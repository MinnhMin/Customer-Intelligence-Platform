import pytest

from customer_intelligence.quality.recommendation_validation_report import (
    build_recommendation_validation_report,
)

# Rule coverage and validation findings.
pytestmark = pytest.mark.core_dq


def _rule(rule_id, persona, *, enabled=True, priority=10, code=None, title=None) -> dict:
    return {
        "rule_id": rule_id,
        "enabled": enabled,
        "priority": priority,
        "persona": persona,
        "conditions": {"all": [{"field": "segment", "operator": "eq", "value": persona}]},
        "recommendation": {"code": code or f"{rule_id}_CODE", "title": title or f"{rule_id} title"},
        "explanation_template": "Gợi ý cho {segment}.",
    }


def _ruleset(**overrides) -> dict:
    result = {
        "version": "1.0",
        "supported_personas": ["VIP", "High Value", "Churn Risk", "Inactive", "Potential"],
        "excluded_personas": [
            {
                "persona": "New Customer",
                "missing_feature_definition": "customer_lifecycle_and_timezone_semantics",
            },
            {"persona": "Family", "missing_feature_definition": "family_travel_signal"},
            {"persona": "Business Traveler", "missing_feature_definition": "business_travel_signal"},
            {"persona": "Golf Lover", "missing_feature_definition": "golf_interest_signal"},
        ],
        "precedence": ["priority DESC", "rule_id ASC"],
        "rules": [_rule("R_VIP", "VIP"), _rule("R_POTENTIAL", "Potential")],
        "fallback": {
            "rule_id": "SYSTEM_FALLBACK",
            "rule_version": "1.0",
            "rank": 1,
            "evidence": {"outcome": "NO_ELIGIBLE_RULE_MATCHED", "detail": "no rule matched"},
            "recommendation": {"code": "FALLBACK_CODE", "title": "Fallback title"},
            "explanation_template": "Chưa có gợi ý cho {recommendation.title}.",
            "explanation": "Chưa có gợi ý cho Fallback title.",
        },
    }
    result.update(overrides)
    return result


def _row(customer_id, *, segment="VIP", rule_id="R_VIP", **overrides) -> dict:
    is_fallback = rule_id == "SYSTEM_FALLBACK"
    result = {
        "run_id": "rec-1",
        "customer_id": customer_id,
        "segment": segment,
        "secondary_flags": [],
        "segmentation_rule_id": "SEG_VIP",
        "segmentation_rule_version": "s2-segmentation-draft-v1",
        "customer_score": 83,
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 4,
        "formula_version": "sprint2-score-rfm-v1",
        "recommendation_code": "FALLBACK_CODE" if is_fallback else f"{rule_id}_CODE",
        "recommendation_title": "Fallback title" if is_fallback else f"{rule_id} title",
        "rank": 1,
        "rule_id": rule_id,
        "rule_version": "1.0",
        "as_of_date": "2026-07-23",
        "data_version": "sprint1",
        "evidence": {
            "outcome": "MATCHED" if rule_id != "SYSTEM_FALLBACK" else "NO_ELIGIBLE_RULE_MATCHED",
            "segment": segment,
            "detail": "no rule matched" if is_fallback else f"Rule {rule_id} matched customer.",
            "matched_conditions": [] if is_fallback else [{"field": "segment", "operator": "eq", "expected": segment, "actual": segment}],
            "missing_features": [],
        },
        "explanation": "Chưa có gợi ý cho Fallback title." if is_fallback else f"Gợi ý cho {segment}.",
    }
    result.update(overrides)
    return result


def _recommendation_result(**overrides) -> dict:
    result = {
        "run_id": "rec-1",
        "source_run_id": "source-1",
        "score_dataset_run_id": "score-1",
        "status": "COMPLETE",
        "rule_version": "1.0",
        "input_valid_count": 2,
        "output_count": 2,
        "quarantined_count": 0,
        "quarantined": [],
    }
    result.update(overrides)
    return result


