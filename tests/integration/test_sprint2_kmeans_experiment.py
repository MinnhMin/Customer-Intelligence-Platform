"""S2-ANL-05 (Bonus) integration: run the K-Means experiment over the real Sprint 2 snapshot.

Uses the deterministic reconciliation fixture (100 customers across all six segments) built by
the real Sprint 1 -> Sprint 2 pipeline, then runs the experiment pipeline against those on-disk
artifacts. No API server / Streamlit needed; numpy is the only extra dependency.
"""

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from customer_intelligence.experiments.kmeans import EXPERIMENT_VERSION, OFFICIAL_SEGMENTS
from customer_intelligence.pipelines.sprint2_kmeans import run_sprint2_kmeans_experiment
from customer_intelligence.reconciliation.fixture import build_reconciliation_fixture
from customer_intelligence.storage.snapshots import checksum_file


def _build_snapshot(base_dir: Path) -> dict:
    """Build the fixture snapshot and recover the pre-validation run id from the score report."""
    fixture = build_reconciliation_fixture(base_dir, as_of_date=date(2026, 7, 23))
    score_report = json.loads(
        (fixture.report_dir / "sprint2" / fixture.final_run_id / "score_dataset_result.json").read_text(
            encoding="utf-8"
        )
    )[0]
    return {
        "base_dir": base_dir,
        "final_run_id": fixture.final_run_id,
        "source_run_id": fixture.source_run_id,
        "prevalidation_run_id": score_report["prevalidation_run_id"],
        "score_dataset_run_id": fixture.final_run_id,
        "output_dir": fixture.output_dir,
        "report_dir": fixture.report_dir,
    }


@pytest.fixture(scope="module")
def _snapshot_template(tmp_path_factory):
    """Build the Sprint 1 -> Sprint 2 workspace once for this module.

    No test receives this directly: `snapshot` hands out a copy, so a test that
    tampers with an artifact cannot reach another test and nothing depends on the
    order the module runs in.
    """
    return _build_snapshot(tmp_path_factory.mktemp("kmeans-workspace"))


@pytest.fixture
def snapshot(_snapshot_template, tmp_path):
    """A private copy of the shared workspace, one per test.

    Copying costs a fraction of rebuilding the pipeline and keeps exactly the
    isolation the per-test build gave: several tests here rewrite datasets and
    reports on purpose.
    """
    workspace = tmp_path / "workspace"
    shutil.copytree(_snapshot_template["base_dir"], workspace)
    return {
        **_snapshot_template,
        "base_dir": workspace,
        "output_dir": workspace / "output",
        "report_dir": workspace / "reports",
    }


def _run(snapshot: dict, **overrides) -> dict:
    return run_sprint2_kmeans_experiment(
        snapshot["source_run_id"],
        snapshot["prevalidation_run_id"],
        snapshot["score_dataset_run_id"],
        snapshot["output_dir"],
        snapshot["report_dir"],
        **overrides,
    )


