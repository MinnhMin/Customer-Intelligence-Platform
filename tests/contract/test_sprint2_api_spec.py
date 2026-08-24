from pathlib import Path

import pytest

# Published Insight API specification.
pytestmark = pytest.mark.integration_api


ROOT = Path(__file__).parents[2]
SPEC = ROOT / "docs" / "sprint2" / "minh" / "customer_insight_api_spec.md"


def test_customer_insight_api_spec_records_approved_decisions():
    text = SPEC.read_text(encoding="utf-8")

    assert "APPROVED DRAFT" in text
    assert "SCORE_NOT_READY" in text
    assert "409 Conflict" in text
    assert 'Enum cố định: `[]` hoặc `["VIP"]`' in text
    assert "Segment/score chỉ đọc Customer Score Dataset" in text
    assert "không mask trong approved draft" in text
    assert "sprint2-insight-api-v1" in text


def test_customer_insight_api_spec_covers_four_endpoints_and_snapshot_metadata():
    text = SPEC.read_text(encoding="utf-8")

    for endpoint in (
        "GET /customer/{id}/profile",
        "GET /customer/{id}/segment",
        "GET /customer/{id}/score",
        "GET /segments",
    ):
        assert endpoint in text

    assert "run_id" in text
    assert "as_of_date" in text
    assert "data_version" in text

    segment_section = text[text.index("## 4. `GET /customer/{id}/segment`"):text.index("## 5. `GET /customer/{id}/score`")]
    assert "| `customer_score` | integer `0..100` | Không |" in segment_section
    assert "cùng row Customer Score Dataset mà `/score` đọc" in segment_section
