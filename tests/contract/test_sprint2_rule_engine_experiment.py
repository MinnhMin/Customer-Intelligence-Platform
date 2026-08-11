from pathlib import Path


ROOT = Path(__file__).parents[2]
DOCUMENT = ROOT / "docs" / "sprint2" / "vuong020304" / "rule_engine_experiment.md"
CONFIG = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_rules_experiment.json"
PRODUCT_BACKLOG = ROOT / "BACKLOG" / "PRODUCT_BACKLOG.md"
SPRINT_BACKLOG = ROOT / "BACKLOG" / "SPRINT_2_SEGMENTATION_INSIGHT.md"
TASK_CHECKLIST = ROOT / "BACKLOG" / "TASK_CHECKLIST.md"
DRAFT_RULES = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_rules_draft.yaml"
RULE_DEFINITION = ROOT / "docs" / "sprint2" / "vuong020304" / "segmentation_rule_definition.md"


def test_rule_engine_experiment_is_published_and_done():
    text = DOCUMENT.read_text(encoding="utf-8")

    for expected in (
        "JSON-only",
        "SEG_POTENTIAL_FALLBACK",
        "segment_customer()",
        "missing fact",
        "segmentation_rules_experiment.json",
    ):
        assert expected in text
    assert CONFIG.is_file()

    for tracker in (PRODUCT_BACKLOG, SPRINT_BACKLOG):
        line = next(
            line for line in tracker.read_text(encoding="utf-8").splitlines()
            if line.startswith("| `S2-C360-06`")
        )
        assert "rule_engine_experiment.md" in line
        assert "segmentation_rules_experiment.json" in line
        assert line.endswith("| DONE |")

    checklist = TASK_CHECKLIST.read_text(encoding="utf-8")
    line = next(line for line in checklist.splitlines() if "`S2-C360-06`" in line)
    assert line.startswith("- [x] `S2-C360-06`")
    assert "**Trạng thái:** `DONE`" in line
    assert "rule_engine_experiment.md" in line


def test_sprint2_docs_distinguish_json_experiment_from_sprint3_loader():
    expected = "S2-C360-06 delivered an isolated JSON-only experiment; generic YAML/JSON loading remains Sprint 3 scope."

    assert expected in DRAFT_RULES.read_text(encoding="utf-8")
    assert expected in RULE_DEFINITION.read_text(encoding="utf-8")
