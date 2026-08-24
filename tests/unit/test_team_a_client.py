import httpx
import pytest
from pydantic import SecretStr

from customer_intelligence.clients.team_a import (
    WATERMARK_QUERY_PARAMS,
    IncrementalIngestionNotSupported,
    TeamAApiError,
    TeamAClient,
    auth_headers,
    ALLOWED_API_PREFIXES,
    TeamAConfigError,
    normalize_api_prefix,
    origin_or_none,
    normalize_base_url,
    reject_watermark_filters,
)
from customer_intelligence.contracts.customer import Customer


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

    with httpx.Client(base_url="http://team-a", transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            hotels = list(client.hotels())

    assert [hotel.id for hotel in hotels] == [1]
    assert hotels[0].address is None
    assert hotels[0].star_rating is None
    assert client.parse_errors["/hotels"] == []


@pytest.mark.core_dq
def test_client_quarantines_a_hotel_missing_a_required_key():
    """A null value parses; an absent key does not. The row is quarantined, and the
    rest of the batch survives, exactly as for the other three endpoints."""
    complete = {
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
    without_city = {key: value for key, value in complete.items() if key != "city"}
    without_city["id"] = 2
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "success": True,
        "message": "OK",
        "data": [complete, without_city],
    }, request=request))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
            hotels = list(client.hotels())

    assert [hotel.id for hotel in hotels] == [1]
    assert len(client.parse_errors["/hotels"]) == 1
    assert client.parse_errors["/hotels"][0]["raw"]["id"] == 2
    assert [error["loc"] for error in client.parse_errors["/hotels"][0]["errors"]] == [("city",)]
    # The raw payload is still snapshotted whole, quarantined row included.
    assert len(client.raw_pages["/hotels"][0]["data"]) == 2


@pytest.mark.core_dq
def test_client_wraps_invalid_envelope_as_team_a_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[], request=request))
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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
    with httpx.Client(base_url="http://team-a", transport=transport) as http_client:
        with TeamAClient("http://team-a", api_prefix="/api/v1", client=http_client) as client:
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


def _requests_for_all_endpoints(base_url: str, api_prefix: str = "", **client_kwargs) -> list[httpx.Request]:
    """Call all four endpoints and return the requests Team A would receive.

    The harness client is built from the raw ``base_url`` on purpose, so a base URL
    written with a trailing slash is exercised exactly as httpx would join it.
    """
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _empty_envelope(request)

    with httpx.Client(base_url=base_url, transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient(base_url, client=http_client, api_prefix=api_prefix, **client_kwargs) as client:
            for endpoint in ENDPOINT_ORDER:
                list(getattr(client, endpoint)())
    return seen


def _urls_for_all_endpoints(base_url: str, api_prefix: str = "") -> list[str]:
    return [str(request.url) for request in _requests_for_all_endpoints(base_url, api_prefix)]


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


# --- Optional X-API-Key. Team A has authentication switched off today, so the
# default is to send no header at all; the key may be configured ahead of time. ---

API_KEY = "test-key-not-a-real-secret"


@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        # No key at all, and the three ways a key can be "present but blank":
        # a `TEAM_A_API_KEY=` line in an env file must never become an empty header.
        (None, {}),
        ("", {}),
        ("   ", {}),
        (SecretStr(""), {}),
        # A real key, plain and wrapped the way Settings holds it.
        (API_KEY, {"X-API-Key": API_KEY}),
        (SecretStr(API_KEY), {"X-API-Key": API_KEY}),
    ],
)
def test_auth_headers(configured, expected):
    assert auth_headers(configured) == expected


@pytest.mark.integration_api
def test_without_a_key_no_endpoint_sends_the_header():
    for request in _requests_for_all_endpoints(LIVE_BASE_URL):
        assert "X-API-Key" not in request.headers


@pytest.mark.integration_api
def test_a_configured_key_is_sent_on_all_four_endpoints():
    """Wrapped in a SecretStr, which is the type Settings actually hands the client.

    test_auth_headers covers plain strings and SecretStr side by side; using the
    SecretStr here is what pins the real path from configuration to HTTP header.
    """
    requests = _requests_for_all_endpoints(LIVE_BASE_URL, api_key=SecretStr(API_KEY))

    assert [request.url.path for request in requests] == [
        "/customers",
        "/bookings",
        "/hotels",
        "/transactions",
    ]
    for request in requests:
        assert request.headers["X-API-Key"] == API_KEY


