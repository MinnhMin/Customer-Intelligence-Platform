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
