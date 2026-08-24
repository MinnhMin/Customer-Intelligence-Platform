import hashlib
import json
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from customer_intelligence.clients.team_a import (
    WATERMARK_QUERY_PARAMS,
    TeamAApiError,
    TeamAClient,
    TeamAPaginationError,
)
from customer_intelligence.pipelines.admission import AsOfDateNotAdmissible, SourceMode
from customer_intelligence.pipelines.sprint1 import HotelSourceParseError, run_sprint1
from customer_intelligence.storage.source_read_evidence import write_source_read_evidence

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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
        with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
            with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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


# Injected instead of reading real Git, so the test never depends on the working tree.
COMMIT_FOR_RECEIPT = "0123456789abcdef0123456789abcdef01234567"


def _recording_transport(requested_paths: list[str]):
    def transport(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        name = request.url.path.rsplit("/", 1)[-1] + ".json"
        payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
        return httpx.Response(200, json=payload, request=request)

    return transport


@pytest.mark.parametrize(
    ("api_prefix", "expected_first_path"),
    [("/api/v1", "/api/v1/customers"), ("", "/customers")],
)
def test_manifest_records_the_route_prefix_the_run_actually_called(
    tmp_path, api_prefix, expected_first_path
):
    """base_url is the origin and `endpoints` are logical, so the prefix is what shows the route.

    The empty prefix is a real configuration (the fixtures and the local mock serve at the
    root), so it is recorded as an empty string rather than left out.
    """
    requested_paths: list[str] = []
    transport = httpx.MockTransport(_recording_transport(requested_paths))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix=api_prefix, client=http_client) as client:
            result = run_sprint1(
                client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23)
            )

    manifest = json.loads(
        (tmp_path / "raw" / result["run_id"] / "manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["api_prefix"] == api_prefix
    assert manifest["base_url"] == "http://team-a"
    # Endpoint keys stay logical whichever prefix was used.
    assert manifest["endpoints"] == ["/customers", "/hotels", "/bookings", "/transactions"]
    assert requested_paths[0] == expected_first_path
    assert manifest["base_url"] + manifest["api_prefix"] + "/customers" == (
        "http://team-a" + expected_first_path
    )


def test_a_receipt_built_from_a_real_run_carries_that_run_route_prefix(tmp_path):
    """The two halves meet: the pipeline writes the prefix, the receipt reads it back.

    Everything is offline -- the source is a MockTransport and Git is injected -- so no
    Team A request is made and no receipt is written under docs/.
    """
    transport = httpx.MockTransport(_recording_transport([]))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(
                client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23)
            )

    def git_runner(args: list[str]) -> str:
        return COMMIT_FOR_RECEIPT if args[:1] == ["rev-parse"] else ""

    written = write_source_read_evidence(
        evidence_root=tmp_path / "evidence",
        run_id=result["run_id"],
        source_mode=SourceMode.live,
        raw_dir=tmp_path / "raw",
        output_dir=tmp_path / "output",
        report_dir=tmp_path / "reports",
        git_runner=git_runner,
    )
    receipt = json.loads(written.read_text(encoding="utf-8"))

    assert receipt["source"]["api_prefix"] == "/api/v1"
    assert receipt["source"]["base_url"] == "http://team-a"
    assert sorted(receipt["source"]["endpoints"]) == [
        "/bookings", "/customers", "/hotels", "/transactions",
    ]
    assert written.is_relative_to(tmp_path)


@pytest.mark.smoke
def test_sprint1_pipeline_acceptance_e2e(tmp_path):
    requested_paths = []
    transport = httpx.MockTransport(_transport_with_hotel_orphan_booking(requested_paths))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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


# --- Hotel-only fail-fast --------------------------------------------------
#
# /hotels is the master reference behind favorite_location, so a row Team B
# cannot parse stops the whole run. A null value is a different thing entirely:
# the contract allows it and the run continues. Which values are legal is locked
# in tests/contract/test_team_a_contract.py; what is tested here is the pipeline
# policy, not the model.

HOTEL_NULLABLE_FIELDS = ("address", "city", "country", "star_rating", "description")


def _transport_with_hotels(rewrite):
    """Serve the shared fixtures, with the /hotels rows rewritten by `rewrite`."""

    def transport(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1] + ".json"
        payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
        if name == "hotels.json":
            payload["data"] = rewrite(payload["data"])
        return httpx.Response(200, json=payload, request=request)

    return transport


def _run_with_hotels(rewrite, tmp_path):
    transport = httpx.MockTransport(_transport_with_hotels(rewrite))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            return client, run_sprint1(
                client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23)
            )


