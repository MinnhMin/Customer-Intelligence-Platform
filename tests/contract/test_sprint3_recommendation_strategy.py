from pathlib import Path
import re

import yaml

import pytest

# Recommendation strategy and offer mapping.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
STRATEGY = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_strategy_v1.md"

EXPECTED_RULES = {
    "REC-CHURN-001": (600, "Churn Risk", "WIN_BACK_OFFER"),
    "REC-VIP-001": (500, "VIP", "LUXURY_PACKAGE"),
    "REC-HIGH-VALUE-001": (400, "High Value", "PREMIUM_UPGRADE"),
    "REC-INACTIVE-001": (200, "Inactive", "REACTIVATION_OFFER"),
    "REC-POTENTIAL-001": (100, "Potential", "DISCOVERY_OFFER"),
}


def test_strategy_covers_all_supported_segments_and_offer_rules():
    text = STRATEGY.read_text(encoding="utf-8")

    for rule_id, (priority, persona, offer_code) in EXPECTED_RULES.items():
        row = f'| {priority} | `{rule_id}` | `{persona}` | `segment = "{persona}"` | `{offer_code}` |'
        assert row in text

    assert "priority DESC" in text
    assert "rule_id ASC" in text
    assert "rank = 1" in text


def test_strategy_defines_fallback_and_excluded_personas():
    text = STRATEGY.read_text(encoding="utf-8")

    for value in (
        "SYSTEM_FALLBACK",
        "NO_ELIGIBLE_RULE_MATCHED",
        "GENERAL_OFFER",
        "New Customer",
        "Family",
        "Business Traveler",
        "Golf Lover",
        "NOT_EVALUATED_MISSING_FEATURE",
    ):
        assert value in text


def test_strategy_persona_sets_are_canonical_and_disjoint():
    text = STRATEGY.read_text(encoding="utf-8")
    match = re.search(r"```yaml\nsupported_personas:.*?excluded_personas:.*?```", text, re.DOTALL)
    assert match is not None

    contract = yaml.safe_load(match.group(0).removesuffix("```").removeprefix("```yaml\n"))
    supported = set(contract["supported_personas"])
    excluded = set(contract["excluded_personas"])

    assert supported == {persona for _, persona, _ in EXPECTED_RULES.values()}
    assert excluded == {"New Customer", "Family", "Business Traveler", "Golf Lover"}
    assert supported.isdisjoint(excluded)
    assert "Family Traveler" not in text


def test_new_customer_rule_is_conditional_until_team_a_lifecycle_gate_closes():
    text = STRATEGY.read_text(encoding="utf-8")

    assert "`New Customer` nằm trong `excluded_personas`" in text
    assert "`REC-NEW-001` không thuộc ma trận production" in text
    assert "| 300 | `REC-NEW-001` |" not in text
    assert "`WELCOME_PROMOTION`" in text
    assert "| Trạng thái | Conditional draft, chưa activate production |" in text
    assert "Team A xác nhận" in text
    assert "created_at" in text
    assert "UTC+07:00" in text


def test_strategy_preserves_sprint2_snapshot_and_rfm_only_contract():
    text = STRATEGY.read_text(encoding="utf-8")

    for value in (
        "as_of_date",
        "data_version",
        "source_run_id",
        "customer_score",
        "formula_version",
        "RFM_ONLY",
        "engagement_score",
    ):
        assert value in text
