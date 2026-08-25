import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from customer_intelligence.api.app import create_app


TEST_API_KEY = "test-api-key"
DATA_PATHS = (
    "/customers",
    "/segments",
    "/customer/1/profile",
    "/customer/1/segment",
    "/customer/1/score",
    "/v1/customer/1/summary",
    "/v1/customer/1/insight",
    "/v1/customer/1/recommendation",
)
SPRINT2_OPENAPI_PATHS = (
    "/customers",
    "/segments",
    "/customer/{id}/profile",
    "/customer/{id}/segment",
    "/customer/{id}/score",
)
LANDING_RESPONSES = {
    "/": {
        "service": "customer-intelligence-api",
        "status": "ok",
        "docs": "/api/docs",
        "openapi": "/openapi.json",
        "health": "/api/health",
    },
    "/v1": {
        "service": "customer-intelligence-api-v1",
        "status": "ok",
        "docs": "/v1/docs",
        "openapi": "/v1/openapi.json",
        "health": "/api/health",
    },
}


def test_data_routes_reject_missing_key(ready_settings):
    ready_settings.customer_intelligence_api_key = SecretStr(TEST_API_KEY)
    client = TestClient(create_app(ready_settings), raise_server_exceptions=False)

    for path in DATA_PATHS:
        response = client.get(path)

        assert response.status_code == 401
        body = response.json()
        assert body["error"]["code"] == "API_KEY_INVALID"
        assert TEST_API_KEY not in response.text
        if path.startswith("/v1/"):
            assert set(body) == {"data", "meta", "error"}
            assert set(body["meta"]) == {
                "as_of_date",
                "data_version",
                "rule_version",
                "request_id",
            }
            assert body["error"]["request_id"] == body["meta"]["request_id"]
        else:
            assert "generated_at" in body["meta"]


def test_data_routes_accept_the_configured_key(ready_settings):
    ready_settings.customer_intelligence_api_key = SecretStr(TEST_API_KEY)
    client = TestClient(
        create_app(ready_settings),
        headers={"X-API-Key": TEST_API_KEY},
        raise_server_exceptions=False,
    )

    for path in DATA_PATHS:
        assert client.get(path).status_code in {200, 404, 409}


@pytest.mark.parametrize(
    "path",
    ("/health", "/docs", "/openapi.json", "/docs/oauth2-redirect", "/v1/docs", "/v1/openapi.json"),
)
def test_public_paths_do_not_require_key(ready_settings, path):
    ready_settings.customer_intelligence_api_key = SecretStr(TEST_API_KEY)
    client = TestClient(create_app(ready_settings), raise_server_exceptions=False)

    assert client.get(path).status_code == 200


@pytest.mark.parametrize("path, expected", LANDING_RESPONSES.items())
def test_public_landing_paths_return_exact_json_without_key(ready_settings, path, expected):
    ready_settings.customer_intelligence_api_key = SecretStr(TEST_API_KEY)
    client = TestClient(create_app(ready_settings), raise_server_exceptions=False)

    response = client.get(path)

    assert response.status_code == 200
    assert response.json() == expected


def test_missing_server_key_fails_closed_with_503(ready_settings):
    ready_settings.customer_intelligence_api_key = None
    response = TestClient(create_app(ready_settings), raise_server_exceptions=False).get("/customers")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "API_AUTH_NOT_CONFIGURED"
    assert TEST_API_KEY not in response.text


def test_sprint2_openapi_declares_api_key_per_data_route(ready_settings):
    schema = TestClient(create_app(ready_settings)).get("/openapi.json").json()

    assert schema["components"]["securitySchemes"]["XApiKey"] == {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
    }
    for path in SPRINT2_OPENAPI_PATHS:
        assert schema["paths"][path]["get"]["security"] == [{"XApiKey": []}]
    assert "security" not in schema["paths"]["/health"]["get"]
    assert not any(path.startswith("/v1/") for path in schema["paths"])


def test_sprint2_openapi_uses_configured_public_api_prefix(ready_settings):
    settings = ready_settings.model_copy(update={"api_public_prefix": "/api"})
    schema = TestClient(create_app(settings)).get("/openapi.json").json()

    assert schema["servers"] == [{"url": "/api"}]


def test_sprint2_openapi_keeps_direct_uvicorn_origin_when_prefix_is_blank(ready_settings):
    schema = TestClient(create_app(ready_settings)).get("/openapi.json").json()

    assert "servers" not in schema