def test_hotels_with_every_nullable_field_null_do_not_stop_the_run(tmp_path):
    """A null value is legal, so the run publishes as usual."""

    def null_out_every_nullable_field(rows):
        return [{**row, **{field: None for field in HOTEL_NULLABLE_FIELDS}} for row in rows]

    client, result = _run_with_hotels(null_out_every_nullable_field, tmp_path)

    assert client.parse_errors["/hotels"] == []
    features = json.loads(
        (tmp_path / "output" / result["run_id"] / "customer_feature_dataset.json").read_text(encoding="utf-8")
    )
    assert features
    report = json.loads(
        (tmp_path / "reports" / result["run_id"] / "data_quality_report.json").read_text(encoding="utf-8")
    )[0]
    assert report["status"] == "COMPLETE"


def _drop_city_from_the_second_hotel(rows):
    """One good row, one row missing a required key, in the same batch."""
    broken = {key: value for key, value in rows[1].items() if key != "city"}
    return [rows[0], broken] + list(rows[2:])


def test_an_unparsable_hotel_stops_the_run_before_anything_is_published(tmp_path):
    with pytest.raises(HotelSourceParseError) as error:
        _run_with_hotels(_drop_city_from_the_second_hotel, tmp_path)

    message = str(error.value)
    assert "Hotel endpoint contains 1 invalid record(s)" in message
    assert "stopped before publishing datasets" in message
    # Nothing downstream may exist: no dataset, no manifest, no report.
    assert not (tmp_path / "output").exists()
    assert not (tmp_path / "reports").exists()
    assert list((tmp_path / "raw").rglob("manifest.json")) == []


def test_the_stop_message_carries_a_count_and_no_source_data(tmp_path):
    """A count is safe to log; a hotel name, address or city is not."""
    hotels = json.loads((ROOT / "team-b-api-contract" / "mock-data" / "hotels.json").read_text(encoding="utf-8"))
    identifying_values = [
        str(row[field])
        for row in hotels["data"]
        for field in ("name", "address", "city")
        if row.get(field)
    ]

    with pytest.raises(HotelSourceParseError) as error:
        _run_with_hotels(_drop_city_from_the_second_hotel, tmp_path)

    message = str(error.value)
    assert identifying_values  # the fixture really does carry values to leak
    for value in identifying_values:
        assert value not in message


def test_the_hotel_gate_runs_after_all_four_sources_are_materialised(tmp_path):
    """The gate must read a finished parse_errors, not a half-drained generator."""
    transport = httpx.MockTransport(_transport_with_hotels(_drop_city_from_the_second_hotel))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            with pytest.raises(HotelSourceParseError):
                run_sprint1(
                    client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23)
                )

    endpoints = ["/customers", "/hotels", "/bookings", "/transactions"]
    assert sorted(client.parse_errors) == sorted(endpoints)
    assert sorted(client.fetched_at) == sorted(endpoints)
    # Each source was fetched exactly once and its raw snapshot kept as evidence.
    assert all(len(client.raw_pages[endpoint]) == 1 for endpoint in endpoints)
    run_dir = next((tmp_path / "raw").iterdir())
    assert sorted(path.name for path in run_dir.glob("*.json")) == [
        "bookings.json",
        "customers.json",
        "hotels.json",
        "transactions.json",
    ]


