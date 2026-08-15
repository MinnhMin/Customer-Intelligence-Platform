import copy
import json
import re
import threading
from pathlib import Path

import pytest

import customer_intelligence.recommendations as recommendations
import customer_intelligence.recommendations.rules as rules_module
from customer_intelligence.recommendations import load_rules, ruleset_fingerprint


ROOT = Path(__file__).parents[2]
RULES_YAML = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"
RULES_JSON = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.json"


@pytest.fixture
def canonical_config():
    return json.loads(RULES_JSON.read_text(encoding="utf-8"))


def write_json_rules(tmp_path: Path, config: dict, name: str = "rules.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return path


def new_processor():
    processor_type = getattr(recommendations, "RuleProcessor", None)
    assert processor_type is not None, "RuleProcessor is not implemented"
    return processor_type()


ENGINE_VERSION = "engine-fixture-1"


def engine_config(canonical_config: dict, rules: list[dict]) -> dict:
    """Build a synthetic ruleset for engine-mechanics tests.

    Engine tests need rule IDs and tie-breaking priorities that the pinned
    production matrix does not contain, so they run on their own version.
    """
    config = copy.deepcopy(canonical_config)
    config["version"] = ENGINE_VERSION
    config["fallback"]["rule_version"] = ENGINE_VERSION
    config["rules"] = rules
    return config


def make_rule(
    rule_id: str,
    priority: int,
    code: str,
    title: str,
    *,
    enabled: bool = True,
    persona: str = "VIP",
    explanation_template: str = "Gợi ý {recommendation.title} cho {segment}.",
) -> dict:
    return {
        "rule_id": rule_id,
        "enabled": enabled,
        "priority": priority,
        "persona": persona,
        "conditions": {
            "all": [{"field": "segment", "operator": "eq", "value": persona}]
        },
        "recommendation": {"code": code, "title": title},
        "explanation_template": explanation_template,
    }


def test_load_rules_parses_canonical_yaml_and_json_identically(tmp_path):
    yml_path = tmp_path / "rules.yml"
    yml_path.write_text(RULES_YAML.read_text(encoding="utf-8"), encoding="utf-8")

    assert load_rules(RULES_YAML) == load_rules(yml_path) == load_rules(RULES_JSON)


@pytest.mark.parametrize("root", [[], "not an object", None])
def test_load_rules_rejects_non_object_roots(tmp_path, root):
    with pytest.raises(ValueError, match=r"config"):
        load_rules(write_json_rules(tmp_path, root))


@pytest.mark.parametrize(
    ("name", "contents", "message"),
    [
        ("invalid.json", "{", r"line 1 column 2"),
        ("invalid.yaml", "rules: [", r"line 1.*column"),
    ],
)
def test_load_rules_rejects_syntax_errors_with_parse_location(tmp_path, name, contents, message):
    path = tmp_path / name
    path.write_text(contents, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_rules(path)


def test_load_rules_rejects_unreadable_file(tmp_path):
    with pytest.raises(ValueError, match=r"config:.*read"):
        load_rules(tmp_path / "missing.json")


def test_load_rules_rejects_unsupported_extension(tmp_path, canonical_config):
    path = write_json_rules(tmp_path, canonical_config, "rules.txt")

    with pytest.raises(ValueError, match=r"config:.*extension"):
        load_rules(path)


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config.pop("version"), "version"),
        (lambda config: config.__setitem__("unexpected", True), "unexpected"),
        (lambda config: config.__setitem__("precedence", ["priority ASC"]), "precedence"),
        (lambda config: config.__setitem__("supported_personas", []), "supported_personas"),
        (lambda config: config["supported_personas"].append("VIP"), "supported_personas"),
        (lambda config: config.__setitem__("rules", {}), "rules"),
    ],
)
def test_load_rules_rejects_root_schema_errors(tmp_path, canonical_config, mutate, path):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=re.escape(path)):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (
            lambda config: config["excluded_personas"][0].__setitem__("persona", config["supported_personas"][0]),
            "excluded_personas[0].persona",
        ),
        (
            lambda config: config["excluded_personas"].append(copy.deepcopy(config["excluded_personas"][0])),
            "excluded_personas[4].persona",
        ),
        (
            lambda config: config["excluded_personas"][0].__setitem__("unexpected", True),
            "excluded_personas[0].unexpected",
        ),
        (
            lambda config: config["excluded_personas"][0].pop("missing_feature_definition"),
            "excluded_personas[0].missing_feature_definition",
        ),
    ],
)
def test_load_rules_rejects_persona_partition_errors(tmp_path, canonical_config, mutate, path):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=re.escape(path)):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda config: config["supported_personas"].append("Other"),
        lambda config: config["excluded_personas"][0].__setitem__(
            "missing_feature_definition", "other_signal"
        ),
    ],
)
def test_load_rules_rejects_noncanonical_persona_partition(
    tmp_path, canonical_config, mutate
):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=r"(supported|excluded)_personas"):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config["rules"][0].pop("rule_id"), "rules[0].rule_id"),
        (lambda config: config["rules"][0].__setitem__("unexpected", True), "rules[0].unexpected"),
        (
            lambda config: config["rules"].append(copy.deepcopy(config["rules"][0])),
            "rules[5].rule_id",
        ),
        (lambda config: config["rules"][0].__setitem__("enabled", 1), "rules[0].enabled"),
        (lambda config: config["rules"][0].__setitem__("priority", True), "rules[0].priority"),
        (
            lambda config: config["rules"][0].__setitem__(
                "persona", config["excluded_personas"][0]["persona"]
            ),
            "rules[0].persona",
        ),
    ],
)
def test_load_rules_rejects_rule_schema_errors(tmp_path, canonical_config, mutate, path):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=re.escape(path)):
        load_rules(write_json_rules(tmp_path, malformed))


