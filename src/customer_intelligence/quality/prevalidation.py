from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from customer_intelligence.quality.audit import build_audit_event

# feature_dataset_contract.md section 3: the only columns marked "Không NULL".
_REQUIRED_FIELDS = ("customer_id", "as_of_date", "data_version")
_REVENUE_FIELDS = ("total_revenue", "avg_spending")
_INVALID = object()


@dataclass
class PreValidationResult:
    eligible_customer_ids: list[int] = field(default_factory=list)
    excluded: list[dict] = field(default_factory=list)
    audit_events: list[dict] = field(default_factory=list)


def _parse_decimal(raw_value):
    if raw_value is None:
        return None
    try:
        return Decimal(str(raw_value))
    except InvalidOperation:
        return _INVALID


def run_prevalidation(feature_rows: list[dict], *, run_id: str) -> PreValidationResult:
    """S2-DATA-01: gate the Sprint 1 Customer Feature Dataset before it feeds
    S2-DATA-02 (scoring) and S2-C360-03 (segmentation). Re-checks the dataset
    as an external input at this pipeline boundary rather than trusting
    Sprint 1's own checks blindly -- see BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md.

    "Booking trùng" is checked at the grain the Feature Dataset itself
    exposes: feature_dataset_contract.md section 1 defines the logical key
    as (customer_id, as_of_date), so more than one row for the same
    customer_id already violates that key. Sprint 1's own booking-level dedup
    runs upstream in quality/checks.py; its Data Quality Report only keeps up
    to 3 examples per issue type (quality/audit.py:summarize_audit_events),
    so it can't reliably hand back a full affected-customer_id list to this
    stage -- re-deriving duplication from the Feature Dataset avoids relying
    on that truncated summary.
    """
    customer_id_counts: dict = {}
    for row in feature_rows:
        cid = row.get("customer_id")
        customer_id_counts[cid] = customer_id_counts.get(cid, 0) + 1

    events: list[dict] = []
    excluded: list[dict] = []
    eligible: list[int] = []

    for row in feature_rows:
        customer_id = row.get("customer_id")
        row_events: list[dict] = []

        for field_name in _REQUIRED_FIELDS:
            if row.get(field_name) in (None, ""):
                row_events.append(build_audit_event(
                    run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                    event_type="missing_required_feature", event_category="data_quality_issue",
                    field_name=field_name, raw_value=row.get(field_name), action="row_quarantine",
                    reason=f"Required field '{field_name}' is missing from the Feature Dataset row.",
                ))

        if customer_id is not None and customer_id_counts.get(customer_id, 0) > 1:
            row_events.append(build_audit_event(
                run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                event_type="duplicate_feature_row", event_category="data_quality_issue",
                field_name="customer_id", raw_value=customer_id, action="row_quarantine",
                reason="customer_id appears more than once in the Feature Dataset for this "
                       "as_of_date; violates the (customer_id, as_of_date) logical key.",
            ))

        for revenue_field in _REVENUE_FIELDS:
            raw_value = row.get(revenue_field)
            parsed = _parse_decimal(raw_value)
            if parsed is _INVALID:
                row_events.append(build_audit_event(
                    run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                    event_type="invalid_revenue_format", event_category="data_quality_issue",
                    field_name=revenue_field, raw_value=raw_value, action="row_quarantine",
                    reason=f"{revenue_field} could not be parsed as a decimal number.",
                ))
            elif parsed is not None and parsed < 0:
                row_events.append(build_audit_event(
                    run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                    event_type="negative_revenue", event_category="data_quality_issue",
                    field_name=revenue_field, raw_value=raw_value, action="row_quarantine",
                    reason=f"{revenue_field} is negative.",
                ))

        events.extend(row_events)
        if row_events:
            excluded.append({
                "customer_id": customer_id,
                "issue_types": sorted({e["event_type"] for e in row_events}),
                "reasons": [e["reason"] for e in row_events],
            })
        else:
            eligible.append(customer_id)

    return PreValidationResult(eligible_customer_ids=eligible, excluded=excluded, audit_events=events)
