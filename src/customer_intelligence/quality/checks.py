from dataclasses import dataclass, field

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.quality.audit import build_audit_event

_DATE_FIELDS = {"booking_date", "check_in", "check_out"}


@dataclass
class ReferentialCheckResult:
    valid_bookings: list[Booking] = field(default_factory=list)
    audit_events: list[dict] = field(default_factory=list)


def _touches_date_field(errors: list[dict]) -> bool:
    return any(_DATE_FIELDS.intersection(str(part) for part in error.get("loc", ())) for error in errors)


def check_booking_references(
    bookings: list[Booking],
    booking_parse_errors: list[dict],
    customer_ids: set[int],
    hotel_ids: set[int],
    *,
    run_id: str,
) -> ReferentialCheckResult:
    events: list[dict] = []

    for error in booking_parse_errors:
        raw = error.get("raw")
        booking_id = raw.get("id") if isinstance(raw, dict) else None
        event_type = "invalid_date_format" if _touches_date_field(error.get("errors", [])) else "invalid_structure"
        events.append(build_audit_event(
            run_id=run_id, source_endpoint="/bookings", source_record_id=booking_id,
            event_type=event_type, event_category="data_quality_issue",
            action="record_quarantine", reason=error.get("error"),
        ))

    valid_bookings: list[Booking] = []
    for booking in bookings:
        missing_customer = booking.customer_id not in customer_ids
        missing_hotel = booking.hotel_id not in hotel_ids
        if missing_customer:
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/bookings", source_record_id=booking.id,
                customer_id=booking.customer_id, event_type="orphan_booking_customer",
                event_category="data_quality_issue", field_name="customer_id",
                raw_value=booking.customer_id, action="record_quarantine",
                reason="Booking references a customer_id with no accepted Customer profile.",
            ))
        if missing_hotel:
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/bookings", source_record_id=booking.id,
                customer_id=booking.customer_id, event_type="orphan_booking_hotel",
                event_category="data_quality_issue", field_name="hotel_id",
                raw_value=booking.hotel_id, action="record_quarantine",
                reason="Booking references a hotel_id with no matching Hotel record.",
            ))
        if missing_customer or missing_hotel:
            continue
        valid_bookings.append(booking)

    return ReferentialCheckResult(valid_bookings=valid_bookings, audit_events=events)
