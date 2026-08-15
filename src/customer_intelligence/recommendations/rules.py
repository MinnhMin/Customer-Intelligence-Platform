"""Load and validate the recommendation ruleset contract."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from pathlib import Path
from string import Formatter
from types import SimpleNamespace
from typing import Any, NoReturn

import yaml


class RuleConfigError(ValueError):
    """Raised when a recommendation ruleset does not meet its contract."""


class RuleEvaluationError(ValueError):
    """Raised when facts or processor state cannot be evaluated."""


class RuleProcessor:
    """Evaluate one active, validated recommendation ruleset."""

    def __init__(self) -> None:
        self._state_lock = threading.RLock()
        self._active_ruleset: dict | None = None
        self._previous_ruleset: dict | None = None

    @property
    def active_version(self) -> str | None:
        with self._state_lock:
            return self._active_ruleset["version"] if self._active_ruleset else None

    def activate(self, path: str | Path) -> None:
        # load_rules parses a fresh object per call, so the processor already
        # owns what it activates here.
        self._activate_owned(load_rules(path))

    def activate_ruleset(self, ruleset: dict) -> None:
        """Validate and activate an already-parsed ruleset.

        A pipeline that fingerprints a ruleset for its lineage record must
        evaluate from that same content; loading the file a second time here
        would leave room for fingerprinting one config and evaluating another.

        The caller keeps its own reference, so the copy is taken before
        validation: an active ruleset that still aliased caller state could be
        edited after activation, which would bypass both validation and the
        pinned production matrix.
        """
        candidate = copy.deepcopy(ruleset)
        _validate_ruleset(candidate)
        self._activate_owned(candidate)

    def _activate_owned(self, candidate: dict) -> None:
        """Activate a validated ruleset that no caller can still reach."""
        with self._state_lock:
            candidate_fingerprint = _canonical_ruleset(candidate)
            if self._active_ruleset is not None and candidate["version"] == self._active_ruleset["version"]:
                if candidate_fingerprint == _canonical_ruleset(self._active_ruleset):
                    return
                raise RuleConfigError(
                    "version: changed ruleset content requires a new version"
                )
            if (
                self._previous_ruleset is not None
                and candidate["version"] == self._previous_ruleset["version"]
                and candidate_fingerprint != _canonical_ruleset(self._previous_ruleset)
            ):
                raise RuleConfigError(
                    "version: changed ruleset content requires a new version"
                )
            self._previous_ruleset = self._active_ruleset
            self._active_ruleset = candidate

    def evaluate(self, facts: dict) -> dict:
        if not isinstance(facts, dict):
            raise RuleEvaluationError("facts: must be an object")
        with self._state_lock:
            ruleset = self._active_ruleset
            if ruleset is None:
                raise RuleEvaluationError("rules: activate a valid ruleset before evaluation")

            rules = sorted(
                ruleset["rules"],
                key=lambda rule: (-rule["priority"], rule["rule_id"]),
            )
            evaluation_trace: list[dict] = []
            missing_features: list[str] = []

            for rule in rules:
                if not rule["enabled"]:
                    evaluation_trace.append(
                        {"rule_id": rule["rule_id"], "outcome": "DISABLED"}
                    )
                    continue

                matched_conditions: list[dict] = []
                condition_missing: list[str] = []
                conditions_match = True
                for condition in rule["conditions"]["all"]:
                    field = condition["field"]
                    if field not in facts or facts[field] is None:
                        condition_missing.append(field)
                        conditions_match = False
                    elif facts[field] == condition["value"]:
                        matched_conditions.append(
                            {
                                "field": field,
                                "operator": condition["operator"],
                                "expected": condition["value"],
                                "actual": facts[field],
                            }
                        )
                    else:
                        conditions_match = False

                if condition_missing:
                    evaluation_trace.append(
                        _missing_trace(rule["rule_id"], condition_missing)
                    )
                    _extend_unique(missing_features, condition_missing)
                    continue
                if not conditions_match:
                    evaluation_trace.append(
                        {"rule_id": rule["rule_id"], "outcome": "NOT_MATCHED"}
                    )
                    continue

                explanation_missing = _missing_template_features(
                    rule["explanation_template"], facts
                )
                if explanation_missing:
                    evaluation_trace.append(
                        _missing_trace(rule["rule_id"], explanation_missing)
                    )
                    _extend_unique(missing_features, explanation_missing)
                    continue

                evaluation_trace.append(
                    {"rule_id": rule["rule_id"], "outcome": "MATCHED"}
                )
                recommendation = rule["recommendation"]
                return {
                    "rank": 1,
                    "code": recommendation["code"],
                    "title": recommendation["title"],
                    "rule_id": rule["rule_id"],
                    "rule_version": ruleset["version"],
                    "evidence": {
                        "outcome": "MATCHED",
                        "segment": facts.get("segment"),
                        "detail": f"Rule {rule['rule_id']} matched customer.",
                        "matched_conditions": matched_conditions,
                        "missing_features": [],
                    },
                    "explanation": _render_explanation(
                        rule["explanation_template"], facts, recommendation["title"]
                    ),
                    "evaluation_trace": evaluation_trace,
                }

            return _fallback_result(
                ruleset,
                facts,
                missing_features,
                evaluation_trace,
            )


    def rollback(self) -> None:
        with self._state_lock:
            if self._previous_ruleset is None:
                raise RuleEvaluationError("rules: no previous valid ruleset to rollback")
            self._active_ruleset, self._previous_ruleset = (
                self._previous_ruleset,
                self._active_ruleset,
            )


_ROOT_FIELDS = (
    "version",
    "supported_personas",
    "excluded_personas",
    "precedence",
    "rules",
    "fallback",
)
_EXCLUDED_PERSONA_FIELDS = ("persona", "missing_feature_definition")
_RULE_FIELDS = (
    "rule_id",
    "enabled",
    "priority",
    "persona",
    "conditions",
    "recommendation",
    "explanation_template",
)
_CONDITIONS_FIELDS = ("all",)
_CONDITION_FIELDS = ("field", "operator", "value")
_RECOMMENDATION_FIELDS = ("code", "title")
_FALLBACK_FIELDS = (
    "rule_id",
    "rule_version",
    "rank",
    "evidence",
    "recommendation",
    "explanation_template",
    "explanation",
)
_EVIDENCE_FIELDS = ("outcome", "detail")
_ALLOWED_TEMPLATE_FIELDS = frozenset(
    {
        "recommendation.title",
        "segment",
        "days_since_last_booking",
        "customer_score",
        "recency_score",
        "frequency_score",
        "monetary_score",
        "as_of_date",
    }
)
_EXPECTED_PRECEDENCE = ["priority DESC", "rule_id ASC"]
_EXPECTED_SUPPORTED_PERSONAS = frozenset(
    {"VIP", "High Value", "Churn Risk", "Inactive", "Potential"}
)
_EXPECTED_EXCLUDED_PERSONAS = {
    "New Customer": "customer_lifecycle_and_timezone_semantics",
    "Family": "family_travel_signal",
    "Business Traveler": "business_travel_signal",
    "Golf Lover": "golf_interest_signal",
}
_FALLBACK_RULE_ID = "SYSTEM_FALLBACK"
_PINNED_MATRIX_VERSION = "1.0"
_PINNED_PRODUCTION_MATRIX = {
    "REC-CHURN-001": {
        "priority": 600,
        "persona": "Churn Risk",
        "code": "WIN_BACK_OFFER",
        "title": "Win-back Offer",
    },
    "REC-VIP-001": {
        "priority": 500,
        "persona": "VIP",
        "code": "LUXURY_PACKAGE",
        "title": "Luxury Resort Package",
    },
    "REC-HIGH-VALUE-001": {
        "priority": 400,
        "persona": "High Value",
        "code": "PREMIUM_UPGRADE",
        "title": "Premium Stay Upgrade",
    },
    "REC-INACTIVE-001": {
        "priority": 200,
        "persona": "Inactive",
        "code": "REACTIVATION_OFFER",
        "title": "Reactivation Offer",
    },
    "REC-POTENTIAL-001": {
        "priority": 100,
        "persona": "Potential",
        "code": "DISCOVERY_OFFER",
        "title": "Discovery Offer",
    },
}


def _canonical_ruleset(ruleset: dict) -> dict:
    canonical = dict(ruleset)
    canonical["supported_personas"] = sorted(ruleset["supported_personas"])
    canonical["excluded_personas"] = sorted(
        (dict(item) for item in ruleset["excluded_personas"]),
        key=lambda item: item["persona"],
    )
    canonical["rules"] = sorted(
        (dict(rule) for rule in ruleset["rules"]),
        key=lambda rule: rule["rule_id"],
    )
    return canonical


def ruleset_fingerprint(ruleset: dict) -> str:
    """Return a SHA-256 fingerprint of a parsed ruleset's meaningful content.

    Hashing the parsed object rather than the file bytes is what makes the
    YAML source-of-truth and its JSON mirror fingerprint identically, and what
    makes a purely presentational reordering of `rules` a no-op. Any change
    that alters evaluation -- mapping, priority, persona, template, fallback,
    version -- changes the fingerprint.
    """
    canonical = _canonical_ruleset(ruleset)
    payload = json.dumps(
        canonical,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_rules(path: str | Path) -> dict:
    """Load and validate a YAML or JSON recommendation ruleset."""
    rules_path = Path(path)
    extension = rules_path.suffix.lower()
    if extension not in {".yaml", ".yml", ".json"}:
        _config_error("config", f"unsupported file extension '{rules_path.suffix}'")

    try:
        text = rules_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise RuleConfigError(f"config: unreadable file: {exc}") from exc

    try:
        config = json.loads(text) if extension == ".json" else yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        kind = "JSON" if extension == ".json" else "YAML"
        raise RuleConfigError(f"config: invalid {kind}: {exc}") from exc

    _validate_ruleset(config)
    return config


def _missing_trace(rule_id: str, missing_features: list[str]) -> dict:
    return {
        "rule_id": rule_id,
        "outcome": "NOT_EVALUATED_MISSING_FEATURE",
        "missing_features": list(dict.fromkeys(missing_features)),
    }


def _extend_unique(values: list[str], additions: list[str]) -> None:
    for value in additions:
        if value not in values:
            values.append(value)


def _missing_template_features(template: str, facts: dict) -> list[str]:
    missing: list[str] = []
    for _literal, field_name, _format_spec, _conversion in Formatter().parse(template):
        if field_name is None or field_name == "recommendation.title":
            continue
        if (field_name not in facts or facts[field_name] is None) and field_name not in missing:
            missing.append(field_name)
    return missing


def _render_explanation(template: str, facts: dict, recommendation_title: str) -> str:
    values = dict(facts)
    values["recommendation"] = SimpleNamespace(title=recommendation_title)
    try:
        return template.format_map(values)
    except (AttributeError, IndexError, KeyError, ValueError) as exc:
        raise RuleEvaluationError("explanation: could not render validated template") from exc


def _fallback_result(
    ruleset: dict,
    facts: dict,
    missing_features: list[str],
    evaluation_trace: list[dict],
) -> dict:
    fallback = ruleset["fallback"]
    recommendation = fallback["recommendation"]
    return {
        "rank": fallback["rank"],
        "code": recommendation["code"],
        "title": recommendation["title"],
        "rule_id": fallback["rule_id"],
        "rule_version": ruleset["version"],
        "evidence": {
            "outcome": fallback["evidence"]["outcome"],
            "segment": facts.get("segment"),
            "detail": fallback["evidence"]["detail"],
            "matched_conditions": [],
            "missing_features": list(missing_features),
        },
        "explanation": _render_explanation(
            fallback["explanation_template"], facts, recommendation["title"]
        ),
        "evaluation_trace": evaluation_trace,
    }


def _validate_ruleset(config: Any) -> None:
    _validate_object(config, "config", _ROOT_FIELDS)
    _validate_nonempty_string(config["version"], "version")

    supported = config["supported_personas"]
    if not isinstance(supported, list) or not supported:
        _config_error("supported_personas", "must be a non-empty list")
    supported_set: set[str] = set()
    for index, persona in enumerate(supported):
        path = f"supported_personas[{index}]"
        _validate_nonempty_string(persona, path)
        if persona in supported_set:
            _config_error(path, f"duplicate persona '{persona}'")
        supported_set.add(persona)
    if supported_set != _EXPECTED_SUPPORTED_PERSONAS:
        _config_error(
            "supported_personas",
            "must equal the canonical production persona set",
        )

    excluded = config["excluded_personas"]
    if not isinstance(excluded, list):
        _config_error("excluded_personas", "must be a list")
    excluded_set: set[str] = set()
    for index, item in enumerate(excluded):
        path = f"excluded_personas[{index}]"
        _validate_object(item, path, _EXCLUDED_PERSONA_FIELDS)
        _validate_nonempty_string(item["persona"], f"{path}.persona")
        _validate_nonempty_string(
            item["missing_feature_definition"],
            f"{path}.missing_feature_definition",
        )
        if item["persona"] in excluded_set:
            _config_error(f"{path}.persona", f"duplicate persona '{item['persona']}'")
        if item["persona"] in supported_set:
            _config_error(
                f"{path}.persona",
                "must not overlap supported_personas",
            )
        excluded_set.add(item["persona"])
    if {
        item["persona"]: item["missing_feature_definition"] for item in excluded
    } != _EXPECTED_EXCLUDED_PERSONAS:
        _config_error(
            "excluded_personas",
            "must equal the canonical production persona mapping",
        )

    precedence = config["precedence"]
    if not isinstance(precedence, list) or precedence != _EXPECTED_PRECEDENCE:
        _config_error(
            "precedence",
            "must equal ['priority DESC', 'rule_id ASC']",
        )

    rules = config["rules"]
    if not isinstance(rules, list):
        _config_error("rules", "must be a list")
    rule_ids: set[str] = set()
    for index, rule in enumerate(rules):
        path = f"rules[{index}]"
        _validate_object(rule, path, _RULE_FIELDS)
        _validate_nonempty_string(rule["rule_id"], f"{path}.rule_id")
        if rule["rule_id"] == _FALLBACK_RULE_ID:
            _config_error(f"{path}.rule_id", "must not equal 'SYSTEM_FALLBACK'")
        if rule["rule_id"] in rule_ids:
            _config_error(
                f"{path}.rule_id",
                f"duplicate rule_id '{rule['rule_id']}'",
            )
        rule_ids.add(rule["rule_id"])

        if not isinstance(rule["enabled"], bool):
            _config_error(f"{path}.enabled", "must be a boolean")
        if not isinstance(rule["priority"], int) or isinstance(rule["priority"], bool):
            _config_error(f"{path}.priority", "must be an integer")
        _validate_nonempty_string(rule["persona"], f"{path}.persona")
        if rule["persona"] in excluded_set:
            _config_error(f"{path}.persona", "must not be an excluded persona")
        if rule["persona"] not in supported_set:
            _config_error(f"{path}.persona", "must be a supported persona")
        _validate_conditions(rule["conditions"], rule["persona"], f"{path}.conditions")
        _validate_recommendation(rule["recommendation"], f"{path}.recommendation")
        _validate_template(rule["explanation_template"], f"{path}.explanation_template")

    _validate_fallback(config["fallback"], config["version"])
    _validate_pinned_production_matrix(config)


def _validate_pinned_production_matrix(config: dict) -> None:
    """Pin the released production matrix for the frozen ruleset version.

    Only the released version is pinned. A different version stays governed by
    the generic schema rules above so mapping and priority can change through
    versioning alone, without a source change.
    """
    if config["version"] != _PINNED_MATRIX_VERSION:
        return

    rules = config["rules"]
    actual_ids = {rule["rule_id"] for rule in rules}
    expected_ids = set(_PINNED_PRODUCTION_MATRIX)

    if missing := sorted(expected_ids - actual_ids):
        _config_error(
            "rules",
            f"version '{_PINNED_MATRIX_VERSION}' requires production rule(s) "
            f"{', '.join(missing)}",
        )
    if unexpected := sorted(actual_ids - expected_ids):
        _config_error(
            "rules",
            f"version '{_PINNED_MATRIX_VERSION}' does not allow rule(s) "
            f"{', '.join(unexpected)}",
        )

    for index, rule in enumerate(rules):
        expected = _PINNED_PRODUCTION_MATRIX[rule["rule_id"]]
        path = f"rules[{index}]"
        if rule["enabled"] is not True:
            _config_error(f"{path}.enabled", "must be true in the production matrix")
        if rule["priority"] != expected["priority"]:
            _config_error(f"{path}.priority", f"must equal {expected['priority']}")
        if rule["persona"] != expected["persona"]:
            _config_error(f"{path}.persona", f"must equal '{expected['persona']}'")
        if rule["recommendation"]["code"] != expected["code"]:
            _config_error(
                f"{path}.recommendation.code", f"must equal '{expected['code']}'"
            )
        if rule["recommendation"]["title"] != expected["title"]:
            _config_error(
                f"{path}.recommendation.title", f"must equal '{expected['title']}'"
            )


def _validate_conditions(conditions: Any, persona: str, path: str) -> None:
    _validate_object(conditions, path, _CONDITIONS_FIELDS)
    all_conditions = conditions["all"]
    if not isinstance(all_conditions, list) or not all_conditions:
        _config_error(f"{path}.all", "must be a non-empty list")
    for index, condition in enumerate(all_conditions):
        condition_path = f"{path}.all[{index}]"
        _validate_object(condition, condition_path, _CONDITION_FIELDS)
        _validate_nonempty_string(condition["field"], f"{condition_path}.field")
        _validate_nonempty_string(condition["operator"], f"{condition_path}.operator")
        if condition["field"] != "segment":
            _config_error(f"{condition_path}.field", "must equal 'segment'")
        if condition["operator"] != "eq":
            _config_error(f"{condition_path}.operator", "must equal 'eq'")
        if condition["value"] != persona:
            _config_error(f"{condition_path}.value", "must equal the rule persona")


def _validate_recommendation(recommendation: Any, path: str) -> None:
    _validate_object(recommendation, path, _RECOMMENDATION_FIELDS)
    _validate_nonempty_string(recommendation["code"], f"{path}.code")
    _validate_nonempty_string(recommendation["title"], f"{path}.title")


def _validate_fallback(fallback: Any, version: str) -> None:
    _validate_object(fallback, "fallback", _FALLBACK_FIELDS)
    if fallback["rule_id"] != _FALLBACK_RULE_ID:
        _config_error("fallback.rule_id", "must equal 'SYSTEM_FALLBACK'")
    _validate_nonempty_string(fallback["rule_version"], "fallback.rule_version")
    if fallback["rule_version"] != version:
        _config_error("fallback.rule_version", "must equal ruleset version")
    if not isinstance(fallback["rank"], int) or isinstance(fallback["rank"], bool):
        _config_error("fallback.rank", "must be the integer 1")
    if fallback["rank"] != 1:
        _config_error("fallback.rank", "must be the integer 1")

    _validate_object(fallback["evidence"], "fallback.evidence", _EVIDENCE_FIELDS)
    if fallback["evidence"]["outcome"] != "NO_ELIGIBLE_RULE_MATCHED":
        _config_error(
            "fallback.evidence.outcome",
            "must equal 'NO_ELIGIBLE_RULE_MATCHED'",
        )
    _validate_nonempty_string(fallback["evidence"]["detail"], "fallback.evidence.detail")
    _validate_recommendation(fallback["recommendation"], "fallback.recommendation")

    parsed = _validate_template(fallback["explanation_template"], "fallback.explanation_template")
    _validate_nonempty_string(fallback["explanation"], "fallback.explanation")
    rendered = _render_fallback_template(
        parsed,
        fallback["recommendation"]["title"],
        "fallback.explanation_template",
    )
    if fallback["explanation"] != rendered:
        _config_error(
            "fallback.explanation",
            "must equal the rendered explanation_template",
        )


def _validate_template(template: Any, path: str) -> list[tuple[str, str | None, str | None, str | None]]:
    _validate_nonempty_string(template, path)
    try:
        parsed = list(Formatter().parse(template))
    except ValueError as exc:
        _config_error(path, f"invalid template: {exc}")

    for _literal, field_name, format_spec, conversion in parsed:
        if field_name is None:
            continue
        if not field_name:
            _config_error(path, "positional placeholders are not allowed")
        if field_name not in _ALLOWED_TEMPLATE_FIELDS:
            _config_error(path, f"unknown placeholder '{field_name}'")
        if conversion is not None:
            _config_error(path, f"conversion '!{conversion}' is not allowed")
        if format_spec or _has_explicit_format_spec(template, field_name):
            _config_error(path, "format specifications are not allowed")
    return parsed


def _has_explicit_format_spec(template: str, field_name: str) -> bool:
    marker = "{" + field_name + ":"
    start = 0
    while (index := template.find(marker, start)) != -1:
        opening_braces = 0
        cursor = index - 1
        while cursor >= 0 and template[cursor] == "{":
            opening_braces += 1
            cursor -= 1
        if opening_braces % 2 == 0:
            return True
        start = index + len(marker)
    return False


def _render_fallback_template(
    parsed: list[tuple[str, str | None, str | None, str | None]],
    recommendation_title: str,
    path: str,
) -> str:
    rendered: list[str] = []
    for literal, field_name, _format_spec, _conversion in parsed:
        rendered.append(literal)
        if field_name is None:
            continue
        if field_name != "recommendation.title":
            _config_error(
                path,
                f"placeholder '{field_name}' cannot be rendered by fallback",
            )
        rendered.append(recommendation_title)
    return "".join(rendered)


def _validate_object(value: Any, path: str, fields: tuple[str, ...]) -> None:
    if not isinstance(value, dict):
        _config_error(path, "must be an object")
    allowed = set(fields)
    for field in fields:
        if field not in value:
            _config_error(f"{path}.{field}", "is required")
    for field in value:
        if field not in allowed:
            _config_error(f"{path}.{field}", "is not allowed")


def _validate_nonempty_string(value: Any, path: str) -> None:
    if not isinstance(value, str) or not value.strip():
        _config_error(path, "must be a non-empty string")


def _config_error(path: str, message: str) -> NoReturn:
    raise RuleConfigError(f"{path}: {message}")
