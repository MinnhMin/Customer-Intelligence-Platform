from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from customer_intelligence.contracts.booking import Booking, BookingStatus
from customer_intelligence.contracts.transaction import Transaction, TransactionStatus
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


@dataclass
class TransactionCheckResult:
    valid_transactions: list[Transaction] = field(default_factory=list)
    audit_events: list[dict] = field(default_factory=list)


def _next_day_utc_boundary(as_of_date: date) -> datetime:
    return datetime.combine(as_of_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)


def _contribution(t: Transaction) -> tuple:
    return (t.booking_id, t.status, t.amount, t.currency, t.created_at)


def check_transactions(
    transactions: list[Transaction],
    transaction_parse_errors: list[dict],
    bookings_by_id: dict[int, Booking],
    as_of_date: date,
    *,
    run_id: str,
) -> TransactionCheckResult:
    events: list[dict] = []

    for error in transaction_parse_errors:
        raw = error.get("raw")
        transaction_id = raw.get("id") if isinstance(raw, dict) else None
        events.append(build_audit_event(
            run_id=run_id, source_endpoint="/transactions", source_record_id=transaction_id,
            event_type="invalid_structure", event_category="data_quality_issue",
            action="record_quarantine", reason=error.get("error"),
        ))

    groups: dict[int, list[Transaction]] = defaultdict(list)
    for transaction in transactions:
        groups[transaction.id].append(transaction)

    candidates: list[Transaction] = []
    for transaction_id, records in groups.items():
        if len(records) == 1:
            candidates.append(records[0])
            continue
        contributions = {_contribution(t) for t in records}
        if len(contributions) == 1:
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/transactions", source_record_id=transaction_id,
                event_type="duplicate_transaction_same_contribution", event_category="data_quality_issue",
                action="deduplicate", reason="Same transaction.id repeated with identical metric contribution.",
            ))
            candidates.append(records[0])
        else:
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/transactions", source_record_id=transaction_id,
                event_type="duplicate_transaction_conflicting", event_category="data_quality_issue",
                action="record_quarantine",
                reason="Same transaction.id repeated with conflicting booking_id/status/amount/currency/created_at.",
            ))

    boundary = _next_day_utc_boundary(as_of_date)
    valid_transactions: list[Transaction] = []
    for transaction in candidates:
        if transaction.created_at >= boundary:
            # Outside the as_of_date snapshot boundary; not a Data Quality Issue.
            continue
        if transaction.status != TransactionStatus.paid:
            # pending/failed/refunded are out of Paid Transaction Scope, not an error.
            continue

        booking = bookings_by_id.get(transaction.booking_id)
        if transaction.amount < 0:
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/transactions", source_record_id=transaction.id,
                event_type="invalid_amount", event_category="data_quality_issue", field_name="amount",
                raw_value=str(transaction.amount), action="record_quarantine",
                reason="Transaction amount is negative.",
            ))
            continue
        if transaction.currency != "USD":
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/transactions", source_record_id=transaction.id,
                event_type="non_usd_currency", event_category="data_quality_issue", field_name="currency",
                raw_value=transaction.currency, action="record_quarantine",
                reason="Sprint 1 only accepts USD, no currency conversion.",
            ))
            continue
        if booking is None:
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/transactions", source_record_id=transaction.id,
                event_type="orphan_transaction_booking", event_category="data_quality_issue", field_name="booking_id",
                raw_value=transaction.booking_id, action="record_quarantine",
                reason="Transaction references a booking_id with no matching Booking record.",
            ))
            continue
        if booking.status == BookingStatus.cancelled:
            events.append(build_audit_event(
                run_id=run_id, source_endpoint="/transactions", source_record_id=transaction.id,
                customer_id=booking.customer_id, event_type="cancelled_parent_booking",
                event_category="data_quality_issue", field_name="booking_id",
                raw_value=transaction.booking_id, action="record_quarantine",
                reason="Transaction's parent Booking is cancelled.",
            ))
            continue

        valid_transactions.append(transaction)

    return TransactionCheckResult(valid_transactions=valid_transactions, audit_events=events)
