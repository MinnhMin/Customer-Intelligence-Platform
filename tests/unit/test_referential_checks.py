from datetime import date

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.quality.checks import check_booking_references


def _booking(**overrides) -> Booking:
    base = {
        "id": 1, "customer_id": 1, "hotel_id": 10, "promotion_id": None,
        "booking_date": "2026-06-01", "check_in": "2026-07-01", "check_out": "2026-07-03",
        "total_amount": 100, "currency": "USD", "status": "completed",
        "created_at": "2026-06-01T00:00:00Z", "updated_at": "2026-06-01T00:00:00Z",
    }
    base.update(overrides)
    return Booking.model_validate(base)


def _event_types(events: list[dict]) -> list[str]:
    return [event["event_type"] for event in events]


def test_valid_booking_is_kept_without_events():
    result = check_booking_references([_booking()], [], customer_ids={1}, hotel_ids={10}, run_id="run-1")
    assert result.valid_bookings == [_booking()]
    assert result.audit_events == []


def test_booking_with_unknown_customer_is_quarantined():
    booking = _booking(customer_id=99)
    result = check_booking_references([booking], [], customer_ids={1}, hotel_ids={10}, run_id="run-1")
    assert result.valid_bookings == []
    assert _event_types(result.audit_events) == ["orphan_booking_customer"]
    assert result.audit_events[0]["raw_value"] == 99


def test_booking_referencing_quarantined_customer_is_orphaned():
    # customer_id 1 existed at Team A but S1-DATA-02 rejected it (e.g. same_timestamp_conflict);
    # only accepted customer_ids should be passed in, so this booking must be flagged too.
    booking = _booking(customer_id=1)
    result = check_booking_references([booking], [], customer_ids=set(), hotel_ids={10}, run_id="run-1")
    assert result.valid_bookings == []
    assert _event_types(result.audit_events) == ["orphan_booking_customer"]


def test_booking_with_unknown_hotel_is_quarantined():
    booking = _booking(hotel_id=999)
    result = check_booking_references([booking], [], customer_ids={1}, hotel_ids={10}, run_id="run-1")
    assert result.valid_bookings == []
    assert _event_types(result.audit_events) == ["orphan_booking_hotel"]
    assert result.audit_events[0]["raw_value"] == 999


def test_parse_error_on_date_field_is_invalid_date_format():
    parse_errors = [{
        "raw": {"id": 5, "customer_id": 1, "hotel_id": 10},
        "error": "check_in: invalid date format",
        "errors": [{"loc": ("check_in",), "msg": "invalid date", "type": "date_parsing"}],
    }]
    result = check_booking_references([], parse_errors, customer_ids={1}, hotel_ids={10}, run_id="run-1")
    assert result.valid_bookings == []
    assert _event_types(result.audit_events) == ["invalid_date_format"]
    assert result.audit_events[0]["source_record_id"] == 5


def test_parse_error_on_non_date_field_is_invalid_structure():
    parse_errors = [{
        "raw": {"id": 6, "customer_id": 1},
        "error": "hotel_id: field required",
        "errors": [{"loc": ("hotel_id",), "msg": "field required", "type": "missing"}],
    }]
    result = check_booking_references([], parse_errors, customer_ids={1}, hotel_ids={10}, run_id="run-1")
    assert _event_types(result.audit_events) == ["invalid_structure"]
    assert result.audit_events[0]["source_record_id"] == 6


def test_parse_error_missing_id_reports_null_source_record_id():
    parse_errors = [{
        "raw": {"customer_id": 1, "hotel_id": 10},
        "error": "id: field required",
        "errors": [{"loc": ("id",), "msg": "field required", "type": "missing"}],
    }]
    result = check_booking_references([], parse_errors, customer_ids={1}, hotel_ids={10}, run_id="run-1")
    assert result.audit_events[0]["source_record_id"] is None
