from pathlib import Path

import pytest
import yaml

from customer_intelligence.recommendations import RuleProcessor, load_rules

# Reviewed rule examples against the active ruleset.
pytestmark = pytest.mark.core_dq

ROOT = Path(__file__).parents[2]
REVIEW = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rule_review.md"
RULES = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"


def test_review_record_covers_active_rules_and_required_edges():
    text = REVIEW.read_text(encoding="utf-8")
    ruleset = yaml.safe_load(RULES.read_text(encoding="utf-8"))

    for rule in ruleset["rules"]:
        assert rule["rule_id"] in text
        assert rule["recommendation"]["code"] in text

    for scenario in tuple(f"RR-{index:02d}" for index in range(1, 11)):
        assert f"## {scenario}" in text

    for value in (
        "SYSTEM_FALLBACK",
        "NO_ELIGIBLE_RULE_MATCHED",
        "NOT_EVALUATED_MISSING_FEATURE",
        "priority DESC",
        "rule_id ASC",
        "New Customer",
        "Kết quả: PASS",
        "test_pipeline_publishes_rule_review_personas_with_evidence",
    ):
        assert value in text


@pytest.mark.parametrize(
    ("facts", "rule_id", "code", "explanation_fragments"),
    [
        (
            {"segment": "Churn Risk", "days_since_last_booking": 200},
            "REC-CHURN-001",
            "WIN_BACK_OFFER",
            ("Churn Risk", "200"),
        ),
        (
            {
                "segment": "VIP",
                "customer_score": 83,
                "recency_score": 5,
                "frequency_score": 4,
                "monetary_score": 4,
            },
            "REC-VIP-001",
            "LUXURY_PACKAGE",
            ("customer_score = 83", "RFM evidence 5/4/4"),
        ),
        (
            {"segment": "High Value", "customer_score": 50},
            "REC-HIGH-VALUE-001",
            "PREMIUM_UPGRADE",
            ("customer_score = 50", "chưa đạt điều kiện VIP"),
        ),
        (
            {"segment": "Inactive", "days_since_last_booking": 366},
            "REC-INACTIVE-001",
            "REACTIVATION_OFFER",
            ("Inactive", "366"),
        ),
        (
            {"segment": "Potential"},
            "REC-POTENTIAL-001",
            "DISCOVERY_OFFER",
            ("Potential", "chưa khớp nhóm ưu tiên chuyên biệt"),
        ),
    ],
)
def test_review_examples_match_active_ruleset(
    facts, rule_id, code, explanation_fragments
):
    processor = RuleProcessor()
    processor.activate_ruleset(load_rules(RULES))

    result = processor.evaluate(facts)

    assert result["rule_id"] == rule_id
    assert result["code"] == code
    assert result["rank"] == 1
    assert result["evidence"]["outcome"] == "MATCHED"
    for fragment in explanation_fragments:
        assert fragment in result["explanation"]


def test_new_customer_remains_excluded_and_receives_fallback():
    processor = RuleProcessor()
    processor.activate_ruleset(load_rules(RULES))

    result = processor.evaluate({"segment": "New Customer"})

    assert result["rule_id"] == "SYSTEM_FALLBACK"
    assert result["code"] == "GENERAL_OFFER"
    assert result["rule_version"] == "1.0"
    assert result["rank"] == 1
    assert result["evidence"]["outcome"] == "NO_ELIGIBLE_RULE_MATCHED"
    assert result["explanation"] == (
        "Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer."
    )
