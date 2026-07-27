import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def create_run_id() -> str:
    return f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}"


def write_snapshot(root: Path, run_id: str, name: str, payload: dict) -> Path:
    path = root / run_id / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def checksum_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
