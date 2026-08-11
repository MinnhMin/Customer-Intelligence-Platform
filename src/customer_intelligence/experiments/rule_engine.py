"""JSON-only, isolated rule-engine experiment for S2-C360-06."""

import json
from string import Formatter
from pathlib import Path
from typing import NoReturn


_ROOT_FIELDS = {"version", "precedence", "rules", "fallback"}
_RULE_FIELDS = {"segment", "conditions", "explanation_template"}
_FALLBACK_FIELDS = {"rule_id", "segment", "explanation_template"}
_OPERATORS = {"eq", "gt", "gte", "lte", "is_null"}


class RuleConfigError(ValueError):
    """Raised when a JSON rule configuration does not meet the experiment schema."""


class RuleEvaluationError(ValueError):
    """Raised when supplied facts cannot evaluate a valid configured rule."""


def load_rule_config(path: str | Path) -> dict:
    """Load and validate a complete JSON rule configuration."""
    try:
        config = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonstandard_constant,
        )
    except (OSError, ValueError) as exc:
        raise RuleConfigError(f"config: invalid JSON: {exc}") from exc
    _validate_config(config)
    return config


def evaluate_rules(config: dict, facts: dict) -> dict:
    """Return the first configured matching rule, or the configured fallback."""
    _validate_config(config)
    if not isinstance(facts, dict):
        raise RuleEvaluationError("facts: must be an object")

    for rule_id in config["precedence"]:
        rule = config["rules"][rule_id]
        if all(
            _matches(condition, facts, f"rules.{rule_id}.conditions[{index}]")
            for index, condition in enumerate(rule["conditions"])
        ):
            return _result(rule_id, rule, config["version"], facts, f"rules.{rule_id}")

    fallback = config["fallback"]
    return _result(
        fallback["rule_id"], fallback, config["version"], facts, "fallback"
    )


def _validate_config(config) -> None:
    _validate_object(config, "config", _ROOT_FIELDS)
    _validate_nonempty_string(config["version"], "config.version")

    precedence = config["precedence"]
    if not isinstance(precedence, list) or not precedence:
        _config_error("precedence", "must be a non-empty array")
    for index, rule_id in enumerate(precedence):
        _validate_nonempty_string(rule_id, f"precedence[{index}]")
        if rule_id in precedence[:index]:
            _config_error(f"precedence[{index}]", f"duplicate rule_id '{rule_id}'")

    rules = config["rules"]
    if not isinstance(rules, dict):
        _config_error("rules", "must be an object")
    for rule_id in precedence:
        if rule_id not in rules:
            _config_error(f"rules.{rule_id}", "missing rule")
    for rule_id in rules:
        if rule_id not in precedence:
            _config_error(f"rules.{rule_id}", "not declared in precedence")
        _validate_rule(rules[rule_id], f"rules.{rule_id}")

    _validate_object(config["fallback"], "fallback", _FALLBACK_FIELDS)
    for field in _FALLBACK_FIELDS:
        _validate_nonempty_string(config["fallback"][field], f"fallback.{field}")
    _validate_template(config["fallback"]["explanation_template"], "fallback.explanation_template")
    if config["fallback"]["rule_id"] in precedence:
        _config_error("fallback.rule_id", "must not duplicate a precedence rule_id")


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key '{key}'")
        result[key] = value
    return result


def _reject_nonstandard_constant(value: str) -> NoReturn:
    raise ValueError(f"non-standard JSON constant '{value}'")


def _validate_rule(rule, path: str) -> None:
    _validate_object(rule, path, _RULE_FIELDS)
    _validate_nonempty_string(rule["segment"], f"{path}.segment")
    _validate_nonempty_string(rule["explanation_template"], f"{path}.explanation_template")
    _validate_template(rule["explanation_template"], f"{path}.explanation_template")
    conditions = rule["conditions"]
    if not isinstance(conditions, list) or not conditions:
        _config_error(f"{path}.conditions", "must be a non-empty array")
    for index, condition in enumerate(conditions):
        _validate_condition(condition, f"{path}.conditions[{index}]")


def _validate_condition(condition, path: str) -> None:
    if not isinstance(condition, dict):
        _config_error(path, "must be an object")
    required = {"field", "operator"}
    operator = condition.get("operator")
    if operator != "is_null":
        required.add("value")
    _validate_object(condition, path, required)
    _validate_nonempty_string(condition["field"], f"{path}.field")
    _validate_nonempty_string(condition["operator"], f"{path}.operator")
    if condition["operator"] not in _OPERATORS:
        _config_error(f"{path}.operator", f"unsupported operator '{condition['operator']}'")


def _validate_object(value, path: str, fields: set[str]) -> None:
    if not isinstance(value, dict):
        _config_error(path, "must be an object")
    for field in fields:
        if field not in value:
            _config_error(f"{path}.{field}", "is required")
    for field in value:
        if field not in fields:
            _config_error(f"{path}.{field}", "is not allowed")


def _validate_nonempty_string(value, path: str) -> None:
    if not isinstance(value, str) or not value.strip():
        _config_error(path, "must be a non-empty string")


def _validate_template(template: str, path: str) -> None:
    try:
        fields = list(Formatter().parse(template))
    except ValueError as exc:
        _config_error(path, f"invalid template: {exc}")
    for _, field_name, _, _ in fields:
        if field_name is not None and not field_name.isidentifier():
            _config_error(path, f"placeholder '{field_name}' must be an identifier")


def _matches(condition: dict, facts: dict, path: str) -> bool:
    field = condition["field"]
    if field not in facts:
        raise RuleEvaluationError(f"{path}.field: missing fact '{field}'")
    actual = facts[field]
    operator = condition["operator"]
    if operator == "is_null":
        return actual is None

    expected = condition["value"]
    try:
        if operator == "eq":
            return actual == expected
        if operator == "gt":
            return actual > expected
        if operator == "gte":
            return actual >= expected
        return actual <= expected
    except TypeError as exc:
        raise RuleEvaluationError(f"{path}: cannot compare fact '{field}'") from exc


def _result(rule_id: str, rule: dict, version: str, facts: dict, path: str) -> dict:
    try:
        explanation = rule["explanation_template"].format(**facts)
    except KeyError as exc:
        raise RuleEvaluationError(
            f"{path}.explanation_template: missing fact '{exc.args[0]}'"
        ) from exc
    except (IndexError, ValueError) as exc:
        raise RuleEvaluationError(f"{path}.explanation_template: invalid template") from exc
    return {
        "rule_id": rule_id,
        "rule_version": version,
        "segment": rule["segment"],
        "explanation": explanation,
    }


def _config_error(path: str, message: str) -> NoReturn:
    raise RuleConfigError(f"{path}: {message}")
