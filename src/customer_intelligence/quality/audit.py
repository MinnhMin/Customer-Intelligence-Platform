from datetime import datetime, timezone

# docs/sprint1/identity_business_rules.md, section 9: shared audit event
# schema, reused by identity resolution (S1-DATA-02) and referential checks
# (S1-DATA-03) so both feed one Data Quality Report format (S1-DATA-05).


def build_audit_event(
    *,
    run_id: str,
    event_type: str,
    event_category: str,
    source_endpoint: str = "/customers",
    customer_id: int | None = None,
    related_customer_ids: list[int] | None = None,
    source_record_id: int | None = None,
    field_name: str | None = None,
    raw_value=None,
    normalized_value=None,
    old_value=None,
    new_value=None,
    old_updated_at: str | None = None,
    new_updated_at: str | None = None,
    action: str | None = None,
    reason: str | None = None,
) -> dict:
    return {
        "run_id": run_id,
        "source_endpoint": source_endpoint,
        "detected_at": datetime.now(timezone.utc).isoformat(),
        "customer_id": customer_id,
        "related_customer_ids": related_customer_ids or [],
        "source_record_id": source_record_id,
        "event_type": event_type,
        "event_category": event_category,
        "field": field_name,
        "raw_value": raw_value,
        "normalized_value": normalized_value,
        "old_value": old_value,
        "new_value": new_value,
        "old_updated_at": old_updated_at,
        "new_updated_at": new_updated_at,
        "action": action,
        "reason": reason,
    }


def summarize_audit_events(events: list[dict], *, max_examples: int = 3) -> dict[str, dict]:
    """Group audit events by `event_type` into count + example, matching the
    "số lượng và ví dụ" (count and examples) acceptance criteria for
    S1-DATA-02/S1-DATA-03. Feeds directly into the S1-DATA-05 report."""
    summary: dict[str, dict] = {}
    for event in events:
        bucket = summary.setdefault(event["event_type"], {"count": 0, "examples": []})
        bucket["count"] += 1
        if len(bucket["examples"]) < max_examples:
            bucket["examples"].append(event)
    return summary
