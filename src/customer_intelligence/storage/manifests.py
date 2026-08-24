import json
from pathlib import Path


def write_manifest(
    path: Path,
    *,
    run_id: str,
    as_of_date,
    started_at: str,
    counts: dict,
    endpoints: list[str],
    base_url: str,
    api_prefix: str,
    fetched_at: dict[str, str],
    checksums: dict[str, str],
    ingestion_counts: dict,
    request_telemetry: dict,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "run_id": run_id,
        "as_of_date": as_of_date.isoformat(),
        "started_at": started_at,
        "base_url": base_url,
        # Route prefix this run actually called, straight from the client. base_url is the
        # origin and `endpoints` are logical paths, so neither one shows whether the run hit
        # /customers or /api/v1/customers; this field is what closes that gap. The value can
        # only be one of TeamAClient.ALLOWED_API_PREFIXES: the client refuses to be built
        # with anything else, so a key pasted into TEAM_A_API_PREFIX stops there rather than
        # being sent to Team A and written here.
        "api_prefix": api_prefix,
        "endpoints": endpoints,
        "fetched_at": fetched_at,
        "counts": counts,
        # Per-endpoint ingestion counts: received / parsed / failed. Numbers only --
        # never a raw row, an email, a phone number or a parse error detail.
        "ingestion_counts": ingestion_counts,
        # Operational provenance for the HTTP calls this run made: timings,
        # status, correlation id, page numbers, row counts. An allowlist -- no
        # headers, no query string, no payload, no error text. This is not the
        # durable evidence store, which is still an open decision.
        "source_request_telemetry": request_telemetry,
        "snapshot_checksums": checksums,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