def test_load_rules_rejects_reserved_fallback_rule_id(tmp_path, canonical_config):
    malformed = copy.deepcopy(canonical_config)
    malformed["rules"][0]["rule_id"] = "SYSTEM_FALLBACK"

    with pytest.raises(ValueError, match=r"^rules\[0\]\.rule_id:"):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config["rules"][0].__setitem__("conditions", {"any": []}), "rules[0].conditions.all"),
        (lambda config: config["rules"][0]["conditions"]["all"].clear(), "rules[0].conditions.all"),
        (
            lambda config: config["rules"][0]["conditions"]["all"][0].__setitem__("field", "score"),
            "rules[0].conditions.all[0].field",
        ),
        (
            lambda config: config["rules"][0]["conditions"]["all"][0].__setitem__("operator", "gte"),
            "rules[0].conditions.all[0].operator",
        ),
        (
            lambda config: config["rules"][0]["conditions"]["all"][0].__setitem__("value", "other"),
            "rules[0].conditions.all[0].value",
        ),
        (
            lambda config: config["rules"][0]["conditions"]["all"][0].pop("value"),
            "rules[0].conditions.all[0].value",
        ),
        (
            lambda config: config["rules"][0]["conditions"]["all"][0].__setitem__("unexpected", True),
            "rules[0].conditions.all[0].unexpected",
        ),
    ],
)
def test_load_rules_rejects_condition_errors(tmp_path, canonical_config, mutate, path):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=re.escape(path)):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config["rules"][0]["recommendation"].pop("code"), "rules[0].recommendation.code"),
        (lambda config: config["rules"][0]["recommendation"].__setitem__("title", " "), "rules[0].recommendation.title"),
        (
            lambda config: config["rules"][0]["recommendation"].__setitem__("unexpected", True),
            "rules[0].recommendation.unexpected",
        ),
    ],
)
def test_load_rules_rejects_recommendation_errors(tmp_path, canonical_config, mutate, path):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=re.escape(path)):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    "template",
    [
        "",
        "   ",
        "Gợi ý {unknown}",
        "Gợi ý {}",
        "Gợi ý {0}",
        "Gợi ý {segment!r}",
        "Gợi ý {customer_score:.2f}",
        "Gợi ý {segment",
    ],
)
def test_load_rules_rejects_invalid_rule_templates(tmp_path, canonical_config, template):
    malformed = copy.deepcopy(canonical_config)
    malformed["rules"][0]["explanation_template"] = template

    with pytest.raises(ValueError, match=r"rules\[0\]\.explanation_template"):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (
            lambda config: config["rules"][0].__setitem__(
                "explanation_template",
                config["rules"][0]["explanation_template"].replace(
                    "{recommendation.title}", "{recommendation.title:}"
                ),
            ),
            "rules[0].explanation_template",
        ),
        (
            lambda config: config["fallback"].__setitem__(
                "explanation_template",
                config["fallback"]["explanation_template"].replace(
                    "{recommendation.title}", "{recommendation.title:}"
                ),
            ),
            "fallback.explanation_template",
        ),
    ],
)
def test_load_rules_rejects_empty_format_specifiers(tmp_path, canonical_config, mutate, path):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=re.escape(path)):
        load_rules(write_json_rules(tmp_path, malformed))


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config["fallback"].__setitem__("rule_id", "OTHER"), "fallback.rule_id"),
        (lambda config: config["fallback"].__setitem__("rule_version", "old"), "fallback.rule_version"),
        (lambda config: config["fallback"].__setitem__("rank", 2), "fallback.rank"),
        (lambda config: config["fallback"].__setitem__("rank", True), "fallback.rank"),
        (
            lambda config: config["fallback"]["evidence"].__setitem__("outcome", "OTHER"),
            "fallback.evidence.outcome",
        ),
        (
            lambda config: config["fallback"]["evidence"].__setitem__("detail", " "),
            "fallback.evidence.detail",
        ),
        (
            lambda config: config["fallback"]["recommendation"].pop("code"),
            "fallback.recommendation.code",
        ),
        (
            lambda config: config["fallback"].__setitem__("explanation_template", "Fallback {unknown}"),
            "fallback.explanation_template",
        ),
        (
            lambda config: config["fallback"].__setitem__("explanation", "Fallback {recommendation.title}"),
            "fallback.explanation",
        ),
        (
            lambda config: config["fallback"].__setitem__("unexpected", True),
            "fallback.unexpected",
        ),
    ],
)
def test_load_rules_rejects_fallback_errors(tmp_path, canonical_config, mutate, path):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=path):
        load_rules(write_json_rules(tmp_path, malformed))


