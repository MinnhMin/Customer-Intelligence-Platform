from datetime import date

import pytest

from customer_intelligence.contracts.booking import Booking
from customer_intelligence.contracts.transaction import Transaction
from customer_intelligence.quality.checks import check_transactions

# Revenue eligibility from transactions.
pytestmark = pytest.mark.core_dq


def _booking(**overrides) -> Booking:
    base = {
        "id": 1, "customer_id": 1, "hotel_id": 10, "promotion_id": None,
        "booking_date": "2026-06-01", "check_in": "2026-07-01", "check_out": "2026-07-03",
        "total_amount": "100.00", "currency": "USD", "status": "completed",
        "created_at": "2026-06-01T00:00:00Z", "updated_at": "2026-06-01T00:00:00Z",
    }
    base.update(overrides)
    return Booking.model_validate(base)


def _transaction(**overrides) -> Transaction:
    base = {
        "id": 1, "booking_id": 1, "payment_method": "credit_card", "amount": "100.00",
        "currency": "USD", "status": "paid", "provider_ref": None,
        "created_at": "2026-06-01T00:00:00Z", "updated_at": "2026-06-01T00:00:00Z",
    }
    base.update(overrides)
    return Transaction.model_validate(base)


def _event_types(events: list[dict]) -> list[str]:
    return [event["event_type"] for event in events]


AS_OF_DATE = date(2026, 7, 23)


def test_valid_paid_transaction_passes_through():
    booking = _booking()
    result = check_transactions([_transaction()], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert len(result.valid_transactions) == 1
    assert result.audit_events == []


def test_pending_failed_refunded_are_excluded_silently():
    booking = _booking()
    transactions = [
        _transaction(id=1, status="pending"),
        _transaction(id=2, status="failed"),
        _transaction(id=3, status="refunded"),
    ]
    result = check_transactions(transactions, [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert result.audit_events == []


def test_transaction_after_as_of_date_boundary_is_excluded_silently():
    booking = _booking()
    transaction = _transaction(created_at="2026-07-23T17:00:00Z")
    result = check_transactions([transaction], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert result.audit_events == []
    assert result.quarantined_row_count == 0


def test_transaction_just_before_boundary_is_included():
    booking = _booking()
    transaction = _transaction(created_at="2026-07-23T16:59:59Z")
    result = check_transactions([transaction], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert len(result.valid_transactions) == 1


def test_transaction_at_vietnam_midnight_boundary_is_excluded_silently():
    booking = _booking()
    transaction = _transaction(created_at="2026-07-24T00:00:00+07:00")
    result = check_transactions([transaction], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert result.audit_events == []
    assert result.quarantined_row_count == 0


def test_transaction_without_timezone_is_quarantined_as_data_quality_issue():
    booking = _booking()
    transaction = _transaction(created_at="2026-07-23T16:59:59")
    result = check_transactions([transaction], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert _event_types(result.audit_events) == ["invalid_timezone"]
    assert result.quarantined_row_count == 1


def test_negative_amount_is_data_quality_issue():
    booking = _booking()
    transaction = _transaction(amount="-10.00")
    result = check_transactions([transaction], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert _event_types(result.audit_events) == ["invalid_amount"]
    assert result.quarantined_row_count == 1


def test_non_usd_currency_is_data_quality_issue():
    booking = _booking()
    transaction = _transaction(currency="VND")
    result = check_transactions([transaction], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert _event_types(result.audit_events) == ["non_usd_currency"]


def test_orphan_transaction_booking_is_data_quality_issue():
    transaction = _transaction(booking_id=999)
    result = check_transactions([transaction], [], {}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert _event_types(result.audit_events) == ["orphan_transaction_booking"]


def test_cancelled_parent_booking_is_data_quality_issue():
    booking = _booking(status="cancelled")
    transaction = _transaction()
    result = check_transactions([transaction], [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert _event_types(result.audit_events) == ["cancelled_parent_booking"]


def test_duplicate_transaction_id_with_same_contribution_is_deduplicated():
    booking = _booking()
    transactions = [_transaction(id=1), _transaction(id=1)]
    result = check_transactions(transactions, [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert len(result.valid_transactions) == 1
    assert _event_types(result.audit_events) == ["duplicate_transaction_same_contribution"]
    assert result.audit_events[0]["event_category"] == "data_quality_issue"
    # One event, but one row (the extra duplicate) is the actual quarantined row.
    assert result.quarantined_row_count == 1


def test_duplicate_transaction_id_with_conflicting_contribution_is_quarantined():
    booking = _booking()
    transactions = [
        _transaction(id=1, amount="100.00"),
        _transaction(id=1, amount="999.00"),
    ]
    result = check_transactions(transactions, [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert _event_types(result.audit_events) == ["duplicate_transaction_conflicting"]
    # One event, but both rows are isolated -- row count must reflect that.
    assert result.quarantined_row_count == 2


def test_quarantined_row_count_reflects_three_conflicting_duplicate_rows():
    transactions = [
        _transaction(id=1, amount="100.00"),
        _transaction(id=1, amount="200.00"),
        _transaction(id=1, amount="300.00"),
    ]
    result = check_transactions(transactions, [], {}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert _event_types(result.audit_events) == ["duplicate_transaction_conflicting"]
    assert result.quarantined_row_count == 3


def test_quarantined_row_count_ignores_routine_scope_exclusions():
    booking = _booking()
    transactions = [
        _transaction(id=1, status="pending"),
        _transaction(id=2, created_at="2026-07-23T17:00:00Z"),
    ]
    result = check_transactions(transactions, [], {booking.id: booking}, AS_OF_DATE, run_id="run-1")
    assert result.audit_events == []
    assert result.quarantined_row_count == 0


def test_structural_parse_error_is_record_quarantined():
    parse_errors = [{"raw": {"id": 5}, "error": "booking_id: field required"}]
    result = check_transactions([], parse_errors, {}, AS_OF_DATE, run_id="run-1")
    assert result.valid_transactions == []
    assert result.audit_events[0]["event_type"] == "invalid_structure"
    assert result.audit_events[0]["source_record_id"] == 5
    assert result.quarantined_row_count == 1