def _build(**overrides):
    inputs = {
        "recommendation_result": _recommendation_result(),
        "dataset_rows": [_row(1, segment="VIP", rule_id="R_VIP"), _row(2, segment="Potential", rule_id="R_POTENTIAL")],
        "ruleset": _ruleset(),
        "run_id": "validation-rec-1",
    }
    inputs.update(overrides)
    return build_recommendation_validation_report(**inputs)


def test_counts_and_reconciliation_for_clean_run():
    report = _build()

    assert report["counts"] == {"input_valid_count": 2, "output_count": 2, "quarantined_count": 0}
    assert report["counts_reconciliation"]["input_partition_balanced"] is True
    assert report["validation_status"] == "PASS"
    assert report["passed"] is True


def test_rule_coverage_includes_zero_matched_rules_and_fallback():
    report = _build(dataset_rows=[_row(1, segment="VIP", rule_id="R_VIP")])

    coverage = {item["rule_id"]: item for item in report["rule_coverage"]}
    assert coverage["R_VIP"]["matched_count"] == 1
    assert coverage["R_POTENTIAL"]["matched_count"] == 0
    assert coverage["SYSTEM_FALLBACK"]["matched_count"] == 0
    assert coverage["R_VIP"]["matched_pct"] == 100.0


def test_persona_breakdown_covers_supported_and_excluded_personas():
    report = _build(dataset_rows=[
        _row(1, segment="VIP", rule_id="R_VIP"),
        _row(2, segment="New Customer", rule_id="SYSTEM_FALLBACK"),
    ])

    supported = {item["persona"]: item for item in report["supported_persona_breakdown"]}
    assert supported["VIP"]["customer_count"] == 1
    assert supported["VIP"]["matched_count"] == 1
    assert supported["Potential"]["customer_count"] == 0

    excluded = {item["persona"]: item for item in report["excluded_persona_breakdown"]}
    assert excluded["New Customer"]["customer_count"] == 1
    assert excluded["New Customer"]["fallback_count"] == 1
    assert excluded["New Customer"]["missing_feature_definition"] == "customer_lifecycle_and_timezone_semantics"


def test_missing_metadata_row_is_flagged():
    report = _build(dataset_rows=[
        _row(1, segment="VIP", rule_id="R_VIP", recommendation_code=""),
        _row(2, segment="Potential", rule_id="R_POTENTIAL"),
    ])

    finding = next(f for f in report["findings"] if f["issue_type"] == "missing_metadata")
    assert finding["count"] == 1
    assert report["validation_status"] == "FAIL"
    assert report["passed"] is False


def test_duplicate_customer_row_is_flagged():
    report = _build(dataset_rows=[
        _row(1, segment="VIP", rule_id="R_VIP"),
        _row(1, segment="VIP", rule_id="R_VIP"),
    ])

    finding = next(f for f in report["findings"] if f["issue_type"] == "duplicate_customer_row")
    assert finding["count"] == 2
    assert report["validation_status"] == "FAIL"


def test_invalid_fallback_shape_is_flagged_when_outcome_is_wrong():
    bad_fallback_row = _row(
        1, segment="New Customer", rule_id="SYSTEM_FALLBACK",
        evidence={
            "outcome": "MATCHED",
            "segment": "New Customer",
            "detail": "wrong outcome for fallback",
            "matched_conditions": [],
            "missing_features": [],
        },
    )
    report = _build(dataset_rows=[bad_fallback_row])

    finding = next(f for f in report["findings"] if f["issue_type"] == "invalid_fallback_shape")
    assert finding["count"] == 1
    assert report["validation_status"] == "FAIL"


def test_regular_rule_with_fallback_outcome_is_flagged():
    row = _row(1, segment="VIP", rule_id="R_VIP")
    row["evidence"]["outcome"] = "NO_ELIGIBLE_RULE_MATCHED"

    report = _build(
        recommendation_result=_recommendation_result(input_valid_count=1, output_count=1),
        dataset_rows=[row],
    )

    finding = next(f for f in report["findings"] if f["issue_type"] == "invalid_fallback_shape")
    assert finding["count"] == 1
    assert report["validation_status"] == "FAIL"


