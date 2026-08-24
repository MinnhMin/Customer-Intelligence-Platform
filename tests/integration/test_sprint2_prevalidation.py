import json
from datetime import date
from pathlib import Path

import httpx

import pytest

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import run_sprint2_prevalidation

# Pre-validation over published Sprint 1 artifacts.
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


@pytest.mark.smoke
def test_prevalidation_marks_clean_feature_dataset_fully_eligible(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]

    result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")

    assert result["input_row_count"] == 5
    assert result["eligible_count"] == 5
    assert result["excluded_count"] == 0

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "prevalidation_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert report["status"] == "COMPLETE"
    assert report["source_run_id"] == source_run_id
    assert sorted(report["eligible_customer_ids"]) == [1, 2, 3, 4, 5]
    assert report["excluded"] == []
    assert report["issue_summary"] == {}


def test_prevalidation_excludes_row_with_injected_negative_revenue(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]

    feature_dataset_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))
    rows[0]["total_revenue"] = "-99.00"
    feature_dataset_path.write_text(json.dumps(rows), encoding="utf-8")

    result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")

    assert result["eligible_count"] == 4
    assert result["excluded_count"] == 1

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "prevalidation_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert report["issue_summary"]["negative_revenue"]["count"] == 1
    assert report["excluded"][0]["customer_id"] == rows[0]["customer_id"]


def test_prevalidation_excludes_row_with_null_total_revenue(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]

    feature_dataset_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))
    rows[0]["total_revenue"] = None
    feature_dataset_path.write_text(json.dumps(rows), encoding="utf-8")

    result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")

    assert result["eligible_count"] == 4
    assert result["excluded_count"] == 1

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "prevalidation_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert report["issue_summary"]["missing_required_feature"]["count"] == 1


def _transport_with_conflicting_duplicate_booking(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    if name == "bookings.json":
        duplicate = dict(next(booking for booking in payload["data"] if booking["id"] == 2))
        duplicate["customer_id"] = 1
        payload["data"].append(duplicate)
    return httpx.Response(200, json=payload, request=request)


def test_prevalidation_carries_forward_sprint1_conflicting_duplicate_booking(tmp_path):
    transport = httpx.MockTransport(_transport_with_conflicting_duplicate_booking)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            sprint1_result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))
    source_run_id = sprint1_result["run_id"]

    result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "prevalidation_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert report["carried_forward_issues"]["duplicate_booking_conflicting"]["count"] == 1
    # The conflicting booking is already excluded upstream by Sprint 1 -- it
    # must not cause a *new* S2-DATA-01 exclusion on top of that.
    assert report["excluded"] == []


def test_prevalidation_rejects_batch_with_mixed_as_of_date(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]

    feature_dataset_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))
    rows[0]["as_of_date"] = "2026-07-24"
    feature_dataset_path.write_text(json.dumps(rows), encoding="utf-8")

    result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")

    assert result["status"] == "REJECTED"

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "prevalidation_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert report["status"] == "REJECTED"
    assert "2026-07-24" in report["batch_rejection_reason"]
    assert report["eligible_customer_ids"] == []