def find_rule(config: dict, rule_id: str) -> dict:
    return next(rule for rule in config["rules"] if rule["rule_id"] == rule_id)


def remap_persona(rule: dict, persona: str) -> None:
    """Repoint a rule at another supported persona without breaking its schema."""
    rule["persona"] = persona
    for condition in rule["conditions"]["all"]:
        condition["value"] = persona


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda config: config.__setitem__("rules", []), "rules"),
        (
            lambda config: config["rules"].remove(find_rule(config, "REC-VIP-001")),
            "rules",
        ),
        (
            lambda config: config["rules"].append(
                make_rule("REC-EXTRA-001", 50, "EXTRA_CODE", "Extra title")
            ),
            "rules",
        ),
        (
            lambda config: [rule.__setitem__("enabled", False) for rule in config["rules"]],
            r"rules\[\d+\]\.enabled",
        ),
        (
            lambda config: find_rule(config, "REC-VIP-001").__setitem__("priority", 999),
            r"rules\[\d+\]\.priority",
        ),
        (
            lambda config: remap_persona(find_rule(config, "REC-VIP-001"), "Inactive"),
            r"rules\[\d+\]\.persona",
        ),
        (
            lambda config: find_rule(config, "REC-VIP-001")["recommendation"].__setitem__(
                "code", "WIN_BACK_OFFER"
            ),
            r"rules\[\d+\]\.recommendation\.code",
        ),
        (
            lambda config: find_rule(config, "REC-VIP-001")["recommendation"].__setitem__(
                "title", "Another title"
            ),
            r"rules\[\d+\]\.recommendation\.title",
        ),
    ],
)
def test_load_rules_pins_production_matrix_for_released_version(
    tmp_path, canonical_config, mutate, path
):
    malformed = copy.deepcopy(canonical_config)
    mutate(malformed)

    with pytest.raises(ValueError, match=path):
        load_rules(write_json_rules(tmp_path, malformed))


def test_load_rules_pins_matrix_regardless_of_physical_rule_order(
    tmp_path, canonical_config
):
    reordered = copy.deepcopy(canonical_config)
    reordered["rules"].reverse()

    assert load_rules(write_json_rules(tmp_path, reordered, "reordered.json"))

    broken = copy.deepcopy(reordered)
    find_rule(broken, "REC-CHURN-001")["recommendation"]["code"] = "DISCOVERY_OFFER"

    with pytest.raises(ValueError, match=r"rules\[\d+\]\.recommendation\.code"):
        load_rules(write_json_rules(tmp_path, broken, "broken.json"))


def test_load_rules_does_not_pin_matrix_for_a_newer_version(tmp_path, canonical_config):
    updated = copy.deepcopy(canonical_config)
    updated["version"] = "1.1"
    updated["fallback"]["rule_version"] = "1.1"
    find_rule(updated, "REC-VIP-001")["recommendation"] = {
        "code": "LUXURY_PACKAGE_PLUS",
        "title": "Luxury Resort Package Plus",
    }
    find_rule(updated, "REC-CHURN-001")["priority"] = 50

    loaded = load_rules(write_json_rules(tmp_path, updated))

    assert loaded["version"] == "1.1"
    assert find_rule(loaded, "REC-VIP-001")["recommendation"]["code"] == "LUXURY_PACKAGE_PLUS"


def _retag_version(config: dict) -> None:
    """Move off the baseline version the test already applies."""
    config["version"] = "1.2"
    config["fallback"]["rule_version"] = "1.2"


def test_ruleset_fingerprint_is_equal_for_equivalent_yaml_and_json():
    assert ruleset_fingerprint(load_rules(RULES_YAML)) == ruleset_fingerprint(load_rules(RULES_JSON))


