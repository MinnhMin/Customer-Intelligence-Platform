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
    fetched_at: dict[str, str],
    checksums: dict[str, str],
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "run_id": run_id,
        "as_of_date": as_of_date.isoformat(),
        "started_at": started_at,
        "base_url": base_url,
        "endpoints": endpoints,
        "fetched_at": fetched_at,
        "counts": counts,
        "snapshot_checksums": checksums,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
