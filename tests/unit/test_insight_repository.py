import json
import os

import pytest

from customer_intelligence.api.repository import (
    ScoreCorrupt,
    ScoreNotReady,
    SnapshotRepository,
    SourceUnavailable,
)
from customer_intelligence.storage.snapshots import checksum_file

# Repository loading plus checksum, lineage and corruption handling.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


def _repo(snapshot_dirs, sids, *, source_run_id=..., score_run_id=...) -> SnapshotRepository:
    output_dir, report_dir = snapshot_dirs
    return SnapshotRepository(
        output_dir,
        report_dir,
        source_run_id=sids.source_run_id if source_run_id is ... else source_run_id,
        score_dataset_run_id=sids.final_run_id if score_run_id is ... else score_run_id,
    )


def _score_report_path(snapshot_dirs, sids):
    _, report_dir = snapshot_dirs
    return report_dir / "sprint2" / sids.final_run_id / "score_dataset_result.json"


# --- source snapshot ---

def test_source_snapshot_loads_and_classifies(snapshot_dirs, sids):
    source = _repo(snapshot_dirs, sids).get_source_snapshot()

    assert source.source_run_id == sids.source_run_id
    assert source.as_of_date == sids.as_of_date
    assert source.data_version == sids.data_version
    assert set(source.profiles) == {sids.scored, sids.scored_zero, sids.quarantined, sids.profile_only}
    assert source.feature_availability(sids.scored) == "AVAILABLE"
    assert source.feature_availability(sids.quarantined) == "UNAVAILABLE_PREVALIDATION"
    assert source.is_quarantined(sids.quarantined) is True
    assert source.is_quarantined(sids.scored) is False


def test_unconfigured_source_is_unavailable(snapshot_dirs, sids):
    with pytest.raises(SourceUnavailable):
        _repo(snapshot_dirs, sids, source_run_id=None).get_source_snapshot()


def test_missing_source_artifacts_unavailable(snapshot_dirs, sids):
    with pytest.raises(SourceUnavailable):
        _repo(snapshot_dirs, sids, source_run_id="nope").get_source_snapshot()


def test_duplicate_profile_customer_id_is_unavailable(snapshot_dirs, sids):
    output_dir, _ = snapshot_dirs
    path = output_dir / sids.source_run_id / "customer_dataset.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append(dict(records[0]))  # duplicate customer_id
    path.write_text(json.dumps(records), encoding="utf-8")
    with pytest.raises(SourceUnavailable):
        _repo(snapshot_dirs, sids).get_source_snapshot()


def test_source_reloads_when_feature_file_changes(snapshot_dirs, sids):
    repo = _repo(snapshot_dirs, sids)
    first = repo.get_source_snapshot()
    assert repo.get_source_snapshot() is first  # cached

    output_dir, _ = snapshot_dirs
    path = output_dir / sids.source_run_id / "customer_feature_dataset.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records = [r for r in records if r["customer_id"] != sids.profile_only]
    path.write_text(json.dumps(records), encoding="utf-8")
    os.utime(path, (10_000_000, 10_000_000))  # force a distinct mtime

    reloaded = repo.get_source_snapshot()
    assert reloaded is not first
    assert sids.profile_only not in reloaded.features


# --- score snapshot ---

def test_score_snapshot_loads(snapshot_dirs, sids):
    score = _repo(snapshot_dirs, sids).get_score_snapshot()
    assert score.final_run_id == sids.final_run_id
    assert set(score.score_rows) == {sids.scored, sids.scored_zero}


def test_unconfigured_score_not_ready(snapshot_dirs, sids):
    with pytest.raises(ScoreNotReady):
        _repo(snapshot_dirs, sids, score_run_id=None).get_score_snapshot()


def test_missing_score_artifact_not_ready(snapshot_dirs, sids):
    with pytest.raises(ScoreNotReady):
        _repo(snapshot_dirs, sids, score_run_id="nope").get_score_snapshot()


def test_corrupt_score_dataset_raises(snapshot_dirs, sids):
    output_dir, _ = snapshot_dirs
    dataset = output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    dataset.write_text("{ not valid json", encoding="utf-8")
    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_score_dataset_checksum_mismatch_raises(snapshot_dirs, sids):
    output_dir, _ = snapshot_dirs
    dataset = output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    records = json.loads(dataset.read_text(encoding="utf-8"))
    records[0]["customer_score"] = 42
    dataset.write_text(json.dumps(records), encoding="utf-8")

    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_invalid_score_dataset_value_raises(snapshot_dirs, sids):
    output_dir, _ = snapshot_dirs
    dataset = output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    records = json.loads(dataset.read_text(encoding="utf-8"))
    records[0]["customer_score"] = "83"
    dataset.write_text(json.dumps(records), encoding="utf-8")
    _rewrite_report(snapshot_dirs, sids, dataset_checksum=checksum_file(dataset))

    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


