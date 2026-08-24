import pytest

from customer_intelligence.contracts.customer import Customer
from customer_intelligence.customer360.identity import resolve_identities
from customer_intelligence.customer360.normalization import normalize_email, normalize_phone

# Identity cleaning, duplicates and quarantine.
pytestmark = pytest.mark.core_dq


def _customer(**overrides) -> Customer:
    base = {
        "id": 1, "full_name": "A", "email": "a@example.com", "phone": "0910000001",
        "gender": "male", "date_of_birth": "1990-01-01", "nationality": "Vietnamese",
        "created_at": "2026-07-23T00:00:00Z", "updated_at": "2026-07-23T00:00:00Z",
    }
    base.update(overrides)
    return Customer.model_validate(base)


def _event_types(events: list[dict]) -> list[str]:
    return [event["event_type"] for event in events]


def test_single_record_resolves_without_events():
    resolution = resolve_identities([_customer()], [], run_id="run-1")
    assert len(resolution.profiles) == 1
    assert resolution.profiles[0]["customer_id"] == 1
    assert resolution.audit_events == []


def test_historical_record_and_field_change_for_older_record():
    older = _customer(full_name="Old Name", updated_at="2026-07-01T00:00:00Z")
    newer = _customer(full_name="New Name", updated_at="2026-07-23T00:00:00Z")
    resolution = resolve_identities([older, newer], [], run_id="run-1")

    assert len(resolution.profiles) == 1
    assert resolution.profiles[0]["name"] == "New Name"
    types = _event_types(resolution.audit_events)
    assert "historical_record" in types
    assert "field_change" in types
    field_change = next(e for e in resolution.audit_events if e["event_type"] == "field_change")
    assert field_change["field"] == "full_name"
    assert field_change["old_value"] == "Old Name"
    assert field_change["new_value"] == "New Name"


def test_field_change_tracked_for_every_consecutive_transition():
    t1 = _customer(full_name="Name One", updated_at="2026-07-01T00:00:00Z")
    t2 = _customer(full_name="Name Two", updated_at="2026-07-10T00:00:00Z")
    t3 = _customer(full_name="Name Three", updated_at="2026-07-23T00:00:00Z")
    resolution = resolve_identities([t1, t2, t3], [], run_id="run-1")

    assert resolution.profiles[0]["name"] == "Name Three"
    field_changes = [e for e in resolution.audit_events if e["event_type"] == "field_change" and e["field"] == "full_name"]
    transitions = {(e["old_value"], e["new_value"]) for e in field_changes}
    assert transitions == {("Name One", "Name Two"), ("Name Two", "Name Three")}


def test_exact_duplicate_at_same_timestamp_keeps_one_profile():
    resolution = resolve_identities([_customer(), _customer()], [], run_id="run-1")
    assert len(resolution.profiles) == 1
    assert _event_types(resolution.audit_events) == ["exact_duplicate"]


def test_normalization_equivalent_at_same_timestamp():
    a = _customer(email="A@EXAMPLE.COM")
    b = _customer(email="a@example.com")
    resolution = resolve_identities([a, b], [], run_id="run-1")
    assert len(resolution.profiles) == 1
    assert _event_types(resolution.audit_events) == ["normalization_equivalent"]


def test_same_timestamp_conflict_at_latest_quarantines_group():
    a = _customer(full_name="Name A")
    b = _customer(full_name="Name B")
    resolution = resolve_identities([a, b], [], run_id="run-1")
    assert resolution.profiles == []
    assert _event_types(resolution.audit_events) == ["same_timestamp_conflict"]
    assert resolution.audit_events[0]["action"] == "record_quarantine"


def test_same_timestamp_conflict_at_older_timestamp_still_resolves_canonical():
    old_a = _customer(full_name="Old A", updated_at="2026-07-01T00:00:00Z")
    old_b = _customer(full_name="Old B", updated_at="2026-07-01T00:00:00Z")
    newer = _customer(full_name="Newer", updated_at="2026-07-23T00:00:00Z")
    resolution = resolve_identities([old_a, old_b, newer], [], run_id="run-1")

    assert len(resolution.profiles) == 1
    assert resolution.profiles[0]["name"] == "Newer"
    conflicts = [e for e in resolution.audit_events if e["event_type"] == "same_timestamp_conflict"]
    assert len(conflicts) == 1
    assert conflicts[0]["action"] == "audit_conflict"


def test_identity_collision_on_email_across_different_ids():
    a = _customer(id=1, email="shared@example.com", phone="0910000001")
    b = _customer(id=2, email="shared@example.com", phone="0910000002")
    resolution = resolve_identities([a, b], [], run_id="run-1")

    assert len(resolution.profiles) == 2
    collisions = [e for e in resolution.audit_events if e["event_type"] == "identity_collision"]
    assert len(collisions) == 2
    assert {e["customer_id"] for e in collisions} == {1, 2}
    assert all(e["field"] == "email" for e in collisions)


