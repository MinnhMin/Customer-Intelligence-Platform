"""FastAPI application for the Customer Insight API (S2-ANL-02).

Unversioned Sprint 2 paths per the contract; versioned /v1 consolidation is Sprint 3
and lives in team-c-api-contract, which this service does not touch.
"""

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

from customer_intelligence.api import responses
from customer_intelligence.api.auth import (
    API_KEY_HEADER,
    authentication_error_code,
    is_public_path,
)
from customer_intelligence.api.errors import ERROR_STATUS, ApiError
from customer_intelligence.api.repository import SnapshotRepository
from customer_intelligence.api.service import InsightService
from customer_intelligence.api.v1 import responses as v1_responses
from customer_intelligence.api.v1.errors import ERROR_STATUS_V1
from customer_intelligence.api.v1.repository import V1SnapshotRepository
from customer_intelligence.api.v1.routes import V1_PREFIX, create_v1_router
from customer_intelligence.api.v1.service import IntelligenceServiceV1
from customer_intelligence.config import Settings
from customer_intelligence.storage.published import (
    REMOTE_NOT_PUBLISHED,
    REMOTE_UNAVAILABLE,
    resolve_published_settings,
)

_API_DESCRIPTION = (
    "Sprint 2 Customer Insight API. Read-only endpoints over the Sprint 1 Customer "
    "Profile / Feature Dataset (SOURCE_RUN_ID) and the published Customer Score "
    "Dataset (SCORE_DATASET_RUN_ID). Contract: "
    "docs/sprint2/minh/customer_insight_api_spec.md."
)
_SPRINT2_DATA_PATHS = (
    "/customers",
    "/segments",
    "/customer/{id}/profile",
    "/customer/{id}/segment",
    "/customer/{id}/score",
)


def _parse_customer_id(raw: str) -> int:
    """Path {id} must be a positive integer; anything else is 400."""
    if isinstance(raw, str) and raw.isascii() and raw.isdigit():
        value = int(raw)
        if value >= 1:
            return value
    raise ApiError("INVALID_CUSTOMER_ID", "Customer id must be a positive integer.", customer_id=None)


def _v1_unexpected_response(request: Request) -> JSONResponse:
    """Render an unexpected v1 failure in the v1 envelope."""
    request_id = getattr(request.state, "v1_request_id", None) or v1_responses.new_request_id()
    try:
        best_effort = request.app.state.v1_repository.meta_best_effort()
    except Exception:  # noqa: BLE001 - the error path must never raise
        best_effort = {"as_of_date": None, "data_version": None, "rule_version": None}
    meta = v1_responses.meta(
        request_id,
        as_of_date=best_effort["as_of_date"],
        data_version=best_effort["data_version"],
        rule_version=best_effort["rule_version"],
    )
    return JSONResponse(
        status_code=500,
        content=v1_responses.error(meta, "INTERNAL_ERROR", "An internal error occurred.", None),
    )


def _error_meta(request: Request) -> dict:
    """Best-effort meta for error envelopes, shaped by endpoint. Never raises."""
    repository: SnapshotRepository = request.app.state.repository
    if request.url.path.rstrip("/") == "/segments":
        return responses.segments_error_meta(repository.segments_meta_best_effort())
    return responses.customer_error_meta(repository.customer_meta_best_effort())


def _authentication_error_response(request: Request, code: str) -> JSONResponse:
    messages = {
        "API_KEY_INVALID": "API key is invalid.",
        "API_AUTH_NOT_CONFIGURED": "API authentication is not configured.",
    }
    if request.url.path.startswith(f"{V1_PREFIX}/"):
        request_id = v1_responses.new_request_id()
        try:
            best_effort = request.app.state.v1_repository.meta_best_effort()
        except Exception:  # noqa: BLE001 - the error path must never raise
            best_effort = {"as_of_date": None, "data_version": None, "rule_version": None}
        meta = v1_responses.meta(
            request_id,
            as_of_date=best_effort["as_of_date"],
            data_version=best_effort["data_version"],
            rule_version=best_effort["rule_version"],
        )
        return JSONResponse(
            status_code=ERROR_STATUS_V1[code],
            content=v1_responses.error(meta, code, messages[code], None),
        )

    return JSONResponse(
        status_code=ERROR_STATUS[code],
        content=responses.error(_error_meta(request), code, messages[code], None),
    )


def _configure_services(app: FastAPI, settings: Settings, *, remote_state: str = "ready") -> None:
    repository = SnapshotRepository(
        output_dir=settings.output_dir,
        report_dir=settings.report_dir,
        source_run_id=settings.source_run_id,
        score_dataset_run_id=settings.score_dataset_run_id,
    )
    service = InsightService(
        repository, remote_artifacts_not_published=(remote_state == REMOTE_NOT_PUBLISHED)
    )
    # S3-ANL-02 keeps its own repository/service: the v1 contract needs a
    # not-ready/corrupt split and a three-snapshot lineage gate that the Sprint 2
    # boundary does not provide, and must not inherit its error enum.
    v1_repository = V1SnapshotRepository(
        output_dir=settings.output_dir,
        report_dir=settings.report_dir,
        source_run_id=settings.source_run_id,
        score_dataset_run_id=settings.score_dataset_run_id,
        recommendation_dataset_run_id=settings.recommendation_dataset_run_id,
    )
    v1_service = IntelligenceServiceV1(
        v1_repository, remote_unavailable=(remote_state == REMOTE_UNAVAILABLE)
    )

    app.state.repository = repository
    app.state.service = service
    app.state.v1_repository = v1_repository
    app.state.v1_service = v1_service
    app.state.canonical_contract_path = settings.canonical_contract_path


