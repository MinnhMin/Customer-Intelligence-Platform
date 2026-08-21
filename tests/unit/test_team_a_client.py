import httpx
import pytest

from customer_intelligence.clients.team_a import (
    TeamAApiError,
    TeamAClient,
    normalize_api_prefix,
    normalize_base_url,
)


@pytest.mark.core_dq
def test_client_reads_record_list():
    requested_paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        item = {
            "id": 1,
            "full_name": "Customer 1",
            "email": "customer1@example.com",
            "phone": "0987654321",
            "gender": "female",
            "date_of_birth": "1990-01-01",
            "nationality": "Vietnamese",
            "created_at": "2026-07-23T09:00:00Z",
            "updated_at": "2026-07-23T09:00:00Z",
        }
        return httpx.Response(200, json={
            "success": True,
            "message": "OK",
            "data": [item],
        }, request=request)

    with httpx.Client(base_url="http://team-a/api/v1", transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            customers = list(client.customers())

    assert [customer.id for customer in customers] == [1]
    assert requested_paths == ["/api/v1/customers"]


@pytest.mark.core_dq
def test_client_reads_transactions():
    transaction = {
        "id": 1,
        "booking_id": 1,
        "payment_method": "credit_card",
        "amount": 120,
        "currency": "USD",
        "status": "paid",
        "provider_ref": None,
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "success": True,
        "message": "OK",
        "data": [transaction],
    }, request=request))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            transactions = list(client.transactions())

    assert transactions[0].amount == 120


@pytest.mark.core_dq
def test_client_accepts_nullable_hotel_fields_from_contract():
    hotel = {
        "id": 1,
        "name": "Sunrise Riverside Hanoi",
        "address": None,
        "city": None,
        "country": None,
        "star_rating": None,
        "description": None,
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "success": True,
        "message": "OK",
        "data": [hotel],
    }, request=request))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            hotels = list(client.hotels())

    assert [hotel.id for hotel in hotels] == [1]
    assert hotels[0].address is None
    assert hotels[0].star_rating is None
    assert client.parse_errors["/hotels"] == []


@pytest.mark.core_dq
def test_client_wraps_invalid_envelope_as_team_a_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[], request=request))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            with pytest.raises(TeamAApiError, match="Invalid Team A response"):
                list(client.customers())


@pytest.mark.core_dq
def test_client_tolerates_one_invalid_record_without_discarding_the_batch():
    good = {
        "id": 1,
        "full_name": "Good Customer",
        "email": "good@example.com",
        "phone": "0910000001",
        "gender": "male",
        "date_of_birth": "1990-01-01",
        "nationality": "Vietnamese",
        "created_at": "2026-07-23T09:00:00Z",
        "updated_at": "2026-07-23T09:00:00Z",
    }
    bad = {**good, "id": None}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "success": True,
        "message": "OK",
        "data": [good, bad],
    }, request=request))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            customers = list(client.customers())

    assert [customer.id for customer in customers] == [1]
    assert len(client.parse_errors["/customers"]) == 1
    assert client.parse_errors["/customers"][0]["raw"]["id"] is None
    # Raw payload (including the bad record) must still be preserved for snapshotting.
    assert len(client.raw_pages["/customers"][0]["data"]) == 2


# --- Base URL and route prefix composition (Team A live serves the four list
# endpoints at the host root; TEAM_A_API_PREFIX prepares the move to /api/v1). ---

LIVE_BASE_URL = "https://edp-main.example"
ENDPOINT_ORDER = ("customers", "bookings", "hotels", "transactions")


def _empty_envelope(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200, json={"success": True, "message": "OK", "data": []}, request=request
    )


