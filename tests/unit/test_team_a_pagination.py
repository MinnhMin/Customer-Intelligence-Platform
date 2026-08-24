"""Reading a whole source when Team A splits it into pages.

Pagination divides one full read into pages; it is not an incremental read. What
these tests protect is completeness: every row Team A says exists has to arrive,
or the read fails loudly rather than publishing a short snapshot.

Record-level parsing and quarantine keep their own tests in test_team_a_client.py.
"""

from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAPaginationError, TeamAClient
from customer_intelligence.contracts.customer import Customer

# Team A ingestion completeness: pagination contract of the source client.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

BASE_URL = "http://team-a"


def _customer(customer_id: int) -> dict:
    return {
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


def _envelope(rows: list[dict], pagination: dict | None = None) -> dict:
    payload = {"success": True, "message": "OK", "data": rows}
    if pagination is not None:
        payload["pagination"] = pagination
    return payload


def _paged_source(rows: list[dict], page_size: int, overrides: dict | None = None):
    """Serve `rows` in pages of `page_size`, with a top-level pagination block.

    `overrides` maps a page number to a payload that replaces the correct one,
    so a test can break exactly one page and leave the rest honest.
    """
    overrides = overrides or {}
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        query = parse_qs(urlsplit(str(request.url)).query)
        page = int(query.get("page", ["1"])[0])
        if page in overrides:
            return httpx.Response(200, json=overrides[page], request=request)
        start = (page - 1) * page_size
        payload = _envelope(
            rows[start:start + page_size],
            {"page": page, "page_size": page_size, "total": len(rows)},
        )
        return httpx.Response(200, json=payload, request=request)

    return requests, httpx.MockTransport(handler)


def _read_customers(transport) -> tuple[TeamAClient, list]:
    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            return client, list(client.customers())


def _queries(requests: list[httpx.Request]) -> list[dict]:
    return [parse_qs(urlsplit(str(request.url)).query) for request in requests]


# --- the contract in force today -------------------------------------------


def test_a_response_without_pagination_is_read_in_one_unqueried_request():
    """Team A does not paginate yet. That path must not change at all."""
    rows = [_customer(index) for index in range(1, 26)]
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_envelope(rows), request=request)

    client, customers = _read_customers(httpx.MockTransport(handler))

    assert len(requests) == 1
    assert urlsplit(str(requests[0].url)).query == ""
    assert len(client.raw_pages["/customers"]) == 1
    assert [customer.id for customer in customers] == [row["id"] for row in rows]


# --- reading every page ----------------------------------------------------


def test_every_page_is_read_and_every_row_arrives_exactly_once():
    rows = [_customer(index) for index in range(1, 26)]
    requests, transport = _paged_source(rows, page_size=10)

    client, customers = _read_customers(transport)

    assert len(requests) == 3  # 10 + 10 + 5
    ids = [customer.id for customer in customers]
    assert ids == [row["id"] for row in rows]
    assert len(ids) == len(set(ids))
    assert len(client.raw_pages["/customers"]) == 3
    assert sum(len(page["data"]) for page in client.raw_pages["/customers"]) == len(rows)
    assert client.parse_errors["/customers"] == []


def test_the_first_request_carries_no_query_and_later_pages_use_the_published_page_size():
    """The first read stays byte-for-byte what it is today, so a deployment that
    ignores query parameters is unaffected. Only the follow-ups are queried, and
    with the page_size the server itself published rather than one of our own."""
    rows = [_customer(index) for index in range(1, 26)]
    requests, transport = _paged_source(rows, page_size=10)

    _read_customers(transport)

    queries = _queries(requests)
    assert queries[0] == {}
    assert queries[1] == {"page": ["2"], "page_size": ["10"]}
    assert queries[2] == {"page": ["3"], "page_size": ["10"]}
    # sort/order are out of scope for this work and must not be sent.
    assert not any(key in query for query in queries for key in ("sort", "order"))


def test_rows_that_fail_validation_still_count_towards_the_total():
    """`total` counts what Team A sent, not what Team B could parse. Counting
    parsed rows instead would make a page of broken records look like a short
    read and hide the quarantine behind a pagination error."""
    rows = [_customer(index) for index in range(1, 7)]
    rows[3] = {**rows[3], "id": None}
    requests, transport = _paged_source(rows, page_size=2)

    client, customers = _read_customers(transport)

    assert len(requests) == 3
    assert len(customers) == 5
    assert len(client.parse_errors["/customers"]) == 1
    assert sum(len(page["data"]) for page in client.raw_pages["/customers"]) == 6


