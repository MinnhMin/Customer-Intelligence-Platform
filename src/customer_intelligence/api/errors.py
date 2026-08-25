"""Error contract for the Customer Insight API.

Every failing response uses the same envelope (see api/responses.py); the codes
below map one-to-one onto the HTTP status codes required by S2-ANL-02.
"""

# code -> HTTP status. INVALID_CUSTOMER_ID/CUSTOMER_NOT_FOUND/INTERNAL_ERROR come
# straight from the API spec; SCORE_NOT_READY (409) is required by S2-ANL-02 for a
# valid customer when the Customer Score Dataset run is unconfigured or missing.
ERROR_STATUS = {
    "API_KEY_INVALID": 401,
    "API_AUTH_NOT_CONFIGURED": 503,
    "INVALID_CUSTOMER_ID": 400,
    "CUSTOMER_NOT_FOUND": 404,
    "SCORE_NOT_READY": 409,
    "INTERNAL_ERROR": 500,
}


class ApiError(Exception):
    """A client- or server-facing error rendered into the response envelope."""

    def __init__(self, code: str, message: str, *, customer_id: int | None = None):
        if code not in ERROR_STATUS:
            raise KeyError(f"Unknown error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.customer_id = customer_id

    @property
    def status_code(self) -> int:
        return ERROR_STATUS[self.code]
