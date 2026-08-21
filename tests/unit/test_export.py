import json
from datetime import date
from decimal import Decimal

import pytest

from customer_intelligence.datasets.export import write_json_records

# Decimal and date precision in published artifacts.
pytestmark = pytest.mark.core_dq


def test_decimal_is_exported_as_string_to_preserve_precision(tmp_path):
    # feature_dataset_contract.md: total_revenue/avg_spending are JSON strings
    # (e.g. "320.00"), not JSON numbers, to preserve exact Decimal precision.
    path = write_json_records(tmp_path / "out.json", [{"total_revenue": Decimal("120.00")}])
    raw = path.read_text(encoding="utf-8")
    parsed = json.loads(raw)
    assert parsed[0]["total_revenue"] == "120.00"
    assert isinstance(parsed[0]["total_revenue"], str)
    assert '"120.00"' in raw


def test_date_is_exported_as_iso_string(tmp_path):
    path = write_json_records(tmp_path / "out.json", [{"as_of_date": date(2026, 7, 23)}])
    parsed = json.loads(path.read_text(encoding="utf-8"))
    assert parsed[0]["as_of_date"] == "2026-07-23"
