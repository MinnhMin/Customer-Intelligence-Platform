from pathlib import Path

import yaml

import pytest

# Segmentation thresholds and rule ids.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
RULES = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_rule_definition.md"
FRAMEWORK = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_framework.md"
CONFIG = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_rules_draft.yaml"


def test_segmentation_rule_definition_covers_all_six_rule_ids():
    text = RULES.read_text(encoding="utf-8")

    for rule_id in (
        "SEG_CHURN_RISK",
        "SEG_VIP",
        "SEG_HIGH_VALUE",
        "SEG_NEW_CUSTOMER",
        "SEG_INACTIVE",
        "SEG_POTENTIAL_FALLBACK",
    ):
        assert rule_id in text

    assert "181–365" in text
    assert "> 365" in text
    assert "booking_count = 0" in text
    assert "không đồng nghĩa Customer chưa từng đặt phòng" in " ".join(text.split())
    assert "avg_spending IS NULL" in text
    assert "APPROVED DRAFT" in text


def test_rule_definition_matches_doc02_runtime_and_scenario_evidence():
    text = RULES.read_text(encoding="utf-8")

    for expected in (
        "`S2-DOC-02`",
        "UTC+07:00",
        "### 1.2. Field sources",
        "RFM sum {rfm_sum} (>=10)",
        "RFM sum {rfm_sum} ([7..9])",
        "Profile được tạo {profile_age_days} ngày ([0..30])",
        "segmentation_scenario_validation.md",
    ):
        assert expected in text


def test_draft_config_externalizes_thresholds_and_vip_secondary_flag():
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    expected_rule_ids = {
        "SEG_CHURN_RISK",
        "SEG_VIP",
        "SEG_HIGH_VALUE",
        "SEG_NEW_CUSTOMER",
        "SEG_INACTIVE",
        "SEG_POTENTIAL_FALLBACK",
    }

    assert config["status"] == "approved_draft"
    assert config["precedence"] == [
        "SEG_CHURN_RISK",
        "SEG_VIP",
        "SEG_HIGH_VALUE",
        "SEG_NEW_CUSTOMER",
        "SEG_INACTIVE",
        "SEG_POTENTIAL_FALLBACK",
    ]
    assert set(config["rules"]) == expected_rule_ids
    assert all(config["rules"][rule_id]["status"] in {"approved_draft", "fallback"} for rule_id in expected_rule_ids)
    assert config["rules"]["SEG_CHURN_RISK"]["recency_days"] == {"min": 181, "max": 365}
    assert config["rules"]["SEG_INACTIVE"]["recency_days"] == {"min_exclusive": 365}
    assert config["rules"]["SEG_VIP"]["conditions"]["recency_days_max"] == 180
    assert config["rules"]["SEG_NEW_CUSTOMER"]["conditions"] == {
        "profile_age_days": {"min": 0, "max": 30},
        "booking_count": 0,
        "no_valid_paid_transaction": True,
    }
    assert config["secondary_flags"]["VIP"]["source_rule_id"] == "SEG_VIP"
    assert config["secondary_flags"]["VIP"]["conditions"] == {
        "rfm_sum_min": 10,
        "m_score_min": 3,
        "frequency_cnt_min": 5,
    }
    assert "recency_days_max" not in config["secondary_flags"]["VIP"]["conditions"]
    assert config["secondary_flags"]["VIP"]["emit_when_primary_segment_is_not"] == "VIP"

    framework = FRAMEWORK.read_text(encoding="utf-8")
    assert '"secondary_flags": []' in framework
    assert 'secondary_flags = ["VIP"]' in framework
