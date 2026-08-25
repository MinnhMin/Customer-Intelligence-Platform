from secrets import compare_digest

from pydantic import SecretStr


API_KEY_HEADER = "X-API-Key"
PUBLIC_PATHS = frozenset(
    {
        "/",
        "/health",
        "/docs",
        "/openapi.json",
        "/v1",
        "/v1/docs",
        "/v1/openapi.json",
        "/docs/oauth2-redirect",
    }
)


def is_public_path(path: str) -> bool:
    return (path.rstrip("/") or "/") in PUBLIC_PATHS


def authentication_error_code(
    configured_key: SecretStr | None, presented_key: str | None
) -> str | None:
    if configured_key is None or not configured_key.get_secret_value().strip():
        return "API_AUTH_NOT_CONFIGURED"
    if presented_key is None or not compare_digest(
        configured_key.get_secret_value(), presented_key
    ):
        return "API_KEY_INVALID"
    return None
