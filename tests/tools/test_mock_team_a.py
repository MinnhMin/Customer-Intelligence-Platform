"""Tests for the contract-backed local Mock Team A server (tools/mock_team_a.py).

Uses FastAPI's TestClient so nothing binds a real port; a scratch fixture root
exercises the missing/corrupt-fixture error path without touching mock-data/.
"""

import json

import pytest
from fastapi.testclient import TestClient

from tools.mock_team_a import DEFAULT_FIXTURE_ROOT, ENTITIES, create_app


@pytest.fixture
def client() -> TestClient:
    """Client over the real committed fixtures in team-b-api-contract/mock-data/."""
    return TestClient(create_app())


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("entity", ENTITIES)
def test_endpoint_returns_exact_fixture_json(client: TestClient, entity: str) -> None:
    expected = json.loads((DEFAULT_FIXTURE_ROOT / f"{entity}.json").read_text(encoding="utf-8"))
    response = client.get(f"/api/v1/{entity}")
    assert response.status_code == 200
    # The mock must preserve the parsed JSON payload without reshaping the envelope.
    assert response.json() == expected


def test_missing_fixture_returns_clear_500(tmp_path) -> None:
    # Empty fixture root: the fixture file does not exist.
    client = TestClient(create_app(fixture_root=tmp_path))
    response = client.get("/api/v1/customers")
    assert response.status_code == 500
    body = response.json()
    assert body["success"] is False
    assert body["data"] is None
    assert "customers" in body["message"]


def test_corrupt_fixture_returns_clear_500(tmp_path) -> None:
    (tmp_path / "bookings.json").write_text("{ this is not valid json", encoding="utf-8")
    client = TestClient(create_app(fixture_root=tmp_path))
    response = client.get("/api/v1/bookings")
    assert response.status_code == 500
    body = response.json()
    assert body["success"] is False
    # Never a silent empty dataset on corruption.
    assert body["data"] is None


def _write_fixture(tmp_path, entity: str, content: str) -> TestClient:
    (tmp_path / f"{entity}.json").write_text(content, encoding="utf-8")
    return TestClient(create_app(fixture_root=tmp_path))


def _assert_clear_500(response, entity: str) -> None:
    assert response.status_code == 500
    body = response.json()
    assert body["success"] is False
    assert body["data"] is None
    assert entity in body["message"]


def test_bare_list_fixture_off_contract_returns_500(tmp_path) -> None:
    # Valid JSON but not the Team A envelope (a raw list, not {success,message,data}).
    client = _write_fixture(tmp_path, "customers", "[]")
    _assert_clear_500(client.get("/api/v1/customers"), "customers")


def test_fixture_missing_data_key_returns_500(tmp_path) -> None:
    client = _write_fixture(tmp_path, "hotels", '{"success": true, "message": "ok"}')
    _assert_clear_500(client.get("/api/v1/hotels"), "hotels")


def test_fixture_success_false_returns_500(tmp_path) -> None:
    client = _write_fixture(tmp_path, "customers", '{"success": false, "message": "nope", "data": []}')
    _assert_clear_500(client.get("/api/v1/customers"), "customers")


def test_fixture_data_not_list_returns_500(tmp_path) -> None:
    client = _write_fixture(tmp_path, "transactions", '{"success": true, "message": "ok", "data": {}}')
    _assert_clear_500(client.get("/api/v1/transactions"), "transactions")
