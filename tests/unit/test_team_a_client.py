import httpx
import pytest

from customer_intelligence.clients.team_a import TeamAApiError, TeamAClient


def test_client_reads_all_pages():
    requested_pages = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        requested_pages.append(page)
        item = {
            "id": page,
            "full_name": f"Customer {page}",
            "email": f"customer{page}@example.com",
            "phone": f"098765432{page}",
            "status": "active",
            "created_at": "2026-07-23T09:00:00Z",
        }
        return httpx.Response(200, json={
            "success": True,
            "message": "OK",
            "data": {"items": [item], "page": page, "limit": 1, "total": 2},
        }, request=request)

    with httpx.Client(base_url="http://team-a/api/v1", transport=httpx.MockTransport(handler)) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            customers = list(client.customers())

    assert [customer.id for customer in customers] == [1, 2]
    assert requested_pages == [1, 2]


def test_client_wraps_invalid_envelope_as_team_a_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[], request=request))
    with httpx.Client(base_url="http://team-a/api/v1", transport=transport) as http_client:
        with TeamAClient("http://team-a/api/v1", client=http_client) as client:
            with pytest.raises(TeamAApiError, match="Invalid Team A response"):
                list(client.customers())
