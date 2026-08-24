import pytest

from customer_intelligence.quality.prevalidation import run_prevalidation

# Feature-row validation and exclusion reasons.
pytestmark = pytest.mark.core_dq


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
    assert result.batch_rejected is False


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


def test_null_total_revenue_is_excluded_as_missing():
    # feature_dataset_contract.md section 3: total_revenue's "no data" default
    # is the string "0", produced unconditionally by customer360/metrics.py --
    # an actual null is a malformed row, unlike avg_spending which may be null.
    row = _row(total_revenue=None)
    result = run_prevalidation([row], run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["missing_required_feature"]
    assert result.audit_events[0]["field"] == "total_revenue"


def test_missing_total_revenue_key_is_excluded_as_missing():
    row = _row()
    del row["total_revenue"]
    result = run_prevalidation([row], run_id="run-1")
    assert _event_types(result.audit_events) == ["missing_required_feature"]
    assert result.audit_events[0]["field"] == "total_revenue"


def test_missing_booking_count_is_excluded_as_missing():
    row = _row()
    del row["booking_count"]
    result = run_prevalidation([row], run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["missing_required_feature"]
    assert result.audit_events[0]["field"] == "booking_count"


@pytest.mark.parametrize("field_name", ["avg_spending", "last_booking_date", "days_since_last_booking"])
def test_missing_nullable_segmentation_feature_is_excluded(field_name):
    row = _row()
    del row[field_name]

    result = run_prevalidation([row], run_id="run-1")

    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["missing_required_feature"]
    assert result.audit_events[0]["field"] == field_name


def test_null_booking_count_is_excluded_as_missing():
    result = run_prevalidation([_row(booking_count=None)], run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["missing_required_feature"]
    assert result.audit_events[0]["field"] == "booking_count"


def test_negative_booking_count_is_excluded():
    result = run_prevalidation([_row(booking_count=-1)], run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["negative_booking_count"]
    assert result.audit_events[0]["field"] == "booking_count"


def test_non_integer_booking_count_is_excluded():
    result = run_prevalidation([_row(booking_count="3")], run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["invalid_booking_count"]
    assert result.audit_events[0]["field"] == "booking_count"


def test_null_avg_spending_is_eligible():
    # avg_spending legitimately nulls when there's no paid booking.
    row = _row(avg_spending=None)
    result = run_prevalidation([row], run_id="run-1")
    assert result.eligible_customer_ids == [1]
    assert result.audit_events == []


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


def test_duplicate_customer_id_and_as_of_date_rows_are_both_excluded():
    rows = [_row(customer_id=1), _row(customer_id=1)]
    result = run_prevalidation(rows, run_id="run-1")
    assert result.eligible_customer_ids == []
    assert _event_types(result.audit_events) == ["duplicate_feature_row", "duplicate_feature_row"]
    assert len(result.excluded) == 2


def test_multiple_as_of_date_values_in_batch_are_rejected():
    # Logical key is (customer_id, as_of_date) per feature_dataset_contract.md
    # section 1 -- a batch spanning more than one as_of_date isn't a single
    # coherent snapshot, so it's rejected wholesale rather than checked row-by-row.
    rows = [_row(customer_id=1, as_of_date="2026-07-27"), _row(customer_id=2, as_of_date="2026-07-28")]
    result = run_prevalidation(rows, run_id="run-1")
    assert result.batch_rejected is True
    assert "2026-07-27" in result.batch_rejection_reason
    assert "2026-07-28" in result.batch_rejection_reason
    assert result.eligible_customer_ids == []
    assert result.excluded == []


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


def test_booking_duplicate_events_are_carried_forward_from_sprint1():
    source_issue_summary = {
        "duplicate_booking_conflicting": {
            "count": 2,
            "examples": [{"source_record_id": 42, "event_type": "duplicate_booking_conflicting"}],
        },
        "orphan_booking_hotel": {"count": 1, "examples": []},  # unrelated event type, must not leak through
    }
    result = run_prevalidation([_row()], run_id="run-1", source_issue_summary=source_issue_summary)
    assert result.carried_forward_issues == {
        "duplicate_booking_conflicting": source_issue_summary["duplicate_booking_conflicting"],
    }
    # Carried-forward Sprint 1 issues don't re-exclude rows already accepted downstream.
    assert result.eligible_customer_ids == [1]


def test_no_source_issue_summary_gives_empty_carried_forward_issues():
    result = run_prevalidation([_row()], run_id="run-1")
    assert result.carried_forward_issues == {}


def test_future_last_booking_date_is_excluded():
    result = run_prevalidation(
        [_row(last_booking_date="2026-07-28", days_since_last_booking=0)],
        run_id="run-1",
    )

    assert result.eligible_customer_ids == []
    assert result.excluded[0]["issue_types"] == ["future_last_booking_date"]
    assert result.audit_events[0]["field"] == "last_booking_date"


def test_inconsistent_recency_is_excluded():
    result = run_prevalidation([_row(days_since_last_booking=200)], run_id="run-1")

    assert result.eligible_customer_ids == []
    assert result.excluded[0]["issue_types"] == ["inconsistent_recency"]
    assert result.audit_events[0]["field"] == "days_since_last_booking"


def test_multiple_booking_metric_issues_are_all_reported():
    row = _row(booking_count=2, last_booking_date=None, days_since_last_booking=10)
    result = run_prevalidation([row], run_id="run-1")

    assert result.eligible_customer_ids == []
    assert result.excluded[0]["issue_types"] == [
        "inconsistent_recency",
        "missing_last_booking_date",
    ]
    assert {event["event_type"] for event in result.audit_events} == {
        "inconsistent_recency",
        "missing_last_booking_date",
    }