def test_a_favorite_hotel_without_a_city_reaches_the_data_quality_report(tmp_path):
    """A legal null is a data quality issue, not a reason to stop the run."""

    def null_the_city(rows):
        return [{**row, "city": None} for row in rows]

    _, result = _run_with_hotels(null_the_city, tmp_path)

    report = json.loads(
        (tmp_path / "reports" / result["run_id"] / "data_quality_report.json").read_text(encoding="utf-8")
    )[0]
    assert report["status"] == "COMPLETE"

    summary = report["issue_summary"]["favorite_hotel_city_missing"]
    assert summary["count"] >= 1
    example = summary["examples"][0]
    assert example["source_endpoint"] == "/hotels"
    assert example["field"] == "city"
    assert example["action"] == "null_favorite_location"
    assert example["raw_value"] is None

    features = json.loads(
        (tmp_path / "output" / result["run_id"] / "customer_feature_dataset.json").read_text(encoding="utf-8")
    )
    with_a_favorite = [row for row in features if row["favorite_hotel_id"] is not None]
    assert with_a_favorite, "the fixture must contain at least one customer with a favourite hotel"
    assert all(row["favorite_location"] is None for row in with_a_favorite)


# --- as_of_date admission guard --------------------------------------------
#
# `as_of_date` is the date the snapshot is taken as of, not the day the job
# runs. Asking a live source for a date that has not happened yet yields a
# snapshot that looks complete while missing everything still to come. Fixture
# and backtest runs declare their mode and are not subject to this.

FUTURE_AS_OF_DATE = date(2099, 1, 1)


def _client_that_records_requests():
    requested = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return fixture_transport(request)

    return requested, httpx.MockTransport(handler)


def test_a_live_run_with_a_future_as_of_date_stops_before_touching_anything(tmp_path):
    requested, transport = _client_that_records_requests()

    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            with pytest.raises(AsOfDateNotAdmissible) as error:
                run_sprint1(
                    client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports",
                    FUTURE_AS_OF_DATE, source_mode=SourceMode.live,
                )

    assert "Live source mode rejects as_of_date 2099-01-01" in str(error.value)
    assert "Asia/Ho_Chi_Minh" in str(error.value)
    # No request reached Team A, and no run id, directory or file was created.
    assert requested == []
    assert client.fetched_at == {}
    assert not (tmp_path / "raw").exists()
    assert not (tmp_path / "output").exists()
    assert not (tmp_path / "reports").exists()


@pytest.mark.parametrize("mode", [SourceMode.fixture, SourceMode.backtest])
def test_fixture_and_backtest_runs_accept_the_same_future_as_of_date(tmp_path, mode):
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(
                client, tmp_path / mode / "raw", tmp_path / mode / "output", tmp_path / mode / "reports",
                FUTURE_AS_OF_DATE, source_mode=mode,
            )

    features = json.loads(
        (tmp_path / mode / "output" / result["run_id"] / "customer_feature_dataset.json").read_text(encoding="utf-8")
    )
    assert features


def test_a_run_that_declares_no_mode_is_treated_as_live(tmp_path):
    """The default is the strict mode, so forgetting to declare one cannot loosen
    the check."""
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            with pytest.raises(AsOfDateNotAdmissible):
                run_sprint1(
                    client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports",
                    FUTURE_AS_OF_DATE,
                )


# --- Full snapshot every run -----------------------------------------------
#
# Three separate ideas that are easy to blur together:
#   - `updated_at` is metadata on a record;
#   - a full snapshot is the scope one run reads;
#   - a watermark is a marker for reading only what changed since last time.
# Sprint 1 uses the first, always does the second, and never does the third.

EXPECTED_SOURCE_URLS = [
    "http://team-a/api/v1/customers",
    "http://team-a/api/v1/hotels",
    "http://team-a/api/v1/bookings",
    "http://team-a/api/v1/transactions",
]


def test_a_run_reads_all_four_sources_once_with_no_query_string(tmp_path):
    """Exact URLs, so this pins three things at once: every source is read, each is
    read once under the current unpaginated contract, and nothing narrows it."""
    requested, transport = _client_that_records_requests()

    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    assert requested == EXPECTED_SOURCE_URLS


def _transport_with_spread_customer_timestamps(request: httpx.Request) -> httpx.Response:
    """Give each customer a different `updated_at`, years apart."""
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
    if name == "customers.json":
        for index, row in enumerate(payload["data"]):
            row["updated_at"] = f"{2020 + index}-01-01T00:00:00Z"
    return httpx.Response(200, json=payload, request=request)


