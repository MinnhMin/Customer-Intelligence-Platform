import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_score_dataset,
    run_sprint2_scoring,
    run_sprint2_segmentation,
)
from customer_intelligence.pipelines.sprint3 import (
    run_sprint3_recommendations,
    run_sprint3_validation_report,
)

# Recommendation validation report end to end.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


ROOT = Path(__file__).parents[2]
RULES_YAML = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"


def fixture_transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


@pytest.fixture
def snapshot(tmp_path):
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            sprint1 = run_sprint1(
                client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23),
            )
    source_run_id = sprint1["run_id"]
    prevalidation = run_sprint2_prevalidation(source_run_id, tmp_path / "output", tmp_path / "reports")
    scoring = run_sprint2_scoring(source_run_id, prevalidation["run_id"], tmp_path / "output", tmp_path / "reports")
    segmentation = run_sprint2_segmentation(
        source_run_id, prevalidation["run_id"], tmp_path / "output", tmp_path / "reports",
    )
    score_dataset = run_sprint2_score_dataset(
        source_run_id, prevalidation["run_id"], scoring["run_id"], segmentation["run_id"],
        tmp_path / "output", tmp_path / "reports",
    )
    recommendation = run_sprint3_recommendations(
        source_run_id, score_dataset["run_id"], RULES_YAML, tmp_path / "output", tmp_path / "reports",
    )
    return {
        "source_run_id": source_run_id,
        "score_dataset_run_id": score_dataset["run_id"],
        "recommendation_run_id": recommendation["run_id"],
        "output_dir": tmp_path / "output",
        "report_dir": tmp_path / "reports",
    }


def test_validation_report_is_generated_end_to_end(snapshot):
    result = run_sprint3_validation_report(
        snapshot["source_run_id"],
        snapshot["score_dataset_run_id"],
        snapshot["recommendation_run_id"],
        RULES_YAML,
        snapshot["output_dir"],
        snapshot["report_dir"],
    )

    report_path = snapshot["report_dir"] / "sprint3" / result["run_id"] / "recommendation_validation_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))[0]

    assert report["source_run_id"] == snapshot["source_run_id"]
    assert report["recommendation_run_id"] == snapshot["recommendation_run_id"]
    assert report["counts_reconciliation"]["input_partition_balanced"] is True
    assert report["findings"] == []
    assert report["validation_status"] == "PASS"
    assert sum(item["matched_count"] for item in report["rule_coverage"]) == report["counts"]["output_count"]


def test_validation_report_rejects_ruleset_mismatch(snapshot):
    other_rules = ROOT / "recommendation_rules_v1_mismatch.does.not.exist.yaml"
    with pytest.raises((ValueError, FileNotFoundError)):
        run_sprint3_validation_report(
            snapshot["source_run_id"],
            snapshot["score_dataset_run_id"],
            snapshot["recommendation_run_id"],
            other_rules,
            snapshot["output_dir"],
            snapshot["report_dir"],
        )


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda report: report.__setitem__("run_id", "other-run"), r"run_id"),
        (lambda report: report.__setitem__("dataset_path", "sprint3/other/dataset.json"), r"dataset_path"),
        (lambda report: report.__setitem__("dataset_checksum", "0" * 64), r"checksum"),
        (lambda report: report.__setitem__("output_count", 99), r"output_count"),
    ],
)
def test_validation_report_rejects_recommendation_artifact_lineage_faults(snapshot, mutate, message):
    report_path = (
        snapshot["report_dir"]
        / "sprint3"
        / snapshot["recommendation_run_id"]
        / "recommendation_dataset_result.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    mutate(report[0])
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        run_sprint3_validation_report(
            snapshot["source_run_id"],
            snapshot["score_dataset_run_id"],
            snapshot["recommendation_run_id"],
            RULES_YAML,
            snapshot["output_dir"],
            snapshot["report_dir"],
        )