@pytest.mark.parametrize("field, value", [
    ("rule_version", "s2-segmentation-draft-v0"),
    ("formula_version", "sprint2-score-rfm-v0"),
])
def test_unsupported_version_raises(snapshot_dirs, sids, field, value):
    output_dir, _ = snapshot_dirs
    dataset = output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    records = json.loads(dataset.read_text(encoding="utf-8"))
    records[0][field] = value
    dataset.write_text(json.dumps(records), encoding="utf-8")
    _rewrite_report(snapshot_dirs, sids, dataset_checksum=checksum_file(dataset))

    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_duplicate_score_customer_id_raises(snapshot_dirs, sids):
    output_dir, _ = snapshot_dirs
    dataset = output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    records = json.loads(dataset.read_text(encoding="utf-8"))
    records.append(dict(records[0]))  # duplicate customer_id
    dataset.write_text(json.dumps(records), encoding="utf-8")
    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_score_reloads_when_dataset_changes(snapshot_dirs, sids):
    repo = _repo(snapshot_dirs, sids)
    first = repo.get_score_snapshot()
    assert repo.get_score_snapshot() is first  # cached

    output_dir, _ = snapshot_dirs
    dataset = output_dir / "sprint2" / sids.final_run_id / "customer_score_dataset.json"
    records = json.loads(dataset.read_text(encoding="utf-8"))
    records[0]["customer_score"] = 42
    dataset.write_text(json.dumps(records), encoding="utf-8")
    _rewrite_report(snapshot_dirs, sids, dataset_checksum=checksum_file(dataset))
    os.utime(dataset, (10_000_000, 10_000_000))

    reloaded = repo.get_score_snapshot()
    assert reloaded is not first
    assert reloaded.score_rows[sids.scored]["customer_score"] == 42


# --- score lineage validation ---

def _rewrite_report(snapshot_dirs, sids, **changes) -> None:
    path = _score_report_path(snapshot_dirs, sids)
    report = json.loads(path.read_text(encoding="utf-8"))[0]
    report.update(changes)
    path.write_text(json.dumps([report]), encoding="utf-8")


def test_report_source_run_id_mismatch_raises_corrupt(snapshot_dirs, sids):
    _rewrite_report(snapshot_dirs, sids, source_run_id="some-other-source")
    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_report_run_id_mismatch_raises_corrupt(snapshot_dirs, sids):
    _rewrite_report(snapshot_dirs, sids, run_id="some-other-run")
    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_report_incomplete_status_raises_corrupt(snapshot_dirs, sids):
    _rewrite_report(snapshot_dirs, sids, status="REJECTED")
    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_report_missing_raises_corrupt(snapshot_dirs, sids):
    _score_report_path(snapshot_dirs, sids).unlink()
    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_report_not_single_object_raises_corrupt(snapshot_dirs, sids):
    _score_report_path(snapshot_dirs, sids).write_text("[]", encoding="utf-8")
    with pytest.raises(ScoreCorrupt):
        _repo(snapshot_dirs, sids).get_score_snapshot()


def test_score_reloads_when_report_changes(snapshot_dirs, sids):
    repo = _repo(snapshot_dirs, sids)
    first = repo.get_score_snapshot()
    assert repo.get_score_snapshot() is first  # cached

    _rewrite_report(snapshot_dirs, sids)  # rewrite identical content, new mtime
    os.utime(_score_report_path(snapshot_dirs, sids), (10_000_000, 10_000_000))

    reloaded = repo.get_score_snapshot()
    assert reloaded is not first


# --- best-effort metadata ---

def test_meta_best_effort_null_when_nothing_configured(snapshot_dirs, sids):
    repo = _repo(snapshot_dirs, sids, source_run_id=None, score_run_id=None)
    assert repo.customer_meta_best_effort() == {"as_of_date": None, "data_version": None, "run_id": None}
    assert repo.segments_meta_best_effort() == {"as_of_date": None, "data_version": None}


def test_customer_meta_best_effort_falls_back_to_source(snapshot_dirs, sids):
    repo = _repo(snapshot_dirs, sids, score_run_id=None)
    meta = repo.customer_meta_best_effort()
    assert meta["as_of_date"] == sids.as_of_date
    assert meta["run_id"] is None