def test_no_record_is_dropped_for_being_old(tmp_path):
    """The oldest record has to arrive alongside the newest: a run reads the source
    as it stands, not the part of it that changed recently."""
    transport = httpx.MockTransport(_transport_with_spread_customer_timestamps)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    snapshot = json.loads(
        (tmp_path / "raw" / result["run_id"] / "customers.json").read_text(encoding="utf-8")
    )
    rows = snapshot["pages"][0]["data"]
    timestamps = sorted(row["updated_at"] for row in rows)

    assert len(timestamps) == len(rows) > 1
    assert timestamps[0].startswith("2020-")
    assert timestamps[-1].startswith(f"{2019 + len(rows)}-")
    assert result["customers"] == len(rows)


def test_the_manifest_carries_provenance_and_no_resume_marker(tmp_path):
    """`fetched_at` says when this run read each source. It is provenance, not a
    marker to resume from.

    Deliberately not an exact-shape assertion: the manifest is expected to gain
    evidence fields later (request ids, durations, schema fingerprints), and this
    test has no business blocking those. It checks for the one thing the policy
    forbids.
    """
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    manifest = json.loads(
        (tmp_path / "raw" / result["run_id"] / "manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["endpoints"] == ["/customers", "/hotels", "/bookings", "/transactions"]
    assert sorted(manifest["fetched_at"]) == sorted(manifest["endpoints"])
    assert not set(manifest) & WATERMARK_QUERY_PARAMS


# --- Sprint 1 over a paginated source --------------------------------------
#
# Team A does not paginate yet; the tests above cover that path and must keep
# passing unchanged. These cover the shape Team A has announced: the same full
# read, split across pages.

PAGE_SIZE = 2


def _paginated_fixture_transport(break_page=None):
    """Serve the shared fixtures in pages of PAGE_SIZE.

    `break_page` is an optional (path, page, payload) that replaces one page, so a
    test can break exactly one endpoint and leave the other three honest.
    """
    def transport(request: httpx.Request) -> httpx.Response:
        path = urlsplit(str(request.url)).path
        name = path.rsplit("/", 1)[-1] + ".json"
        query = parse_qs(urlsplit(str(request.url)).query)
        page = int(query.get("page", ["1"])[0])
        if break_page and (path.endswith(break_page[0]) and page == break_page[1]):
            return httpx.Response(200, json=break_page[2], request=request)
        payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / name).read_text(encoding="utf-8"))
        rows = payload["data"]
        start = (page - 1) * PAGE_SIZE
        return httpx.Response(
            200,
            json={
                "success": True,
                "message": "OK",
                "data": rows[start:start + PAGE_SIZE],
                "pagination": {"page": page, "page_size": PAGE_SIZE, "total": len(rows)},
            },
            request=request,
        )

    return httpx.MockTransport(transport)


def _fixture_row_counts() -> dict:
    counts = {}
    for name in ("customers", "hotels", "bookings", "transactions"):
        payload = json.loads((ROOT / "team-b-api-contract" / "mock-data" / f"{name}.json").read_text(encoding="utf-8"))
        counts[name] = len(payload["data"])
    return counts