def test_ruleset_fingerprint_ignores_physical_rule_order(tmp_path, canonical_config):
    reordered = copy.deepcopy(canonical_config)
    reordered["rules"].reverse()
    reordered["supported_personas"].reverse()
    reordered["excluded_personas"].reverse()

    assert ruleset_fingerprint(load_rules(write_json_rules(tmp_path, reordered))) == ruleset_fingerprint(
        load_rules(RULES_YAML)
    )


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(
            lambda config: find_rule(config, "REC-VIP-001")["recommendation"].__setitem__(
                "code", "LUXURY_PACKAGE_PLUS"
            ),
            id="mapping",
        ),
        pytest.param(
            lambda config: find_rule(config, "REC-VIP-001").__setitem__("priority", 550),
            id="priority",
        ),
        pytest.param(
            lambda config: find_rule(config, "REC-POTENTIAL-001").__setitem__(
                "explanation_template", "Gợi ý {recommendation.title} cho {segment}."
            ),
            id="template",
        ),
        pytest.param(_retag_version, id="version"),
    ],
)
def test_ruleset_fingerprint_changes_when_meaning_changes(tmp_path, canonical_config, mutate):
    changed = copy.deepcopy(canonical_config)
    changed["version"] = "1.1"
    changed["fallback"]["rule_version"] = "1.1"
    mutate(changed)

    baseline = copy.deepcopy(canonical_config)
    baseline["version"] = "1.1"
    baseline["fallback"]["rule_version"] = "1.1"

    changed_path = write_json_rules(tmp_path, changed, "changed.json")
    baseline_path = write_json_rules(tmp_path, baseline, "baseline.json")

    assert changed != baseline
    assert ruleset_fingerprint(load_rules(changed_path)) != ruleset_fingerprint(
        load_rules(baseline_path)
    )


def test_activate_ruleset_validates_the_in_memory_object(tmp_path, canonical_config):
    processor = new_processor()
    processor.activate_ruleset(copy.deepcopy(canonical_config))
    assert processor.active_version == "1.0"

    malformed = copy.deepcopy(canonical_config)
    find_rule(malformed, "REC-VIP-001")["recommendation"]["code"] = "WIN_BACK_OFFER"
    with pytest.raises(ValueError, match=r"rules\[\d+\]\.recommendation\.code"):
        processor.activate_ruleset(malformed)

    assert processor.active_version == "1.0"


def test_activate_ruleset_does_not_alias_the_caller_object():
    """Mutating the caller's ruleset after activation must not reach evaluation.

    An aliased active ruleset would let any caller edit mapping, priority or
    persona after validation, bypassing the pinned v1 production matrix.
    """
    facts = {
        "segment": "VIP",
        "customer_score": 91,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 5,
    }
    ruleset = load_rules(RULES_YAML)
    processor = new_processor()
    processor.activate_ruleset(ruleset)
    before = processor.evaluate(facts)

    find_rule(ruleset, "REC-VIP-001")["recommendation"] = {
        "code": "WIN_BACK_OFFER",
        "title": "Win-back Offer",
    }
    find_rule(ruleset, "REC-VIP-001")["priority"] = 1
    ruleset["version"] = "tampered"
    ruleset["rules"].clear()

    assert processor.evaluate(facts) == before
    assert processor.evaluate(facts)["code"] == "LUXURY_PACKAGE"
    assert processor.active_version == "1.0"


def test_activate_ruleset_rejects_tampering_before_it_reaches_state():
    ruleset = load_rules(RULES_YAML)
    processor = new_processor()
    processor.activate(RULES_YAML)

    find_rule(ruleset, "REC-VIP-001")["recommendation"]["code"] = "WIN_BACK_OFFER"
    ruleset["version"] = "1.0"
    with pytest.raises(ValueError, match=r"rules\[\d+\]\.recommendation\.code"):
        processor.activate_ruleset(ruleset)

    assert processor.active_version == "1.0"
    assert processor.evaluate({"segment": "VIP", "customer_score": 91, "recency_score": 5,
                               "frequency_score": 4, "monetary_score": 5})["code"] == "LUXURY_PACKAGE"


def test_activate_path_and_activate_ruleset_produce_the_same_evaluation():
    facts = {
        "segment": "VIP",
        "customer_score": 91,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 5,
    }
    from_path = new_processor()
    from_path.activate(RULES_YAML)
    from_object = new_processor()
    from_object.activate_ruleset(load_rules(RULES_YAML))

    assert from_path.evaluate(facts) == from_object.evaluate(facts)


def test_rule_processor_matches_enabled_rule_with_snapshot_evidence():
    processor = new_processor()
    processor.activate(RULES_YAML)

    result = processor.evaluate(
        {
            "segment": "VIP",
            "customer_score": 91,
            "recency_score": 5,
            "frequency_score": 4,
            "monetary_score": 5,
        }
    )

    assert result["rank"] == 1
    assert result["code"] == "LUXURY_PACKAGE"
    assert result["title"] == "Luxury Resort Package"
    assert result["rule_id"] == "REC-VIP-001"
    assert result["rule_version"] == "1.0"
    assert result["evidence"] == {
        "outcome": "MATCHED",
        "segment": "VIP",
        "detail": "Rule REC-VIP-001 matched customer.",
        "matched_conditions": [
            {
                "field": "segment",
                "operator": "eq",
                "expected": "VIP",
                "actual": "VIP",
            }
        ],
        "missing_features": [],
    }
    assert (
        result["explanation"]
        == "Gợi ý Luxury Resort Package vì customer thuộc VIP, có customer_score = 91 "
        "và RFM evidence 5/4/5."
    )
    assert result["evaluation_trace"] == [
        {"rule_id": "REC-CHURN-001", "outcome": "NOT_MATCHED"},
        {"rule_id": "REC-VIP-001", "outcome": "MATCHED"},
    ]


