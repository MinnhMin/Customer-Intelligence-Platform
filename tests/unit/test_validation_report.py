import pytest

from customer_intelligence.quality.validation_report import build_sprint2_validation_report

# Sprint 2 validation findings.
pytestmark = pytest.mark.core_dq


def _prevalidation(**overrides) -> dict:
    result = {
        "run_id": "pre-1",
        "source_run_id": "source-1",
        "status": "COMPLETE",
        "input_row_count": 2,
        "eligible_customer_ids": [1, 2],
        "eligible_count": 2,
        "excluded": [],
        "excluded_count": 0,
        "issue_summary": {},
        "carried_forward_issues": {},
    }
    result.update(overrides)
    return result


def _score_dataset_result(**overrides) -> dict:
    result = {
        "run_id": "dataset-1",
        "source_run_id": "source-1",
        "prevalidation_run_id": "pre-1",
        "status": "COMPLETE",
        "valid_count": 2,
        "quarantined_count": 0,
        "quarantined": [],
        "dataset_checksum": "sha256:dataset",
        "reproducibility_checksum": "sha256:repro",
    }
    result.update(overrides)
    return result


def _row(customer_id, **overrides) -> dict:
    result = {
        "customer_id": customer_id,
        "segment": "VIP",
        "recency_score": 5,
        "frequency_score": 4,
        "monetary_score": 4,
        "customer_score": 83,
        "engagement_score": None,
        "score_basis": "RFM_ONLY",
        "active_components": ["R", "F", "M"],
        "formula_version": "sprint2-score-rfm-v1",
    }
    result.update(overrides)
    return result


def _build(**overrides):
    inputs = {
        "prevalidation": _prevalidation(),
        "score_dataset_result": _score_dataset_result(),
        "dataset_rows": [_row(1), _row(2)],
        "reconciliation": None,
        "run_id": "validation-1",
        "actual_dataset_checksum": "sha256:dataset",
    }
    inputs.update(overrides)
    return build_sprint2_validation_report(**inputs)


def test_counts_and_partitions_reconcile_for_clean_run():
    report = _build()

    assert report["counts"] == {
        "input_row_count": 2,
        "valid_count": 2,
        "rejected_count": 0,
        "quarantined_count": 0,
    }
    assert report["counts_reconciliation"] == {
        "input_partition_balanced": True,
        "eligible_partition_balanced": True,
    }


def test_prevalidation_issue_summary_becomes_rejected_issue_group_with_owner_and_decision():
    report = _build(
        prevalidation=_prevalidation(
            eligible_customer_ids=[1],
            eligible_count=1,
            excluded=[{"customer_id": 2, "issue_types": ["negative_revenue"], "reasons": ["total_revenue is negative."]}],
            excluded_count=1,
            issue_summary={
                "negative_revenue": {
                    "count": 1,
                    "examples": [{"customer_id": 2, "field": "total_revenue", "reason": "total_revenue is negative."}],
                }
            },
        ),
        score_dataset_result=_score_dataset_result(valid_count=1, quarantined_count=1, quarantined=[
            {"customer_id": 2, "issue_types": ["negative_revenue"], "reasons": ["total_revenue is negative."]}
        ]),
        dataset_rows=[_row(1)],
    )

    group = next(g for g in report["issue_groups"] if g["issue_type"] == "negative_revenue")
    assert group["count"] == 1
    assert group["owner"]
    assert group["decision"]
    assert report["counts"]["rejected_count"] == 1
    assert report["counts"]["quarantined_count"] == 0


def test_carried_forward_booking_duplicate_becomes_issue_group():
    report = _build(
        prevalidation=_prevalidation(
            carried_forward_issues={
                "duplicate_booking_same_contribution": {
                    "count": 3,
                    "examples": [{"source_record_id": 501, "reason": "duplicate booking id"}],
                }
            }
        ),
    )

    group = next(g for g in report["issue_groups"] if g["issue_type"] == "duplicate_booking_same_contribution")
    assert group["count"] == 3
    assert "Sprint 1" in group["owner"]


def test_join_only_quarantine_excludes_customers_already_counted_by_prevalidation():
    excluded = {"customer_id": 2, "issue_types": ["negative_revenue"], "reasons": ["total_revenue is negative."]}
    joined_only = {"customer_id": 3, "issue_types": ["invalid_segment"], "reasons": ["segment must be one of the six approved values."]}
    report = _build(
        prevalidation=_prevalidation(
            eligible_customer_ids=[1, 3], eligible_count=2, excluded=[excluded], excluded_count=1, input_row_count=3,
        ),
        score_dataset_result=_score_dataset_result(
            valid_count=1, quarantined_count=2, quarantined=[excluded, joined_only],
        ),
        dataset_rows=[_row(1)],
    )

    issue_types = {g["issue_type"]: g for g in report["issue_groups"]}
    assert issue_types["invalid_segment"]["count"] == 1
    # negative_revenue must not be double counted from both the prevalidation
    # issue_summary and the carried-forward quarantine entry.
    assert "negative_revenue" not in issue_types
    assert report["counts"]["rejected_count"] == 1
    assert report["counts"]["quarantined_count"] == 1


