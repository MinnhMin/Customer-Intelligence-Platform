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


def _transport_with_structurally_broken_customer(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    if name == "customers.json":
        payload["data"].append({
            "id": None, "full_name": "Broken", "email": "broken@example.com", "phone": "0910000099",
            "gender": None, "date_of_birth": None, "nationality": None,
            "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
        })
    return httpx.Response(200, json=payload, request=request)


def test_sprint1_pipeline_ingests_transactions_and_counts_raw_totals(tmp_path):
    transport = httpx.MockTransport(_transport_with_structurally_broken_customer)
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    run_id = result["run_id"]
    assert (tmp_path / "raw" / run_id / "transactions.json").exists()

    manifest = json.loads((tmp_path / "raw" / run_id / "manifest.json").read_text(encoding="utf-8"))
    assert "transactions" in manifest["snapshot_checksums"]
    assert "/transactions" in manifest["endpoints"]
    # Raw total includes the structurally-broken customer even though it
    # never made it into the accepted dataset.
    assert manifest["counts"]["customers"] == 6
    assert result["customers"] == 6
    assert manifest["started_at"] <= manifest["fetched_at"]["/customers"]

    report = json.loads((tmp_path / "reports" / run_id / "data_quality_report.json").read_text(encoding="utf-8"))
    assert report[0]["quarantined_customer_count"] == 1
    assert "missing_customer_id" in report[0]["issue_summary"]


def test_data_quality_report_is_complete_and_self_contained(tmp_path):
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    report = json.loads((tmp_path / "reports" / result["run_id"] / "data_quality_report.json").read_text(encoding="utf-8"))[0]

    assert report["status"] == "COMPLETE"
    assert report["total_input_counts"]["customers"] == 5
    assert report["output_row_counts"]["customer_dataset"] == 5
    assert set(report["referential_consistency"]) == {"customer_to_booking", "booking_to_hotel", "transaction_to_booking"}
    assert "cancelled_booking_count" in report["cancelled_booking_handling"]
    assert "automated_proof" in report["reproducibility_evidence"]
    assert "affected_customer_count" in report
    assert not any("TEMPLATE_INCOMPLETE" in limitation for limitation in report["known_limitations"])
    # Fixture data has no orphan bookings/transactions -- every referential
    # check should report checked=True, consistent=True, issue_count=0.
    for consistency in report["referential_consistency"].values():
        assert consistency == {"checked": True, "consistent": True, "issue_count": 0}


def _transport_with_hotel_orphan_booking(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    if name == "bookings.json":
        payload["data"].append({
            "id": 999, "customer_id": 1, "hotel_id": 99999, "promotion_id": None,
            "booking_date": "2026-07-01", "check_in": "2026-07-10", "check_out": "2026-07-12",
            "status": "completed", "currency": "USD", "total_amount": "50.00",
            "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
        })
    return httpx.Response(200, json=payload, request=request)


def test_hotel_orphan_booking_is_kept_for_metrics_with_null_location_and_not_quarantined(tmp_path):
    transport = httpx.MockTransport(_transport_with_hotel_orphan_booking)
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    run_id = result["run_id"]
    features = json.loads((tmp_path / "output" / run_id / "customer_feature_dataset.json").read_text(encoding="utf-8"))
    customer_1 = next(f for f in features if f["customer_id"] == 1)
    # Booking 999 is customer 1's only completed booking -> it must remain
    # the favorite hotel, with only favorite_location nulled.
    assert customer_1["favorite_hotel_id"] == 99999
    assert customer_1["favorite_location"] is None

    report = json.loads((tmp_path / "reports" / run_id / "data_quality_report.json").read_text(encoding="utf-8"))[0]
    assert report["referential_consistency"]["booking_to_hotel"] == {
        "checked": True, "consistent": False, "issue_count": 1,
    }
    # The orphan-hotel booking is retained for metrics, not quarantined.
    assert report["quarantined_booking_count"] == 0
