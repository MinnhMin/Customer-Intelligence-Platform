"""How many rows a source read received, parsed and failed on.

These three numbers describe ingestion and nothing else. They are not the Feature
Dataset row count, not the count after identity resolution, and not the business
quarantine count in the Data Quality Report -- those are produced further down the
pipeline and answer different questions.

Pagination mechanics, record parsing and the Hotel fail-fast keep their own tests.
What is added here is only the counting.
"""

import httpx
import pytest

from customer_intelligence.clients.team_a import IngestionCountError, TeamAClient

# Team A ingestion counts: received / parsed / failed per endpoint.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

BASE_URL = "http://team-a"
ENDPOINTS = ("customers", "hotels", "bookings", "transactions")


def _customer(customer_id: int, valid: bool = True) -> dict:
    row = {
        "id": customer_id,
        "full_name": f"Customer {customer_id}",
        "email": f"customer{customer_id}@example.invalid",
        "phone": f"09000000{customer_id:02d}",
        "gender": None,
        "date_of_birth": None,
        "nationality": None,
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    return row if valid else {**row, "id": None}


def _hotel(hotel_id: int, valid: bool = True) -> dict:
    row = {
        "id": hotel_id,
        "name": f"Hotel {hotel_id}",
        "address": None,
        "city": "Da Nang",
        "country": "Vietnam",
        "star_rating": None,
        "description": None,
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    return row if valid else {key: value for key, value in row.items() if key != "city"}


def _booking(booking_id: int, valid: bool = True) -> dict:
    row = {
        "id": booking_id,
        "customer_id": 1,
        "hotel_id": 1,
        "promotion_id": None,
        "booking_date": "2026-07-01",
        "check_in": "2026-07-02",
        "check_out": "2026-07-03",
        "total_amount": "100.00",
        "currency": "USD",
        "status": "confirmed",
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    return row if valid else {**row, "status": "not-a-status"}


def _transaction(transaction_id: int, valid: bool = True) -> dict:
    row = {
        "id": transaction_id,
        "booking_id": 1,
        "payment_method": "credit_card",
        "amount": "100.00",
        "currency": "USD",
        "status": "paid",
        "provider_ref": None,
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    return row if valid else {**row, "amount": "not-a-number"}


BUILDERS = {
    "customers": _customer,
    "hotels": _hotel,
    "bookings": _booking,
    "transactions": _transaction,
}


def _serving(rows_by_endpoint: dict, page_size: int | None = None):
    """Serve each endpoint its own rows, optionally split into pages."""

    def handler(request: httpx.Request) -> httpx.Response:
        endpoint = request.url.path.rsplit("/", 1)[-1]
        rows = rows_by_endpoint[endpoint]
        if page_size is None:
            return httpx.Response(
                200, json={"success": True, "message": "OK", "data": rows}, request=request
            )
        page = int(request.url.params.get("page", 1))
        start = (page - 1) * page_size
        return httpx.Response(
            200,
            json={
                "success": True,
                "message": "OK",
                "data": rows[start:start + page_size],
                "pagination": {"page": page, "page_size": page_size, "total": len(rows)},
            },
            request=request,
        )

    return httpx.MockTransport(handler)


def _read_all(transport) -> TeamAClient:
    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            for endpoint in ENDPOINTS:
                list(getattr(client, endpoint)())
            return client


# --- the counts themselves --------------------------------------------------


def test_a_clean_read_parses_everything_it_received():
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 5)] for endpoint in ENDPOINTS}

    client = _read_all(_serving(rows))

    assert client.ingestion_counts() == {
        "/bookings": {"received": 4, "parsed": 4, "failed": 0},
        "/customers": {"received": 4, "parsed": 4, "failed": 0},
        "/hotels": {"received": 4, "parsed": 4, "failed": 0},
        "/transactions": {"received": 4, "parsed": 4, "failed": 0},
    }


@pytest.mark.parametrize("broken_endpoint", ENDPOINTS)
def test_one_unparseable_row_moves_exactly_one_row_from_parsed_to_failed(broken_endpoint):
    """Every endpoint counts the same way, not just /customers."""
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 5)] for endpoint in ENDPOINTS}
    rows[broken_endpoint][2] = BUILDERS[broken_endpoint](3, valid=False)

    client = _read_all(_serving(rows))
    counts = client.ingestion_counts()

    assert counts[f"/{broken_endpoint}"] == {"received": 4, "parsed": 3, "failed": 1}
    for endpoint in ENDPOINTS:
        if endpoint != broken_endpoint:
            assert counts[f"/{endpoint}"] == {"received": 4, "parsed": 4, "failed": 0}


