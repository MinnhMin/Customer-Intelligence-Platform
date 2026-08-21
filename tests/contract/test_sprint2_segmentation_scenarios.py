from pathlib import Path

import pytest

# Segmentation business scenarios.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
SCENARIOS = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_scenario_validation.md"


def test_segmentation_scenario_log_covers_all_business_cases():
    text = SCENARIOS.read_text(encoding="utf-8")

    for scenario_id in (
        "SC-01",
        "SC-02",
        "SC-03",
        "SC-04",
        "SC-05",
        "SC-06",
        "SC-07",
        "SC-08",
    ):
        assert f"## {scenario_id}" in text

    for expected in (
        "VIP",
        "High Value",
        "Churn Risk",
        "New Customer",
        "Inactive",
        "Potential",
        "SEG_CHURN_RISK",
        "SEG_VIP",
        "SEG_HIGH_VALUE",
        "SEG_NEW_CUSTOMER",
        "SEG_INACTIVE",
        "SEG_POTENTIAL_FALLBACK",
        "rule_version = s2-segmentation-draft-v1",
        "as_of_date = 2026-07-23",
        "data_version = sprint1",
    ):
        assert expected in text

    assert text.count("Kết quả: PASS") == 8
    assert 'secondary_flags=["VIP"]' in text
    assert "booking_count=0 không đồng nghĩa New Customer" in text
