import json
from datetime import date
from pathlib import Path

import httpx

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1


ROOT = Path(__file__).parents[2]


def fixture_transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


def test_sprint1_pipeline_writes_snapshots_and_datasets(tmp_path):
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    assert result["customers"] == 5
    assert result["hotels"] == 3
    assert result["bookings"] == 4
    run_dir = tmp_path / "output" / result["run_id"]
    assert (run_dir / "customer_dataset.json").exists()
    assert (run_dir / "customer_feature_dataset.json").exists()
    assert (tmp_path / "raw" / result["run_id"] / "manifest.json").exists()
    assert (tmp_path / "reports" / result["run_id"] / "data_quality_report.json").exists()
    raw = json.loads((tmp_path / "raw" / result["run_id"] / "customers.json").read_text(encoding="utf-8"))
    assert raw["pages"][0]["success"] is True


def test_sprint1_pipeline_is_reproducible_for_same_input(tmp_path):
    def run_once(name: str) -> dict:
        transport = httpx.MockTransport(fixture_transport)
        with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
            with TeamAClient("http://team-a/api/v1", client=http_client) as client:
                result = run_sprint1(client, tmp_path / name / "raw", tmp_path / name / "output", tmp_path / name / "reports", date(2026, 7, 23))
        run_dir = tmp_path / name
        raw_dir = run_dir / "raw" / result["run_id"]
        output_dir = run_dir / "output" / result["run_id"]
        return {
            "manifest": json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8")),
            "snapshots": {snapshot: (raw_dir / f"{snapshot}.json").read_text(encoding="utf-8") for snapshot in ("customers", "hotels", "bookings")},
            "customer_dataset": (output_dir / "customer_dataset.json").read_text(encoding="utf-8"),
            "customer_feature_dataset": (output_dir / "customer_feature_dataset.json").read_text(encoding="utf-8"),
        }

    first = run_once("run1")
    second = run_once("run2")

    assert first["snapshots"] == second["snapshots"]
    assert first["manifest"]["snapshot_checksums"] == second["manifest"]["snapshot_checksums"]
    assert first["manifest"]["base_url"] == second["manifest"]["base_url"]
    assert first["customer_dataset"] == second["customer_dataset"]
    assert first["customer_feature_dataset"] == second["customer_feature_dataset"]