@pytest.mark.integration_api
def test_the_key_changes_the_headers_and_nothing_about_the_urls():
    with_key = [str(request.url) for request in _requests_for_all_endpoints(LIVE_BASE_URL, api_key=API_KEY)]

    assert with_key == _urls_for_all_endpoints(LIVE_BASE_URL)


@pytest.mark.integration_api
def test_a_failed_request_does_not_carry_the_key_into_the_error():
    """The key must not reach an exception message, which is what gets logged."""
    transport = httpx.MockTransport(lambda request: httpx.Response(500, text="upstream boom", request=request))
    with httpx.Client(base_url=LIVE_BASE_URL, transport=transport) as http_client:
        with TeamAClient(LIVE_BASE_URL, client=http_client, api_key=API_KEY) as client:
            with pytest.raises(TeamAApiError) as error:
                list(client.customers())

    assert API_KEY not in str(error.value)
    assert API_KEY not in repr(error.value)


@pytest.mark.integration_api
def test_a_client_built_without_a_key_still_works_unchanged():
    """Backward compatibility: every existing caller omits the key argument."""
    with httpx.Client(
        base_url=LIVE_BASE_URL, transport=httpx.MockTransport(_empty_envelope)
    ) as http_client:
        with TeamAClient(LIVE_BASE_URL, client=http_client) as client:
            assert list(client.customers()) == []
            assert client.parse_errors["/customers"] == []


@pytest.mark.integration_api
@pytest.mark.parametrize("configured", [API_KEY, SecretStr(API_KEY)])
def test_the_client_does_not_hold_the_key_in_the_clear(configured):
    """Whatever the caller passes, the client stores a SecretStr, not a bare string.

    A dict of ready-made headers would keep the key readable for the lifetime of the
    client, so a stray dump of client internals would print it. Holding the secret
    and rebuilding the header per request keeps that window down to one request.
    """
    with httpx.Client(
        base_url=LIVE_BASE_URL, transport=httpx.MockTransport(_empty_envelope)
    ) as http_client:
        with TeamAClient(LIVE_BASE_URL, client=http_client, api_key=configured) as client:
            # Reaching into a private attribute is the point here: this test is
            # about how the client stores the key, not about what it sends.
            assert API_KEY not in repr(vars(client))
            assert isinstance(client._api_key, SecretStr)


# --- Full snapshot, never an incremental read ------------------------------
#
# `updated_at` stays in the records and identity resolution still uses it to pick
# a canonical row; what is refused here is using it to narrow what a run reads.
# Those are different things and the tests for the first live elsewhere.


# Driven off the set itself, so a name added to the policy cannot arrive without
# coverage.
@pytest.mark.core_dq
@pytest.mark.parametrize("watermark", sorted(WATERMARK_QUERY_PARAMS))
def test_every_declared_watermark_query_is_refused(watermark):
    with pytest.raises(IncrementalIngestionNotSupported) as error:
        reject_watermark_filters({watermark: "2026-07-23T00:00:00Z"})

    message = str(error.value)
    assert "full snapshot" in message
    assert "incremental updated_at watermark" in message
    assert watermark in message


@pytest.mark.core_dq
def test_a_watermark_is_matched_whatever_the_casing():
    """Query parameters are typed by hand; casing must not open a way past the policy."""
    with pytest.raises(IncrementalIngestionNotSupported):
        reject_watermark_filters({"UPDATED_AT": "2026-07-23T00:00:00Z"})


@pytest.mark.core_dq
@pytest.mark.parametrize("allowed", ["page", "page_size", "limit", "sort", "order", "cursor"])
def test_pagination_style_parameters_are_not_refused(allowed):
    """Pagination splits one full read into pages; it does not make it a delta read.
    The client does not accept these yet -- that is a separate item -- but this
    policy must not be what stands in the way when it does."""
    reject_watermark_filters({allowed: "1"})


