import json
from datetime import date
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from customer_intelligence.api import app as api_app
from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.config import Settings
from customer_intelligence.pipelines.admission import SourceMode
from customer_intelligence.pipelines.production import run_production_pipeline
from customer_intelligence.storage.artifact_store import ArtifactStoreError


ROOT = Path(__file__).resolve().parents[2]
RULES_PATH = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"


class RecordingStore:
    def __init__(self):
        self.published = None
        self.workspace = None

    def publish(self, workspace, runs) -> None:
        self.workspace = Path(workspace)
        self.published = runs


def _transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


def test_production_pipeline_publishes_after_all_dataset_stages_complete(tmp_path):
    settings = Settings(
        raw_snapshot_dir=tmp_path / "raw",
        output_dir=tmp_path / "output",
        report_dir=tmp_path / "reports",
        sprint1_source_mode=SourceMode.fixture,
    )
    store = RecordingStore()
    with httpx.Client(base_url="http://team-a", transport=httpx.MockTransport(_transport)) as http_client:
        with TeamAClient("http://team-a", client=http_client) as client:
            runs = run_production_pipeline(
                settings,
                client=client,
                store=store,
                as_of_date=date(2026, 7, 23),
                rules_path=RULES_PATH,
            )

    assert store.published == runs
    assert (store.workspace / "output" / "sprint3" / runs.recommendation_dataset_run_id / "customer_recommendation_dataset.json").is_file()
    assert (store.workspace / "reports" / "sprint3" / runs.recommendation_dataset_run_id / "recommendation_dataset_result.json").is_file()


def test_production_pipeline_reconciles_before_first_s3_publication(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTIFACT_BUCKET", "customer-intelligence")

    def unavailable(settings):
        if settings.artifact_bucket:
            raise ArtifactStoreError("Published artifact pointer is unavailable or invalid.")
        return settings

    monkeypatch.setattr(api_app, "hydrate_published_settings", unavailable)
    settings = Settings(
        raw_snapshot_dir=tmp_path / "raw",
        output_dir=tmp_path / "output",
        report_dir=tmp_path / "reports",
        sprint1_source_mode=SourceMode.fixture,
    )
    store = RecordingStore()
    with httpx.Client(base_url="http://team-a", transport=httpx.MockTransport(_transport)) as http_client:
        with TeamAClient("http://team-a", client=http_client) as client:
            runs = run_production_pipeline(
                settings,
                client=client,
                store=store,
                as_of_date=date(2026, 7, 23),
                rules_path=RULES_PATH,
            )

    assert store.published == runs


def test_api_health_starts_before_first_s3_publication(monkeypatch):
    def unavailable(_settings):
        raise ArtifactStoreError("Published artifact pointer is unavailable or invalid.")

    monkeypatch.setattr(api_app, "hydrate_published_settings", unavailable)

    response = TestClient(api_app.create_app(Settings(artifact_bucket="customer-intelligence"))).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
