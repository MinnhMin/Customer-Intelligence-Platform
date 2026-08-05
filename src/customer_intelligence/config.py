from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    team_a_base_url: str = "http://localhost:8000/api/v1"
    team_a_timeout_seconds: float = 10.0
    raw_snapshot_dir: Path = Path("data/raw")
    output_dir: Path = Path("data/output")
    report_dir: Path = Path("data/reports")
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
