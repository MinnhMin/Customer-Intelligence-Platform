"""Error contract for Customer Intelligence API v1.

The v1 enum is closed: openapi.yaml declares exactly these four codes, and Team C
branches on `code` rather than on `message`. `SCORE_NOT_READY` from the Sprint 2
API is deliberately absent -- a v1 route that cannot read its Score Dataset
reports `DATA_NOT_READY`, because "which upstream artifact was missing" is an
internal detail the versioned contract does not expose.
"""

# code -> HTTP status, exactly as published in team-c-api-contract/openapi.yaml.
ERROR_STATUS_V1 = {
    "API_KEY_INVALID": 401,
    "API_AUTH_NOT_CONFIGURED": 503,
    "INVALID_CUSTOMER_ID": 400,
    "CUSTOMER_NOT_FOUND": 404,
    "DATA_NOT_READY": 409,
    "INTERNAL_ERROR": 500,
}


class ApiErrorV1(Exception):
    """A v1 error rendered into the v1 envelope."""

    def __init__(self, code: str, message: str, *, customer_id: int | None = None):
        if code not in ERROR_STATUS_V1:
            raise KeyError(f"Unknown v1 error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.customer_id = customer_id

    @property
    def status_code(self) -> int:
        return ERROR_STATUS_V1[self.code]