def test_experiment_assigns_exactly_one_cluster_per_eligible_customer(snapshot):
    summary = _run(snapshot)

    assignments = json.loads(
        (snapshot["output_dir"] / summary["assignments_path"]).read_text(encoding="utf-8")
    )
    score_rows = json.loads(
        (snapshot["output_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "customer_score_dataset.json").read_text(
            encoding="utf-8"
        )
    )
    eligible_ids = {row["customer_id"] for row in score_rows}  # all 100 eligible were scored

    assigned_ids = [a["customer_id"] for a in assignments]
    assert len(assigned_ids) == len(eligible_ids)
    assert set(assigned_ids) == eligible_ids
    assert len(assigned_ids) == len(set(assigned_ids))  # exactly one cluster per customer


def test_assignment_metadata_and_lineage(snapshot):
    summary = _run(snapshot)

    assert summary["experiment_version"] == EXPERIMENT_VERSION
    assert summary["source_run_id"] == snapshot["source_run_id"]
    assert summary["score_dataset_run_id"] == snapshot["score_dataset_run_id"]

    assignments = json.loads(
        (snapshot["output_dir"] / summary["assignments_path"]).read_text(encoding="utf-8")
    )
    for row in assignments:
        assert row["source_run_id"] == snapshot["source_run_id"]
        assert row["score_dataset_run_id"] == snapshot["score_dataset_run_id"]
        assert row["as_of_date"] == "2026-07-23"
        assert row["experiment_version"] == EXPERIMENT_VERSION
        assert isinstance(row["cluster_id"], int)


def test_report_metrics_and_comparison_cover_six_segments(snapshot):
    summary = _run(snapshot)
    report = json.loads(
        (snapshot["report_dir"] / summary["report_path"]).read_text(encoding="utf-8")
    )[0]

    ks = [m["k"] for m in report["metrics_per_k"]]
    assert ks == [2, 3, 4, 5, 6, 7]
    for metric in report["metrics_per_k"]:
        assert set(metric["cluster_sizes"]) == {str(c) for c in range(metric["k"])}
        assert sum(metric["cluster_sizes"].values()) == report["n_customers"]

    assert report["recommended_k"] in ks
    assert report["recommended_reason"]

    table = report["comparison"]["recommended"]["cluster_x_segment"]
    for _cluster, counts in table.items():
        assert set(OFFICIAL_SEGMENTS).issubset(set(counts))
    # Every rule-based segment in the snapshot is represented somewhere in the crosstab.
    total_by_segment = {segment: 0 for segment in OFFICIAL_SEGMENTS}
    for counts in table.values():
        for segment in OFFICIAL_SEGMENTS:
            total_by_segment[segment] += counts[segment]
    assert all(total > 0 for total in total_by_segment.values())


def test_experiment_is_reproducible_for_same_snapshot(snapshot):
    first = _run(snapshot)
    second = _run(snapshot)

    # A fresh run id each time, but the clustering itself is identical.
    assert first["run_id"] != second["run_id"]
    assert first["reproducibility_checksum"] == second["reproducibility_checksum"]
    assert first["recommended_k"] == second["recommended_k"]

    a1 = json.loads((snapshot["output_dir"] / first["assignments_path"]).read_text(encoding="utf-8"))
    a2 = json.loads((snapshot["output_dir"] / second["assignments_path"]).read_text(encoding="utf-8"))

    def strip(rows: list[dict]) -> list[tuple[int, int]]:
        return sorted((row["customer_id"], row["cluster_id"]) for row in rows)

    assert strip(a1) == strip(a2)


def _score_dataset_path(snapshot: dict) -> Path:
    return (
        snapshot["output_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "customer_score_dataset.json"
    )


def _feature_dataset_path(snapshot: dict) -> Path:
    return snapshot["output_dir"] / snapshot["source_run_id"] / "customer_feature_dataset.json"


def _rewrite(path: Path, rows: list[dict]) -> None:
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def _sync_score_checksum(snapshot: dict) -> None:
    dataset_path = _score_dataset_path(snapshot)
    report_path = snapshot["report_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "score_dataset_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report[0]["dataset_checksum"] = checksum_file(dataset_path)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def _sync_feature_dataset_checksum(snapshot: dict) -> None:
    report_path = snapshot["report_dir"] / "sprint2" / snapshot["prevalidation_run_id"] / "prevalidation_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report[0]["feature_dataset_checksum"] = checksum_file(_feature_dataset_path(snapshot))
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def test_rejects_mixed_data_version_in_score_dataset(snapshot):
    path = _score_dataset_path(snapshot)
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0]["data_version"] = "sprint1-other"
    _rewrite(path, rows)
    _sync_score_checksum(snapshot)
    with pytest.raises(ValueError, match="Customer Score Dataset rows do not share a single data_version"):
        _run(snapshot)


def test_rejects_mixed_data_version_in_eligible_feature_rows(snapshot):
    eligible = {row["customer_id"] for row in json.loads(_score_dataset_path(snapshot).read_text(encoding="utf-8"))}
    path = _feature_dataset_path(snapshot)
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        if row.get("customer_id") in eligible:
            row["data_version"] = "sprint1-other"
            break
    _rewrite(path, rows)
    _sync_feature_dataset_checksum(snapshot)
    with pytest.raises(ValueError, match="Feature Dataset eligible rows has mixed data_version"):
        _run(snapshot)


def test_rejects_data_version_mismatch_between_feature_and_score(snapshot):
    # Each side is internally consistent, but they describe different snapshots.
    path = _score_dataset_path(snapshot)
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        row["data_version"] = "sprint1-other"
    _rewrite(path, rows)
    _sync_score_checksum(snapshot)
    with pytest.raises(ValueError, match="data_version do not match"):
        _run(snapshot)


def test_rejects_as_of_date_mismatch_between_feature_and_score(snapshot):
    path = _score_dataset_path(snapshot)
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        row["as_of_date"] = "2026-07-24"  # valid ISO date, but a different snapshot day
    _rewrite(path, rows)
    _sync_score_checksum(snapshot)
    with pytest.raises(ValueError, match="as_of_date do not match"):
        _run(snapshot)


def test_experiment_rejects_broken_lineage(snapshot):
    with pytest.raises(ValueError, match="source_run_id"):
        run_sprint2_kmeans_experiment(
            "not-the-source-run",
            snapshot["prevalidation_run_id"],
            snapshot["score_dataset_run_id"],
            snapshot["output_dir"],
            snapshot["report_dir"],
        )


def test_experiment_rejects_prevalidation_run_id_mismatch(snapshot):
    # Eligibility comes from prevalidation_run_id; the score dataset must be built on that same
    # run. Tamper the score report to name a DIFFERENT prevalidation run (same source) and the
    # experiment must fail fast even though source_run_id and status are still valid.
    report_path = (
        snapshot["report_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "score_dataset_result.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report[0]["prevalidation_run_id"] = "some-other-prevalidation-run"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    with pytest.raises(ValueError, match="pre-validation run"):
        run_sprint2_kmeans_experiment(
            snapshot["source_run_id"],
            snapshot["prevalidation_run_id"],
            snapshot["score_dataset_run_id"],
            snapshot["output_dir"],
            snapshot["report_dir"],
        )


def test_experiment_rejects_score_dataset_checksum_mismatch(snapshot):
    path = _score_dataset_path(snapshot)
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0]["segment"] = "Potential"
    _rewrite(path, rows)

    with pytest.raises(ValueError, match="checksum"):
        _run(snapshot)


def test_experiment_rejects_feature_dataset_changed_after_prevalidation(snapshot):
    path = _feature_dataset_path(snapshot)
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0]["total_revenue"] = "999.00"
    _rewrite(path, rows)

    with pytest.raises(ValueError, match="checksum"):
        _run(snapshot)


def test_experiment_does_not_touch_official_score_dataset(snapshot):
    dataset_path = (
        snapshot["output_dir"] / "sprint2" / snapshot["score_dataset_run_id"] / "customer_score_dataset.json"
    )
    before = dataset_path.read_bytes()
    _run(snapshot)
    assert dataset_path.read_bytes() == before  # experiment only reads the official dataset