def test_rule_processor_skips_disabled_rules_and_sorts_priority_then_rule_id(
    tmp_path, canonical_config
):
    config = engine_config(
        canonical_config,
        [
            make_rule("Z-SAME", 500, "Z_CODE", "Z title"),
            make_rule("DISABLED-HIGH", 900, "DISABLED_CODE", "Disabled title", enabled=False),
            make_rule("LOW", 100, "LOW_CODE", "Low title"),
            make_rule("A-SAME", 500, "A_CODE", "A title"),
        ],
    )
    processor = new_processor()
    processor.activate(write_json_rules(tmp_path, config))

    result = processor.evaluate({"segment": "VIP"})

    assert result["code"] == "A_CODE"
    assert result["title"] == "A title"
    assert result["rule_id"] == "A-SAME"
    assert result["evaluation_trace"] == [
        {"rule_id": "DISABLED-HIGH", "outcome": "DISABLED"},
        {"rule_id": "A-SAME", "outcome": "MATCHED"},
    ]


def test_rule_processor_is_independent_of_physical_rule_order_and_format(
    tmp_path, canonical_config
):
    config = engine_config(
        canonical_config,
        [
            make_rule("Z-SAME", 500, "Z_CODE", "Z title"),
            make_rule("A-SAME", 500, "A_CODE", "A title"),
        ],
    )
    reversed_config = copy.deepcopy(config)
    reversed_config["rules"].reverse()

    first = new_processor()
    first.activate(write_json_rules(tmp_path, config, "first.json"))
    second = new_processor()
    second.activate(write_json_rules(tmp_path, reversed_config, "second.json"))

    facts = {"segment": "VIP"}
    first_outputs = [first.evaluate(facts) for _ in range(3)]
    second_output = second.evaluate(facts)

    assert first_outputs == [first_outputs[0]] * 3
    assert first_outputs[0] == second_output
    assert json.dumps(first_outputs[0], ensure_ascii=False, sort_keys=True) == json.dumps(
        second_output, ensure_ascii=False, sort_keys=True
    )


def test_rule_processor_returns_equal_output_for_canonical_yaml_and_json():
    facts = {
        "segment": "VIP",
        "customer_score": 91,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 5,
    }

    yaml_processor = new_processor()
    yaml_processor.activate(RULES_YAML)
    json_processor = new_processor()
    json_processor.activate(RULES_JSON)

    assert yaml_processor.evaluate(facts) == json_processor.evaluate(facts)


def test_rule_processor_evaluates_from_start_snapshot_during_reload(
    tmp_path, canonical_config, monkeypatch
):
    updated = copy.deepcopy(canonical_config)
    updated["version"] = "2.0"
    updated["fallback"]["rule_version"] = "2.0"
    updated["fallback"]["recommendation"] = {
        "code": "UPDATED_FALLBACK",
        "title": "Updated fallback",
    }
    updated["fallback"]["explanation_template"] = "Use {recommendation.title}."
    updated["fallback"]["explanation"] = "Use Updated fallback."

    processor = new_processor()
    processor.activate(RULES_YAML)
    facts = {
        "segment": "VIP",
        "customer_score": 91,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 5,
    }
    expected = processor.evaluate(facts)
    updated_path = write_json_rules(tmp_path, updated, "updated.json")

    original_render = rules_module._render_explanation
    render_started = threading.Event()
    release_render = threading.Event()
    reload_started = threading.Event()
    reload_finished = threading.Event()

    def render_with_reload(template, render_facts, recommendation_title):
        render_started.set()
        assert release_render.wait(timeout=5)
        return original_render(template, render_facts, recommendation_title)

    monkeypatch.setattr(rules_module, "_render_explanation", render_with_reload)

    result_holder = {}

    def evaluate():
        result_holder["result"] = processor.evaluate(facts)

    evaluator = threading.Thread(target=evaluate)
    evaluator.start()
    assert render_started.wait(timeout=5)

    def reload():
        reload_started.set()
        processor.activate(updated_path)
        reload_finished.set()

    reloader = threading.Thread(target=reload)
    reloader.start()
    assert reload_started.wait(timeout=5)
    reloaded_during_render = reload_finished.wait(timeout=0.1)
    release_render.set()
    evaluator.join(timeout=5)
    reloader.join(timeout=5)

    assert not evaluator.is_alive()
    assert not reloader.is_alive()
    assert not reloaded_during_render
    assert processor.active_version == "2.0"
    assert result_holder["result"] == expected


