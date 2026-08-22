"""S2-ANL-06 (Bonus) integration: run the simple CLV experiment over the real Sprint 2 snapshot.

Uses the deterministic reconciliation fixture (100 customers across all six segments) built by
the real Sprint 1 -> Sprint 2 pipeline, then runs the CLV pipeline against those on-disk
artifacts. Standard library only; no API server / Streamlit / numpy needed.
"""

import json
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from customer_intelligence.experiments.clv import FORMULA_VERSION
from customer_intelligence.pipelines.sprint2_clv import run_sprint2_clv_experiment
from customer_intelligence.reconciliation.fixture import build_reconciliation_fixture
from customer_intelligence.storage.snapshots import checksum_file


def _build_snapshot(base_dir: Path) -> dict:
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
        "output_dir": fixture.output_dir,
        "report_dir": fixture.report_dir,
    }


def _eligible_ids(snapshot: dict) -> set[int]:
    prevalidation = json.loads(
        (snapshot["report_dir"] / "sprint2" / snapshot["prevalidation_run_id"] / "prevalidation_result.json").read_text(
            encoding="utf-8"
        )
    )[0]
    return set(prevalidation["eligible_customer_ids"])


@pytest.fixture(scope="module")
def _snapshot_template(tmp_path_factory):
    """Build the Sprint 1 -> Sprint 2 workspace once for this module.

    No test receives this directly: `snapshot` hands out a copy, so a test that
    tampers with an artifact cannot reach another test and nothing depends on the
    order the module runs in.
    """
    return _build_snapshot(tmp_path_factory.mktemp("clv-workspace"))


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


def _run(snapshot: dict) -> dict:
    return run_sprint2_clv_experiment(
        snapshot["source_run_id"],
        snapshot["prevalidation_run_id"],
        snapshot["output_dir"],
        snapshot["report_dir"],
    )


def _feature_dataset_path(snapshot: dict) -> Path:
    return snapshot["output_dir"] / snapshot["source_run_id"] / "customer_feature_dataset.json"


def _sync_feature_dataset_checksum(snapshot: dict) -> None:
    path = snapshot["report_dir"] / "sprint2" / snapshot["prevalidation_run_id"] / "prevalidation_result.json"
    prevalidation = json.loads(path.read_text(encoding="utf-8"))
    prevalidation[0]["feature_dataset_checksum"] = checksum_file(_feature_dataset_path(snapshot))
    path.write_text(json.dumps(prevalidation, ensure_ascii=False, indent=2), encoding="utf-8")


def test_clv_output_one_row_per_eligible_customer(snapshot):
    summary = _run(snapshot)
    rows = json.loads((snapshot["output_dir"] / summary["output_path"]).read_text(encoding="utf-8"))

    eligible = _eligible_ids(snapshot)
    ids = [r["customer_id"] for r in rows]
    assert set(ids) == eligible
    assert len(ids) == len(eligible) == len(set(ids))


def test_output_row_metadata_and_lineage(snapshot):
    summary = _run(snapshot)
    assert summary["formula_version"] == FORMULA_VERSION
    assert summary["source_run_id"] == snapshot["source_run_id"]

    rows = json.loads((snapshot["output_dir"] / summary["output_path"]).read_text(encoding="utf-8"))
    for row in rows:
        assert row["source_run_id"] == snapshot["source_run_id"]
        assert row["prevalidation_run_id"] == snapshot["prevalidation_run_id"]
        assert row["as_of_date"] == "2026-07-23"
        assert row["formula_version"] == FORMULA_VERSION
        # historical + projected identity holds on the serialized (string) money values.
        assert Decimal(row["clv_simple_total"]) == Decimal(row["historical_value"]) + Decimal(
            row["projected_future_value"]
        )


def test_new_customers_have_historical_but_no_projection(snapshot):
    # The fixture's 35 New Customers have no booking; they must keep historical (0.00 here) and
    # a zero projection with the no-booking reason -- never dropped, never invented.
    summary = _run(snapshot)
    rows = json.loads((snapshot["output_dir"] / summary["output_path"]).read_text(encoding="utf-8"))

    no_booking = [r for r in rows if r["projection_reason"] == "NO_VALID_BOOKING_ACTIVITY_FOR_PROJECTION"]
    assert len(no_booking) == 35
    for row in no_booking:
        assert Decimal(row["projected_future_value"]) == Decimal("0.00")
        assert row["observation_months"] is None