def create_app(settings: Settings | None = None) -> FastAPI:
    base_settings = settings or Settings()
    app = FastAPI(
        title="Customer Insight API",
        version="sprint2-insight-api-v1",
        description=_API_DESCRIPTION,
    )
    app.state.base_settings = base_settings
    # Never raises: an unpublished or unusable store leaves the run IDs empty, which the
    # repositories turn into a not-ready answer on the data routes while /health keeps
    # responding.
    app.state.serving_settings, app.state.remote_state = resolve_published_settings(base_settings)
    _configure_services(app, app.state.serving_settings, remote_state=app.state.remote_state)

    @app.middleware("http")
    async def _authenticate_and_refresh_published_artifacts(request: Request, call_next):
        if not is_public_path(request.url.path):
            code = authentication_error_code(
                request.app.state.base_settings.customer_intelligence_api_key,
                request.headers.get(API_KEY_HEADER),
            )
            if code is not None:
                return _authentication_error_response(request, code)

        # Health must remain a pure liveness probe when object storage is unavailable.
        if request.url.path != "/health" and request.app.state.base_settings.artifact_bucket:
            # Same contract on every request as at startup.
            refreshed, remote_state = resolve_published_settings(
                request.app.state.base_settings
            )
            current = request.app.state.serving_settings
            if (
                refreshed.source_run_id,
                refreshed.score_dataset_run_id,
                refreshed.recommendation_dataset_run_id,
            ) != (
                current.source_run_id,
                current.score_dataset_run_id,
                current.recommendation_dataset_run_id,
            ) or remote_state != request.app.state.remote_state:
                request.app.state.serving_settings = refreshed
                request.app.state.remote_state = remote_state
                _configure_services(request.app, refreshed, remote_state=remote_state)
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def _handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        meta = _error_meta(request)
        return JSONResponse(
            status_code=exc.status_code,
            content=responses.error(meta, exc.code, exc.message, exc.customer_id),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Backstop only. v1 routes convert their own failures inside the handler
        # so they never reach here; if one ever does, it must still leave in the
        # v1 envelope rather than the Sprint 2 one.
        if request.url.path.startswith(f"{V1_PREFIX}/"):
            return _v1_unexpected_response(request)
        meta = _error_meta(request)
        return JSONResponse(
            status_code=500,
            content=responses.error(meta, "INTERNAL_ERROR", "An internal error occurred.", None),
        )

    @app.get("/", tags=["ops"], summary="Customer Intelligence API landing")
    async def landing() -> dict:
        return {
            "service": "customer-intelligence-api",
            "status": "ok",
            "docs": "/api/docs",
            "openapi": "/openapi.json",
            "health": "/api/health",
        }

    @app.get("/health", tags=["ops"], summary="Liveness probe")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/customers", tags=["insight"], summary="List canonical customer IDs")
    async def get_customers(request: Request) -> JSONResponse:
        data, source = request.app.state.service.list_customer_ids()
        return JSONResponse(status_code=200, content=responses.success(data, responses.profile_meta(source)))

    @app.get("/segments", tags=["insight"], summary="List the six official segments")
    async def get_segments(request: Request) -> JSONResponse:
        data, source = request.app.state.service.list_segments()
        return JSONResponse(status_code=200, content=responses.success(data, responses.segments_meta(source)))

    @app.get("/customer/{id}/profile", tags=["insight"], summary="Customer profile + features")
    async def get_profile(request: Request, id: str) -> JSONResponse:
        customer_id = _parse_customer_id(id)
        data, source = request.app.state.service.get_profile(customer_id)
        return JSONResponse(status_code=200, content=responses.success(data, responses.profile_meta(source)))

    @app.get("/customer/{id}/segment", tags=["insight"], summary="Customer segment")
    async def get_segment(request: Request, id: str) -> JSONResponse:
        customer_id = _parse_customer_id(id)
        data, score = request.app.state.service.get_segment(customer_id)
        return JSONResponse(status_code=200, content=responses.success(data, responses.score_meta(score)))

    @app.get("/customer/{id}/score", tags=["insight"], summary="Customer RFM score")
    async def get_score(request: Request, id: str) -> JSONResponse:
        customer_id = _parse_customer_id(id)
        data, score = request.app.state.service.get_score(customer_id)
        return JSONResponse(status_code=200, content=responses.success(data, responses.score_meta(score)))

    app.include_router(create_v1_router())

    def custom_openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        schema.setdefault("components", {}).setdefault("securitySchemes", {})["XApiKey"] = {
            "type": "apiKey",
            "in": "header",
            "name": API_KEY_HEADER,
        }
        for path in _SPRINT2_DATA_PATHS:
            schema["paths"][path]["get"]["security"] = [{"XApiKey": []}]
        public_api_prefix = base_settings.api_public_prefix.strip().rstrip("/")
        if public_api_prefix:
            schema["servers"] = [{"url": public_api_prefix}]
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi
    return app


# Module-level ASGI app for `uvicorn customer_intelligence.api.app:app`.
app = create_app()
