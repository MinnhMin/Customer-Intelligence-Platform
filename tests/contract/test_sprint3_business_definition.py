import re
from pathlib import Path

import yaml

import pytest

# Business meaning of every published field.
pytestmark = pytest.mark.core_dq


ROOT = Path(__file__).parents[2]
DOCUMENT = ROOT / "docs" / "sprint3" / "vuong020304" / "business_definition_v1.md"
API_SPEC = ROOT / "docs" / "sprint3" / "minh" / "customer_intelligence_api_v1_draft.md"
CONTRACT = ROOT / "team-c-api-contract" / "openapi.yaml"
TRACKERS = (
    ROOT / "BACKLOG" / "PRODUCT_BACKLOG.md",
    ROOT / "BACKLOG" / "SPRINT_3_RECOMMENDATION_API.md",
    ROOT / "BACKLOG" / "TASK_CHECKLIST.md",
)
SECTIONS = {
    "envelope": "## 2. Envelope dùng chung",
    "summary": "## 3. Summary",
    "insight": "## 4. Insight",
    "recommendation": "## 5. Recommendation",
}
RESPONSES = {
    "summary": "SummaryResponse",
    "insight": "InsightResponse",
    "recommendation": "RecommendationResponse",
}
REQUIRED_CONCEPTS = (
    "summary",
    "insight",
    "recommendation",
    "persona",
    "recommendation code",
    "rank",
    "evidence",
    "explanation",
    "segment",
    "score",
    "feature",
    "as-of date",
    "version",
)


def _contract():
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


def _document():
    return DOCUMENT.read_text(encoding="utf-8")


def _resolve(contract, schema):
    while "$ref" in schema:
        node = contract
        for part in schema["$ref"].removeprefix("#/").split("/"):
            node = node[part]
        schema = node
    return schema


def _field_paths(contract, schema, prefix):
    schema = _resolve(contract, schema)
    paths = []
    for name, child in schema.get("properties", {}).items():
        path = f"{prefix}.{name}"
        paths.append(path)
        child = _resolve(contract, child)
        if child.get("type") == "array":
            paths.extend(_field_paths(contract, child["items"], f"{path}[]"))
        elif "properties" in child:
            paths.extend(_field_paths(contract, child, path))
    return paths


def _section(text, heading):
    start = text.index(heading)
    next_heading = text.find("\n## ", start + len(heading))
    return text[start : next_heading if next_heading != -1 else None]


def _dictionary_row(section, path):
    match = re.search(rf"^\| `{re.escape(path)}` \|.*$", section, re.MULTILINE)
    assert match, f"Dictionary thiếu dòng cho {path}"
    return match.group(0)


def _tracker_row(tracker):
    return next(
        line
        for line in tracker.read_text(encoding="utf-8").splitlines()
        if line.startswith(("| `S3-DOC-03`", "- [ ] `S3-DOC-03`", "- [x] `S3-DOC-03`"))
    )


def test_document_has_the_required_sections():
    text = _document()
    for heading in SECTIONS.values():
        assert heading in text, f"Business Definition thiếu mục {heading}"


def test_document_covers_every_contract_field_in_its_section():
    contract = _contract()
    text = _document()

    envelope = _section(text, SECTIONS["envelope"])
    for path in _field_paths(contract, contract["components"]["schemas"]["Meta"], "meta"):
        _dictionary_row(envelope, path)
    for path in _field_paths(contract, contract["components"]["schemas"]["ApiError"], "error"):
        _dictionary_row(envelope, path)

    for name, response_name in RESPONSES.items():
        response = contract["components"]["schemas"][response_name]
        data_schema = _resolve(contract, response["properties"]["data"])
        section = _section(text, SECTIONS[name])
        for path in _field_paths(contract, data_schema, "data"):
            _dictionary_row(section, path)


def test_document_states_required_business_semantics():
    text = _document()
    normalized = " ".join(text.lower().split())

    for concept in REQUIRED_CONCEPTS:
        assert concept in normalized, f"Business Definition thiếu khái niệm {concept}"
    for value in (
        "SYSTEM_FALLBACK",
        "NO_ELIGIBLE_RULE_MATCHED",
        "GENERAL_OFFER",
        "RFM_ONLY",
        "engagement_score = null",
        "error = null",
        "data = null",
        "Marketing",
        "CRM",
        "Team C",
    ):
        assert value.lower() in normalized, f"Business Definition thiếu {value}"

    assert "segment.rule_version" in normalized
    assert "meta.rule_version" in normalized
    assert "segmentation" in normalized
    assert "active recommendation ruleset" in normalized
    for section_name, path, meta_path in (
        ("summary", "data.primary_recommendation.rule_version", "meta.rule_version"),
        ("insight", "data.as_of_date", "meta.as_of_date"),
        ("insight", "data.data_version", "meta.data_version"),
        ("insight", "data.rule_version", "meta.rule_version"),
        ("recommendation", "data.recommendations[].rule_version", "meta.rule_version"),
        ("recommendation", "data.as_of_date", "meta.as_of_date"),
        ("recommendation", "data.data_version", "meta.data_version"),
        ("recommendation", "data.rule_version", "meta.rule_version"),
    ):
        row = _dictionary_row(_section(text, SECTIONS[section_name]), path)
        assert f"Bằng `{meta_path}`" in row, f"{path} phải bằng {meta_path}"
    assert "fallback là response thành công http `200`" in normalized
    assert "không phải rule match" in normalized
    assert "response lỗi" in normalized and "có thể là `null`" in normalized


def test_v1_metadata_removal_is_reserved_for_v2():
    for path in (DOCUMENT, API_SPEC):
        normalized = " ".join(path.read_text(encoding="utf-8").lower().split())
        assert "metadata response-level" in normalized
        assert "chỉ thực hiện trong `/v2`" in normalized


def test_document_links_resolve_and_trackers_reference_the_reviewable_artifact():
    text = _document()
    for target in re.findall(r"\]\(([^)]+)\)", text):
        target = target.split("#", 1)[0]
        if target and not target.startswith(("#", "http://", "https://")):
            assert (DOCUMENT.parent / target).exists(), f"Link hỏng: {target}"

    rows = [_tracker_row(tracker) for tracker in TRACKERS]
    for row in rows:
        assert "business_definition_v1.md" in row
        assert "test_sprint3_business_definition.py" in row

    statuses = set()
    for row in rows:
        match = re.search(r"\b(REVIEW|DONE)\b", row)
        assert match, f"Trạng thái không hợp lệ: {row}"
        statuses.add(match.group(1))
    assert len(statuses) == 1, f"Tracker lệch trạng thái: {rows}"
    checklist = rows[-1]
    if statuses.pop() == "DONE":
        assert checklist.startswith("- [x]")
    else:
        assert checklist.startswith("- [ ]")