@pytest.mark.core_dq
def test_a_watermark_fails_before_any_request_is_sent():
    requested = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return _empty_envelope(request)

    with httpx.Client(base_url=LIVE_BASE_URL, transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient(LIVE_BASE_URL, client=http_client) as client:
            # Reaching for the private request helper on purpose: no public method
            # takes a query, so this is the only way to prove the guard sits in
            # front of the transport rather than behind it.
            with pytest.raises(IncrementalIngestionNotSupported):
                list(client._records("/customers", Customer, updated_at="2026-07-23T00:00:00Z"))

    assert requested == []


# --- the route prefix is configuration, and configuration is checked first ---


@pytest.mark.core_dq
@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("label", "api_prefix"),
    [
        ("unlisted version", "/api/v2"),
        ("unlisted route", "/edp/api/v1"),
        # Path-shaped and free of any telling word: only an allowlist stops it.
        ("a key pasted into the variable", "/9f2c41ab7d6e40f8b1c35a07e2d94c18"),
    ],
)
def test_an_unreviewed_route_prefix_is_refused_before_any_request(label, api_prefix):
    """The client cannot be built, so nothing reaches Team A and nothing reaches a manifest."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _empty_envelope(request)

    with httpx.Client(
        base_url=LIVE_BASE_URL, transport=httpx.MockTransport(handler)
    ) as http_client:
        with pytest.raises(TeamAConfigError) as raised:
            TeamAClient(LIVE_BASE_URL, client=http_client, api_prefix=api_prefix)

    assert seen == []
    # The rejected value may be the secret itself, so it is never quoted back.
    assert api_prefix not in str(raised.value)


@pytest.mark.integration_api
def test_the_reviewed_prefixes_are_the_two_team_a_serves():
    """Widening this list is a deliberate edit, visible in the diff."""
    assert ALLOWED_API_PREFIXES == ("", "/api/v1")


# --- the base URL is an origin, and that is checked first too ---


@pytest.mark.core_dq
@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("label", "base_url"),
    [
        ("carries the route", "https://edp-main.example/api/v1"),
        ("carries a deeper path", "https://edp-main.example/edp/api"),
        ("carries a query", "https://edp-main.example?page=1"),
        ("carries a fragment", "https://edp-main.example#top"),
        ("carries userinfo", "https://admin:hunter2@edp-main.example"),
        ("no scheme", "edp-main.example"),
        ("not http", "ftp://edp-main.example"),
        ("empty", "   "),
    ],
)
def test_a_base_url_that_is_not_a_bare_origin_is_refused_before_any_request(label, base_url):
    """Checked before the HTTP client exists, so nothing is sent and nothing is recorded."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _empty_envelope(request)

    with httpx.Client(
        base_url=LIVE_BASE_URL, transport=httpx.MockTransport(handler)
    ) as http_client:
        with pytest.raises(TeamAConfigError):
            TeamAClient(base_url, client=http_client)

    assert seen == []


@pytest.mark.core_dq
@pytest.mark.integration_api
def test_an_injected_client_carrying_a_path_is_refused_too():
    """`TeamAClient.base_url` reports the injected client's URL, so it is checked as well."""
    with httpx.Client(
        base_url="https://edp-main.example/api/v1", transport=httpx.MockTransport(_empty_envelope)
    ) as http_client:
        with pytest.raises(TeamAConfigError):
            TeamAClient(LIVE_BASE_URL, client=http_client, api_prefix="/api/v1")


@pytest.mark.core_dq
def test_a_rejected_base_url_never_echoes_its_credentials():
    """A base URL can carry userinfo, and errors reach consoles and logs."""
    with pytest.raises(TeamAConfigError) as raised:
        TeamAClient("https://admin:sentinel-secret-value@edp-main.example")

    assert "sentinel-secret-value" not in str(raised.value)
    assert "admin" not in str(raised.value)


@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://edp-main.example", "https://edp-main.example"),
        ("https://edp-main.example/", "https://edp-main.example"),
        ("http://127.0.0.1:8001", "http://127.0.0.1:8001"),
        ("  https://edp-main.example  ", "https://edp-main.example"),
        ("https://edp-main.example/api/v1", None),
        ("https://user:pass@edp-main.example", None),
        ("https://edp-main.example?a=1", None),
        ("https://edp-main.example#f", None),
        ("ftp://edp-main.example", None),
        ("edp-main.example", None),
        ("", None),
        (None, None),
    ],
)
def test_origin_or_none(raw, expected):
    assert origin_or_none(raw) == expected
