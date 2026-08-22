"""What one HTTP call to Team A is allowed to leave behind.

Operational provenance for a source read: when each call was made, how long it
took, what status came back, which page it asked for, how many rows it returned.
Deliberately not a log of the conversation -- no headers, no query string, no
payload, no error text.

Pagination mechanics, ingestion counts and the API key header keep their own
tests; what is added here is only the telemetry.
"""

import json

import httpx
import pytest

from customer_intelligence.clients.team_a import (
    RequestTelemetry,
    TelemetryPagination,
    TeamAApiError,
    TeamAClient,
    safe_pagination,
)

# Team A ingestion provenance: per-request telemetry and its redaction rules.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

BASE_URL = "http://team-a"
SENTINEL_KEY = "sentinel-api-key-not-a-real-secret"

# A row carrying every kind of value that must never reach telemetry.
SENSITIVE_ROW = {
    "id": 1,
    "full_name": "Nguyen Van Sentinel",
    "email": "sentinel@example.invalid",
    "phone": "0900000001",
    "gender": None,
    "date_of_birth": "1990-01-01",
    "nationality": "Vietnamese",
    "created_at": "2026-07-23T09:00:00Z",
    "updated_at": "2026-07-23T09:00:00Z",
}


def _envelope(rows, pagination=None):
    payload = {"success": True, "message": "OK", "data": rows}
    if pagination is not None:
        payload["pagination"] = pagination
    return payload


def _serve(payload, headers=None, status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=payload, headers=headers or {}, request=request)

    return httpx.MockTransport(handler)


def _read(transport, api_key=None, endpoint="customers"):
    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client, api_key=api_key) as client:
            list(getattr(client, endpoint)())
            return client


# --- one call, one entry ----------------------------------------------------


def test_a_single_read_records_one_entry_with_the_whole_schema():
    transport = _serve(_envelope([SENSITIVE_ROW]), headers={"X-Request-ID": "corr-1"})

    client = _read(transport)
    entries = client.request_telemetry["/customers"]

    assert len(entries) == 1
    entry = entries[0]
    assert set(entry) == {
        "request_number",
        "request_kind",
        "started_at_utc",
        "completed_at_utc",
        "duration_ms",
        "http_status",
        "team_a_request_id",
        "pagination",
        "received_rows",
    }
    assert entry["request_number"] == 1
    assert entry["request_kind"] == "initial"
    assert entry["http_status"] == 200
    assert entry["team_a_request_id"] == "corr-1"
    assert entry["received_rows"] == 1
    assert entry["pagination"] is None
    assert entry["duration_ms"] >= 0
    assert entry["started_at_utc"] <= entry["completed_at_utc"]
    assert entry["started_at_utc"].endswith("+00:00")


def test_a_missing_correlation_header_is_recorded_as_null():
    """Team A may not send the header. Inventing a value would make the field a lie."""
    transport = _serve(_envelope([SENSITIVE_ROW]))

    client = _read(transport)

    assert client.request_telemetry["/customers"][0]["team_a_request_id"] is None
    assert client.request_telemetry["/customers"][0]["http_status"] == 200


def test_each_endpoint_keeps_its_own_entries_under_the_logical_path():
    """Keyed by logical endpoint, so provenance survives a move to /api/v1."""
    transport = _serve(_envelope([]))

    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client, api_prefix="/api/v1") as client:
            for endpoint in ("customers", "hotels", "bookings", "transactions"):
                list(getattr(client, endpoint)())

    assert sorted(client.request_telemetry) == [
        "/bookings",
        "/customers",
        "/hotels",
        "/transactions",
    ]


def test_a_reread_starts_the_entries_again_rather_than_accumulating():
    transport = _serve(_envelope([SENSITIVE_ROW]))

    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            list(client.customers())
            list(client.customers())

    assert len(client.request_telemetry["/customers"]) == 1
    assert client.request_telemetry["/customers"][0]["request_number"] == 1


# --- pagination -------------------------------------------------------------


def test_every_page_gets_its_own_entry_in_order():
    rows = [{**SENSITIVE_ROW, "id": index} for index in range(1, 6)]

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("page", 1))
        start = (page - 1) * 2
        return httpx.Response(
            200,
            json=_envelope(rows[start:start + 2], {"page": page, "page_size": 2, "total": 5}),
            headers={"X-Request-ID": f"corr-{page}"},
            request=request,
        )

    client = _read(httpx.MockTransport(handler))
    entries = client.request_telemetry["/customers"]

    assert [entry["request_number"] for entry in entries] == [1, 2, 3]
    assert [entry["request_kind"] for entry in entries] == ["initial", "pagination", "pagination"]
    assert [entry["pagination"]["page"] for entry in entries] == [1, 2, 3]
    assert [entry["received_rows"] for entry in entries] == [2, 2, 1]
    assert [entry["team_a_request_id"] for entry in entries] == ["corr-1", "corr-2", "corr-3"]
    # The two sides of the read agree on how much arrived.
    assert sum(entry["received_rows"] for entry in entries) == (
        client.ingestion_counts("/customers")["/customers"]["received"]
    )


