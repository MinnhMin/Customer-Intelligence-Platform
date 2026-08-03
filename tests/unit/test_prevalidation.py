from customer_intelligence.quality.prevalidation import run_prevalidation


def _row(**overrides) -> dict:
    base = {
        "customer_id": 1, "booking_count": 3, "total_revenue": "320.00", "avg_spending": "160.00",
        "first_booking_date": "2026-03-01", "last_booking_date": "2026-07-15",
        "days_since_last_booking": 12, "favorite_hotel_id": 10, "favorite_location": "Da Nang",
        "as_of_date": "2026-07-27", "data_version": "sprint1",
    }
    base.update(overrides)
    return base


def _event_types(events: list[dict]) -> list[str]:
    return [event["event_type"] for event in events]


def test_clean_row_is_eligible_without_events():
    result = run_prevalidation([_row()], run_id="run-1")
    assert result.eligible_customer_ids == [1]
    assert result.excluded == []
    assert result.audit_events == []


def test_row_with_no_bookings_is_eligible():
    # booking_count=0 with total_revenue="0" is the documented default, not an error.
    row = _row(customer_id=2, booking_count=0, total_revenue="0", avg_spending=None,
               first_booking_date=None, last_booking_date=None, days_since_last_booking=None,
               favorite_hotel_id=None, favorite_location=None)
    result = run_prevalidation([row], run_id="run-1")
    assert result.eligible_customer_ids == [2]
    assert result.excluded == []


def test_negative_total_revenue_is_excluded():
    row = _row(customer_id=3, total_revenue="-40.00")
    result = run_prevalidation([row], run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["negative_revenue"]
    assert result.excluded == [{
        "customer_id": 3, "issue_types": ["negative_revenue"],
        "reasons": ["total_revenue is negative."],
    }]


def test_negative_avg_spending_is_excluded():
    row = _row(customer_id=4, avg_spending="-1.00")
    result = run_prevalidation([row], run_id="run-1")
    assert _event_types(result.audit_events) == ["negative_revenue"]
    assert result.audit_events[0]["field"] == "avg_spending"


def test_unparseable_revenue_is_excluded():
    row = _row(customer_id=5, total_revenue="not-a-number")
    result = run_prevalidation([row], run_id="run-1")
    assert _event_types(result.audit_events) == ["invalid_revenue_format"]
    assert result.audit_events[0]["raw_value"] == "not-a-number"


def test_missing_customer_id_is_excluded():
    row = _row(customer_id=None)
    result = run_prevalidation([row], run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["missing_required_feature"]
    assert result.audit_events[0]["field"] == "customer_id"


def test_missing_as_of_date_is_excluded():
    row = _row(as_of_date=None)
    result = run_prevalidation([row], run_id="run-1")
    assert _event_types(result.audit_events) == ["missing_required_feature"]
    assert result.audit_events[0]["field"] == "as_of_date"


def test_duplicate_customer_id_rows_are_both_excluded():
    rows = [_row(customer_id=1), _row(customer_id=1)]
    result = run_prevalidation(rows, run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["duplicate_feature_row", "duplicate_feature_row"]
    assert len(result.excluded) == 2


def test_row_can_have_multiple_issues_at_once():
    row = _row(customer_id=None, total_revenue="-5.00")
    result = run_prevalidation([row], run_id="run-1")
    assert set(_event_types(result.audit_events)) == {"missing_required_feature", "negative_revenue"}
    assert result.excluded[0]["issue_types"] == ["missing_required_feature", "negative_revenue"]


def test_multiple_rows_partition_into_eligible_and_excluded():
    rows = [_row(customer_id=1), _row(customer_id=2, total_revenue="-1.00")]
    result = run_prevalidation(rows, run_id="run-1")
    assert result.eligible_customer_ids == [1]
    assert [e["customer_id"] for e in result.excluded] == [2]
