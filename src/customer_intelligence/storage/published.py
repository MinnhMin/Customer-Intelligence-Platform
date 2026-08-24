"""Resolve the current remote publication into local repository settings."""

from typing import Any

from customer_intelligence.config import Settings
from customer_intelligence.storage.artifact_store import S3ArtifactStore


def hydrate_published_settings(settings: Settings, *, store: Any | None = None) -> Settings:
    """Return Settings pointed at the current S3 publication when configured."""
    if not settings.artifact_bucket:
        return settings
    store = store or S3ArtifactStore(
        settings.artifact_bucket,
        settings.artifact_prefix,
        endpoint_url=settings.artifact_endpoint_url,
    )
    runs = store.sync_current(settings.artifact_cache_dir)
    return settings.model_copy(
        update={
            "output_dir": settings.artifact_cache_dir / "output",
            "report_dir": settings.artifact_cache_dir / "reports",
            "source_run_id": runs.source_run_id,
            "score_dataset_run_id": runs.score_dataset_run_id,
            "recommendation_dataset_run_id": runs.recommendation_dataset_run_id,
        }
    )
