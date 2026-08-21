import hashlib
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1

# Sprint 1 pipeline over fixtures plus the Data Quality Report.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


ROOT = Path(__file__).parents[2]


def fixture_transport(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    return httpx.Response(200, json=payload, request=request)


def _transport_with_transaction_created_at(created_at: str):
    def transport(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1] + ".json"
        payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
        if name == "transactions.json":
            payload["data"][0]["created_at"] = created_at
        return httpx.Response(200, json=payload, request=request)

    return transport


@pytest.mark.parametrize(
    ("created_at", "expected_revenue"),
    [("2026-07-23T16:59:59Z", "120.00"), ("2026-07-23T17:00:00Z", "0")],
)
def test_pipeline_uses_vietnam_midnight_for_transaction_cutoff(tmp_path, created_at, expected_revenue):
    transport = httpx.MockTransport(_transport_with_transaction_created_at(created_at))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    run_id = result["run_id"]
    features = json.loads((tmp_path / "output" / run_id / "customer_feature_dataset.json").read_text(encoding="utf-8"))
    customer_1 = next(feature for feature in features if feature["customer_id"] == 1)
    report = json.loads((tmp_path / "reports" / run_id / "data_quality_report.json").read_text(encoding="utf-8"))[0]
    assert customer_1["total_revenue"] == expected_revenue
    assert report["quarantined_transaction_count"] == 0
    assert "created_at_after_as_of_date" not in report["issue_summary"]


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
            "snapshots": {
                snapshot: (raw_dir / f"{snapshot}.json").read_text(encoding="utf-8")
                for snapshot in ("customers", "hotels", "bookings", "transactions")
            },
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


def _transport_with_hotel_orphan_booking(requested_paths: list[str]):
    def transport(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        name = request.url.path.rsplit("/", 1)[-1] + ".json"
        payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
        if name == "bookings.json":
            payload["data"].append({
                "id": 999, "customer_id": 1, "hotel_id": 99999, "promotion_id": None,
                "booking_date": "2026-07-01", "check_in": "2026-07-10", "check_out": "2026-07-12",
                "status": "completed", "currency": "USD", "total_amount": "50.00",
                "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
            })
        if name == "transactions.json":
            payload["data"].append({
                "id": 999, "booking_id": 999, "payment_method": "credit_card", "amount": "50.00",
                "currency": "USD", "status": "paid", "provider_ref": None,
                "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
            })
        return httpx.Response(200, json=payload, request=request)

    return transport


@pytest.mark.smoke
def test_sprint1_pipeline_acceptance_e2e(tmp_path):
    requested_paths = []
    transport = httpx.MockTransport(_transport_with_hotel_orphan_booking(requested_paths))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    run_id = result["run_id"]
    raw_dir = tmp_path / "raw" / run_id
    output_dir = tmp_path / "output" / run_id
    report_dir = tmp_path / "reports" / run_id
    assert requested_paths == [
        "/api/v1/customers",
        "/api/v1/hotels",
        "/api/v1/bookings",
        "/api/v1/transactions",
    ]

    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["endpoints"] == ["/customers", "/hotels", "/bookings", "/transactions"]
    expected_counts = {"customers": 5, "hotels": 3, "bookings": 5, "transactions": 4}
    for name in expected_counts:
        assert (raw_dir / f"{name}.json").exists()
    assert (raw_dir / "manifest.json").exists()
    assert (output_dir / "customer_dataset.json").exists()
    assert (output_dir / "customer_feature_dataset.json").exists()
    assert (report_dir / "data_quality_report.json").exists()
    assert {
        name: len(json.loads((raw_dir / f"{name}.json").read_text(encoding="utf-8"))["pages"][0]["data"])
        for name in expected_counts
    } == expected_counts
    assert manifest["counts"] == expected_counts
    checksum_paths = {
        "customers": raw_dir / "customers.json",
        "hotels": raw_dir / "hotels.json",
        "bookings": raw_dir / "bookings.json",
        "transactions": raw_dir / "transactions.json",
        "customer_dataset": output_dir / "customer_dataset.json",
        "customer_feature_dataset": output_dir / "customer_feature_dataset.json",
    }
    assert manifest["snapshot_checksums"] == {
        name: hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in checksum_paths.items()
    }

    profiles = json.loads((output_dir / "customer_dataset.json").read_text(encoding="utf-8"))
    features = json.loads((output_dir / "customer_feature_dataset.json").read_text(encoding="utf-8"))
    assert len(profiles) == 5
    assert len(features) == 5
    assert {row["customer_id"] for row in profiles} == {1, 2, 3, 4, 5}
    assert {row["customer_id"] for row in features} == {1, 2, 3, 4, 5}
    assert {row["customer_id"] for row in profiles} == {row["customer_id"] for row in features}

    customer_1 = next(f for f in features if f["customer_id"] == 1)
    # Booking 999 is customer 1's only completed booking -> it must remain
    # the favorite hotel, with only favorite_location nulled.
    assert customer_1["booking_count"] == 1
    assert customer_1["total_revenue"] == "170.00"
    assert customer_1["avg_spending"] == "85.00"
    assert customer_1["first_booking_date"] == "2026-07-01"
    assert customer_1["last_booking_date"] == "2026-07-01"
    assert customer_1["days_since_last_booking"] == 22
    assert customer_1["favorite_hotel_id"] == 99999
    assert customer_1["favorite_location"] is None

    customer_5 = next(f for f in features if f["customer_id"] == 5)
    assert customer_5["booking_count"] == 0
    assert customer_5["total_revenue"] == "0"
    assert customer_5["avg_spending"] is None
    assert customer_5["favorite_hotel_id"] is None
    assert customer_5["favorite_location"] is None

    report = json.loads((report_dir / "data_quality_report.json").read_text(encoding="utf-8"))[0]
    assert report["status"] == "COMPLETE"
    assert report["total_input_counts"] == expected_counts
    assert report["output_row_counts"] == {
        "customer_dataset": 5,
        "customer_feature_dataset": 5,
    }
    assert report["audit_event_count"] == 3
    assert report["issue_summary"]["null_gender"]["count"] == 1
    assert report["issue_summary"]["orphan_booking_hotel"]["count"] == 1
    assert report["issue_summary"]["favorite_hotel_unmapped"]["count"] == 1
    assert report["referential_consistency"]["booking_to_hotel"] == {
        "checked": True, "consistent": False, "issue_count": 1,
    }
    # The orphan-hotel booking is retained for metrics, not quarantined.
    assert report["quarantined_booking_count"] == 0
    assert report["quarantined_transaction_count"] == 0


def _transport_with_customer_orphan_booking_and_transaction(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    if name == "bookings.json":
        payload["data"].append({
            "id": 998, "customer_id": 99999, "hotel_id": 1, "promotion_id": None,
            "booking_date": "2026-07-01", "check_in": "2026-07-10", "check_out": "2026-07-12",
            "status": "completed", "currency": "USD", "total_amount": "50.00",
            "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
        })
    if name == "transactions.json":
        payload["data"].append({
            "id": 998, "booking_id": 998, "payment_method": "credit_card", "amount": "50.00",
            "currency": "USD", "status": "paid", "provider_ref": None,
            "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
        })
    return httpx.Response(200, json=payload, request=request)


def test_customer_orphan_booking_cannot_validate_its_transaction(tmp_path):
    transport = httpx.MockTransport(_transport_with_customer_orphan_booking_and_transaction)
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    report = json.loads((tmp_path / "reports" / result["run_id"] / "data_quality_report.json").read_text(encoding="utf-8"))[0]
    assert report["quarantined_booking_count"] == 1
    assert report["quarantined_transaction_count"] == 1
    assert "orphan_booking_customer" in report["issue_summary"]
    assert "orphan_transaction_booking" in report["issue_summary"]


def _transport_with_conflicting_duplicate_booking(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    if name == "bookings.json":
        duplicate = dict(next(booking for booking in payload["data"] if booking["id"] == 2))
        duplicate["customer_id"] = 1
        payload["data"].append(duplicate)
    return httpx.Response(200, json=payload, request=request)


def test_conflicting_duplicate_booking_cannot_contribute_transaction_revenue(tmp_path):
    transport = httpx.MockTransport(_transport_with_conflicting_duplicate_booking)
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    run_id = result["run_id"]
    features = json.loads((tmp_path / "output" / run_id / "customer_feature_dataset.json").read_text(encoding="utf-8"))
    customer_1 = next(feature for feature in features if feature["customer_id"] == 1)
    customer_2 = next(feature for feature in features if feature["customer_id"] == 2)
    assert customer_1["total_revenue"] == "120.00"
    assert customer_2["total_revenue"] == "0"

    report = json.loads((tmp_path / "reports" / run_id / "data_quality_report.json").read_text(encoding="utf-8"))[0]
    assert report["quarantined_booking_count"] == 2
    assert "duplicate_booking_conflicting" in report["issue_summary"]
    assert "orphan_transaction_booking" in report["issue_summary"]
