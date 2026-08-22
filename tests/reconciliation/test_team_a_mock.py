from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from customer_intelligence.reconciliation.team_a_mock import app

# Offline Team A mock server used by the fixture runner.
pytestmark = pytest.mark.integration_api


ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize(
    ("path", "count"),
    [
        ("/api/v1/customers", 100),
        ("/api/v1/hotels", 15),
        ("/api/v1/bookings", 100),
        ("/api/v1/transactions", 100),
    ],
)
def test_team_a_mock_serves_team_a_success_envelope(path: str, count: int):
    response = TestClient(app).get(path)

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert len(response.json()["data"]) == count


def test_reconciliation_documentation_includes_http_team_a_mock():
    text = (
        ROOT / "docs" / "sprint2" / "minh" / "reconciliation_implementation.md"
    ).read_text(encoding="utf-8")

    assert "team_a_mock:app" in text
    assert "--team-a-base-url http://127.0.0.1:8001/api/v1" in text