def test_invalid_rule_assignment_is_flagged_when_rule_persona_mismatches_segment():
    mismatched_row = _row(1, segment="Potential", rule_id="R_VIP")
    report = _build(dataset_rows=[mismatched_row])

    finding = next(f for f in report["findings"] if f["issue_type"] == "invalid_rule_assignment")
    assert finding["count"] == 1
    assert report["validation_status"] == "FAIL"


def test_invalid_rule_assignment_is_flagged_when_rule_id_unknown():
    unknown_rule_row = _row(1, segment="VIP", rule_id="R_GHOST")
    report = _build(dataset_rows=[unknown_rule_row])

    finding = next(f for f in report["findings"] if f["issue_type"] == "invalid_rule_assignment")
    assert finding["count"] == 1


def test_invalid_rule_assignment_is_flagged_when_matched_rule_is_disabled():
    ruleset = _ruleset(rules=[_rule("R_VIP", "VIP", enabled=False), _rule("R_POTENTIAL", "Potential")])
    row = _row(1, segment="VIP", rule_id="R_VIP")
    report = _build(ruleset=ruleset, dataset_rows=[row], recommendation_result=_recommendation_result(input_valid_count=1, output_count=1))

    finding = next(f for f in report["findings"] if f["issue_type"] == "invalid_rule_assignment")
    assert finding["count"] == 1


def test_selected_rule_must_follow_ruleset_precedence():
    ruleset = _ruleset(
        rules=[
            _rule("R_LOW", "VIP", priority=10),
            _rule("R_HIGH", "VIP", priority=20),
            _rule("R_POTENTIAL", "Potential"),
        ]
    )
    report = _build(
        ruleset=ruleset,
        recommendation_result=_recommendation_result(input_valid_count=1, output_count=1),
        dataset_rows=[_row(1, segment="VIP", rule_id="R_LOW")],
    )

    finding = next(f for f in report["findings"] if f["issue_type"] == "invalid_rule_output")
    assert finding["count"] == 1
    assert report["validation_status"] == "FAIL"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("recommendation_code", "WRONG_CODE"),
        ("recommendation_title", "Wrong title"),
        ("rank", 2),
        ("explanation", "Wrong explanation"),
    ],
)
def test_regular_rule_output_fields_must_match_ruleset(field, value):
    row = _row(1, segment="VIP", rule_id="R_VIP")
    row[field] = value

    report = _build(
        recommendation_result=_recommendation_result(input_valid_count=1, output_count=1),
        dataset_rows=[row],
    )

    finding = next(f for f in report["findings"] if f["issue_type"] == "invalid_rule_output")
    assert finding["count"] == 1


def test_quarantine_from_recommendation_result_becomes_a_finding_group():
    report = _build(
        recommendation_result=_recommendation_result(
            output_count=1, quarantined_count=1,
            quarantined=[{"customer_id": 9, "issue_types": ["missing_feature"], "reasons": ["Customer Feature Dataset has no row for the scored customer."]}],
        ),
        dataset_rows=[_row(1, segment="VIP", rule_id="R_VIP")],
    )

    finding = next(f for f in report["findings"] if f["issue_type"] == "missing_feature")
    assert finding["count"] == 1
    assert finding["owner"]
    assert finding["decision"]


def test_reconciliation_mismatch_fails_validation():
    report = _build(recommendation_result=_recommendation_result(input_valid_count=5))

    assert report["counts_reconciliation"]["input_partition_balanced"] is False
    assert report["validation_status"] == "FAIL"


def test_rule_version_mismatch_between_result_and_ruleset_raises():
    with pytest.raises(ValueError, match="rule_version"):
        _build(recommendation_result=_recommendation_result(rule_version="2.0"))


def test_incomplete_recommendation_result_status_raises():
    with pytest.raises(ValueError, match="COMPLETE"):
        _build(recommendation_result=_recommendation_result(status="REJECTED"))