def test_only_the_three_published_numbers_are_kept_from_the_pagination_block():
    """A server that adds fields to the block must not widen what is stored."""
    extra = {"page": 1, "page_size": 10, "total": 1, "next_url": "http://team-a/customers?page=2"}
    transport = _serve(_envelope([SENSITIVE_ROW], extra))

    client = _read(transport)

    assert client.request_telemetry["/customers"][0]["pagination"] == {
        "page": 1,
        "page_size": 10,
        "total": 1,
    }


@pytest.mark.parametrize(
    "block",
    [
        None,
        "not-a-block",
        {"page": "1", "page_size": 10, "total": 1},  # a string where an int belongs
        {"page": 1, "page_size": 10},  # total missing
        {},
    ],
)
def test_an_unusable_pagination_block_leaves_the_field_null(block):
    """Telemetry never invents a new way for a read to fail: it records nothing."""
    assert safe_pagination({"pagination": block} if block is not None else {}) is None


def test_the_pagination_model_refuses_a_key_that_is_not_one_of_the_three():
    """dict[str, int] would have accepted this; naming the fields is what closes it."""
    with pytest.raises(ValueError):
        TelemetryPagination(page=1, page_size=10, total=25, offset=0)


@pytest.mark.parametrize("missing", ["page", "page_size", "total"])
def test_the_pagination_model_requires_all_three_numbers(missing):
    numbers = {"page": 1, "page_size": 10, "total": 25}
    del numbers[missing]

    with pytest.raises(ValueError):
        TelemetryPagination(**numbers)


def test_the_pagination_model_refuses_a_number_given_as_a_string():
    with pytest.raises(ValueError):
        TelemetryPagination(page="1", page_size=10, total=25)


# --- failures still leave a trace ------------------------------------------


def test_an_error_status_is_recorded_without_the_response_body():
    transport = _serve({"detail": "sentinel@example.invalid leaked"}, status=500)

    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            with pytest.raises(TeamAApiError):
                list(client.customers())

    entry = client.request_telemetry["/customers"][0]
    assert entry["http_status"] == 500
    assert entry["received_rows"] is None
    assert entry["duration_ms"] >= 0
    assert "sentinel@example.invalid" not in json.dumps(client.request_telemetry)


def test_a_transport_failure_is_recorded_with_no_status_at_all():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused to sentinel-host", request=request)

    with httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            with pytest.raises(httpx.ConnectError):
                list(client.customers())

    entry = client.request_telemetry["/customers"][0]
    assert entry["http_status"] is None
    assert entry["team_a_request_id"] is None
    assert entry["received_rows"] is None
    assert "sentinel-host" not in json.dumps(client.request_telemetry)


# --- redaction --------------------------------------------------------------


@pytest.mark.parametrize("api_key", [None, SENTINEL_KEY])
def test_nothing_sensitive_reaches_the_telemetry(api_key):
    """One payload carrying a name, an email, a phone number and a birthday, read
    with and without a key. None of it may appear in what gets published."""
    transport = _serve(_envelope([SENSITIVE_ROW]), headers={"X-Request-ID": "corr-1"})

    client = _read(transport, api_key=api_key)
    rendered = json.dumps(client.request_telemetry)

    for secret in (
        SENTINEL_KEY,
        SENSITIVE_ROW["full_name"],
        SENSITIVE_ROW["email"],
        SENSITIVE_ROW["phone"],
        SENSITIVE_ROW["date_of_birth"],
    ):
        assert secret not in rendered
    for forbidden in ("X-API-Key", "Authorization", "headers", "cookie", "params", "query"):
        assert forbidden.lower() not in rendered.lower()


def test_the_entry_model_refuses_a_field_that_is_not_on_the_allowlist():
    """The schema is a decision, not a filter: widening it has to be deliberate."""
    with pytest.raises(ValueError):
        RequestTelemetry(
            request_number=1,
            request_kind="initial",
            started_at_utc="2026-08-22T00:00:00+00:00",
            completed_at_utc="2026-08-22T00:00:00+00:00",
            duration_ms=1,
            request_headers={"X-API-Key": SENTINEL_KEY},
        )


@pytest.mark.parametrize("kind", ["retry", "", "INITIAL", None])
def test_the_entry_model_refuses_an_unknown_request_kind(kind):
    with pytest.raises(ValueError):
        RequestTelemetry(
            request_number=1,
            request_kind=kind,
            started_at_utc="2026-08-22T00:00:00+00:00",
            completed_at_utc="2026-08-22T00:00:00+00:00",
            duration_ms=1,
        )