def test_report_written_to_separate_path_with_summary(snapshot):
    summary = _run(snapshot)
    report = json.loads((snapshot["report_dir"] / summary["report_path"]).read_text(encoding="utf-8"))[0]

    assert summary["output_path"].startswith("sprint2/clv/")
    assert summary["report_path"].startswith("sprint2/clv/")
    assert report["eligible_customer_count"] == len(_eligible_ids(snapshot))
    assert report["projected_customer_count"] + sum(report["no_projection_by_reason"].values()) == report[
        "eligible_customer_count"
    ]
    for metric in ("historical_value", "projected_future_value", "clv_simple_total"):
        assert set(report["summary"][metric]) == {"min", "median", "p75", "p90", "max", "total"}


def test_rejects_broken_source_lineage(snapshot):
    with pytest.raises(ValueError, match="source_run_id"):
        run_sprint2_clv_experiment(
            "not-the-source-run",
            snapshot["prevalidation_run_id"],
            snapshot["output_dir"],
            snapshot["report_dir"],
        )


def test_rejects_prevalidation_not_complete(snapshot):
    prevalidation_path = (
        snapshot["report_dir"] / "sprint2" / snapshot["prevalidation_run_id"] / "prevalidation_result.json"
    )
    data = json.loads(prevalidation_path.read_text(encoding="utf-8"))
    data[0]["status"] = "REJECTED"
    prevalidation_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="COMPLETE"):
        _run(snapshot)


def test_rejects_eligible_customer_missing_feature_row(snapshot):
    prevalidation_path = (
        snapshot["report_dir"] / "sprint2" / snapshot["prevalidation_run_id"] / "prevalidation_result.json"
    )
    data = json.loads(prevalidation_path.read_text(encoding="utf-8"))
    data[0]["eligible_customer_ids"] = data[0]["eligible_customer_ids"] + [999999]
    prevalidation_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        _run(snapshot)


def test_rejects_feature_dataset_changed_after_prevalidation(snapshot):
    path = _feature_dataset_path(snapshot)
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0]["total_revenue"] = "999.00"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    with pytest.raises(ValueError, match="checksum"):
        _run(snapshot)


def test_experiment_is_reproducible_for_same_snapshot(snapshot):
    first = _run(snapshot)
    second = _run(snapshot)
    assert first["run_id"] != second["run_id"]
    assert first["reproducibility_checksum"] == second["reproducibility_checksum"]
    r1 = json.loads((snapshot["output_dir"] / first["output_path"]).read_text(encoding="utf-8"))
    r2 = json.loads((snapshot["output_dir"] / second["output_path"]).read_text(encoding="utf-8"))

    def strip(rows: list[dict]) -> list[dict]:
        return [dict(row) for row in sorted(rows, key=lambda row: row["customer_id"])]

    assert strip(r1) == strip(r2)


def _tamper_first_eligible_data_version(snapshot: dict, new_value) -> None:
    """Set the data_version of one eligible customer's feature row and rewrite the artifact."""
    eligible = _eligible_ids(snapshot)
    feature_path = snapshot["output_dir"] / snapshot["source_run_id"] / "customer_feature_dataset.json"
    rows = json.loads(feature_path.read_text(encoding="utf-8"))
    for row in rows:
        if row.get("customer_id") in eligible:
            row["data_version"] = new_value
            break
    feature_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def test_rejects_mixed_data_versions_across_eligible_rows(snapshot):
    _tamper_first_eligible_data_version(snapshot, "sprint1-other")
    _sync_feature_dataset_checksum(snapshot)
    with pytest.raises(ValueError, match="data_version"):
        _run(snapshot)


@pytest.mark.parametrize("bad_value", [None, ""])
def test_rejects_null_or_empty_data_version(snapshot, bad_value):
    _tamper_first_eligible_data_version(snapshot, bad_value)
    _sync_feature_dataset_checksum(snapshot)
    with pytest.raises(ValueError, match="data_version"):
        _run(snapshot)


def test_experiment_does_not_touch_official_score_dataset(snapshot):
    dataset_path = (
        snapshot["output_dir"] / "sprint2" / snapshot["final_run_id"] / "customer_score_dataset.json"
    )
    before = dataset_path.read_bytes()
    _run(snapshot)
    assert dataset_path.read_bytes() == before