def _urls_for_all_endpoints(base_url: str, api_prefix: str = "") -> list[str]:
    """Call all four endpoints and return the full URLs Team A would receive.

    The harness client is built from the raw ``base_url`` on purpose, so a base URL
    written with a trailing slash is exercised exactly as httpx would join it.
    """
    urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        return _empty_envelope(request)

    with httpx.Client(base_url=base_url, transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient(base_url, client=http_client, api_prefix=api_prefix) as client:
            for endpoint in ENDPOINT_ORDER:
                list(getattr(client, endpoint)())
    return urls


@pytest.mark.integration_api
def test_bare_base_url_without_prefix_calls_the_four_root_endpoints():
    assert _urls_for_all_endpoints(LIVE_BASE_URL) == [
        "https://edp-main.example/customers",
        "https://edp-main.example/bookings",
        "https://edp-main.example/hotels",
        "https://edp-main.example/transactions",
    ]


@pytest.mark.integration_api
def test_trailing_slash_on_base_url_does_not_change_the_request_urls():
    assert _urls_for_all_endpoints(LIVE_BASE_URL + "/") == _urls_for_all_endpoints(LIVE_BASE_URL)


@pytest.mark.integration_api
def test_a_configured_prefix_builds_the_versioned_urls():
    """One spelling is enough here: test_normalize_api_prefix already proves that
    "api/v1", "/api/v1/" and "api/v1/" all normalise to the value used below, so
    repeating them at the URL layer would re-test the normaliser, not the client."""
    assert _urls_for_all_endpoints(LIVE_BASE_URL, "/api/v1") == [
        "https://edp-main.example/api/v1/customers",
        "https://edp-main.example/api/v1/bookings",
        "https://edp-main.example/api/v1/hotels",
        "https://edp-main.example/api/v1/transactions",
    ]


@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("base_url", "api_prefix"),
    [
        # Only a trailing slash on the base URL can meet a leading slash on the path,
        # so these two are where "//" would appear. The bare-base combinations are
        # already pinned by exact URL equality in the two tests above.
        (LIVE_BASE_URL + "/", ""),
        (LIVE_BASE_URL + "/", "/api/v1/"),
    ],
)
def test_no_url_contains_a_double_slash_after_the_scheme(base_url: str, api_prefix: str):
    for url in _urls_for_all_endpoints(base_url, api_prefix):
        assert "//" not in url.split("://", 1)[1]


@pytest.mark.core_dq
@pytest.mark.integration_api
def test_client_records_stay_keyed_by_the_logical_endpoint_path_under_a_prefix():
    # The prefix belongs to the URL only: raw_pages, fetched_at and parse_errors
    # are keyed by "/hotels" so the pipeline's gates and manifests keep working.
    with httpx.Client(
        base_url=LIVE_BASE_URL, transport=httpx.MockTransport(_empty_envelope)
    ) as http_client:
        with TeamAClient(LIVE_BASE_URL, client=http_client, api_prefix="/api/v1") as client:
            list(client.hotels())

    assert client.raw_pages["/hotels"] == [{"success": True, "message": "OK", "data": []}]
    assert client.parse_errors["/hotels"] == []
    assert "/hotels" in client.fetched_at


@pytest.mark.integration_api
def test_owned_client_normalises_the_base_url():
    with TeamAClient(LIVE_BASE_URL + "//") as client:
        assert client.base_url == LIVE_BASE_URL


@pytest.mark.integration_api
def test_prefix_defaults_to_empty():
    with httpx.Client(
        base_url=LIVE_BASE_URL, transport=httpx.MockTransport(_empty_envelope)
    ) as http_client:
        with TeamAClient(LIVE_BASE_URL, client=http_client) as client:
            assert client.api_prefix == ""


@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("   ", ""),
        ("/", ""),
        ("//", ""),
        ("/api/v1", "/api/v1"),
        ("api/v1", "/api/v1"),
        ("api/v1/", "/api/v1"),
        ("/api/v1/", "/api/v1"),
        (" /api/v1/ ", "/api/v1"),
        ("/api//v1/", "/api/v1"),
    ],
)
def test_normalize_api_prefix(raw: str, expected: str):
    assert normalize_api_prefix(raw) == expected


@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (LIVE_BASE_URL, LIVE_BASE_URL),
        (LIVE_BASE_URL + "/", LIVE_BASE_URL),
        (LIVE_BASE_URL + "//", LIVE_BASE_URL),
        (" " + LIVE_BASE_URL + " ", LIVE_BASE_URL),
    ],
)
def test_normalize_base_url(raw: str, expected: str):
    assert normalize_base_url(raw) == expected
