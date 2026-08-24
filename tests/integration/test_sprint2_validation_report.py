import json
from datetime import date
from pathlib import Path

import httpx

import pytest

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_score_dataset,
    run_sprint2_scoring,
    run_sprint2_segmentation,
    run_sprint2_validation_report,
)

# Sprint 2 validation report end to end.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


ROOT = Path(__file__).parents[2]


def fixture_transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


def _run_up_to_score_dataset(tmp_path) -> dict:
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            sprint1 = run_sprint1(
                client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23),
            )
    prevalidation = run_sprint2_prevalidation(sprint1["run_id"], tmp_path / "output", tmp_path / "reports")
    scoring = run_sprint2_scoring(
        sprint1["run_id"], prevalidation["run_id"], tmp_path / "output", tmp_path / "reports",
    )
    segmentation = run_sprint2_segmentation(
        sprint1["run_id"], prevalidation["run_id"], tmp_path / "output", tmp_path / "reports",
    )
    score_dataset = run_sprint2_score_dataset(
        sprint1["run_id"], prevalidation["run_id"], scoring["run_id"], segmentation["run_id"],
        tmp_path / "output", tmp_path / "reports",
    )
    return {
        "source_run_id": sprint1["run_id"],
        "prevalidation_run_id": prevalidation["run_id"],
        "score_dataset_run_id": score_dataset["run_id"],
    }


def test_validation_report_is_generated_end_to_end(tmp_path):
    ids = _run_up_to_score_dataset(tmp_path)

    result = run_sprint2_validation_report(
        ids["source_run_id"], ids["prevalidation_run_id"], ids["score_dataset_run_id"],
        tmp_path / "output", tmp_path / "reports",
    )

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "sprint2_validation_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]

    assert report["source_run_id"] == ids["source_run_id"]
    assert report["score_dataset_run_id"] == ids["score_dataset_run_id"]
    assert report["counts"]["valid_count"] == 5
    assert report["counts_reconciliation"] == {
        "input_partition_balanced": True,
        "eligible_partition_balanced": True,
    }
    assert sum(report["segment_distribution"].values()) == 5
    assert report["out_of_range_count"] == 0
    assert report["reproducibility"]["reproducibility_checksum"]
    assert report["reconciliation"] == {"status": "NOT_RUN", "passed": None, "failed_checks": []}


def test_validation_report_picks_up_reconciliation_report_when_present(tmp_path):
    ids = _run_up_to_score_dataset(tmp_path)
    reconciliation_path = (
        tmp_path / "reports" / "sprint2" / ids["score_dataset_run_id"] / "reconciliation_report.json"
    )
    write_json_records(reconciliation_path, [{
        "passed": False,
        "checks": [{"name": "vip_list_vs_dataset", "passed": False}],
    }])

    result = run_sprint2_validation_report(
        ids["source_run_id"], ids["prevalidation_run_id"], ids["score_dataset_run_id"],
        tmp_path / "output", tmp_path / "reports",
    )

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "sprint2_validation_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]

    assert report["reconciliation"] == {
        "status": "AVAILABLE",
        "passed": False,
        "failed_checks": ["vip_list_vs_dataset"],
    }
