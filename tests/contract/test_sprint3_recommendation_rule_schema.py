import json
from pathlib import Path
from string import Formatter

import yaml

import pytest

# Ruleset schema, persona partition and fallback.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
RULES_YAML = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"
RULES_JSON = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.json"
SCHEMA = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rule_schema.md"

SUPPORTED_PERSONAS = {"VIP", "High Value", "Churn Risk", "Inactive", "Potential"}
EXCLUDED_PERSONAS = {"New Customer", "Family", "Business Traveler", "Golf Lover"}
EXPECTED_EXCLUDED_PERSONAS = {
    "New Customer": "customer_lifecycle_and_timezone_semantics",
    "Family": "family_travel_signal",
    "Business Traveler": "business_travel_signal",
    "Golf Lover": "golf_interest_signal",
}
EXPECTED_RULES = {
    "REC-CHURN-001": (600, "Churn Risk", "WIN_BACK_OFFER", "Win-back Offer"),
    "REC-VIP-001": (500, "VIP", "LUXURY_PACKAGE", "Luxury Resort Package"),
    "REC-HIGH-VALUE-001": (
        400,
        "High Value",
        "PREMIUM_UPGRADE",
        "Premium Stay Upgrade",
    ),
    "REC-INACTIVE-001": (200, "Inactive", "REACTIVATION_OFFER", "Reactivation Offer"),
    "REC-POTENTIAL-001": (100, "Potential", "DISCOVERY_OFFER", "Discovery Offer"),
}
ALLOWED_EXPLANATION_FIELDS = {
    "recommendation.title",
    "segment",
    "days_since_last_booking",
    "customer_score",
    "recency_score",
    "frequency_score",
    "monetary_score",
    "as_of_date",
}


def load_yaml_rules():
    return yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))


def load_json_rules():
    return json.loads(RULES_JSON.read_text(encoding="utf-8"))


def test_yaml_is_canonical_and_json_parses_to_the_same_object():
    assert load_yaml_rules() == load_json_rules()


def test_production_persona_sets_are_exact_and_disjoint():
    ruleset = load_yaml_rules()

    supported = set(ruleset["supported_personas"])
    excluded_items = ruleset["excluded_personas"]
    excluded = {item["persona"] for item in excluded_items}

    assert supported == SUPPORTED_PERSONAS
    assert excluded == EXCLUDED_PERSONAS
    assert all(set(item) == {"persona", "missing_feature_definition"} for item in excluded_items)
    assert {
        item["persona"]: item["missing_feature_definition"] for item in excluded_items
    } == EXPECTED_EXCLUDED_PERSONAS
    assert supported.isdisjoint(excluded)


def test_production_rules_have_exact_ids_and_mappings():
    rules = load_yaml_rules()["rules"]

    assert {rule["rule_id"] for rule in rules} == set(EXPECTED_RULES)
    assert len(rules) == len(EXPECTED_RULES)

    for rule in rules:
        priority, persona, offer_code, title = EXPECTED_RULES[rule["rule_id"]]
        assert rule["enabled"] is True
        assert rule["priority"] == priority
        assert rule["persona"] == persona
        assert "all" in rule["conditions"]
        assert "code" in rule["recommendation"]
        assert "title" in rule["recommendation"]
        assert rule["recommendation"]["code"] == offer_code
        assert rule["recommendation"]["title"] == title

        template = rule["explanation_template"]
        assert isinstance(template, str)
        assert template.strip()
        assert "Gợi ý " in template
        fields = [field_name for _, field_name, _, _ in Formatter().parse(template) if field_name]
        assert fields
        assert set(fields) <= ALLOWED_EXPLANATION_FIELDS


def test_production_conditions_only_match_segment_with_eq():
    for rule in load_yaml_rules()["rules"]:
        conditions = rule["conditions"]["all"]
        assert len(conditions) == 1
        assert conditions[0] == {
            "field": "segment",
            "operator": "eq",
            "value": rule["persona"],
        }


def test_rule_ids_are_unique_and_precedence_is_exact():
    ruleset = load_yaml_rules()
    rules = ruleset["rules"]
    rule_ids = [rule["rule_id"] for rule in rules]

    assert len(rule_ids) == len(set(rule_ids))
    assert ruleset["precedence"] == ["priority DESC", "rule_id ASC"]