def test_rule_processor_missing_condition_feature_falls_back_with_internal_trace():
    processor = new_processor()
    processor.activate(RULES_YAML)

    result = processor.evaluate({"customer_score": 91})

    assert result["rule_id"] == "SYSTEM_FALLBACK"
    assert result["rule_version"] == "1.0"
    assert result["evidence"]["outcome"] == "NO_ELIGIBLE_RULE_MATCHED"
    assert result["evidence"]["missing_features"] == ["segment"]
    assert result["evaluation_trace"] == [
        {"rule_id": "REC-CHURN-001", "outcome": "NOT_EVALUATED_MISSING_FEATURE", "missing_features": ["segment"]},
        {"rule_id": "REC-VIP-001", "outcome": "NOT_EVALUATED_MISSING_FEATURE", "missing_features": ["segment"]},
        {"rule_id": "REC-HIGH-VALUE-001", "outcome": "NOT_EVALUATED_MISSING_FEATURE", "missing_features": ["segment"]},
        {"rule_id": "REC-INACTIVE-001", "outcome": "NOT_EVALUATED_MISSING_FEATURE", "missing_features": ["segment"]},
        {"rule_id": "REC-POTENTIAL-001", "outcome": "NOT_EVALUATED_MISSING_FEATURE", "missing_features": ["segment"]},
    ]


def test_rule_processor_treats_null_condition_feature_as_missing():
    processor = new_processor()
    processor.activate(RULES_YAML)

    result = processor.evaluate({"segment": None})

    assert result["rule_id"] == "SYSTEM_FALLBACK"
    assert result["evidence"]["segment"] is None
    assert result["evidence"]["missing_features"] == ["segment"]
    assert all(
        trace["outcome"] == "NOT_EVALUATED_MISSING_FEATURE"
        and trace["missing_features"] == ["segment"]
        for trace in result["evaluation_trace"]
    )


@pytest.mark.parametrize("facts", [{"segment": "VIP"}, {"segment": "VIP", "customer_score": None}])
def test_rule_processor_missing_explanation_feature_continues_to_next_rule(
    tmp_path, canonical_config, facts
):
    config = engine_config(
        canonical_config,
        [
            make_rule(
                "MISSING-EVIDENCE",
                900,
                "MISSING_CODE",
                "Missing evidence title",
                explanation_template="Gợi ý {customer_score}.",
            ),
            make_rule("COMPLETE-EVIDENCE", 800, "COMPLETE_CODE", "Complete title"),
        ],
    )
    processor = new_processor()
    processor.activate(write_json_rules(tmp_path, config))

    result = processor.evaluate(facts)

    assert result["code"] == "COMPLETE_CODE"
    assert result["title"] == "Complete title"
    assert result["rule_id"] == "COMPLETE-EVIDENCE"
    assert result["evidence"]["outcome"] == "MATCHED"
    assert result["evaluation_trace"] == [
        {
            "rule_id": "MISSING-EVIDENCE",
            "outcome": "NOT_EVALUATED_MISSING_FEATURE",
            "missing_features": ["customer_score"],
        },
        {"rule_id": "COMPLETE-EVIDENCE", "outcome": "MATCHED"},
    ]


def test_rule_processor_missing_explanation_feature_ends_in_configured_fallback(
    tmp_path, canonical_config
):
    config = engine_config(
        canonical_config,
        [
            make_rule(
                "MISSING-EVIDENCE",
                900,
                "MISSING_CODE",
                "Missing evidence title",
                explanation_template="Gợi ý {customer_score}.",
            )
        ],
    )
    processor = new_processor()
    processor.activate(write_json_rules(tmp_path, config))

    result = processor.evaluate({"segment": "VIP"})

    assert result["rank"] == 1
    assert result["code"] == "GENERAL_OFFER"
    assert result["title"] == "Ưu đãi phổ thông"
    assert result["rule_id"] == "SYSTEM_FALLBACK"
    assert result["rule_version"] == ENGINE_VERSION
    assert result["evidence"] == {
        "outcome": "NO_ELIGIBLE_RULE_MATCHED",
        "segment": "VIP",
        "detail": "Không có rule đủ điều kiện nào khớp customer.",
        "matched_conditions": [],
        "missing_features": ["customer_score"],
    }
    assert (
        result["explanation"]
        == "Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer."
    )
    assert result["evaluation_trace"] == [
        {
            "rule_id": "MISSING-EVIDENCE",
            "outcome": "NOT_EVALUATED_MISSING_FEATURE",
            "missing_features": ["customer_score"],
        }
    ]


