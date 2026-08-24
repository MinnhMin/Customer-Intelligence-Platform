"""Unit tests for the S2-ANL-06 simple CLV experiment pure logic (experiments/clv.py).

Pure logic only: no file IO. All money assertions use exact string form (Decimal-backed).
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from customer_intelligence.experiments.clv import (
    FORMULA_VERSION,
    REASON_NO_BOOKING,
    REASON_NO_PAID,
    CLVExperimentError,
    build_clv_experiment,
    compute_customer_clv,
)

AS_OF = "2026-07-23"


def _row(customer_id, booking_count, total_revenue, avg_spending, first, last, recency, **extra):
    return {
        "customer_id": customer_id,
        "booking_count": booking_count,
        "total_revenue": total_revenue,
        "avg_spending": avg_spending,
        "first_booking_date": first,
        "last_booking_date": last,
        "days_since_last_booking": recency,
        "as_of_date": AS_OF,
        "data_version": "sprint1",
        **extra,
    }


def _recent(recency_days: int) -> str:
    return (date(2026, 7, 23) - timedelta(days=recency_days)).isoformat()


# --- active-customer formula ---------------------------------------------------------


def test_active_customer_formula_end_to_end():
    # first_booking 2026-01-10 -> observation_days = 194 + 1 = 195; months = 195/30.4375.
    row = _row(1001, 5, "350.00", "70.00", "2026-01-10", "2026-07-20", 3)
    out = compute_customer_clv(row)
    assert out["historical_value"] == Decimal("350.00")
    assert out["observation_months"] == Decimal("6.4066")
    assert out["historical_booking_rate"] == Decimal("0.7804")
    assert out["activity_multiplier"] == Decimal("1.00")
    assert out["expected_future_bookings"] == Decimal("9.3654")
    assert out["projected_future_value"] == Decimal("655.58")
    assert out["clv_simple_total"] == Decimal("1005.58")  # 350.00 + 655.58
    assert out["projection_reason"] == "RECENCY_0_90"
    assert out["formula_version"] == FORMULA_VERSION


def test_clv_total_equals_historical_plus_projected():
    out = compute_customer_clv(_row(1, 4, "200.00", "50.00", "2025-06-01", _recent(120), 120))
    assert out["clv_simple_total"] == out["historical_value"] + out["projected_future_value"]


# --- recency boundaries --------------------------------------------------------------


@pytest.mark.parametrize(
    "recency, multiplier, reason",
    [
        (90, "1.00", "RECENCY_0_90"),
        (91, "0.50", "RECENCY_91_180"),
        (180, "0.50", "RECENCY_91_180"),
        (181, "0.20", "RECENCY_181_365"),
        (365, "0.20", "RECENCY_181_365"),
        (366, "0.00", "RECENCY_OVER_365"),
    ],
)
def test_recency_boundaries(recency, multiplier, reason):
    out = compute_customer_clv(_row(1, 3, "300.00", "100.00", "2024-01-01", _recent(recency), recency))
    assert out["activity_multiplier"] == Decimal(multiplier)
    assert out["projection_reason"] == reason
    if multiplier == "0.00":
        assert out["projected_future_value"] == Decimal("0.00")


# --- valid-but-no-projection cases ---------------------------------------------------


def test_no_booking_keeps_historical_but_zero_projection():
    out = compute_customer_clv(_row(2, 0, "0", None, None, None, None))
    assert out["projection_reason"] == REASON_NO_BOOKING
    assert out["historical_value"] == Decimal("0.00")
    assert out["projected_future_value"] == Decimal("0.00")
    assert out["expected_future_bookings"] == Decimal("0.0000")
    assert out["observation_months"] is None
    assert out["historical_booking_rate"] is None
    assert out["activity_multiplier"] is None


def test_recency_null_gives_no_projection():
    # booking dates present but recency signal is null -> cannot project a cadence. (booking
    # dates missing with booking_count>0 is a hard error instead; see the date-validation tests.)
    out = compute_customer_clv(_row(3, 2, "80.00", "40.00", "2026-01-10", "2026-06-01", None))
    assert out["projection_reason"] == REASON_NO_BOOKING
    assert out["projected_future_value"] == Decimal("0.00")


def test_booking_count_zero_but_revenue_positive_keeps_revenue():
    # Valid state: Booking Count Scope and Paid Transaction Scope are independent.
    out = compute_customer_clv(_row(4, 0, "120.00", None, None, None, None))
    assert out["projection_reason"] == REASON_NO_BOOKING
    assert out["historical_value"] == Decimal("120.00")
    assert out["clv_simple_total"] == Decimal("120.00")
    assert out["projected_future_value"] == Decimal("0.00")


def test_avg_spending_null_gives_no_paid_reason():
    out = compute_customer_clv(_row(5, 2, "0.00", None, "2026-01-10", _recent(52), 52))
    assert out["projection_reason"] == REASON_NO_PAID
    assert out["projected_future_value"] == Decimal("0.00")
    assert out["avg_spending"] is None


def test_avg_spending_derivation_is_never_used():
    # booking_count=0, revenue>0: must NOT compute avg = revenue/booking_count (div-by-zero /
    # wrong scope). Projection stays 0 rather than inventing a spend-per-booking.
    out = compute_customer_clv(_row(6, 0, "500.00", None, None, None, None))
    assert out["projected_future_value"] == Decimal("0.00")
    assert out["avg_spending"] is None


# --- invalid money -------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["-1.00", "NaN", "Infinity", "-Infinity", "abc"])
def test_invalid_total_revenue_rejected(bad):
    with pytest.raises(CLVExperimentError):
        compute_customer_clv(_row(1, 1, bad, "10.00", "2026-01-10", _recent(10), 10))


def test_total_revenue_overflow_to_float_is_moot_but_decimal_ok():
    # Money stays Decimal (never cast to float), so a large finite Decimal is accepted exactly.
    out = compute_customer_clv(_row(1, 0, "1000000000.00", None, None, None, None))
    assert out["historical_value"] == Decimal("1000000000.00")


def test_money_that_cannot_be_serialized_is_rejected():
    with pytest.raises(CLVExperimentError, match="precision"):
        compute_customer_clv(_row(1, 0, "1e9999", None, None, None, None))


@pytest.mark.parametrize("bad", ["-5.00", "NaN", "Infinity", "xyz"])
def test_invalid_avg_spending_rejected(bad):
    with pytest.raises(CLVExperimentError):
        compute_customer_clv(_row(1, 2, "50.00", bad, "2026-01-10", _recent(10), 10))


def test_negative_or_wrong_type_booking_count_rejected():
    with pytest.raises(CLVExperimentError):
        compute_customer_clv(_row(1, -1, "50.00", "10.00", "2026-01-10", _recent(10), 10))
    with pytest.raises(CLVExperimentError):
        compute_customer_clv(_row(1, True, "50.00", "10.00", "2026-01-10", _recent(10), 10))


# --- invalid / inconsistent dates ----------------------------------------------------


def test_missing_booking_dates_when_bookings_exist_fails():
    with pytest.raises(CLVExperimentError, match="missing"):
        compute_customer_clv(_row(1, 2, "50.00", "25.00", None, None, 10))


def test_booking_date_after_as_of_fails():
    with pytest.raises(CLVExperimentError, match="after as_of_date"):
        compute_customer_clv(_row(1, 1, "50.00", "50.00", "2026-08-01", "2026-08-01", 0))


def test_first_booking_date_after_last_booking_date_fails():
    with pytest.raises(CLVExperimentError, match="first_booking_date"):
        compute_customer_clv(_row(1, 1, "50.00", "50.00", "2026-07-20", "2026-07-13", 10))


def test_invalid_date_string_fails():
    with pytest.raises(CLVExperimentError, match="ISO date"):
        compute_customer_clv(_row(1, 1, "50.00", "50.00", "not-a-date", _recent(10), 10))


def test_inconsistent_recency_and_last_booking_fails():
    # last_booking 40 days ago but days_since_last_booking says 5 -> inconsistent.
    out_row = _row(1, 1, "50.00", "50.00", "2026-01-10", _recent(40), 5)
    with pytest.raises(CLVExperimentError, match="inconsistent"):
        compute_customer_clv(out_row)


# --- no leakage / determinism --------------------------------------------------------


def test_segment_and_score_fields_never_affect_clv():
    clean = _row(1, 5, "350.00", "70.00", "2026-01-10", _recent(3), 3)
    poisoned = {**clean, "segment": "VIP", "customer_score": 99, "rule_id": "SEG_VIP",
                "recency_score": 5, "kmeans_cluster": 2}
    assert compute_customer_clv(poisoned) == compute_customer_clv(clean)


def test_build_experiment_is_deterministic():
    rows = [
        _row(1, 5, "350.00", "70.00", "2026-01-10", _recent(3), 3),
        _row(2, 0, "0", None, None, None, None),
        _row(3, 2, "120.00", "60.00", "2025-06-01", _recent(200), 200),
    ]
    kwargs = dict(source_run_id="s", prevalidation_run_id="p", as_of_date=AS_OF, data_version="sprint1")
    a = build_clv_experiment(rows, [1, 2, 3], **kwargs)
    b = build_clv_experiment(rows, [1, 2, 3], **kwargs)
    assert a.rows == b.rows
    assert a.report["reproducibility_checksum"] == b.report["reproducibility_checksum"]


def test_build_experiment_reports_counts_and_summary():
    rows = [
        _row(1, 5, "300.00", "60.00", "2026-01-10", _recent(3), 3),     # projected
        _row(2, 0, "120.00", None, None, None, None),                    # no booking
        _row(3, 2, "0.00", None, "2025-06-01", _recent(52), 52),         # no paid
    ]
    result = build_clv_experiment(
        rows, [1, 2, 3], source_run_id="s", prevalidation_run_id="p", as_of_date=AS_OF, data_version="sprint1",
    )
    assert result.report["eligible_customer_count"] == 3
    assert result.report["projected_customer_count"] == 1
    assert result.report["no_projection_by_reason"] == {REASON_NO_BOOKING: 1, REASON_NO_PAID: 1}
    assert result.report["summary"]["historical_value"]["total"] == Decimal("420.00")
    assert result.report["config"]["horizon_months"] == 12


def test_missing_eligible_feature_row_fails():
    with pytest.raises(CLVExperimentError, match="missing"):
        build_clv_experiment(
            [_row(1, 1, "5.00", "5.00", "2026-01-10", _recent(10), 10)],
            [1, 999],
            source_run_id="s", prevalidation_run_id="p", as_of_date=AS_OF, data_version="sprint1",
        )


def test_quarantined_duplicate_rows_do_not_block_another_eligible_customer():
    rows = [
        _row(1, 1, "5.00", "5.00", "2026-01-10", _recent(10), 10),
        _row(1, 1, "5.00", "5.00", "2026-01-10", _recent(10), 10),
        _row(2, 1, "5.00", "5.00", "2026-01-10", _recent(10), 10),
    ]

    result = build_clv_experiment(
        rows, [2], source_run_id="s", prevalidation_run_id="p", as_of_date=AS_OF, data_version="sprint1",
    )

    assert [row["customer_id"] for row in result.rows] == [2]