def test_fallback_contract_is_complete():
    ruleset = load_yaml_rules()
    fallback = ruleset["fallback"]

    assert set(fallback) == {
        "rule_id",
        "rule_version",
        "rank",
        "evidence",
        "recommendation",
        "explanation_template",
        "explanation",
    }
    assert set(fallback["evidence"]) == {"outcome", "detail"}
    assert set(fallback["recommendation"]) == {"code", "title"}
    assert fallback["rule_id"] == "SYSTEM_FALLBACK"
    assert fallback["rule_version"] == "1.0"
    assert fallback["rank"] == 1
    assert fallback["evidence"]["outcome"] == "NO_ELIGIBLE_RULE_MATCHED"
    assert fallback["evidence"]["detail"] == "Không có rule đủ điều kiện nào khớp customer."
    assert fallback["recommendation"]["code"] == "GENERAL_OFFER"
    assert fallback["recommendation"]["title"] == "Ưu đãi phổ thông"
    assert fallback["explanation_template"] == "Áp dụng {recommendation.title} vì không có rule đủ điều kiện nào khớp customer."
    assert fallback["explanation"] == "Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer."
    assert "{" not in fallback["explanation"]


def test_conditional_new_customer_rule_and_offer_are_not_production_rules():
    rules = load_yaml_rules()["rules"]
    rule_ids = {rule["rule_id"] for rule in rules}
    offer_codes = {rule["recommendation"]["code"] for rule in rules}

    assert "REC-NEW-001" not in rule_ids
    assert "WELCOME_PROMOTION" not in offer_codes


def test_vietnamese_schema_documents_required_validation_and_lifecycle_terms():
    text = " ".join(SCHEMA.read_text(encoding="utf-8").lower().split())

    for term in (
        "malformed rules",
        "duplicate ids",
        "unsupported operators",
        "undefined fields",
        "excluded personas",
        "overlapping persona sets",
        "not_evaluated_missing_feature",
        "precedence",
        "versioning",
        "reload",
        "rollback",
    ):
        assert term in text


def test_schema_documents_exact_explanation_placeholder_allowlist_and_missing_evidence():
    text = " ".join(SCHEMA.read_text(encoding="utf-8").lower().split())
    expected_rows = (
        "`recommendation.title` | current rule `recommendation.title` | non-empty string | never null",
        "`segment` | customer score dataset | approved segment string | never null for eligible output",
        "`days_since_last_booking` | customer feature dataset | integer days | required non-null for churn risk/inactive explanation",
        "`customer_score` | customer score dataset | integer 0..100 | required non-null for vip/high value explanation",
        "`recency_score` | customer score dataset | integer 1..5 | required non-null for vip explanation",
        "`frequency_score` | customer score dataset | integer 1..5 | required non-null for vip explanation",
        "`monetary_score` | customer score dataset | integer 1..5 | required non-null for vip explanation",
        "`as_of_date` | snapshot metadata | iso date string | never null for eligible output",
    )

    for row in expected_rows:
        assert row in text
    for phrase in (
        "không phải là field condition mới",
        "một tập con của allowlist",
        "không có placeholder nào khác hợp lệ",
        "renderable từ cùng customer snapshot",
        "missing condition field",
        "ghi rõ field path",
        "placeholder name/path",
        "rule không eligible cho output",
        "không được render explanation rỗng hoặc bịa",
        "tiếp tục xét rule kế tiếp",
        "complete deterministic fallback",
        "configuration validation error trước activation",
        "không phải runtime fallback",
    ):
        assert phrase in text


def test_schema_documents_exact_production_matrix_and_conditional_gate():
    text = " ".join(SCHEMA.read_text(encoding="utf-8").lower().split())
    expected_matrix = (
        (600, "rec-churn-001", "win_back_offer"),
        (500, "rec-vip-001", "luxury_package"),
        (400, "rec-high-value-001", "premium_upgrade"),
        (200, "rec-inactive-001", "reactivation_offer"),
        (100, "rec-potential-001", "discovery_offer"),
    )

    for priority, rule_id, offer_code in expected_matrix:
        assert f"| {priority} | `{rule_id}`" in text
        assert f"`{offer_code}`" in text
    for phrase in (
        "`system_fallback`",
        "`no_eligible_rule_matched`",
        "`segment`",
        "`eq`",
        "`rec-new-001`",
        "`welcome_promotion`",
        "`new customer`",
        "conditional draft-only",
        "team a",
        "lifecycle/timezone gate",
        "vắng mặt trong active files",
    ):
        assert phrase in text