def test_rule_processor_returns_complete_configured_fallback_without_false_missing_data():
    processor = new_processor()
    processor.activate(RULES_YAML)

    result = processor.evaluate({"segment": "Unknown"})

    assert result == {
        "rank": 1,
        "code": "GENERAL_OFFER",
        "title": "Ưu đãi phổ thông",
        "rule_id": "SYSTEM_FALLBACK",
        "rule_version": "1.0",
        "evidence": {
            "outcome": "NO_ELIGIBLE_RULE_MATCHED",
            "segment": "Unknown",
            "detail": "Không có rule đủ điều kiện nào khớp customer.",
            "matched_conditions": [],
            "missing_features": [],
        },
        "explanation": "Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer.",
        "evaluation_trace": [
            {"rule_id": "REC-CHURN-001", "outcome": "NOT_MATCHED"},
            {"rule_id": "REC-VIP-001", "outcome": "NOT_MATCHED"},
            {"rule_id": "REC-HIGH-VALUE-001", "outcome": "NOT_MATCHED"},
            {"rule_id": "REC-INACTIVE-001", "outcome": "NOT_MATCHED"},
            {"rule_id": "REC-POTENTIAL-001", "outcome": "NOT_MATCHED"},
        ],
    }


def test_rule_processor_rejects_invalid_facts_and_unactivated_evaluation():
    processor = new_processor()
    with pytest.raises(ValueError, match=r"activate"):
        processor.evaluate({"segment": "VIP"})

    processor.activate(RULES_YAML)
    with pytest.raises(ValueError, match=r"facts: must be an object"):
        processor.evaluate(None)


@pytest.mark.parametrize("bad_kind", ["missing", "syntax", "validation"])
def test_rule_processor_invalid_reload_preserves_active_version_and_output(
    tmp_path, canonical_config, bad_kind
):
    processor = new_processor()
    processor.activate(RULES_YAML)
    facts = {"segment": "Unknown"}
    before = processor.evaluate(facts)

    if bad_kind == "missing":
        invalid_path = tmp_path / "missing.json"
    elif bad_kind == "syntax":
        invalid_path = tmp_path / "invalid.json"
        invalid_path.write_text("{", encoding="utf-8")
    else:
        invalid_config = copy.deepcopy(canonical_config)
        invalid_config["fallback"]["rule_version"] = "wrong-version"
        invalid_path = write_json_rules(tmp_path, invalid_config, "invalid.json")

    with pytest.raises(ValueError):
        processor.activate(invalid_path)

    assert processor.active_version == "1.0"
    assert processor.evaluate(facts) == before


def test_rule_processor_rejects_changed_same_version_reload_atomically(
    tmp_path, canonical_config
):
    processor = new_processor()
    processor.activate(RULES_YAML)
    facts = {"segment": "Unknown"}
    before = processor.evaluate(facts)

    processor.activate(write_json_rules(tmp_path, copy.deepcopy(canonical_config), "same.json"))
    active_ruleset = processor._active_ruleset
    previous_ruleset = processor._previous_ruleset
    assert processor.evaluate(facts) == before

    changed = copy.deepcopy(canonical_config)
    changed["fallback"]["recommendation"]["code"] = "CHANGED_OFFER"

    with pytest.raises(ValueError, match=r"version"):
        processor.activate(write_json_rules(tmp_path, changed, "changed.json"))

    assert processor.active_version == "1.0"
    assert processor._active_ruleset is active_ruleset
    assert processor._previous_ruleset is previous_ruleset
    assert processor.evaluate(facts) == before

    with pytest.raises(ValueError, match=r"previous"):
        processor.rollback()


def test_rule_processor_idempotent_reload_preserves_previous_for_rollback(
    tmp_path, canonical_config
):
    updated = copy.deepcopy(canonical_config)
    updated["version"] = "2.0"
    updated["fallback"]["rule_version"] = "2.0"
    updated["fallback"]["recommendation"] = {"code": "V2_OFFER", "title": "V2 Offer"}
    updated["fallback"]["explanation_template"] = "Use {recommendation.title}."
    updated["fallback"]["explanation"] = "Use V2 Offer."

    processor = new_processor()
    processor.activate(RULES_YAML)
    facts = {"segment": "Unknown"}
    version_one_output = processor.evaluate(facts)
    version_two_path = write_json_rules(tmp_path, updated, "v2.json")

    processor.activate(version_two_path)
    processor.activate(version_two_path)
    processor.rollback()

    assert processor.active_version == "1.0"
    assert processor.evaluate(facts) == version_one_output


