import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAApiError, TeamAClient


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


def test_client_wraps_invalid_envelope_as_team_a_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[], request=request))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            with pytest.raises(TeamAApiError, match="Invalid Team A response"):
                list(client.customers())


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
