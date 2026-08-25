from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from customer_intelligence.pipelines.admission import SourceMode


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    # TEAM_A_BASE_URL is the scheme and host only: it must not carry an API
    # version or any other route path. TEAM_A_API_PREFIX carries the route prefix
    # instead, so moving Team A from the host root to a versioned path is a
    # configuration change rather than a client change. TeamAClient refuses a base URL
    # that is not a bare origin (no path, query, fragment or credentials), so the two
    # settings cannot both carry the version.
    team_a_base_url: str = "http://localhost:8000"
    # TEAM_A_API_PREFIX is prepended to every Team A endpoint path. The empty default
    # is the local one: the mocks and fixtures serve the four endpoints at the host
    # root. Team A's live deployment serves them under /api/v1, so a live run has to
    # configure that prefix or every request lands on a 404. Leading and trailing
    # slashes are normalised, so "/api/v1", "api/v1/" and "/api/v1/" behave identically.
    team_a_api_prefix: str = ""
    # TEAM_A_API_KEY is unset by default, which suits fixture and backtest runs: they
    # never call Team A. A live run needs a real key, because Team A has authentication
    # enabled and rejects an unauthenticated request; while this is empty the client
    # sends no X-API-Key header at all. It is a SecretStr so that a Settings repr, a log
    # line or model_dump() shows a placeholder instead of the key; the value is unwrapped
    # only where the request header is built.
    team_a_api_key: SecretStr | None = None
    team_a_timeout_seconds: float = 10.0
    # Inbound API key required by every data route. Keep it separate from the
    # outbound Team A credential; production must fail closed when unset.
    customer_intelligence_api_key: SecretStr | None = None
    # API_PUBLIC_PREFIX is the reverse-proxy path used by Swagger Try it out.
    # Direct Uvicorn serves at the origin, while EC2 sets this to /api because
    # Caddy strips that prefix before proxying to the API container.
    api_public_prefix: str = ""

    @field_validator("api_public_prefix")
    @classmethod
    def _validate_api_public_prefix(cls, value: str) -> str:
        value = value.strip()
        if (
            value
            and (
                not value.startswith("/")
                or "//" in value
                or "\\" in value
                or "://" in value
                or "?" in value
                or "#" in value
            )
        ):
            raise ValueError(
                "API_PUBLIC_PREFIX must be empty or a safe root-relative path."
            )
        return value

    # SPRINT1_SOURCE_MODE declares where a Sprint 1 run reads from, and only a
    # live run is refused a future as_of_date. "live" is the default because it
    # is the strict one: forgetting to set this can never loosen the check.
    # Fixture generation and backtests pass their mode in code, not here.
    sprint1_source_mode: SourceMode = SourceMode.live
    raw_snapshot_dir: Path = Path("data/raw")
    output_dir: Path = Path("data/output")
    report_dir: Path = Path("data/reports")
    # Optional S3-compatible publication store. When unset, applications keep reading
    # local artifacts exactly as they do in development and the Render demo.
    artifact_bucket: str | None = None
    artifact_prefix: str = "customer-intelligence"
    # ARTIFACT_ENDPOINT_URL selects an S3-compatible provider other than AWS. Empty means
    # "use AWS S3", which is what an env file carrying `ARTIFACT_ENDPOINT_URL=` says: a
    # variable listed but not filled in. It has to normalise to None rather than "", because
    # boto3 takes an empty string as an endpoint it must parse and refuses to build a client
    # at all -- which the runtime then reports as a store fault on every data route.
    artifact_endpoint_url: str | None = None
    artifact_cache_dir: Path = Path("data/artifact-cache")

    @field_validator("artifact_endpoint_url", "artifact_bucket", mode="before")
    @classmethod
    def _blank_means_unset(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    database_url: str = "postgresql://customer_intelligence:customer_intelligence@localhost:5432/customer_intelligence"

    # S2-ANL-02 Customer Insight API.
    # SOURCE_RUN_ID selects the Sprint 1 snapshot (Customer Profile + Feature
    # Dataset) that /profile, /segment and /segments resolve customers and
    # snapshot metadata from; it is independent of the Score Dataset so /profile
    # works before any score run exists.
    source_run_id: str | None = None
    # SCORE_DATASET_RUN_ID selects the published Customer Score Dataset
    # (S2-DATA-03) that /segment and /score read rows from. When unset or its
    # artifact is missing, a valid non-quarantined customer answers
    # 409 SCORE_NOT_READY.
    score_dataset_run_id: str | None = None
    # S3-ANL-02 Customer Intelligence API v1.
    # RECOMMENDATION_DATASET_RUN_ID selects the published Recommendation Dataset
    # (S3-DATA-02) that the three /v1 routes read. It must descend from the same
    # SOURCE_RUN_ID and SCORE_DATASET_RUN_ID configured above; the v1 repository
    # refuses to serve a response joined across different snapshots. While unset
    # or its artifact is missing, /v1 answers 409 DATA_NOT_READY.
    recommendation_dataset_run_id: str | None = None
    # S3-ANL-03 Swagger v1.
    # CANONICAL_CONTRACT_PATH points at the canonical OpenAPI document that
    # /v1/openapi.json serves. It exists because the canonical file lives outside
    # `src/` and therefore is not package data: a packaged image must mount or
    # copy it to a fixed location and name it here. When unset the loader falls
    # back to searching the repository tree, which covers local work and the
    # editable install the Render build uses. A configured path that does not
    # exist is an error, never a silent fall back to the search.
    canonical_contract_path: Path | None = None