def test_failed_matches_the_quarantined_rows_one_for_one():
    """`failed` is the same set of rows as parse_errors, counted rather than listed."""
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 5)] for endpoint in ENDPOINTS}
    rows["customers"][1] = _customer(2, valid=False)
    rows["customers"][3] = _customer(4, valid=False)

    client = _read_all(_serving(rows))

    assert client.ingestion_counts()["/customers"]["failed"] == len(client.parse_errors["/customers"])
    assert client.ingestion_counts()["/customers"] == {"received": 4, "parsed": 2, "failed": 2}


def test_counts_add_up_across_every_page_of_a_paginated_source():
    """The broken row sits on a later page, so a count taken from page 1 alone
    would look clean."""
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 8)] for endpoint in ENDPOINTS}
    rows["bookings"][5] = _booking(6, valid=False)

    client = _read_all(_serving(rows, page_size=3))

    assert len(client.raw_pages["/bookings"]) == 3
    assert client.ingestion_counts()["/bookings"] == {"received": 7, "parsed": 6, "failed": 1}
    assert client.ingestion_counts()["/customers"] == {"received": 7, "parsed": 7, "failed": 0}


def test_an_empty_source_counts_as_zero_rather_than_being_absent():
    rows = {endpoint: [] for endpoint in ENDPOINTS}

    client = _read_all(_serving(rows))

    assert client.ingestion_counts()["/customers"] == {"received": 0, "parsed": 0, "failed": 0}


def test_one_endpoint_can_be_asked_for_on_its_own():
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 3)] for endpoint in ENDPOINTS}

    client = _read_all(_serving(rows))

    assert client.ingestion_counts("/hotels") == {
        "/hotels": {"received": 2, "parsed": 2, "failed": 0}
    }


# --- when the counts must not be published ---------------------------------


def test_counts_are_refused_while_the_generator_is_only_half_read():
    """A half-drained generator has a real count for the rows pulled so far.
    Publishing that as the whole source is the mistake worth refusing."""
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 11)] for endpoint in ENDPOINTS}

    with httpx.Client(base_url=BASE_URL, transport=_serving(rows)) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            records = client.customers()
            next(records)

            with pytest.raises(IngestionCountError, match="has not been read to the end"):
                client.ingestion_counts("/customers")


def test_the_whole_summary_is_refused_when_any_endpoint_was_left_half_read():
    """One finished endpoint and one abandoned one: the summary must fail, not
    quietly report the finished one and leave the other out. A caller reading that
    result would see a complete-looking picture of the read with a source missing."""
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 11)] for endpoint in ENDPOINTS}

    with httpx.Client(base_url=BASE_URL, transport=_serving(rows)) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            list(client.hotels())
            half_read = client.customers()
            next(half_read)

            with pytest.raises(IngestionCountError, match="/customers was started but not read"):
                client.ingestion_counts()

            # The finished endpoint on its own is still answerable.
            assert client.ingestion_counts("/hotels") == {
                "/hotels": {"received": 10, "parsed": 10, "failed": 0}
            }


def test_counts_are_refused_for_an_endpoint_that_was_never_read():
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 3)] for endpoint in ENDPOINTS}

    with httpx.Client(base_url=BASE_URL, transport=_serving(rows)) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            list(client.customers())

            # An endpoint never read simply does not appear; that is not a fault.
            assert set(client.ingestion_counts()) == {"/customers"}
            with pytest.raises(IngestionCountError):
                client.ingestion_counts("/bookings")


def test_counts_that_do_not_add_up_are_refused_rather_than_reported():
    """The three numbers are gathered independently so they *can* disagree. If the
    bookkeeping is ever wrong, no count is published at all."""
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 5)] for endpoint in ENDPOINTS}

    with httpx.Client(base_url=BASE_URL, transport=_serving(rows)) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            list(client.customers())
            # Simulate the bookkeeping going wrong without touching the raw pages.
            client.parsed_counts["/customers"] += 1

            with pytest.raises(IngestionCountError, match="do not add up"):
                client.ingestion_counts("/customers")


def test_a_reread_starts_the_counts_again_instead_of_accumulating():
    rows = {endpoint: [BUILDERS[endpoint](index) for index in range(1, 4)] for endpoint in ENDPOINTS}

    with httpx.Client(base_url=BASE_URL, transport=_serving(rows)) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            list(client.customers())
            list(client.customers())

            assert client.ingestion_counts("/customers") == {
                "/customers": {"received": 3, "parsed": 3, "failed": 0}
            }
