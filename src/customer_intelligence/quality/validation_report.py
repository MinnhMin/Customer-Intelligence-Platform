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

from customer_intelligence.dashboard.aggregations import OFFICIAL_SEGMENTS

_SCORE_COMPONENT_FIELDS = ("recency_score", "frequency_score", "monetary_score")
_SCORE_COMPONENT_RANGE = (1, 5)
_CUSTOMER_SCORE_RANGE = (0, 100)

_PREVALIDATION_OWNER = "Nguyễn Khánh Toàn (S2-DATA-01 pre-validation)"
_CARRIED_FORWARD_OWNER = "Sprint 1 (carried forward per S2-DATA-01)"
_JOIN_OWNER = "Nguyễn Khánh Toàn (S2-DATA-03 dataset join/validation)"
_QUARANTINE_DECISION = (
    "Row excluded from the Customer Score Dataset; reason retained in the "
    "quarantine/audit trail, never silently corrected."
)


def _issue_group(issue_type: str, bucket: dict, owner: str) -> dict:
    return {
        "issue_type": issue_type,
        "count": bucket.get("count", 0),
        "examples": bucket.get("examples", []),
        "owner": owner,
        "impact": f"{bucket.get('count', 0)} row(s) excluded from the Customer Score Dataset.",
        "decision": _QUARANTINE_DECISION,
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
) -> dict:
    """Build the Sprint 2 Validation Report (S2-DATA-04) from already-published
    stage artifacts. Re-checks stage linkage rather than trusting it, per the
    established pattern of re-validating at every pipeline stage boundary."""
    if score_dataset_result.get("status") != "COMPLETE":
        raise ValueError(f"Score dataset run {score_dataset_result.get('run_id')} is not COMPLETE.")
    if score_dataset_result.get("prevalidation_run_id") != prevalidation.get("run_id"):
        raise ValueError("Score dataset result prevalidation_run_id does not match the supplied pre-validation run.")
    if score_dataset_result.get("source_run_id") != prevalidation.get("source_run_id"):
        raise ValueError("Score dataset result source_run_id does not match the pre-validation source_run_id.")

    excluded_ids = {row.get("customer_id") for row in prevalidation.get("excluded", [])}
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
    rejected_count = len(excluded_ids)
    quarantined_count = len(join_only_quarantine)

    segment_counts = Counter(row.get("segment") for row in dataset_rows)
    segment_distribution = {segment: segment_counts.get(segment, 0) for segment in OFFICIAL_SEGMENTS}
    unexpected_segments = sorted(
        segment for segment in segment_counts if segment not in OFFICIAL_SEGMENTS
    )

    score_ranges = {
        field_name: _score_range_summary(dataset_rows, field_name, *_SCORE_COMPONENT_RANGE)
        for field_name in _SCORE_COMPONENT_FIELDS
    }
    score_ranges["customer_score"] = _score_range_summary(dataset_rows, "customer_score", *_CUSTOMER_SCORE_RANGE)
    out_of_range_count = sum(field_summary["out_of_range_count"] for field_summary in score_ranges.values())

    return {
        "run_id": run_id,
        "source_run_id": prevalidation.get("source_run_id"),
        "prevalidation_run_id": prevalidation.get("run_id"),
        "score_dataset_run_id": score_dataset_result.get("run_id"),
        "status": "COMPLETE",
        "counts": {
            "input_row_count": input_row_count,
            "valid_count": valid_count,
            "rejected_count": rejected_count,
            "quarantined_count": quarantined_count,
        },
        "counts_reconciliation": {
            "input_partition_balanced": input_row_count == valid_count + rejected_count + quarantined_count,
            "eligible_partition_balanced": eligible_count == valid_count + quarantined_count,
        },
        "issue_groups": issue_groups,
        "segment_distribution": segment_distribution,
        "unexpected_segments": unexpected_segments,
        "score_ranges": score_ranges,
        "out_of_range_count": out_of_range_count,
        "reproducibility": {
            "reproducibility_checksum": score_dataset_result.get("reproducibility_checksum"),
            "dataset_checksum": score_dataset_result.get("dataset_checksum"),
        },
        "reconciliation": _reconciliation_summary(reconciliation),
    }