def test_a_paginated_source_is_read_in_full_across_all_four_endpoints(tmp_path):
    expected = _fixture_row_counts()

    with httpx.Client(base_url="http://team-a", transport=_paginated_fixture_transport()) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    # Every endpoint needed more than one page, so this really exercised paging.
    for endpoint, total in expected.items():
        pages = client.raw_pages[f"/{endpoint}"]
        assert len(pages) == -(-total // PAGE_SIZE)
        assert sum(len(page["data"]) for page in pages) == total

    # The raw snapshot on disk keeps every page, in the order they arrived.
    for endpoint, total in expected.items():
        snapshot = json.loads((tmp_path / "raw" / result["run_id"] / f"{endpoint}.json").read_text(encoding="utf-8"))
        assert len(snapshot["pages"]) == -(-total // PAGE_SIZE)
        assert sum(len(page["data"]) for page in snapshot["pages"]) == total

    # And the run counts the same totals it would have counted unpaginated.
    manifest = json.loads((tmp_path / "raw" / result["run_id"] / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"] == expected


def test_a_paginated_run_produces_the_same_output_as_an_unpaginated_one(tmp_path):
    """Paging is a transport detail: the published datasets must not notice it."""
    unpaginated = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=unpaginated) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            one = run_sprint1(client, tmp_path / "a" / "raw", tmp_path / "a" / "output", tmp_path / "a" / "reports", date(2026, 7, 23))

    with httpx.Client(base_url="http://team-a", transport=_paginated_fixture_transport()) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            many = run_sprint1(client, tmp_path / "b" / "raw", tmp_path / "b" / "output", tmp_path / "b" / "reports", date(2026, 7, 23))

    def features(root, run_id):
        return json.loads((root / "output" / run_id / "customer_feature_dataset.json").read_text(encoding="utf-8"))

    assert features(tmp_path / "a", one["run_id"]) == features(tmp_path / "b", many["run_id"])


@pytest.mark.parametrize("endpoint", ["/customers", "/hotels", "/bookings", "/transactions"])
def test_a_pagination_fault_on_any_endpoint_stops_the_run_before_publishing(tmp_path, endpoint):
    # Page 2 arrives without its pagination block: the read can no longer be shown
    # to be complete, whichever source it happens on.
    broken = {"success": True, "message": "OK", "data": []}
    transport = _paginated_fixture_transport(break_page=(endpoint, 2, broken))

    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            with pytest.raises(TeamAPaginationError):
                run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    assert not (tmp_path / "output").exists()
    assert not (tmp_path / "reports").exists()
    assert list((tmp_path / "raw").rglob("manifest.json")) == []


# --- ingestion counts in the manifest --------------------------------------
#
# received / parsed / failed describe what came out of the source read, and
# nothing further down. The Data Quality Report keeps its own quarantine counts,
# which answer a business question rather than an ingestion one.


def _manifest_of(tmp_path, run_id) -> dict:
    return json.loads((tmp_path / "raw" / run_id / "manifest.json").read_text(encoding="utf-8"))


def test_the_manifest_records_ingestion_counts_for_all_four_endpoints(tmp_path):
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    counts = _manifest_of(tmp_path, result["run_id"])["ingestion_counts"]

    assert sorted(counts) == ["/bookings", "/customers", "/hotels", "/transactions"]
    for endpoint, numbers in counts.items():
        assert sorted(numbers) == ["failed", "parsed", "received"]
        assert numbers["received"] == numbers["parsed"] + numbers["failed"]
        assert numbers["failed"] == 0, endpoint
    # Numbers only: no row, address, email or parse detail may travel with them.
    assert "@" not in json.dumps(counts)


def test_an_unparseable_row_shows_up_as_one_failed_row_in_the_manifest(tmp_path):
    transport = httpx.MockTransport(_transport_with_structurally_broken_customer)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    manifest = _manifest_of(tmp_path, result["run_id"])
    customers = manifest["ingestion_counts"]["/customers"]

    assert customers["failed"] == 1
    assert customers["received"] == customers["parsed"] + 1
    # The pre-existing raw total keeps its meaning, and agrees with the new field.
    assert manifest["counts"]["customers"] == customers["received"]
    # The business quarantine count is a different number from a different layer.
    report = json.loads((tmp_path / "reports" / result["run_id"] / "data_quality_report.json").read_text(encoding="utf-8"))
    assert report[0]["quarantined_customer_count"] == 1


def test_counts_cover_every_page_of_a_paginated_source(tmp_path):
    """The fixtures are served in pages of two, so a count taken from the first
    page alone would be short for every endpoint."""
    with httpx.Client(base_url="http://team-a", transport=_paginated_fixture_transport()) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    counts = _manifest_of(tmp_path, result["run_id"])["ingestion_counts"]
    expected = _fixture_row_counts()

    for endpoint, total in expected.items():
        assert counts[f"/{endpoint}"]["received"] == total
        assert counts[f"/{endpoint}"]["parsed"] == total
        assert len(client.raw_pages[f"/{endpoint}"]) > 1


def test_a_hotel_parse_error_still_stops_the_run_and_still_counts_the_rows(tmp_path):
    """The fail-fast policy is unchanged; the counts are simply available on the
    client afterwards, because all four sources were read before the gate."""
    transport = httpx.MockTransport(_transport_with_hotels(_drop_city_from_the_second_hotel))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            with pytest.raises(HotelSourceParseError):
                run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    assert not (tmp_path / "output").exists()
    assert not (tmp_path / "reports").exists()
    assert list((tmp_path / "raw").rglob("manifest.json")) == []

    hotels = client.ingestion_counts()["/hotels"]
    assert hotels["failed"] == 1
    assert hotels["received"] == hotels["parsed"] + hotels["failed"]


# --- request telemetry in the manifest -------------------------------------
#
# Operational provenance for the calls a run made. It rides in the manifest of the
# published source run; it is not the durable evidence store, which is still an
# open decision.


def test_the_manifest_carries_one_telemetry_entry_per_request(tmp_path):
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    manifest = _manifest_of(tmp_path, result["run_id"])
    telemetry = manifest["source_request_telemetry"]

    assert sorted(telemetry) == ["/bookings", "/customers", "/hotels", "/transactions"]
    for endpoint, entries in telemetry.items():
        # Team A does not paginate the fixtures, so one request each.
        assert len(entries) == 1, endpoint
        entry = entries[0]
        assert entry["request_kind"] == "initial"
        assert entry["http_status"] == 200
        assert entry["pagination"] is None
        # Telemetry and the ingestion counts describe the same read.
        assert entry["received_rows"] == manifest["ingestion_counts"][endpoint]["received"]


def test_a_paginated_run_records_every_page_and_agrees_with_the_counts(tmp_path):
    with httpx.Client(base_url="http://team-a", transport=_paginated_fixture_transport()) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    manifest = _manifest_of(tmp_path, result["run_id"])
    telemetry = manifest["source_request_telemetry"]

    for endpoint, entries in telemetry.items():
        assert len(entries) > 1, endpoint
        assert [entry["request_number"] for entry in entries] == list(range(1, len(entries) + 1))
        assert [entry["request_kind"] for entry in entries][0] == "initial"
        assert set(entry["request_kind"] for entry in entries[1:]) == {"pagination"}
        assert [entry["pagination"]["page"] for entry in entries] == list(range(1, len(entries) + 1))
        received = sum(entry["received_rows"] for entry in entries)
        assert received == manifest["ingestion_counts"][endpoint]["received"]


def test_the_published_telemetry_carries_nothing_from_the_payload(tmp_path):
    """The fixtures hold real-looking names, emails and phone numbers; none of it
    may travel with the provenance."""
    transport = httpx.MockTransport(fixture_transport)
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient(
            "http://team-a", api_prefix="/api/v1", client=http_client,
            api_key="sentinel-key-for-a-test",
        ) as client:
            result = run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    rendered = json.dumps(_manifest_of(tmp_path, result["run_id"])["source_request_telemetry"])
    customers = json.loads((ROOT / "team-b-api-contract" / "mock-data" / "customers.json").read_text(encoding="utf-8"))

    assert "sentinel-key-for-a-test" not in rendered
    assert "@" not in rendered
    for row in customers["data"]:
        for field in ("full_name", "email", "phone"):
            if row.get(field):
                assert str(row[field]) not in rendered


def test_a_failing_endpoint_leaves_telemetry_on_the_client_and_no_manifest(tmp_path):
    """The call is worth remembering even though the run is not worth publishing."""
    def transport(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/bookings"):
            return httpx.Response(503, json={"detail": "unavailable"}, request=request)
        return fixture_transport(request)

    with httpx.Client(base_url="http://team-a", transport=httpx.MockTransport(transport)) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            with pytest.raises(TeamAApiError):
                run_sprint1(client, tmp_path / "raw", tmp_path / "output", tmp_path / "reports", date(2026, 7, 23))

    assert not (tmp_path / "output").exists()
    assert not (tmp_path / "reports").exists()
    assert list((tmp_path / "raw").rglob("manifest.json")) == []

    failed = client.request_telemetry["/bookings"][0]
    assert failed["http_status"] == 503
    assert failed["received_rows"] is None
    assert "unavailable" not in json.dumps(client.request_telemetry)