def test_identity_collision_on_phone_across_different_ids():
    a = _customer(id=1, phone="0910000009", email="a@example.com")
    b = _customer(id=2, phone="0910000009", email="b@example.com")
    resolution = resolve_identities([a, b], [], run_id="run-1")

    assert len(resolution.profiles) == 2
    collisions = [e for e in resolution.audit_events if e["event_type"] == "identity_collision"]
    assert len(collisions) == 2
    assert all(e["field"] == "phone" for e in collisions)


def test_invalid_email_is_field_quarantined_to_null():
    resolution = resolve_identities([_customer(email="not an email")], [], run_id="run-1")
    assert resolution.profiles[0]["email"] is None
    assert _event_types(resolution.audit_events) == ["invalid_email"]


def test_invalid_latest_email_falls_back_to_last_valid_value():
    older_valid = _customer(email="valid@example.com", updated_at="2026-07-01T00:00:00Z")
    newer_invalid = _customer(email="not an email", updated_at="2026-07-23T00:00:00Z")
    resolution = resolve_identities([older_valid, newer_invalid], [], run_id="run-1")

    assert resolution.profiles[0]["email"] == "valid@example.com"
    event = next(e for e in resolution.audit_events if e["event_type"] == "invalid_email")
    assert event["action"] == "field_fallback"
    assert event["new_value"] == "valid@example.com"


def test_invalid_latest_email_with_no_prior_valid_value_stays_null():
    older_invalid = _customer(email="also bad", updated_at="2026-07-01T00:00:00Z")
    newer_invalid = _customer(email="still bad", updated_at="2026-07-23T00:00:00Z")
    resolution = resolve_identities([older_invalid, newer_invalid], [], run_id="run-1")

    assert resolution.profiles[0]["email"] is None
    event = next(e for e in resolution.audit_events if e["event_type"] == "invalid_email")
    assert event["action"] == "field_quarantine"


def test_invalid_phone_is_field_quarantined_to_null():
    resolution = resolve_identities([_customer(phone="abc")], [], run_id="run-1")
    assert resolution.profiles[0]["phone"] is None
    assert _event_types(resolution.audit_events) == ["invalid_phone"]


def test_invalid_latest_phone_falls_back_to_last_valid_value():
    older_valid = _customer(phone="0910000001", updated_at="2026-07-01T00:00:00Z")
    newer_invalid = _customer(phone="abc", updated_at="2026-07-23T00:00:00Z")
    resolution = resolve_identities([older_valid, newer_invalid], [], run_id="run-1")

    assert resolution.profiles[0]["phone"] == "0910000001"
    event = next(e for e in resolution.audit_events if e["event_type"] == "invalid_phone")
    assert event["action"] == "field_fallback"


def test_valid_phone_change_during_normalization_is_audited():
    resolution = resolve_identities([_customer(phone="091-000-0001")], [], run_id="run-1")
    assert resolution.profiles[0]["phone"] == "0910000001"
    assert _event_types(resolution.audit_events) == ["phone_normalized"]
    event = resolution.audit_events[0]
    assert event["raw_value"] == "091-000-0001"
    assert event["normalized_value"] == "0910000001"


def test_null_optional_fields_are_profiled_as_audit_not_data_quality_issue():
    resolution = resolve_identities([_customer(gender=None, date_of_birth=None, nationality=None)], [], run_id="run-1")

    events_by_type = {e["event_type"]: e for e in resolution.audit_events}
    assert set(events_by_type) == {"null_gender", "null_birthday", "null_nationality"}
    assert all(e["event_category"] == "audit" for e in events_by_type.values())


def test_customer_with_all_optional_fields_present_has_no_null_events():
    resolution = resolve_identities([_customer()], [], run_id="run-1")
    assert not any(e["event_type"].startswith("null_") for e in resolution.audit_events)


def test_missing_customer_id_is_record_quarantined():
    parse_errors = [{"raw": {"full_name": "No ID"}, "error": "id: field required"}]
    resolution = resolve_identities([], parse_errors, run_id="run-1")
    assert resolution.profiles == []
    assert _event_types(resolution.audit_events) == ["missing_customer_id"]


def test_invalid_structure_is_record_quarantined():
    parse_errors = [{"raw": {"id": 9, "full_name": None}, "error": "full_name: none is not an allowed value"}]
    resolution = resolve_identities([], parse_errors, run_id="run-1")
    assert resolution.profiles == []
    assert resolution.audit_events[0]["event_type"] == "invalid_structure"
    assert resolution.audit_events[0]["customer_id"] == 9


def test_normalize_email_examples_from_rule_doc():
    assert normalize_email(" AN.NGUYEN@Example.COM ") == ("an.nguyen@example.com", True)
    assert normalize_email("user+crm@example.com") == ("user+crm@example.com", True)
    assert normalize_email(" user @example.com ")[1] is False


def test_normalize_phone_examples_from_rule_doc():
    assert normalize_phone("091-234-5678") == ("0912345678", True)
    assert normalize_phone("0084 91 234 5678") == ("+84912345678", True)
    assert normalize_phone("+84 91 234 5678") == ("+84912345678", True)
