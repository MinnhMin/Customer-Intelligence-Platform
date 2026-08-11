"""S2-DATA-04: Sprint 2 Validation Report.

Aggregates S2-DATA-01 (pre-validation), S2-DATA-03 (Customer Score Dataset
join/quarantine) and S2-ANL-04 (reconciliation) results into one report:
count + example per issue group, six-segment distribution, score ranges,
reproducibility evidence and the dataset/API/Dashboard reconciliation
outcome. Mirrors the S1-DATA-05 Data Quality Report convention
(quality/audit.py::summarize_audit_events groups by event_type into
count + examples) so both sprints share one report shape.

Every issue group is presented already resolved: this pipeline never
silently fixes a row, so the "quyết định xử lý" (resolution decision) is the
same across issue types -- quarantine before publish, keep the reason.
"""

from collections import Counter

from customer_intelligence.customer360.scoring import FORMULA_VERSION
from customer_intelligence.dashboard.aggregations import OFFICIAL_SEGMENTS

_SCORE_COMPONENT_FIELDS = ("recency_score", "frequency_score", "monetary_score")
_SCORE_COMPONENT_RANGE = (1, 5)
_CUSTOMER_SCORE_RANGE = (0, 100)
_RFM_ACTIVE_COMPONENTS = ["R", "F", "M"]

_PREVALIDATION_OWNER = "Nguyễn Khánh Toàn (S2-DATA-01 pre-validation)"
_CARRIED_FORWARD_OWNER = "Sprint 1 (carried forward per S2-DATA-01)"
_JOIN_OWNER = "Nguyễn Khánh Toàn (S2-DATA-03 dataset join/validation)"
_OUTPUT_OWNER = "Nguyễn Khánh Toàn (S2-DATA-04 output validation)"
_RECONCILIATION_OWNER = "Nguyễn Tuấn Minh (S2-ANL-04 reconciliation)"
_QUARANTINE_DECISION = (
    "Row excluded from the Customer Score Dataset; reason retained in the "
    "quarantine/audit trail, never silently corrected."
)
_REPAIR_DECISION = "Do not treat this validation run as passing; repair the artifact and rerun validation."


def _issue_group(issue_type: str, bucket: dict, owner: str) -> dict:
    return {
        "issue_type": issue_type,
        "count": bucket.get("count", 0),
        "examples": bucket.get("examples", []),
        "owner": owner,
        "impact": f"{bucket.get('count', 0)} row(s) excluded from the Customer Score Dataset.",
        "decision": _QUARANTINE_DECISION,
    }


def _finding_group(issue_type: str, rows: list[dict], owner: str, decision: str) -> dict:
    return {
        "issue_type": issue_type,
        "count": len(rows),
        "examples": rows[:3],
        "owner": owner,
        "impact": f"{len(rows)} finding(s) prevent this validation run from passing.",
        "decision": decision,
    }


def _summarize_quarantine(rows: list[dict], *, max_examples: int = 3) -> dict[str, dict]:
    summary: dict[str, dict] = {}
    for row in rows:
        for issue_type in row.get("issue_types", []):
            bucket = summary.setdefault(issue_type, {"count": 0, "examples": []})
            bucket["count"] += 1
            if len(bucket["examples"]) < max_examples:
                bucket["examples"].append(row)
    return summary


