import json
import re
from pathlib import Path

import yaml

import pytest

# Rule document against the runtime ruleset.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
DOCUMENT = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rule_document_v1.md"
RULES_YAML = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"
RULES_JSON = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.json"
RUNTIME_RULES = ROOT / "src" / "customer_intelligence" / "recommendations" / "recommendation_rules_v1.yaml"
TRACKERS = (
    ROOT / "BACKLOG" / "PRODUCT_BACKLOG.md",
    ROOT / "BACKLOG" / "SPRINT_3_RECOMMENDATION_API.md",
    ROOT / "BACKLOG" / "TASK_CHECKLIST.md",
)


def _ruleset():
    return yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))


def _document():
    return DOCUMENT.read_text(encoding="utf-8")


def test_yaml_and_json_are_equivalent():
    assert _ruleset() == json.loads(RULES_JSON.read_text(encoding="utf-8"))


def test_documentation_ruleset_matches_runtime_ruleset():
    assert _ruleset() == yaml.safe_load(RUNTIME_RULES.read_text(encoding="utf-8"))


def test_document_and_release_trackers_mark_s3_doc_02_done():
    assert "| **Trạng thái** | `DONE` |" in _document()

    for tracker in TRACKERS:
        row = next(
            line
            for line in tracker.read_text(encoding="utf-8").splitlines()
            if line.startswith(("| `S3-DOC-02`", "- [x] `S3-DOC-02`"))
        )

        assert "[Rule Document v1.0](../docs/sprint3/vuong020304/recommendation_rule_document_v1.md)" in row
        assert "(../tests/contract/test_sprint3_rule_document.py)" in row
        assert "DONE" in row


def test_document_covers_every_production_rule():
    text = _document()

    for rule in _ruleset()["rules"]:
        assert rule["rule_id"] in text
        assert rule["persona"] in text
        assert rule["recommendation"]["code"] in text
        assert rule["recommendation"]["title"] in text


def test_document_matches_disjoint_canonical_persona_partition():
    text = _document()
    ruleset = _ruleset()
    supported = set(ruleset["supported_personas"])
    excluded = {item["persona"] for item in ruleset["excluded_personas"]}

    assert supported.isdisjoint(excluded)
    for persona in supported | excluded:
        assert persona in text
    for item in ruleset["excluded_personas"]:
        assert item["missing_feature_definition"] in text


def test_document_states_operator_precedence_fallback_and_evaluation_semantics():
    text = _document()

    for value in (
        "`segment`",
        "`eq`",
        "priority DESC",
        "rule_id ASC",
        "SYSTEM_FALLBACK",
        "GENERAL_OFFER",
        "NO_ELIGIBLE_RULE_MATCHED",
        "NOT_EVALUATED_MISSING_FEATURE",
        "Malformed configuration",
        "reject",
        "tiếp tục xét rule kế tiếp",
    ):
        assert value in text


def test_document_states_version_reload_and_rollback():
    text = _document().lower()

    for value in ("version", "reload", "rollback", "last-valid"):
        assert value in text


def test_every_relative_link_in_document_resolves():
    for target in re.findall(r"\]\(([^)]+)\)", _document()):
        target = target.split("#", 1)[0]
        if not target or target.startswith(("#", "http://", "https://")):
            continue
        assert (DOCUMENT.parent / target).exists(), f"Link hỏng: {target}"
