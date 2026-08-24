import sys
from decimal import Decimal
from pathlib import Path

import pytest

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from rfm_calculator import calc_f_score, calc_m_score, calc_r_score, compute_rfm


def _feature_row(**overrides):
    base = {
        "customer_id": 1, "booking_count": 0, "total_revenue": "0", "avg_spending": None,
        "first_booking_date": None, "last_booking_date": None, "days_since_last_booking": None,
        "favorite_hotel_id": None, "favorite_location": None,
        "as_of_date": "2026-07-23", "data_version": "sprint1",
    }
    base.update(overrides)
    return base


def test_calc_r_score_maps_band_boundaries():
    # rfm_feature_specification.md section 2.2 A.
    assert calc_r_score(10) == 5
    assert calc_r_score(30) == 5
    assert calc_r_score(31) == 4
    assert calc_r_score(90) == 4
    assert calc_r_score(91) == 3
    assert calc_r_score(180) == 3
    assert calc_r_score(181) == 2
    assert calc_r_score(365) == 2
    assert calc_r_score(366) == 1


def test_calc_r_score_treats_never_booked_as_lowest_band():
    assert calc_r_score(None) == 1


def test_calc_f_score_maps_band_boundaries():
    # rfm_feature_specification.md section 2.2 B.
    assert calc_f_score(0) == 1
    assert calc_f_score(1) == 2
    assert calc_f_score(2) == 3
    assert calc_f_score(3) == 3
    assert calc_f_score(4) == 4
    assert calc_f_score(5) == 4
    assert calc_f_score(6) == 5
    assert calc_f_score(10) == 5


def test_calc_m_score_maps_band_boundaries():
    # rfm_feature_specification.md section 2.2 C: bounds are exclusive, so a
    # customer sitting exactly on 50.00 stays in the band below.
    assert calc_m_score("0") == 1
    assert calc_m_score("0.00") == 1
    assert calc_m_score("10.00") == 2
    assert calc_m_score("50.00") == 2
    assert calc_m_score("50.01") == 3
    assert calc_m_score("200.00") == 3
    assert calc_m_score("200.01") == 4
    assert calc_m_score("500.00") == 4
    assert calc_m_score("500.01") == 5


def test_calc_m_score_accepts_decimal_as_well_as_string():
    # compute_customer_metrics() returns total_revenue as Decimal; the pipeline's
    # JSON output carries the same value as a string. Both must score alike, or
    # moving this function into src/ would silently change results.
    assert calc_m_score(Decimal("120.00")) == calc_m_score("120.00") == 3
    assert calc_m_score(Decimal("0")) == 1


def test_compute_rfm_scores_an_active_paying_customer():
    row = _feature_row(
        booking_count=5, total_revenue="350.00", avg_spending="70.00",
        first_booking_date="2026-05-01", last_booking_date="2026-07-20",
        days_since_last_booking=3, favorite_hotel_id=10, favorite_location="Da Nang",
    )
    result = compute_rfm(row)
    assert result["rfm_code"] == "R5F4M4"
    assert result["rfm_sum"] == 13


def test_compute_rfm_scores_a_customer_with_no_bookings():
    result = compute_rfm(_feature_row())
    assert result["recency_days"] is None
    assert result["frequency_cnt"] == 0
    assert result["monetary_amt"] == "0"
    assert result["rfm_code"] == "R1F1M1"
    assert result["rfm_sum"] == 3


def test_compute_rfm_only_appends_columns():
    # rfm_feature_specification.md section 3: the 11 Sprint 1 columns must
    # survive untouched; RFM adds 8 extended columns beside them.
    row = _feature_row(booking_count=2, total_revenue="80.00", days_since_last_booking=43)
    result = compute_rfm(row)
    for key, value in row.items():
        assert result[key] == value
    assert set(result) - set(row) == {
        "recency_days", "frequency_cnt", "monetary_amt",
        "r_score", "f_score", "m_score", "rfm_code", "rfm_sum",
    }


def test_compute_rfm_rejects_row_missing_a_required_column():
    # A missing column means malformed pipeline output, not an inactive
    # customer, so it must not be defaulted into a legitimate-looking R1F1M1.
    row = _feature_row(booking_count=3, total_revenue="120.00")
    del row["days_since_last_booking"]
    with pytest.raises(KeyError):
        compute_rfm(row)
