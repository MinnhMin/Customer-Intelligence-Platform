from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from customer_intelligence.contracts.customer import Customer
from customer_intelligence.customer360.normalization import normalize_email, normalize_phone
from customer_intelligence.datasets.customer_dataset import build_customer_dataset

# docs/sprint1/identity_business_rules.md, section 7: fields tracked for
# history/field_change comparisons.
TRACKED_FIELDS = ("full_name", "email", "phone", "gender", "date_of_birth", "nationality")


@dataclass
class IdentityResolution:
    profiles: list[dict] = field(default_factory=list)
    # Structurally valid customers that made it into `profiles`, kept alongside
    # for callers (feature dataset) that only need `.id` and don't care about
    # profile-level quarantine.
    accepted_customers: list[Customer] = field(default_factory=list)
    audit_events: list[dict] = field(default_factory=list)


def _audit_event(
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


def _raw_values(customer: Customer) -> dict:
    return {name: getattr(customer, name) for name in TRACKED_FIELDS}


def _canonical_values(customer: Customer) -> dict:
    email, _ = normalize_email(customer.email)
    phone, _ = normalize_phone(customer.phone)
    return {
        "full_name": " ".join(customer.full_name.split()),
        "email": email,
        "phone": phone,
        "gender": customer.gender,
        "date_of_birth": customer.date_of_birth,
        "nationality": customer.nationality,
    }


def _field_changes(previous: Customer, current: Customer) -> list[tuple[str, object, object]]:
    prev_values = _canonical_values(previous)
    curr_values = _canonical_values(current)
    return [(name, prev_values[name], curr_values[name]) for name in TRACKED_FIELDS if prev_values[name] != curr_values[name]]


def _resolve_group(customer_id: int, records: list[Customer], run_id: str, events: list[dict]) -> Customer | None:
    latest_updated_at = max(r.updated_at for r in records)
    by_timestamp: dict[datetime, list[Customer]] = defaultdict(list)
    for record in records:
        by_timestamp[record.updated_at].append(record)

    canonical: Customer | None = None
    previous: Customer | None = None
    for updated_at in sorted(by_timestamp):
        cohort = by_timestamp[updated_at]
        is_latest = updated_at == latest_updated_at

        if len(cohort) > 1:
            canonical_sets = {tuple(sorted(_canonical_values(r).items(), key=lambda kv: kv[0])) for r in cohort}
            if len(canonical_sets) > 1:
                events.append(_audit_event(
                    run_id=run_id, customer_id=customer_id, event_type="same_timestamp_conflict",
                    event_category="data_quality_issue", old_updated_at=updated_at.isoformat(),
                    action="record_quarantine" if is_latest else "audit_conflict",
                    reason="Multiple records share this updated_at with conflicting canonical values.",
                ))
                if is_latest:
                    return None
                continue
            raw_sets = {tuple(sorted(_raw_values(r).items(), key=lambda kv: kv[0])) for r in cohort}
            event_type = "exact_duplicate" if len(raw_sets) == 1 else "normalization_equivalent"
            events.append(_audit_event(
                run_id=run_id, customer_id=customer_id, event_type=event_type, event_category="audit",
                old_updated_at=updated_at.isoformat(), action="deduplicate",
            ))

        record = cohort[0]
        if is_latest:
            canonical = record
        else:
            events.append(_audit_event(
                run_id=run_id, customer_id=customer_id, event_type="historical_record", event_category="audit",
                old_updated_at=updated_at.isoformat(), new_updated_at=latest_updated_at.isoformat(),
                action="keep_history",
            ))
            previous = record

    if canonical is not None and previous is not None:
        for field_name, old_value, new_value in _field_changes(previous, canonical):
            events.append(_audit_event(
                run_id=run_id, customer_id=customer_id, event_type="field_change", event_category="audit",
                field_name=field_name, old_value=str(old_value) if old_value is not None else None,
                new_value=str(new_value) if new_value is not None else None,
                old_updated_at=previous.updated_at.isoformat(), new_updated_at=canonical.updated_at.isoformat(),
                action="replace_field",
            ))
    return canonical


def _build_profile(canonical: Customer, run_id: str, events: list[dict]) -> dict:
    profile = build_customer_dataset([canonical])[0]
    _, email_valid = normalize_email(canonical.email)
    _, phone_valid = normalize_phone(canonical.phone)
    if not email_valid:
        events.append(_audit_event(
            run_id=run_id, customer_id=canonical.id, event_type="invalid_email", event_category="data_quality_issue",
            field_name="email", raw_value=canonical.email, action="field_quarantine",
            reason="Email failed normalization shape validation.",
        ))
        profile["email"] = None
    if not phone_valid:
        events.append(_audit_event(
            run_id=run_id, customer_id=canonical.id, event_type="invalid_phone", event_category="data_quality_issue",
            field_name="phone", raw_value=canonical.phone, action="field_quarantine",
            reason="Phone failed normalization shape validation.",
        ))
        profile["phone"] = None
    return profile


def _detect_identity_collisions(profiles: list[dict], run_id: str, events: list[dict]) -> None:
    for field_name in ("email", "phone"):
        by_value: dict[str, list[int]] = defaultdict(list)
        for profile in profiles:
            value = profile.get(field_name)
            if value:
                by_value[value].append(profile["customer_id"])
        for value, customer_ids in by_value.items():
            if len(customer_ids) < 2:
                continue
            for customer_id in customer_ids:
                events.append(_audit_event(
                    run_id=run_id, customer_id=customer_id,
                    related_customer_ids=[cid for cid in customer_ids if cid != customer_id],
                    event_type="identity_collision", event_category="data_quality_issue",
                    field_name=field_name, normalized_value=value, action="disable_identity_matching",
                    reason=f"Multiple customer_id share the same normalized {field_name}.",
                ))


def resolve_identities(customers: list[Customer], parse_errors: list[dict], *, run_id: str) -> IdentityResolution:
    events: list[dict] = []

    for error in parse_errors:
        raw = error.get("raw")
        customer_id = raw.get("id") if isinstance(raw, dict) else None
        if customer_id is None:
            events.append(_audit_event(
                run_id=run_id, event_type="missing_customer_id", event_category="data_quality_issue",
                action="record_quarantine", reason=error.get("error"),
            ))
        else:
            events.append(_audit_event(
                run_id=run_id, customer_id=customer_id, event_type="invalid_structure",
                event_category="data_quality_issue", action="record_quarantine", reason=error.get("error"),
            ))

    groups: dict[int, list[Customer]] = defaultdict(list)
    for customer in customers:
        groups[customer.id].append(customer)

    profiles: list[dict] = []
    accepted_customers: list[Customer] = []
    for customer_id, records in groups.items():
        canonical = _resolve_group(customer_id, records, run_id, events)
        if canonical is None:
            continue
        profiles.append(_build_profile(canonical, run_id, events))
        accepted_customers.append(canonical)

    _detect_identity_collisions(profiles, run_id, events)

    return IdentityResolution(profiles=profiles, accepted_customers=accepted_customers, audit_events=events)
