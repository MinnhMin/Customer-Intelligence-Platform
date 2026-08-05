from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from customer_intelligence.quality.audit import build_audit_event
from customer_intelligence.quality.feature_validation import feature_metric_issues

# feature_dataset_contract.md section 3: fields that must never be JSON null.
# total_revenue is included even though its own "no data" default is the
# *string* "0" (produced unconditionally by customer360/metrics.py) --
# an actual null there is a malformed row, not "no revenue".
_REQUIRED_FIELDS = ("customer_id", "as_of_date", "data_version", "booking_count", "total_revenue")
# These fields may be null for customers without bookings, but their presence is
# required because segmentation reads each one.
_REQUIRED_NULLABLE_FIELDS = ("avg_spending", "last_booking_date", "days_since_last_booking")
# Checked for negative/unparseable values regardless of required-ness;
# avg_spending is the only one allowed to be null (no paid booking).
_REVENUE_FIELDS = ("total_revenue", "avg_spending")
_INVALID = object()

# Sprint 1 booking-level dedup event types (quality/checks.py) carried
# forward for visibility -- these bookings are already excluded/deduped in
# the Feature Dataset by the time it reaches this stage, so they don't
# trigger a new exclusion here; they're surfaced so the Sprint 2 Validation
# Report doesn't lose the audit trail.
_BOOKING_DUPLICATE_EVENT_TYPES = ("duplicate_booking_same_contribution", "duplicate_booking_conflicting")


@dataclass
class PreValidationResult:
    eligible_customer_ids: list[int] = field(default_factory=list)
    excluded: list[dict] = field(default_factory=list)
    audit_events: list[dict] = field(default_factory=list)
    carried_forward_issues: dict = field(default_factory=dict)
    batch_rejected: bool = False
    batch_rejection_reason: str | None = None


def _parse_decimal(raw_value):
    if raw_value is None:
        return None
    try:
        return Decimal(str(raw_value))
    except InvalidOperation:
        return _INVALID


def run_prevalidation(
    feature_rows: list[dict], *, run_id: str, source_issue_summary: dict | None = None,
) -> PreValidationResult:
    """S2-DATA-01: gate the Sprint 1 Customer Feature Dataset before it feeds
    S2-DATA-02 (scoring) and S2-C360-03 (segmentation). Re-checks the dataset
    as an external input at this pipeline boundary rather than trusting
    Sprint 1's own checks blindly -- see BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md.

    `source_issue_summary` is Sprint 1's `data_quality_report.json`
    `issue_summary` (per source_run_id) -- used to carry forward
    duplicate-booking counts/examples so "booking trùng" is reported using
    Sprint 1's own detection, not re-derived.

    Rows are deduplicated on the (customer_id, as_of_date) logical key per
    feature_dataset_contract.md section 1, not customer_id alone. A batch
    mixing more than one as_of_date is not a per-row issue -- it means the
    input isn't a single coherent snapshot, so the whole batch is rejected.
    """
    distinct_as_of_dates = {row.get("as_of_date") for row in feature_rows}
    if len(distinct_as_of_dates) > 1:
        reason = (
            f"Feature Dataset batch contains {len(distinct_as_of_dates)} distinct as_of_date "
            f"values ({sorted(v for v in distinct_as_of_dates if v is not None)}); a single "
            "pre-validation run must operate on one snapshot."
        )
        return PreValidationResult(batch_rejected=True, batch_rejection_reason=reason)

    key_counts: dict = {}
    for row in feature_rows:
        key = (row.get("customer_id"), row.get("as_of_date"))
        key_counts[key] = key_counts.get(key, 0) + 1

    events: list[dict] = []
    excluded: list[dict] = []
    eligible: list[int] = []

    for row in feature_rows:
        customer_id = row.get("customer_id")
        as_of_date = row.get("as_of_date")
        row_events: list[dict] = []

        missing_fields = [
            field_name for field_name in _REQUIRED_FIELDS if row.get(field_name) in (None, "")
        ] + [
            field_name for field_name in _REQUIRED_NULLABLE_FIELDS if field_name not in row
        ]
        for field_name in missing_fields:
            row_events.append(build_audit_event(
                run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                event_type="missing_required_feature", event_category="data_quality_issue",
                field_name=field_name, raw_value=row.get(field_name), action="row_quarantine",
                reason=f"Required field '{field_name}' is null or missing from the Feature Dataset row.",
            ))

        booking_count = row.get("booking_count")
        if booking_count not in (None, ""):
            if isinstance(booking_count, bool) or not isinstance(booking_count, int):
                row_events.append(build_audit_event(
                    run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                    event_type="invalid_booking_count", event_category="data_quality_issue",
                    field_name="booking_count", raw_value=booking_count, action="row_quarantine",
                    reason="booking_count must be a non-negative integer.",
                ))
            elif booking_count < 0:
                row_events.append(build_audit_event(
                    run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                    event_type="negative_booking_count", event_category="data_quality_issue",
                    field_name="booking_count", raw_value=booking_count, action="row_quarantine",
                    reason="booking_count is negative.",
                ))

        key = (customer_id, as_of_date)
        if customer_id is not None and key_counts.get(key, 0) > 1:
            row_events.append(build_audit_event(
                run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                event_type="duplicate_feature_row", event_category="data_quality_issue",
                field_name="customer_id", raw_value=customer_id, action="row_quarantine",
                reason="(customer_id, as_of_date) appears more than once in the Feature Dataset; "
                       "violates the logical key.",
            ))

        for event_type, field_name, raw_value, reason in feature_metric_issues(row):
            row_events.append(build_audit_event(
                run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                event_type=event_type, event_category="data_quality_issue",
                field_name=field_name, raw_value=raw_value, action="row_quarantine",
                reason=reason,
            ))

        for revenue_field in _REVENUE_FIELDS:
            raw_value = row.get(revenue_field)
            if raw_value is None:
                continue  # missing total_revenue already reported above; avg_spending=None is valid
            parsed = _parse_decimal(raw_value)
            if parsed is _INVALID:
                row_events.append(build_audit_event(
                    run_id=run_id, customer_id=customer_id, source_endpoint="customer_feature_dataset",
                    event_type="invalid_revenue_format", event_category="data_quality_issue",
                    field_name=revenue_field, raw_value=raw_value, action="row_quarantine",
                    reason=f"{revenue_field} could not be parsed as a decimal number.",
                ))
            elif parsed < 0:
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

    carried_forward = {
        event_type: source_issue_summary[event_type]
        for event_type in _BOOKING_DUPLICATE_EVENT_TYPES
        if source_issue_summary and event_type in source_issue_summary
    }

    return PreValidationResult(
        eligible_customer_ids=eligible, excluded=excluded, audit_events=events,
        carried_forward_issues=carried_forward,
    )
