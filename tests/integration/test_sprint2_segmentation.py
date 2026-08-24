import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_segmentation,
)

# Segmentation over published artifacts plus quarantine.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


ROOT = Path(__file__).parents[2]


def fixture_transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


def _run_sprint1(tmp_path) -> dict:
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            return run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))


def _run_prevalidation(tmp_path) -> tuple[dict, dict]:
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    prevalidation_result = run_sprint2_prevalidation(
        source_run_id, tmp_path / "output", tmp_path / "reports",
    )
    return sprint1_result, prevalidation_result


def _read_result(tmp_path, result: dict) -> dict:
    path = tmp_path / "reports" / "sprint2" / result["run_id"] / "segmentation_result.json"
    return json.loads(path.read_text(encoding="utf-8"))[0]


@pytest.mark.smoke
def test_segmentation_runs_for_all_clean_eligible_rows(tmp_path):
    sprint1_result, prevalidation_result = _run_prevalidation(tmp_path)

    result = run_sprint2_segmentation(
        sprint1_result["run_id"],
        prevalidation_result["run_id"],
        tmp_path / "output",
        tmp_path / "reports",
    )
    report = _read_result(tmp_path, result)

    assert result["segmented_count"] == 5
    assert result["skipped_count"] == 0
    assert report["rule_version"] == "s2-segmentation-draft-v1"
    assert {row["customer_id"] for row in report["segments"]} == {1, 2, 3, 4, 5}
    assert {row["customer_id"] for row in report["segments"] if row["segment"] == "New Customer"} == {3, 4, 5}
    assert {row["customer_id"] for row in report["segments"] if row["segment"] == "Potential"} == {1, 2}
    for row in report["segments"]:
        assert row["run_id"] == result["run_id"]
        assert row["source_run_id"] == sprint1_result["run_id"]
        assert row["segment"] is not None


def test_segmentation_carries_prevalidation_exclusions(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    feature_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_path.read_text(encoding="utf-8"))
    excluded_customer_id = rows[0]["customer_id"]
    rows[0]["total_revenue"] = "-5.00"
    feature_path.write_text(json.dumps(rows), encoding="utf-8")

    prevalidation_result = run_sprint2_prevalidation(
        source_run_id, tmp_path / "output", tmp_path / "reports",
    )
    result = run_sprint2_segmentation(
        source_run_id,
        prevalidation_result["run_id"],
        tmp_path / "output",
        tmp_path / "reports",
    )
    report = _read_result(tmp_path, result)

    assert result["segmented_count"] == 4
    assert result["skipped_count"] == 1
    assert excluded_customer_id not in {row["customer_id"] for row in report["segments"]}
    assert report["skipped"][0]["customer_id"] == excluded_customer_id
    assert report["skipped"][0]["issue_types"] == ["negative_revenue"]


def test_segmentation_carries_missing_nullable_feature_from_prevalidation(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    feature_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_path.read_text(encoding="utf-8"))
    excluded_customer_id = rows[0]["customer_id"]
    del rows[0]["days_since_last_booking"]
    feature_path.write_text(json.dumps(rows), encoding="utf-8")

    prevalidation_result = run_sprint2_prevalidation(
        source_run_id, tmp_path / "output", tmp_path / "reports",
    )
    result = run_sprint2_segmentation(
        source_run_id,
        prevalidation_result["run_id"],
        tmp_path / "output",
        tmp_path / "reports",
    )
    report = _read_result(tmp_path, result)

    assert result["segmented_count"] == 4
    skipped = next(row for row in report["skipped"] if row["customer_id"] == excluded_customer_id)
    assert skipped["issue_types"] == ["missing_required_feature"]
    assert "segmentation_input_error" not in skipped["issue_types"]


def test_segmentation_quarantines_missing_profile(tmp_path):
    sprint1_result, prevalidation_result = _run_prevalidation(tmp_path)
    source_run_id = sprint1_result["run_id"]
    profile_path = tmp_path / "output" / source_run_id / "customer_dataset.json"
    profiles = json.loads(profile_path.read_text(encoding="utf-8"))
    missing_customer_id = profiles[0]["customer_id"]
    profile_path.write_text(
        json.dumps([profile for profile in profiles if profile["customer_id"] != missing_customer_id]),
        encoding="utf-8",
    )

    result = run_sprint2_segmentation(
        source_run_id,
        prevalidation_result["run_id"],
        tmp_path / "output",
        tmp_path / "reports",
    )
    report = _read_result(tmp_path, result)

    assert result["segmented_count"] == 4
    assert report["skipped"][-1] == {
        "customer_id": missing_customer_id,
        "issue_types": ["missing_customer_profile"],
        "reasons": ["Customer Profile row is missing for an eligible customer."],
    }


def test_segmentation_quarantines_invalid_profile_timestamp(tmp_path):
    sprint1_result, prevalidation_result = _run_prevalidation(tmp_path)
    source_run_id = sprint1_result["run_id"]
    profile_path = tmp_path / "output" / source_run_id / "customer_dataset.json"
    profiles = json.loads(profile_path.read_text(encoding="utf-8"))
    invalid_customer_id = profiles[0]["customer_id"]
    profiles[0]["created_at"] = "2026-07-24T00:00:00+00:00"
    profile_path.write_text(json.dumps(profiles), encoding="utf-8")

    result = run_sprint2_segmentation(
        source_run_id,
        prevalidation_result["run_id"],
        tmp_path / "output",
        tmp_path / "reports",
    )
    report = _read_result(tmp_path, result)

    assert result["segmented_count"] == 4
    skipped = next(row for row in report["skipped"] if row["customer_id"] == invalid_customer_id)
    assert skipped["issue_types"] == ["segmentation_input_error"]
    assert "created_at is after as_of_date" in skipped["reasons"][0]


def test_segmentation_rejects_incomplete_prevalidation(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    feature_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_path.read_text(encoding="utf-8"))
    rows[0]["as_of_date"] = "2026-07-24"
    feature_path.write_text(json.dumps(rows), encoding="utf-8")
    prevalidation_result = run_sprint2_prevalidation(
        source_run_id, tmp_path / "output", tmp_path / "reports",
    )

    with pytest.raises(ValueError, match="not COMPLETE"):
        run_sprint2_segmentation(
            source_run_id,
            prevalidation_result["run_id"],
            tmp_path / "output",
            tmp_path / "reports",
        )


def test_segmentation_rejects_prevalidation_for_different_source(tmp_path):
    _sprint1_result, prevalidation_result = _run_prevalidation(tmp_path)

    with pytest.raises(ValueError, match="source_run_id"):
        run_sprint2_segmentation(
            "different-source-run",
            prevalidation_result["run_id"],
            tmp_path / "output",
            tmp_path / "reports",
        )


def test_segmentation_rejects_mixed_data_versions(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    feature_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_path.read_text(encoding="utf-8"))
    rows[0]["data_version"] = "sprint2"
    feature_path.write_text(json.dumps(rows), encoding="utf-8")
    prevalidation_result = run_sprint2_prevalidation(
        source_run_id, tmp_path / "output", tmp_path / "reports",
    )

    with pytest.raises(ValueError, match="data_version"):
        run_sprint2_segmentation(
            source_run_id,
            prevalidation_result["run_id"],
            tmp_path / "output",
            tmp_path / "reports",
        )