def test_rule_processor_rejects_changed_reused_version_after_rollback_atomically(
    tmp_path, canonical_config
):
    version_two = copy.deepcopy(canonical_config)
    version_two["version"] = "2.0"
    version_two["fallback"]["rule_version"] = "2.0"
    version_two["fallback"]["recommendation"] = {"code": "V2_OFFER", "title": "V2 Offer"}
    version_two["fallback"]["explanation_template"] = "Use {recommendation.title}."
    version_two["fallback"]["explanation"] = "Use V2 Offer."

    processor = new_processor()
    processor.activate(RULES_YAML)
    version_two_path = write_json_rules(tmp_path, version_two, "v2.json")
    processor.activate(version_two_path)
    processor.rollback()
    facts = {"segment": "Unknown"}
    before = processor.evaluate(facts)
    previous_ruleset = processor._previous_ruleset

    changed_version_two = copy.deepcopy(version_two)
    changed_version_two["fallback"]["recommendation"] = {
        "code": "CHANGED_OFFER",
        "title": "Changed Offer",
    }
    changed_version_two["fallback"]["explanation"] = "Use Changed Offer."

    with pytest.raises(ValueError, match=r"version"):
        processor.activate(write_json_rules(tmp_path, changed_version_two, "changed.json"))

    assert processor.active_version == "1.0"
    assert processor.evaluate(facts) == before
    assert processor._previous_ruleset is previous_ruleset
    processor.rollback()
    assert processor.active_version == "2.0"
    assert processor.evaluate(facts)["code"] == "V2_OFFER"


def test_rule_processor_allows_presentation_only_reordering_at_same_version(
    tmp_path, canonical_config
):
    reordered = copy.deepcopy(canonical_config)
    reordered["rules"].reverse()
    reordered["supported_personas"].reverse()
    reordered["excluded_personas"].reverse()

    processor = new_processor()
    processor.activate(RULES_YAML)
    facts = {
        "segment": "VIP",
        "customer_score": 91,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 5,
    }
    before = processor.evaluate(facts)

    processor.activate(write_json_rules(tmp_path, reordered, "reordered.json"))

    assert processor.active_version == "1.0"
    assert processor.evaluate(facts) == before
    with pytest.raises(ValueError, match=r"previous"):
        processor.rollback()


def test_rule_processor_replaces_valid_version_and_rolls_back_previous_output(
    tmp_path, canonical_config
):
    updated = copy.deepcopy(canonical_config)
    updated["version"] = "2.0"
    updated["fallback"]["rule_version"] = "2.0"
    updated["fallback"]["recommendation"] = {"code": "UPDATED_OFFER", "title": "Updated Offer"}
    updated["fallback"]["explanation_template"] = "Áp dụng {recommendation.title}."
    updated["fallback"]["explanation"] = "Áp dụng Updated Offer."

    processor = new_processor()
    processor.activate(RULES_YAML)
    facts = {"segment": "Unknown"}
    previous_output = processor.evaluate(facts)

    processor.activate(write_json_rules(tmp_path, updated, "updated.json"))
    updated_output = processor.evaluate(facts)

    assert processor.active_version == "2.0"
    assert updated_output["rule_version"] == "2.0"
    assert updated_output["code"] == "UPDATED_OFFER"
    assert updated_output["title"] == "Updated Offer"
    assert updated_output["explanation"] == "Áp dụng Updated Offer."
    assert updated_output != previous_output

    invalid_config = copy.deepcopy(updated)
    invalid_config["fallback"]["rule_version"] = "wrong-version"
    invalid_path = write_json_rules(tmp_path, invalid_config, "invalid-after-update.json")
    with pytest.raises(ValueError):
        processor.activate(invalid_path)

    assert processor.active_version == "2.0"
    assert processor.evaluate(facts) == updated_output

    processor.rollback()
    assert processor.active_version == "1.0"
    assert processor.evaluate(facts) == previous_output


def test_rule_processor_rejects_rollback_without_previous_valid_ruleset():
    processor = new_processor()

    with pytest.raises(ValueError, match=r"previous"):
        processor.rollback()


def test_rule_processor_applies_mapping_change_through_versioning_without_source_change(
    tmp_path, canonical_config
):
    """S3-DATA-04: a new version may change mapping and priority via config only."""
    updated = copy.deepcopy(canonical_config)
    updated["version"] = "1.1"
    updated["fallback"]["rule_version"] = "1.1"
    find_rule(updated, "REC-VIP-001")["recommendation"] = {
        "code": "LUXURY_PACKAGE_PLUS",
        "title": "Luxury Resort Package Plus",
    }
    find_rule(updated, "REC-CHURN-001")["priority"] = 50

    facts = {
        "segment": "VIP",
        "customer_score": 91,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 5,
    }

    processor = new_processor()
    processor.activate(RULES_YAML)
    before = processor.evaluate(facts)
    assert before["code"] == "LUXURY_PACKAGE"
    assert before["rule_version"] == "1.0"

    processor.activate(write_json_rules(tmp_path, updated, "rules-1-1.json"))
    after = processor.evaluate(facts)

    assert processor.active_version == "1.1"
    assert after["code"] == "LUXURY_PACKAGE_PLUS"
    assert after["title"] == "Luxury Resort Package Plus"
    assert after["rule_id"] == "REC-VIP-001"
    assert after["rule_version"] == "1.1"

    processor.rollback()

    assert processor.active_version == "1.0"
    assert processor.evaluate(facts) == before
