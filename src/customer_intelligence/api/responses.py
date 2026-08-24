"""Uniform response envelope for the Customer Insight API.

Every response is {"data": ..., "meta": {...}, "error": ...}. `meta` is always an
object and always carries `generated_at`. On a 200 the snapshot-dependent metadata
is always valid; on an error it is best-effort and may be null when a snapshot
cannot be resolved.
"""

from datetime import datetime, timezone

from customer_intelligence.api.repository import ScoreSnapshot, SourceSnapshot
from customer_intelligence.api.segments_catalog import SEGMENT_CATALOG_VERSION


def generated_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def profile_meta(source: SourceSnapshot) -> dict:
    return {
        "as_of_date": source.as_of_date,
        "data_version": source.data_version,
        "run_id": source.source_run_id,
        "generated_at": generated_at(),
    }


def score_meta(score: ScoreSnapshot) -> dict:
    return {
        "as_of_date": score.as_of_date,
        "data_version": score.data_version,
        "run_id": score.final_run_id,
        "generated_at": generated_at(),
    }


def segments_meta(source: SourceSnapshot) -> dict:
    return {
        "as_of_date": source.as_of_date,
        "data_version": source.data_version,
        "segment_catalog_version": SEGMENT_CATALOG_VERSION,
        "generated_at": generated_at(),
    }


def customer_error_meta(best_effort: dict) -> dict:
    return {
        "as_of_date": best_effort.get("as_of_date"),
        "data_version": best_effort.get("data_version"),
        "run_id": best_effort.get("run_id"),
        "generated_at": generated_at(),
    }


def segments_error_meta(best_effort: dict) -> dict:
    return {
        "as_of_date": best_effort.get("as_of_date"),
        "data_version": best_effort.get("data_version"),
        "segment_catalog_version": best_effort.get("segment_catalog_version"),
        "generated_at": generated_at(),
    }


def success(data, meta: dict) -> dict:
    return {"data": data, "meta": meta, "error": None}


def error(meta: dict, code: str, message: str, customer_id: int | None) -> dict:
    return {
        "data": None,
        "meta": meta,
        "error": {"code": code, "message": message, "customer_id": customer_id},
    }
