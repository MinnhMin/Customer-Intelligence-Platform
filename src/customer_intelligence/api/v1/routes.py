"""Routing for Customer Intelligence API v1.

The three canonical paths from team-c-api-contract/openapi.yaml. Every handler
funnels through `_respond`, which owns the two invariants the contract needs and
Sprint 2's machinery cannot supply: one request_id shared by `meta` and `error`,
and a closed error enum -- any unexpected exception becomes v1's
`500 INTERNAL_ERROR` rather than falling through to the Sprint 2 envelope.
"""

from collections.abc import Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from customer_intelligence.api.v1 import responses
from customer_intelligence.api.v1.errors import ApiErrorV1
from customer_intelligence.api.v1.repository import V1SnapshotRepository
from customer_intelligence.api.v1.service import IntelligenceServiceV1

V1_PREFIX = "/v1"


def _parse_customer_id(raw: str) -> int:
    """Path {id} must match ^[1-9][0-9]*$; anything else is 400."""
    if isinstance(raw, str) and raw.isascii() and raw.isdigit() and not raw.startswith("0"):
        return int(raw)
    raise ApiErrorV1("INVALID_CUSTOMER_ID", "Customer id must be a positive integer.")


def _error_response(request: Request, exc: ApiErrorV1) -> JSONResponse:
    repository: V1SnapshotRepository = request.app.state.v1_repository
    best_effort = repository.meta_best_effort()
    meta = responses.meta(
        request.state.v1_request_id,
        as_of_date=best_effort["as_of_date"],
        data_version=best_effort["data_version"],
        rule_version=best_effort["rule_version"],
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=responses.error(meta, exc.code, exc.message, exc.customer_id),
    )


def _respond(request: Request, raw_id: str, project: Callable[[int], tuple[dict, object]]) -> JSONResponse:
    request.state.v1_request_id = responses.new_request_id()
    try:
        customer_id = _parse_customer_id(raw_id)
        data, snapshots = project(customer_id)
    except ApiErrorV1 as exc:
        return _error_response(request, exc)
    except Exception:  # noqa: BLE001 - the v1 enum is closed; nothing else may escape
        return _error_response(
            request, ApiErrorV1("INTERNAL_ERROR", "An internal error occurred.")
        )
    meta = responses.meta(
        request.state.v1_request_id,
        as_of_date=snapshots.recommendation.as_of_date,
        data_version=snapshots.recommendation.data_version,
        rule_version=snapshots.recommendation.rule_version,
    )
    return JSONResponse(status_code=200, content=responses.success(data, meta))


def create_v1_router() -> APIRouter:
    # Kept out of FastAPI's generated schema on purpose. The canonical contract is
    # team-c-api-contract/openapi.yaml; a schema inferred from these handlers would
    # advertise 200/422 with an empty body schema and become a second, wrong
    # OpenAPI document. Publishing Swagger that matches the canonical file is
    # S3-ANL-03's job.
    router = APIRouter(
        prefix=V1_PREFIX,
        tags=["customer-intelligence-v1"],
        include_in_schema=False,
    )

    @router.get("/customer/{id}/summary", summary="Customer summary for AI Concierge")
    async def get_summary(request: Request, id: str) -> JSONResponse:
        service: IntelligenceServiceV1 = request.app.state.v1_service
        return _respond(request, id, service.get_summary)

    @router.get("/customer/{id}/insight", summary="Customer profile, features, segment and score")
    async def get_insight(request: Request, id: str) -> JSONResponse:
        service: IntelligenceServiceV1 = request.app.state.v1_service
        return _respond(request, id, service.get_insight)

    @router.get("/customer/{id}/recommendation", summary="Ranked recommendation with evidence")
    async def get_recommendation(request: Request, id: str) -> JSONResponse:
        service: IntelligenceServiceV1 = request.app.state.v1_service
        return _respond(request, id, service.get_recommendation)

    return router
