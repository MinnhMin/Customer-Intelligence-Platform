import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_scoring,
    run_sprint2_score_dataset,
    run_sprint2_segmentation,
)

# Score Dataset publication, checksum and lineage.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


ROOT = Path(__file__).parents[2]


def fixture_transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


def _run_all(tmp_path) -> tuple[dict, dict, dict, dict]:
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            sprint1_result = run_sprint1(
                client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23),
            )
    source_run_id = sprint1_result["run_id"]
    prevalidation_result = run_sprint2_prevalidation(
        source_run_id, tmp_path / "output", tmp_path / "reports",
    )
    scoring_result = run_sprint2_scoring(
        source_run_id, prevalidation_result["run_id"], tmp_path / "output", tmp_path / "reports",
    )
    segmentation_result = run_sprint2_segmentation(
        source_run_id, prevalidation_result["run_id"], tmp_path / "output", tmp_path / "reports",
    )
    return sprint1_result, prevalidation_result, scoring_result, segmentation_result


def _report(tmp_path, run_id: str) -> dict:
    path = tmp_path / "reports" / "sprint2" / run_id / "score_dataset_result.json"
    return json.loads(path.read_text(encoding="utf-8"))[0]


@pytest.mark.smoke
def test_score_dataset_publishes_joined_rows_with_final_run_id(tmp_path):
    sprint1, prevalidation, scoring, segmentation = _run_all(tmp_path)

    result = run_sprint2_score_dataset(
        sprint1["run_id"],
        prevalidation["run_id"],
        scoring["run_id"],
        segmentation["run_id"],
        tmp_path / "output",
        tmp_path / "reports",
    )
    report = _report(tmp_path, result["run_id"])
    dataset_path = tmp_path / "output" / "sprint2" / result["run_id"] / "customer_score_dataset.json"
    rows = json.loads(dataset_path.read_text(encoding="utf-8"))

    assert result["valid_count"] == 5
    assert result["quarantined_count"] == 0
    assert report["scoring_run_id"] == scoring["run_id"]
    assert report["segmentation_run_id"] == segmentation["run_id"]
    assert report["reconciliation"] == {
        "input_partition_balanced": True,
        "eligible_partition_balanced": True,
    }
    assert {row["customer_id"] for row in rows} == {1, 2, 3, 4, 5}
    required = {
        "run_id", "customer_id", "segment", "rule_id", "rule_version", "secondary_flags",
        "explanation", "as_of_date", "data_version", "recency_score", "frequency_score",
        "monetary_score", "engagement_score", "customer_score", "score_basis",
        "active_components", "formula_version",
    }
    assert all(required <= row.keys() for row in rows)
    assert all(row["run_id"] == result["run_id"] for row in rows)
    assert all(row["engagement_score"] is None for row in rows)


def test_score_dataset_quarantines_invalid_stage_output(tmp_path):
    sprint1, prevalidation, scoring, segmentation = _run_all(tmp_path)
    scoring_path = tmp_path / "reports" / "sprint2" / scoring["run_id"] / "scoring_result.json"
    scoring_report = json.loads(scoring_path.read_text(encoding="utf-8"))[0]
    scoring_report["scores"][0]["customer_score"] = 101
    scoring_path.write_text(json.dumps([scoring_report]), encoding="utf-8")

    result = run_sprint2_score_dataset(
        sprint1["run_id"], prevalidation["run_id"], scoring["run_id"], segmentation["run_id"],
        tmp_path / "output", tmp_path / "reports",
    )
    report = _report(tmp_path, result["run_id"])

    assert result["valid_count"] == 4
    assert result["quarantined_count"] == 1
    assert report["reconciliation"]["eligible_partition_balanced"] is True
    assert report["quarantined"][0]["customer_id"] == 1
    assert "invalid_customer_score" in report["quarantined"][0]["issue_types"]


def test_score_dataset_rejects_stage_lineage_mismatch(tmp_path):
    sprint1, prevalidation, scoring, segmentation = _run_all(tmp_path)
    segmentation_path = tmp_path / "reports" / "sprint2" / segmentation["run_id"] / "segmentation_result.json"
    segmentation_report = json.loads(segmentation_path.read_text(encoding="utf-8"))[0]
    segmentation_report["source_run_id"] = "different-source"
    segmentation_path.write_text(json.dumps([segmentation_report]), encoding="utf-8")

    with pytest.raises(ValueError, match="source_run_id"):
        run_sprint2_score_dataset(
            sprint1["run_id"], prevalidation["run_id"], scoring["run_id"], segmentation["run_id"],
            tmp_path / "output", tmp_path / "reports",
        )


def test_score_dataset_checksum_is_reproducible_for_same_stage_outputs(tmp_path):
    sprint1, prevalidation, scoring, segmentation = _run_all(tmp_path)
    args = (
        sprint1["run_id"], prevalidation["run_id"], scoring["run_id"], segmentation["run_id"],
        tmp_path / "output", tmp_path / "reports",
    )

    first = run_sprint2_score_dataset(*args)
    second = run_sprint2_score_dataset(*args)

    assert first["run_id"] != second["run_id"]
    assert first["reproducibility_checksum"] == second["reproducibility_checksum"]