def test_a_single_page_source_does_not_ask_for_a_second_page():
    rows = [_customer(index) for index in range(1, 4)]
    requests, transport = _paged_source(rows, page_size=10)

    _read_customers(transport)

    assert len(requests) == 1
    assert _queries(requests) == [{}]


def test_an_empty_source_is_read_without_asking_for_more():
    requests, transport = _paged_source([], page_size=10)

    client, customers = _read_customers(transport)

    assert customers == []
    assert len(requests) == 1
    assert client.parse_errors["/customers"] == []


# --- pagination contract faults --------------------------------------------


@pytest.mark.parametrize(
    ("name", "broken_block"),
    [
        ("missing page", {"page_size": 10, "total": 25}),
        ("missing page_size", {"page": 1, "total": 25}),
        ("missing total", {"page": 1, "page_size": 10}),
        ("page is a string", {"page": "1", "page_size": 10, "total": 25}),
        ("page_size is a string", {"page": 1, "page_size": "ten", "total": 25}),
        ("total is null", {"page": 1, "page_size": 10, "total": None}),
        ("page below one", {"page": 0, "page_size": 10, "total": 25}),
        ("page_size below one", {"page": 1, "page_size": 0, "total": 25}),
        ("negative total", {"page": 1, "page_size": 10, "total": -1}),
    ],
)
def test_an_unusable_pagination_block_fails_the_read(name, broken_block):
    rows = [_customer(index) for index in range(1, 26)]
    _, transport = _paged_source(rows, page_size=10, overrides={1: _envelope(rows[:10], broken_block)})

    with pytest.raises(TeamAPaginationError):
        _read_customers(transport)


def test_a_first_page_that_is_not_page_one_fails_the_read():
    rows = [_customer(index) for index in range(1, 26)]
    _, transport = _paged_source(
        rows, page_size=10, overrides={1: _envelope(rows[:10], {"page": 2, "page_size": 10, "total": 25})}
    )

    with pytest.raises(TeamAPaginationError, match="must be page 1"):
        _read_customers(transport)


def test_a_page_that_does_not_advance_fails_the_read():
    rows = [_customer(index) for index in range(1, 26)]
    repeated = _envelope(rows[:10], {"page": 1, "page_size": 10, "total": 25})
    _, transport = _paged_source(rows, page_size=10, overrides={2: repeated})

    with pytest.raises(TeamAPaginationError, match="repeat or skip"):
        _read_customers(transport)


@pytest.mark.parametrize(
    ("name", "changed"),
    [
        ("total changed", {"page": 2, "page_size": 10, "total": 40}),
        ("page_size changed", {"page": 2, "page_size": 5, "total": 25}),
    ],
)
def test_pagination_that_changes_between_pages_fails_the_read(name, changed):
    rows = [_customer(index) for index in range(1, 26)]
    _, transport = _paged_source(rows, page_size=10, overrides={2: _envelope(rows[10:20], changed)})

    with pytest.raises(TeamAPaginationError, match="changed its pagination mid-read"):
        _read_customers(transport)


def test_a_later_page_that_drops_the_pagination_block_fails_the_read():
    rows = [_customer(index) for index in range(1, 26)]
    _, transport = _paged_source(rows, page_size=10, overrides={2: _envelope(rows[10:20])})

    with pytest.raises(TeamAPaginationError, match="carries no pagination block"):
        _read_customers(transport)


def test_a_short_page_fails_even_when_later_pages_make_the_total_add_up():
    """The case a total-only check cannot see.

    Page 1 hands back 5 rows instead of 10, and the window slides so pages 2 and 3
    return 10 each. The read receives exactly 25 rows, every id is distinct, and
    the total matches - but rows 6 to 10 were never sent and five rows that belong
    after the range arrived in their place. Only a per-page window check catches it.
    """
    rows = [_customer(index) for index in range(1, 26)]
    surplus = [_customer(index) for index in range(100, 105)]
    _, transport = _paged_source(
        rows,
        page_size=10,
        overrides={
            1: _envelope(rows[0:5], {"page": 1, "page_size": 10, "total": 25}),
            2: _envelope(rows[10:20], {"page": 2, "page_size": 10, "total": 25}),
            3: _envelope(rows[20:25] + surplus, {"page": 3, "page_size": 10, "total": 25}),
        },
    )

    with pytest.raises(TeamAPaginationError, match="carries 5 rows where .* require 10"):
        _read_customers(transport)


def test_an_empty_page_fails_the_read():
    """The extreme short page: nothing at all where ten rows were due."""
    rows = [_customer(index) for index in range(1, 26)]
    _, transport = _paged_source(
        rows, page_size=10, overrides={2: _envelope([], {"page": 2, "page_size": 10, "total": 25})}
    )

    with pytest.raises(TeamAPaginationError, match="carries 0 rows where .* require 10"):
        _read_customers(transport)


