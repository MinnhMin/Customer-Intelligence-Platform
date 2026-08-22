from datetime import date, timedelta

import pytest

from customer_intelligence.customer360.segmentation import RULE_VERSION, run_segmentation, segment_customer

# Segment assignment rules.
pytestmark = pytest.mark.core_dq


def _feature(**overrides) -> dict:
    row = {
        "customer_id": 1,
        "booking_count": 5,
        "total_revenue": "350.00",
        "avg_spending": "70.00",
        "first_booking_date": "2026-01-01",
        "last_booking_date": "2026-06-23",
        "days_since_last_booking": 30,
        "as_of_date": "2026-07-23",
        "data_version": "sprint1",
    }
    row.update(overrides)
    if "days_since_last_booking" in overrides and "last_booking_date" not in overrides:
        recency_days = overrides["days_since_last_booking"]
        row["last_booking_date"] = (
            None if recency_days is None else (date(2026, 7, 23) - timedelta(days=recency_days)).isoformat()
        )
    return row


def _profile(**overrides) -> dict:
    profile = {"customer_id": 1, "created_at": "2026-07-13T00:00:00+00:00"}
    profile.update(overrides)
    return profile


def test_vip_output_is_explainable():
    result = segment_customer(_feature(), _profile())

    assert result["segment"] == "VIP"
    assert result["rule_id"] == "SEG_VIP"
    assert result["rule_version"] == RULE_VERSION
    assert result["secondary_flags"] == []
    assert "RFM sum 13" in result["explanation"]
    assert "RFM sum 13 (>=10)" in result["explanation"]
    assert "M score 4 (>=3)" in result["explanation"]
    assert "frequency 5 (>=5)" in result["explanation"]
    assert "recency 30 ngày (<=180)" in result["explanation"]


@pytest.mark.parametrize(
    ("overrides", "expected_segment"),
    [
        ({"days_since_last_booking": 181}, "Churn Risk"),
        ({"days_since_last_booking": 365}, "Churn Risk"),
        ({"days_since_last_booking": 366}, "Inactive"),
    ],
)
def test_recency_boundaries(overrides, expected_segment):
    result = segment_customer(_feature(**overrides), _profile())

    assert result["segment"] == expected_segment


def test_churn_risk_takes_precedence_and_keeps_vip_secondary_flag():
    result = segment_customer(_feature(days_since_last_booking=200), _profile())

    assert result["segment"] == "Churn Risk"
    assert result["rule_id"] == "SEG_CHURN_RISK"
    assert result["secondary_flags"] == ["VIP"]


def test_high_value_is_selected_when_vip_does_not_match():
    result = segment_customer(
        _feature(booking_count=1, total_revenue="120.00", avg_spending="120.00", days_since_last_booking=60),
        _profile(),
    )

    assert result["segment"] == "High Value"
    assert result["rule_id"] == "SEG_HIGH_VALUE"
    assert "RFM sum 9 ([7..9])" in result["explanation"]
    assert "M score 3 (>=3)" in result["explanation"]
    assert "recency 60 ngày (<=180)" in result["explanation"]


@pytest.mark.parametrize(
    ("created_at", "expected_segment"),
    [
        ("2026-07-23T00:00:00+00:00", "New Customer"),
        ("2026-06-23T00:00:00+00:00", "New Customer"),
        ("2026-06-22T00:00:00+00:00", "Potential"),
    ],
)
def test_new_customer_profile_age_boundaries(created_at, expected_segment):
    result = segment_customer(
        _feature(
            booking_count=0,
            total_revenue="0",
            avg_spending=None,
            last_booking_date=None,
            days_since_last_booking=None,
        ),
        _profile(created_at=created_at),
    )

    assert result["segment"] == expected_segment
    if expected_segment == "New Customer":
        assert "[0..30]" in result["explanation"]


def test_booking_count_zero_does_not_imply_new_customer_when_paid_transaction_exists():
    result = segment_customer(
        _feature(
            booking_count=0,
            total_revenue="120.00",
            avg_spending="120.00",
            last_booking_date=None,
            days_since_last_booking=None,
        ),
        _profile(),
    )

    assert result["segment"] == "Potential"


def test_missing_profile_timestamp_skips_new_customer_rule_but_uses_fallback():
    result = segment_customer(
        _feature(
            booking_count=0,
            total_revenue="0",
            avg_spending=None,
            last_booking_date=None,
            days_since_last_booking=None,
        ),
        _profile(created_at=None),
    )

    assert result["segment"] == "Potential"


def test_future_profile_timestamp_is_rejected():
    with pytest.raises(ValueError, match="after as_of_date"):
        segment_customer(_feature(), _profile(created_at="2026-07-24T00:00:00+00:00"))


def test_profile_customer_id_string_is_normalized_for_matching():
    result = segment_customer(_feature(), _profile(customer_id="1"))

    assert result["customer_id"] == 1


def test_batch_segmentation_normalizes_profile_customer_id_for_joining():
    result = run_segmentation(
        [_feature()],
        [_profile(customer_id="1")],
        [1],
        [],
        run_id="segment-1",
        source_run_id="source-1",
    )

    assert [row["customer_id"] for row in result.segments] == [1]
    assert result.skipped == []


def test_inconsistent_last_booking_metrics_are_rejected():
    with pytest.raises(ValueError, match="days_since_last_booking"):
        segment_customer(
            _feature(last_booking_date="2026-07-22", days_since_last_booking=200),
            _profile(),
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"total_revenue": None},
        {"booking_count": -1},
        {"days_since_last_booking": -1},
    ],
)
def test_invalid_feature_row_cannot_receive_a_segment(overrides):
    with pytest.raises(ValueError):
        segment_customer(_feature(**overrides), _profile())
