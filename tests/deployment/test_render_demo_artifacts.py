import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
import yaml

import pytest

from customer_intelligence.api.app import create_app
from customer_intelligence.config import Settings
from customer_intelligence.dashboard.repository import DashboardRepository
from customer_intelligence.storage.snapshots import checksum_file

# Demo deployment wiring: API and Dashboard on one snapshot.
pytestmark = pytest.mark.integration_api


SOURCE_RUN_ID = "render-demo-source-v1"
SCORE_RUN_ID = "render-demo-score-v1"
RECOMMENDATION_RUN_ID = "render-demo-recommendation-v1"


def test_render_demo_artifacts_are_sanitized_and_loadable(tmp_path: Path):
    destination = tmp_path / "demo-artifacts"

    subprocess.run(
        [
            sys.executable,
            "scripts/build_render_demo_artifacts.py",
            "--destination",
            str(destination),
        ],
        check=True,
    )

    output_dir = destination / "output"
    report_dir = destination / "reports"
    profiles = json.loads(
        (output_dir / SOURCE_RUN_ID / "customer_dataset.json").read_text(encoding="utf-8")
    )
    score_path = output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json"
    score_report = json.loads(
        (report_dir / "sprint2" / SCORE_RUN_ID / "score_dataset_result.json").read_text(encoding="utf-8")
    )[0]

    assert len(profiles) == 100
    assert all(set(profile).isdisjoint({"email", "phone", "birthday", "date_of_birth"}) for profile in profiles)
    assert profiles[0]["name"] == "Demo Customer 001"
    assert score_report["run_id"] == SCORE_RUN_ID
    assert score_report["source_run_id"] == SOURCE_RUN_ID
    assert score_report["dataset_checksum"] == checksum_file(score_path)

    recommendation_path = (
        output_dir
        / "sprint3"
        / RECOMMENDATION_RUN_ID
        / "customer_recommendation_dataset.json"
    )
    recommendation_report = json.loads(
        (
            report_dir
            / "sprint3"
            / RECOMMENDATION_RUN_ID
            / "recommendation_dataset_result.json"
        ).read_text(encoding="utf-8")
    )[0]
    assert recommendation_report["run_id"] == RECOMMENDATION_RUN_ID
    assert recommendation_report["source_run_id"] == SOURCE_RUN_ID
    assert recommendation_report["score_dataset_run_id"] == SCORE_RUN_ID
    assert recommendation_report["dataset_checksum"] == checksum_file(recommendation_path)

    settings = Settings(
        output_dir=output_dir,
        report_dir=report_dir,
        source_run_id=SOURCE_RUN_ID,
        score_dataset_run_id=SCORE_RUN_ID,
        recommendation_dataset_run_id=RECOMMENDATION_RUN_ID,
        customer_intelligence_api_key="test-api-key",
    )
    client = TestClient(create_app(settings), headers={"X-API-Key": "test-api-key"})
    response = client.get("/customer/1/score")

    assert response.status_code == 200
    for path in (
        "/v1/customer/1/summary",
        "/v1/customer/1/insight",
        "/v1/customer/1/recommendation",
    ):
        assert client.get(path).status_code == 200
    assert client.get("/v1/openapi.json").status_code == 200
    assert client.get("/v1/docs").status_code == 200
    assert DashboardRepository(output_dir, report_dir, SCORE_RUN_ID).load().score_run_id == SCORE_RUN_ID


def test_render_blueprint_defines_the_production_api_dashboard_and_pipeline():
    blueprint = yaml.safe_load(Path("render.yaml").read_text(encoding="utf-8"))
    services = {service["name"]: service for service in blueprint["services"]}

    api = services["customer-intelligence-api"]
    dashboard = services["customer-intelligence-dashboard"]
    pipeline = services["customer-intelligence-pipeline"]

    assert api["healthCheckPath"] == "/health"
    api_env_keys = {entry["key"] for entry in api["envVars"]}
    assert "CUSTOMER_INTELLIGENCE_API_KEY" in api_env_keys
    assert "CUSTOMER_INTELLIGENCE_API_KEY" not in {
        entry["key"] for entry in dashboard["envVars"] + pipeline["envVars"]
    }
    assert "uvicorn customer_intelligence.api.app:app" in api["startCommand"]
    assert dashboard["healthCheckPath"] == "/_stcore/health"
    assert "streamlit run src/customer_intelligence/dashboard/app.py" in dashboard["startCommand"]
    assert pipeline["type"] == "cron"
    assert pipeline["schedule"] == "0 19 * * *"
    assert pipeline["startCommand"] == "python -m customer_intelligence.pipelines.production"

    for service in (api, dashboard, pipeline):
        assert service["autoDeployTrigger"] == "off"
        assert "ARTIFACT_BUCKET" in {entry["key"] for entry in service["envVars"]}


def test_render_uses_the_supported_local_python_version():
    assert Path(".python-version").read_text(encoding="utf-8").strip() == "3.13.5"
