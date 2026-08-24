import json
from datetime import date
from pathlib import Path

import httpx

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.config import Settings
from customer_intelligence.pipelines.admission import SourceMode
from customer_intelligence.pipelines.production import run_production_pipeline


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