def test_a_page_larger_than_its_window_fails_the_read():
    """The other direction: the source hands over rows it never counted."""
    rows = [_customer(index) for index in range(1, 26)]
    surplus = [_customer(index) for index in range(100, 108)]
    _, transport = _paged_source(
        rows, page_size=10, overrides={3: _envelope(surplus, {"page": 3, "page_size": 10, "total": 25})}
    )

    with pytest.raises(TeamAPaginationError, match="carries 8 rows where .* require 5"):
        _read_customers(transport)


def test_the_last_page_is_allowed_to_be_a_partial_window():
    """25 rows at 10 per page ends on a page of 5, and that is correct, not short."""
    rows = [_customer(index) for index in range(1, 26)]
    requests, transport = _paged_source(rows, page_size=10)

    client, customers = _read_customers(transport)

    assert len(requests) == 3
    assert [len(page["data"]) for page in client.raw_pages["/customers"]] == [10, 10, 5]
    assert len(customers) == 25


def test_the_same_record_on_two_pages_fails_the_read():
    """A moving page window repeats one row and quietly drops another."""
    rows = [_customer(index) for index in range(1, 26)]
    overlapping = _envelope(rows[9:19], {"page": 2, "page_size": 10, "total": 25})
    _, transport = _paged_source(rows, page_size=10, overrides={2: overlapping})

    with pytest.raises(TeamAPaginationError, match="on both page 1 and page 2"):
        _read_customers(transport)


def test_no_record_is_yielded_when_a_later_page_breaks_the_contract():
    """Pages are read and checked before any record is handed out, so a consumer
    cannot end up holding rows from a read that turned out to be short."""
    rows = [_customer(index) for index in range(1, 26)]
    _, transport = _paged_source(rows, page_size=10, overrides={2: _envelope(rows[10:20])})

    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            records = client.customers()
            with pytest.raises(TeamAPaginationError):
                next(records)

    assert client.parse_errors["/customers"] == []


def test_a_pagination_fault_is_a_team_a_api_error():
    """It stays inside the existing client error taxonomy, so a caller that
    already handles an unusable Team A response keeps handling this one."""
    from customer_intelligence.clients.team_a import TeamAApiError

    assert issubclass(TeamAPaginationError, TeamAApiError)


def test_the_pagination_model_is_not_the_unused_page_data_shape():
    """Team A sends `pagination` as a sibling of `data`; PageData nests
    `items`/`limit` inside `data` and describes something else entirely."""
    from customer_intelligence.contracts.common import PageData, SourcePagination

    assert set(SourcePagination.model_fields) == {"page", "page_size", "total"}
    assert "items" in PageData.model_fields
    assert SourcePagination is not PageData


def test_the_reader_is_used_by_every_endpoint():
    """All four sources go through the same paginating reader, so completeness is
    not something only /customers gets."""
    rows_by_path = {
        "/customers": 25,
        "/hotels": 12,
        "/bookings": 30,
        "/transactions": 7,
    }
    seen: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = urlsplit(str(request.url)).path
        query = parse_qs(urlsplit(str(request.url)).query)
        page = int(query.get("page", ["1"])[0])
        seen[path] = seen.get(path, 0) + 1
        total = rows_by_path[path]
        start = (page - 1) * 10
        rows = [{"id": index} for index in range(start + 1, min(start + 10, total) + 1)]
        return httpx.Response(
            200,
            json=_envelope(rows, {"page": page, "page_size": 10, "total": total}),
            request=request,
        )

    with httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            for endpoint in ("customers", "hotels", "bookings", "transactions"):
                # The rows are deliberately unparseable stubs: what is under test is
                # how many raw rows the reader collects, not what they become.
                list(getattr(client, endpoint)())
            received = {path: sum(len(page["data"]) for page in pages)
                        for path, pages in client.raw_pages.items()}

    assert received == rows_by_path
    assert seen == {"/customers": 3, "/hotels": 2, "/bookings": 3, "/transactions": 1}


def test_a_watermark_is_still_refused_on_a_paginated_source():
    """Pagination does not create a back door for an incremental read."""
    from customer_intelligence.clients.team_a import IncrementalIngestionNotSupported

    rows = [_customer(index) for index in range(1, 26)]
    requests, transport = _paged_source(rows, page_size=10)

    with httpx.Client(base_url=BASE_URL, transport=transport) as http_client:
        with TeamAClient(BASE_URL, client=http_client) as client:
            with pytest.raises(IncrementalIngestionNotSupported):
                list(client._records("/customers", Customer, updated_at="2026-07-23T00:00:00Z"))

    assert requests == []
