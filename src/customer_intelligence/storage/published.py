"""Resolve the current remote publication into local repository settings."""

from typing import Any

from customer_intelligence.config import Settings
from customer_intelligence.storage.artifact_store import (
    ArtifactStoreError,
    PointerNotPublished,
    S3ArtifactStore,
)


# What the runtime knows about the remote store right now.
REMOTE_READY = "ready"
REMOTE_NOT_PUBLISHED = "not_published"
REMOTE_UNAVAILABLE = "unavailable"


def resolve_published_settings(
    settings: Settings, *, store: Any | None = None
) -> tuple[Settings, str]:
    """Hydrate from the remote store and say which state the runtime is in.

    Three states, because they mean different things to a caller and must not be collapsed:

    * ``ready`` -- a verified snapshot is local and serving;
    * ``not_published`` -- the bucket has no pointer yet. Normal before the first run, and
      the only state that should read as "come back later";
    * ``unavailable`` -- access was denied, a digest did not match, lineage disagreed, an
      object the pointer names is gone, or the provider failed. Something is wrong, and
      answering "not ready" would hide an IAM mistake, tampering or corruption behind a
      routine-looking status.

    Only a missing *pointer* is readiness. A pointer that resolves to an incomplete snapshot
    is a fault: the publish half-finished, a lifecycle rule removed too much, or the prefix
    is wrong -- none of which get better by waiting.

    The process stays up in all three: ``/health`` is a liveness probe and must not depend
    on object storage.
    """
    if store is None and not settings.artifact_bucket:
        return settings, REMOTE_READY
    try:
        return hydrate_published_settings(settings, store=store), REMOTE_READY
    except PointerNotPublished:
        return _without_runs(settings), REMOTE_NOT_PUBLISHED
    except ArtifactStoreError:
        return _without_runs(settings), REMOTE_UNAVAILABLE


def _without_runs(settings: Settings) -> Settings:
    """No snapshot selected: the repositories then report their own not-ready state."""
    return settings.model_copy(
        update={
            "source_run_id": "",
            "score_dataset_run_id": "",
            "recommendation_dataset_run_id": "",
        }
    )


def hydrate_published_settings_or_unready(
    settings: Settings, *, store: Any | None = None
) -> Settings:
    """Settings only, for callers that just need the process to stay up (the Dashboard)."""
    return resolve_published_settings(settings, store=store)[0]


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
