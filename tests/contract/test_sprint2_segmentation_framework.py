from pathlib import Path

import pytest

# Segment catalogue and precedence.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
FRAMEWORK = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_framework.md"


def test_segmentation_framework_defines_six_segments_and_precedence():
    text = FRAMEWORK.read_text(encoding="utf-8")
    normalized = " ".join(text.split())
    expected_order = [
        "1. Churn Risk",
        "2. VIP",
        "3. High Value",
        "4. New Customer",
        "5. Inactive",
        "6. Potential (fallback)",
    ]

    assert all(segment in text for segment in [
        "VIP",
        "High Value",
        "Potential",
        "New Customer",
        "Inactive",
        "Churn Risk",
    ])
    positions = [text.index(segment) for segment in expected_order]
    assert positions == sorted(positions)
    assert "booking_count = 0" in text
    assert "không đồng nghĩa Customer chưa từng đặt phòng" in normalized
