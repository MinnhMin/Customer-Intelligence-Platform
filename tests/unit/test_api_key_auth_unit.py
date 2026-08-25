from pydantic import SecretStr

from customer_intelligence.api.auth import (
    API_KEY_HEADER,
    authentication_error_code,
    is_public_path,
)


def test_public_paths_bypass_auth_but_data_paths_do_not():
    assert API_KEY_HEADER == "X-API-Key"
    assert is_public_path("/health")
    assert is_public_path("/")
    assert is_public_path("/v1")
    assert is_public_path("/v1/")
    assert is_public_path("/v1/openapi.json")
    assert is_public_path("/v1/docs/")
    assert not is_public_path("/customers")
    assert not is_public_path("/v1/customer/1/summary")


def test_missing_server_key_fails_closed():
    assert authentication_error_code(None, "client-key") == "API_AUTH_NOT_CONFIGURED"
    assert authentication_error_code(SecretStr(""), "client-key") == "API_AUTH_NOT_CONFIGURED"
    assert authentication_error_code(SecretStr("   "), "client-key") == "API_AUTH_NOT_CONFIGURED"


def test_missing_or_wrong_client_key_has_one_public_error_code():
    configured = SecretStr("server-key")
    assert authentication_error_code(configured, None) == "API_KEY_INVALID"
    assert authentication_error_code(configured, "wrong-key") == "API_KEY_INVALID"


def test_correct_client_key_is_accepted():
    assert authentication_error_code(SecretStr("server-key"), "server-key") is None
