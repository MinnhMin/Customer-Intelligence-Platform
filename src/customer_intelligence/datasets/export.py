import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path


def _json_default(value):
    # Decimal -> string preserves exact precision (matches how Team A
    # represents amount fields); date/datetime -> ISO 8601.
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def write_json_records(path: Path, records: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
    return path
