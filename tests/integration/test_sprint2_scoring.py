import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import run_sprint2_prevalidation, run_sprint2_scoring

# Scoring over published artifacts plus lineage refusals.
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
def test_scoring_scores_every_eligible_row_from_clean_dataset(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    prevalidation_result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")

    result = run_sprint2_scoring(
        source_run_id, prevalidation_result["run_id"], tmp_path / "output", tmp_path / "reports",
    )

    assert result["scored_count"] == 5
    assert result["skipped_count"] == 0

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "scoring_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert report["formula_version"] == "sprint2-score-rfm-v1"
    assert len(report["scores"]) == 5
    for score in report["scores"]:
        assert score["run_id"] == result["run_id"]
        assert score["source_run_id"] == source_run_id
        assert score["engagement_score"] is None
        assert score["score_basis"] == "RFM_ONLY"
        assert score["active_components"] == ["R", "F", "M"]
        assert 0 <= score["customer_score"] <= 100


def test_scoring_skips_row_excluded_by_prevalidation(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]

    feature_dataset_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))
    excluded_customer_id = rows[0]["customer_id"]
    rows[0]["total_revenue"] = "-99.00"
    feature_dataset_path.write_text(json.dumps(rows), encoding="utf-8")

    prevalidation_result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")
    result = run_sprint2_scoring(
        source_run_id, prevalidation_result["run_id"], tmp_path / "output", tmp_path / "reports",
    )

    assert result["scored_count"] == 4
    assert result["skipped_count"] == 1

    report_path = tmp_path / "reports" / "sprint2" / result["run_id"] / "scoring_result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]
    assert excluded_customer_id not in {s["customer_id"] for s in report["scores"]}
    assert report["skipped"][0]["customer_id"] == excluded_customer_id
    assert report["skipped"][0]["issue_types"] == ["negative_revenue"]


def test_scoring_rejects_feature_dataset_changed_after_prevalidation(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    prevalidation_result = run_sprint2_prevalidation(
        source_run_id, tmp_path / "output", tmp_path / "reports"
    )

    feature_dataset_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))
    rows[0]["booking_count"] += 1
    feature_dataset_path.write_text(json.dumps(rows), encoding="utf-8")

    with pytest.raises(ValueError, match="checksum"):
        run_sprint2_scoring(
            source_run_id,
            prevalidation_result["run_id"],
            tmp_path / "output",
            tmp_path / "reports",
        )


def test_scoring_rejects_rejected_prevalidation(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]

    feature_dataset_path = tmp_path / "output" / source_run_id / "customer_feature_dataset.json"
    rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))
    rows[0]["as_of_date"] = "2026-07-24"
    feature_dataset_path.write_text(json.dumps(rows), encoding="utf-8")

    prevalidation_result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")
    with pytest.raises(ValueError, match="not COMPLETE"):
        run_sprint2_scoring(
            source_run_id, prevalidation_result["run_id"], tmp_path / "output", tmp_path / "reports",
        )


def test_scoring_rejects_prevalidation_for_different_source(tmp_path):
    sprint1_result = _run_sprint1(tmp_path)
    source_run_id = sprint1_result["run_id"]
    prevalidation_result = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")

    with pytest.raises(ValueError, match="source_run_id"):
        run_sprint2_scoring(
            "different-source-run", prevalidation_result["run_id"], tmp_path / "output", tmp_path / "reports",
        )