def _in_range(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _score_range_summary(rows: list[dict], field_name: str, low: int, high: int) -> dict:
    values = [row.get(field_name) for row in rows]
    out_of_range = [value for value in values if not _in_range(value, low, high)]
    numeric_values = [value for value in values if isinstance(value, int) and not isinstance(value, bool)]
    return {
        "expected_range": [low, high],
        "observed_min": min(numeric_values) if numeric_values else None,
        "observed_max": max(numeric_values) if numeric_values else None,
        "out_of_range_count": len(out_of_range),
    }


def _is_positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _customer_id_key(value):
    """Canonicalize numeric-looking IDs for duplicate detection while validating type separately."""
    if isinstance(value, bool):
        return ("invalid", repr(value))
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            pass
    return ("invalid", repr(value))


def _reconciliation_summary(reconciliation: dict | None) -> dict:
    if reconciliation is None:
        return {"status": "NOT_RUN", "passed": None, "failed_checks": []}
    failed_checks = [
        check["name"] for check in reconciliation.get("checks", []) if not check.get("passed", False)
    ]
    return {
        "status": "AVAILABLE",
        "passed": reconciliation.get("passed"),
        "failed_checks": failed_checks,
    }


def build_sprint2_validation_report(
    prevalidation: dict,
    score_dataset_result: dict,
    dataset_rows: list[dict],
    reconciliation: dict | None,
    *,
    run_id: str,
    actual_dataset_checksum: str,
) -> dict:
    """Build the Sprint 2 Validation Report (S2-DATA-04) from already-published
    stage artifacts. Re-checks stage linkage rather than trusting it, per the
    established pattern of re-validating at every pipeline stage boundary."""
    if prevalidation.get("status") != "COMPLETE":
        raise ValueError(f"Pre-validation run {prevalidation.get('run_id')} is not COMPLETE.")
    if score_dataset_result.get("status") != "COMPLETE":
        raise ValueError(f"Score dataset run {score_dataset_result.get('run_id')} is not COMPLETE.")
    if score_dataset_result.get("prevalidation_run_id") != prevalidation.get("run_id"):
        raise ValueError("Score dataset result prevalidation_run_id does not match the supplied pre-validation run.")
    if score_dataset_result.get("source_run_id") != prevalidation.get("source_run_id"):
        raise ValueError("Score dataset result source_run_id does not match the pre-validation source_run_id.")

    excluded_rows = prevalidation.get("excluded", [])
    excluded_ids = {row.get("customer_id") for row in excluded_rows}
    join_only_quarantine = [
        row for row in score_dataset_result.get("quarantined", []) if row.get("customer_id") not in excluded_ids
    ]

    issue_groups = [
        _issue_group(issue_type, bucket, _PREVALIDATION_OWNER)
        for issue_type, bucket in sorted(prevalidation.get("issue_summary", {}).items())
    ]
    issue_groups += [
        _issue_group(issue_type, bucket, _CARRIED_FORWARD_OWNER)
        for issue_type, bucket in sorted(prevalidation.get("carried_forward_issues", {}).items())
    ]
    issue_groups += [
        _issue_group(issue_type, bucket, _JOIN_OWNER)
        for issue_type, bucket in sorted(_summarize_quarantine(join_only_quarantine).items())
    ]

    input_row_count = prevalidation.get("input_row_count", 0)
    eligible_count = len(prevalidation.get("eligible_customer_ids", []))
    valid_count = score_dataset_result.get("valid_count", len(dataset_rows))
    rejected_count = len(excluded_rows)
    quarantined_count = len(join_only_quarantine)

    segment_counts = Counter(row.get("segment") for row in dataset_rows)
    segment_distribution = {segment: segment_counts.get(segment, 0) for segment in OFFICIAL_SEGMENTS}
    null_segment_rows = [row for row in dataset_rows if row.get("segment") is None]
    invalid_segment_rows = [
        row
        for row in dataset_rows
        if row.get("segment") is not None and row.get("segment") not in OFFICIAL_SEGMENTS
    ]
    unexpected_segments = sorted({str(row.get("segment")) for row in invalid_segment_rows})

    output_issue_groups = []
    if null_segment_rows:
        output_issue_groups.append(
            _finding_group("null_segment", null_segment_rows, _OUTPUT_OWNER, _REPAIR_DECISION)
        )
    if invalid_segment_rows:
        output_issue_groups.append(
            _finding_group("invalid_segment", invalid_segment_rows, _OUTPUT_OWNER, _REPAIR_DECISION)
        )

    invalid_customer_id_rows = [
        row for row in dataset_rows if not _is_positive_int(row.get("customer_id"))
    ]
    if invalid_customer_id_rows:
        output_issue_groups.append(
            _finding_group("invalid_customer_id", invalid_customer_id_rows, _OUTPUT_OWNER, _REPAIR_DECISION)
        )

    customer_id_counts = Counter(_customer_id_key(row.get("customer_id")) for row in dataset_rows)
    duplicate_output_rows = [
        row for row in dataset_rows if customer_id_counts[_customer_id_key(row.get("customer_id"))] > 1
    ]
    if duplicate_output_rows:
        output_issue_groups.append(
            _finding_group("duplicate_output_row", duplicate_output_rows, _OUTPUT_OWNER, _REPAIR_DECISION)
        )

    score_ranges = {
        field_name: _score_range_summary(dataset_rows, field_name, *_SCORE_COMPONENT_RANGE)
        for field_name in _SCORE_COMPONENT_FIELDS
    }
    score_ranges["customer_score"] = _score_range_summary(dataset_rows, "customer_score", *_CUSTOMER_SCORE_RANGE)
    out_of_range_count = sum(field_summary["out_of_range_count"] for field_summary in score_ranges.values())
    for field_name, (low, high) in {
        **{field_name: _SCORE_COMPONENT_RANGE for field_name in _SCORE_COMPONENT_FIELDS},
        "customer_score": _CUSTOMER_SCORE_RANGE,
    }.items():
        invalid_rows = [
            row for row in dataset_rows if not _in_range(row.get(field_name), low, high)
        ]
        if invalid_rows:
            output_issue_groups.append(
                _finding_group(
                    f"invalid_{field_name}", invalid_rows, _OUTPUT_OWNER, _REPAIR_DECISION
                )
            )

    contract_checks = {
        "invalid_engagement_score": [
            row for row in dataset_rows if row.get("engagement_score") is not None
        ],
        "invalid_score_basis": [
            row for row in dataset_rows if row.get("score_basis") != "RFM_ONLY"
        ],
        "invalid_active_components": [
            row for row in dataset_rows if row.get("active_components") != _RFM_ACTIVE_COMPONENTS
        ],
        "invalid_formula_version": [
            row for row in dataset_rows if row.get("formula_version") != FORMULA_VERSION
        ],
    }
    for issue_type, invalid_rows in contract_checks.items():
        if invalid_rows:
            output_issue_groups.append(
                _finding_group(issue_type, invalid_rows, _OUTPUT_OWNER, _REPAIR_DECISION)
            )

    dataset_integrity = {
        "row_count_matches": score_dataset_result.get("valid_count") == len(dataset_rows),
        "checksum_matches": score_dataset_result.get("dataset_checksum") == actual_dataset_checksum,
    }
    if not dataset_integrity["row_count_matches"]:
        output_issue_groups.append(
            _finding_group(
                "dataset_row_count_mismatch",
                [{"reported": score_dataset_result.get("valid_count"), "actual": len(dataset_rows)}],
                _OUTPUT_OWNER,
                _REPAIR_DECISION,
            )
        )
    if not dataset_integrity["checksum_matches"]:
        output_issue_groups.append(
            _finding_group(
                "dataset_checksum_mismatch",
                [{"reported": score_dataset_result.get("dataset_checksum"), "actual": actual_dataset_checksum}],
                _OUTPUT_OWNER,
                _REPAIR_DECISION,
            )
        )

    reconciliation_summary = _reconciliation_summary(reconciliation)
    if reconciliation_summary["passed"] is not True:
        output_issue_groups.append(
            _finding_group(
                "reconciliation_not_passed",
                [{"status": reconciliation_summary["status"], "failed_checks": reconciliation_summary["failed_checks"]}],
                _RECONCILIATION_OWNER,
                "Run and pass S2-ANL-04 reconciliation before approving this validation report.",
            )
        )

    counts_reconciliation = {
        "input_partition_balanced": input_row_count == valid_count + rejected_count + quarantined_count,
        "eligible_partition_balanced": eligible_count == valid_count + quarantined_count,
    }
    passed = (
        all(dataset_integrity.values())
        and all(counts_reconciliation.values())
        and not output_issue_groups
    )

    return {
        "run_id": run_id,
        "source_run_id": prevalidation.get("source_run_id"),
        "prevalidation_run_id": prevalidation.get("run_id"),
        "score_dataset_run_id": score_dataset_result.get("run_id"),
        "status": "COMPLETE",
        "validation_status": "PASS" if passed else "FAIL",
        "passed": passed,
        "counts": {
            "input_row_count": input_row_count,
            "valid_count": valid_count,
            "rejected_count": rejected_count,
            "quarantined_count": quarantined_count,
        },
        "counts_reconciliation": counts_reconciliation,
        "issue_groups": issue_groups + output_issue_groups,
        "segment_distribution": segment_distribution,
        "unexpected_segments": unexpected_segments,
        "score_ranges": score_ranges,
        "out_of_range_count": out_of_range_count,
        "dataset_integrity": dataset_integrity,
        "reproducibility": {
            "reproducibility_checksum": score_dataset_result.get("reproducibility_checksum"),
            "dataset_checksum": score_dataset_result.get("dataset_checksum"),
        },
        "reconciliation": reconciliation_summary,
    }
