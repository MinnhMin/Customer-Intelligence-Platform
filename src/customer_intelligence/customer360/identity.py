from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from customer_intelligence.contracts.customer import Customer
from customer_intelligence.customer360.normalization import normalize_email, normalize_phone
from customer_intelligence.datasets.customer_dataset import build_customer_dataset
from customer_intelligence.quality.audit import build_audit_event as _audit_event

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
    # Representative record of the most recently *resolved* timestamp cohort,
    # updated every iteration so field_change is audited for every consecutive
    # pair (t1->t2, t2->t3, ...), not just the last transition into canonical.
    previous_record: Customer | None = None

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
                # No single representative record for this timestamp; nothing
                # to diff against it, leave previous_record as-is.
                continue
            raw_sets = {tuple(sorted(_raw_values(r).items(), key=lambda kv: kv[0])) for r in cohort}
            event_type = "exact_duplicate" if len(raw_sets) == 1 else "normalization_equivalent"
            events.append(_audit_event(
                run_id=run_id, customer_id=customer_id, event_type=event_type, event_category="audit",
                old_updated_at=updated_at.isoformat(), action="deduplicate",
            ))

        record = cohort[0]

        if previous_record is not None:
            for field_name, old_value, new_value in _field_changes(previous_record, record):
                events.append(_audit_event(
                    run_id=run_id, customer_id=customer_id, event_type="field_change", event_category="audit",
                    field_name=field_name, old_value=str(old_value) if old_value is not None else None,
                    new_value=str(new_value) if new_value is not None else None,
                    old_updated_at=previous_record.updated_at.isoformat(), new_updated_at=record.updated_at.isoformat(),
                    action="replace_field",
                ))

        if is_latest:
            canonical = record
        else:
            events.append(_audit_event(
                run_id=run_id, customer_id=customer_id, event_type="historical_record", event_category="audit",
                old_updated_at=updated_at.isoformat(), new_updated_at=latest_updated_at.isoformat(),
                action="keep_history",
            ))

        previous_record = record

    return canonical


def _latest_valid_value(records: list[Customer], field_name: str, exclude: Customer) -> str | None:
    """Most recent value of `field_name` (other than `exclude`) that passes
    normalization validity, per identity_business_rules.md section 8:
    "Giữ giá trị hợp lệ gần nhất; nếu không có thì xuất null"."""
    normalize = normalize_email if field_name == "email" else normalize_phone
    candidates = sorted((r for r in records if r is not exclude), key=lambda r: r.updated_at, reverse=True)
    for candidate in candidates:
        normalized, valid = normalize(getattr(candidate, field_name))
        if valid:
            return normalized
    return None


def _build_profile(canonical: Customer, records: list[Customer], run_id: str, events: list[dict]) -> dict:
    profile = build_customer_dataset([canonical])[0]
    normalized_email, email_valid = normalize_email(canonical.email)
    normalized_phone, phone_valid = normalize_phone(canonical.phone)

    if not email_valid:
        fallback = _latest_valid_value(records, "email", canonical)
        profile["email"] = fallback
        events.append(_audit_event(
            run_id=run_id, customer_id=canonical.id, event_type="invalid_email", event_category="data_quality_issue",
            field_name="email", raw_value=canonical.email, new_value=fallback,
            action="field_fallback" if fallback else "field_quarantine",
            reason="Latest email failed validation" + ("; fell back to last valid value." if fallback else "; no prior valid value available."),
        ))
    if not phone_valid:
        fallback = _latest_valid_value(records, "phone", canonical)
        profile["phone"] = fallback
        events.append(_audit_event(
            run_id=run_id, customer_id=canonical.id, event_type="invalid_phone", event_category="data_quality_issue",
            field_name="phone", raw_value=canonical.phone, new_value=fallback,
            action="field_fallback" if fallback else "field_quarantine",
            reason="Latest phone failed validation" + ("; fell back to last valid value." if fallback else "; no prior valid value available."),
        ))
    elif normalized_phone != canonical.phone:
        events.append(_audit_event(
            run_id=run_id, customer_id=canonical.id, event_type="phone_normalized", event_category="audit",
            field_name="phone", raw_value=canonical.phone, normalized_value=normalized_phone,
            action="normalize_field", reason="Phone value changed during normalization.",
        ))

    # Null profiling for optional profile fields (Sprint 1 Data Quality
    # Checklist: "phân biệt rõ field bắt buộc bị thiếu và null tùy chọn được
    # chấp nhận"). event_category="audit", not "data_quality_issue" -- these
    # are accepted nulls per customer_360_model.md, not errors. Required
    # fields missing entirely are already distinguished via
    # missing_customer_id/invalid_structure (data_quality_issue).
    for field_name in ("gender", "birthday", "nationality"):
        if profile[field_name] is None:
            events.append(_audit_event(
                run_id=run_id, customer_id=canonical.id, event_type=f"null_{field_name}", event_category="audit",
                field_name=field_name, action="accept_null", reason=f"Optional field {field_name} is null.",
            ))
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
        profiles.append(_build_profile(canonical, records, run_id, events))
        accepted_customers.append(canonical)

    _detect_identity_collisions(profiles, run_id, events)

    return IdentityResolution(profiles=profiles, accepted_customers=accepted_customers, audit_events=events)