def test_segment_distribution_includes_all_six_segments_with_zero_counts():
    report = _build(dataset_rows=[_row(1, segment="VIP"), _row(2, segment="VIP")])

    assert report["segment_distribution"] == {
        "VIP": 2,
        "High Value": 0,
        "Potential": 0,
        "New Customer": 0,
        "Inactive": 0,
        "Churn Risk": 0,
    }
    assert report["unexpected_segments"] == []


def test_unexpected_segment_value_is_flagged():
    report = _build(dataset_rows=[_row(1, segment="VIP"), _row(2, segment="Ghost Segment")])

    assert report["unexpected_segments"] == ["Ghost Segment"]


def test_score_out_of_range_is_flagged():
    report = _build(dataset_rows=[_row(1), _row(2, customer_score=150, monetary_score=9)])

    assert report["score_ranges"]["customer_score"]["out_of_range_count"] == 1
    assert report["score_ranges"]["monetary_score"]["out_of_range_count"] == 1
    assert report["score_ranges"]["recency_score"]["out_of_range_count"] == 0
    assert report["out_of_range_count"] == 2


def test_reproducibility_fields_are_carried_from_score_dataset_result():
    report = _build()

    assert report["reproducibility"]["reproducibility_checksum"] == "sha256:repro"
    assert report["reproducibility"]["dataset_checksum"] == "sha256:dataset"


def test_reconciliation_not_run_when_none_provided():
    report = _build(reconciliation=None)

    assert report["reconciliation"] == {"status": "NOT_RUN", "passed": None, "failed_checks": []}
    assert report["validation_status"] == "FAIL"
    assert report["passed"] is False


def test_reconciliation_summary_reports_failed_checks():
    report = _build(reconciliation={
        "passed": False,
        "checks": [
            {"name": "segment_distribution_vs_dataset", "passed": True},
            {"name": "vip_list_vs_dataset", "passed": False},
        ],
    })

    assert report["reconciliation"] == {
        "status": "AVAILABLE",
        "passed": False,
        "failed_checks": ["vip_list_vs_dataset"],
    }
    assert report["validation_status"] == "FAIL"


def test_validation_passes_only_when_reconciliation_passes():
    report = _build(reconciliation={"passed": True, "checks": []})

    assert report["validation_status"] == "PASS"
    assert report["passed"] is True


def test_dataset_metadata_mismatch_fails_validation_with_an_integrity_finding():
    report = _build(
        dataset_rows=[_row(1)],
        reconciliation={"passed": True, "checks": []},
        actual_dataset_checksum="sha256:actual",
    )

    assert report["validation_status"] == "FAIL"
    assert report["dataset_integrity"] == {
        "row_count_matches": False,
        "checksum_matches": False,
    }
    findings = {group["issue_type"] for group in report["issue_groups"]}
    assert {"dataset_row_count_mismatch", "dataset_checksum_mismatch"} <= findings


def test_invalid_output_rows_become_issue_groups_without_crashing():
    report = _build(
        dataset_rows=[
            _row(1, segment=None, customer_score=150),
            _row(1, segment="Ghost Segment", monetary_score=9),
        ],
        reconciliation={"passed": True, "checks": []},
    )

    assert report["validation_status"] == "FAIL"
    assert report["unexpected_segments"] == ["Ghost Segment"]
    findings = {group["issue_type"]: group for group in report["issue_groups"]}
    assert findings["null_segment"]["count"] == 1
    assert findings["invalid_segment"]["count"] == 1
    assert findings["duplicate_output_row"]["count"] == 2
    assert findings["invalid_customer_score"]["count"] == 1
    assert findings["invalid_monetary_score"]["count"] == 1


def test_rfm_only_contract_violations_fail_validation():
    report = _build(
        dataset_rows=[
            _row(
                1,
                engagement_score=2,
                score_basis="RFME",
                active_components=["R", "F", "M", "E"],
                formula_version="sprint2-score-rfme-v1",
            ),
            _row(2),
        ],
        reconciliation={"passed": True, "checks": []},
    )

    findings = {group["issue_type"] for group in report["issue_groups"]}
    assert report["validation_status"] == "FAIL"
    assert {
        "invalid_engagement_score",
        "invalid_score_basis",
        "invalid_active_components",
        "invalid_formula_version",
    } <= findings


def test_customer_id_type_and_canonical_duplicates_fail_validation():
    report = _build(
        dataset_rows=[_row(1), _row("1")],
        reconciliation={"passed": True, "checks": []},
    )

    findings = {group["issue_type"] for group in report["issue_groups"]}
    assert report["validation_status"] == "FAIL"
    assert "invalid_customer_id" in findings
    assert "duplicate_output_row" in findings


def test_mismatched_prevalidation_linkage_raises():
    with pytest.raises(ValueError, match="prevalidation_run_id"):
        _build(score_dataset_result=_score_dataset_result(prevalidation_run_id="other-run"))


def test_mismatched_source_run_id_raises():
    with pytest.raises(ValueError, match="source_run_id"):
        _build(score_dataset_result=_score_dataset_result(source_run_id="other-source"))


def test_incomplete_score_dataset_status_raises():
    with pytest.raises(ValueError, match="COMPLETE"):
        _build(score_dataset_result=_score_dataset_result(status="REJECTED"))
