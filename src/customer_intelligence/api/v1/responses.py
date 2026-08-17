"""Response envelope for Customer Intelligence API v1.

Every response is `{data, meta, error}` and `meta` carries exactly the four
fields the contract requires: `as_of_date`, `data_version`, `rule_version`,
`request_id`. The Sprint 2 envelope's `run_id`/`generated_at` are not part of v1
and must not appear here.
"""

from uuid import uuid4


def new_request_id() -> str:
    return str(uuid4())


def meta(
    request_id: str,
    *,
    as_of_date: str | None = None,
    data_version: str | None = None,
    rule_version: str | None = None,
) -> dict:
    """Build the v1 meta block.

    On an error the snapshot-dependent values are best-effort and may be null;
    `request_id` is always present so a failing call can still be traced.
    """
    return {
        "as_of_date": as_of_date,
        "data_version": data_version,
        "rule_version": rule_version,
        "request_id": request_id,
    }


def success(data: dict, meta_block: dict) -> dict:
    return {"data": data, "meta": meta_block, "error": None}


def error(
    meta_block: dict,
    code: str,
    message: str,
    customer_id: int | None,
) -> dict:
    """Render a v1 error.

    `error.request_id` is taken from the same meta block the response carries, so
    the two can never disagree. `customer_id` is included only when the request
    resolved to one.
    """
    payload = {
        "code": code,
        "message": message,
        "request_id": meta_block["request_id"],
    }
    if customer_id is not None:
        payload["customer_id"] = customer_id
    return {"data": None, "meta": meta_block, "error": payload}
