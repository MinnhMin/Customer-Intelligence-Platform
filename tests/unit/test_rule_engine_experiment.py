import json
from copy import deepcopy
from pathlib import Path

import pytest

from customer_intelligence.experiments.rule_engine import (
    RuleConfigError,
    RuleEvaluationError,
    evaluate_rules,
    load_rule_config,
)


ROOT = Path(__file__).parents[2]
CONFIG_PATH = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_rules_experiment.json"


@pytest.fixture
def config_path():
    return CONFIG_PATH


@pytest.fixture
def config_data(config_path):
    return json.loads(config_path.read_text(encoding="utf-8"))


@pytest.fixture
def vip_facts():
    return {
        "has_valid_booking": True,
        "recency_days": 10,
        "rfm_sum": 10,
        "m_score": 3,
        "frequency_cnt": 5,
        "profile_age_days": 100,
        "booking_count": 5,
        "avg_spending": "100.00",
    }


def write_config(tmp_path, config):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def test_load_rule_config_covers_six_approved_segments(config_path):
    config = load_rule_config(config_path)

    assert config["version"] == "s2-rule-engine-experiment-v1"
    assert config["precedence"] == [
        "SEG_CHURN_RISK",
        "SEG_VIP",
        "SEG_HIGH_VALUE",
        "SEG_NEW_CUSTOMER",
        "SEG_INACTIVE",
    ]
    assert {rule["segment"] for rule in config["rules"].values()} == {
        "Churn Risk",
        "VIP",
        "High Value",
        "New Customer",
        "Inactive",
    }
    assert config["fallback"]["rule_id"] == "SEG_POTENTIAL_FALLBACK"
    assert config["fallback"]["segment"] == "Potential"


def test_evaluate_rules_uses_configured_precedence(config_path):
    result = evaluate_rules(
        load_rule_config(config_path),
        {
            "has_valid_booking": True,
            "recency_days": 200,
            "rfm_sum": 12,
            "m_score": 3,
            "frequency_cnt": 5,
            "profile_age_days": 100,
            "booking_count": 5,
            "avg_spending": "100.00",
        },
    )

    assert result["rule_id"] == "SEG_CHURN_RISK"
    assert result["rule_version"] == "s2-rule-engine-experiment-v1"
    assert result["segment"] == "Churn Risk"


def test_evaluate_rules_returns_configured_fallback(config_path):
    result = evaluate_rules(
        load_rule_config(config_path),
        {
            "has_valid_booking": False,
            "recency_days": None,
            "rfm_sum": 1,
            "m_score": 1,
            "frequency_cnt": 0,
            "profile_age_days": 100,
            "booking_count": 1,
            "avg_spending": "10.00",
        },
    )

    assert result["rule_id"] == "SEG_POTENTIAL_FALLBACK"
    assert result["segment"] == "Potential"


def test_changed_json_threshold_changes_result(tmp_path, config_data, vip_facts):
    config_data["rules"]["SEG_VIP"]["conditions"][1]["value"] = 11

    result = evaluate_rules(load_rule_config(write_config(tmp_path, config_data)), vip_facts)

    assert result["segment"] == "Potential"


def test_load_rule_config_rejects_invalid_json(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(RuleConfigError, match=r"config: invalid JSON"):
        load_rule_config(path)


def test_load_rule_config_rejects_duplicate_json_key(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(
        """{
          "version": "test",
          "precedence": ["SEG_VIP"],
          "rules": {
            "SEG_VIP": {"segment": "VIP", "conditions": [{"field": "score", "operator": "gte", "value": 10}], "explanation_template": "VIP {score}"},
            "SEG_VIP": {"segment": "VIP", "conditions": [{"field": "score", "operator": "gte", "value": 20}], "explanation_template": "VIP {score}"}
          },
          "fallback": {"rule_id": "SEG_POTENTIAL_FALLBACK", "segment": "Potential", "explanation_template": "Fallback"}
        }""",
        encoding="utf-8",
    )

    with pytest.raises(RuleConfigError, match="duplicate key 'SEG_VIP'"):
        load_rule_config(path)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_load_rule_config_rejects_nonstandard_json_constant(tmp_path, constant):
    path = tmp_path / "rules.json"
    path.write_text(
        f"""{{
          "version": "test",
          "precedence": ["SEG_VIP"],
          "rules": {{
            "SEG_VIP": {{"segment": "VIP", "conditions": [{{"field": "score", "operator": "gte", "value": {constant}}}], "explanation_template": "VIP {{score}}"}}
          }},
          "fallback": {{"rule_id": "SEG_POTENTIAL_FALLBACK", "segment": "Potential", "explanation_template": "Fallback"}}
        }}""",
        encoding="utf-8",
    )

    with pytest.raises(RuleConfigError, match=f"non-standard JSON constant '{constant}'"):
        load_rule_config(path)


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config.__setitem__("unexpected", True), "config.unexpected"),
        (lambda config: config.__setitem__("precedence", ["SEG_VIP", "SEG_VIP"]), "precedence[1]"),
        (
            lambda config: config["rules"]["SEG_VIP"]["conditions"][0].__setitem__("operator", "between"),
            "rules.SEG_VIP.conditions[0].operator",
        ),
        (
            lambda config: config["rules"]["SEG_VIP"]["conditions"][0].pop("value"),
            "rules.SEG_VIP.conditions[0].value",
        ),
        (lambda config: config["fallback"].pop("segment"), "fallback.segment"),
        (lambda config: config["fallback"].__setitem__("rule_id", "SEG_VIP"), "fallback.rule_id"),
    ],
)
def test_load_rule_config_rejects_schema_errors(tmp_path, config_data, mutate, path):
    malformed = deepcopy(config_data)
    mutate(malformed)

    with pytest.raises(RuleConfigError, match=path.replace("[", r"\[").replace("]", r"\]")):
        load_rule_config(write_config(tmp_path, malformed))


def test_evaluate_rules_rejects_missing_fact(config_path):
    with pytest.raises(RuleEvaluationError, match="missing fact 'has_valid_booking'"):
        evaluate_rules(load_rule_config(config_path), {})


def test_evaluate_rules_rejects_missing_explanation_placeholder(config_path, vip_facts):
    config = load_rule_config(config_path)
    config["rules"]["SEG_VIP"]["explanation_template"] = "VIP {unknown_fact}"

    with pytest.raises(RuleEvaluationError, match="rules.SEG_VIP.explanation_template"):
        evaluate_rules(config, vip_facts)


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config["rules"]["SEG_VIP"].__setitem__("explanation_template", "VIP {"), "rules.SEG_VIP.explanation_template"),
        (lambda config: config["fallback"].__setitem__("explanation_template", "Potential {"), "fallback.explanation_template"),
    ],
)
def test_load_rule_config_rejects_invalid_explanation_template(tmp_path, config_data, mutate, path):
    malformed = deepcopy(config_data)
    mutate(malformed)

    with pytest.raises(RuleConfigError, match=path):
        load_rule_config(write_config(tmp_path, malformed))


@pytest.mark.parametrize("template", ["VIP {}", "VIP {0}"])
def test_load_rule_config_rejects_positional_explanation_placeholder(tmp_path, config_data, template):
    config_data["rules"]["SEG_VIP"]["explanation_template"] = template

    with pytest.raises(RuleConfigError, match="rules.SEG_VIP.explanation_template"):
        load_rule_config(write_config(tmp_path, config_data))
