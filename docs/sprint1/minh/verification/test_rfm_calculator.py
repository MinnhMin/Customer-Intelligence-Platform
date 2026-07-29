"""Unit tests cho RFM Calculator (docs/sprint1/minh/verification/rfm_calculator.py).

Chạy:
  $env:PYTHONPATH = "src"
  pytest docs/sprint1/minh/verification/test_rfm_calculator.py -v
  Remove-Item Env:PYTHONPATH
"""

import sys
from decimal import Decimal
from pathlib import Path

# Thêm đường dẫn tới folder chứa rfm_calculator.py
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from rfm_calculator import calc_r_score, calc_f_score, calc_m_score, compute_rfm


def test_calc_r_score():
    assert calc_r_score(10) == 5
    assert calc_r_score(30) == 5
    assert calc_r_score(31) == 4
    assert calc_r_score(90) == 4
    assert calc_r_score(91) == 3
    assert calc_r_score(180) == 3
    assert calc_r_score(181) == 2
    assert calc_r_score(365) == 2
    assert calc_r_score(366) == 1
    assert calc_r_score(None) == 1


def test_calc_f_score():
    assert calc_f_score(0) == 1
    assert calc_f_score(1) == 2
    assert calc_f_score(2) == 3
    assert calc_f_score(3) == 3
    assert calc_f_score(4) == 4
    assert calc_f_score(5) == 4
    assert calc_f_score(6) == 5
    assert calc_f_score(10) == 5


def test_calc_m_score():
    assert calc_m_score("0") == 1
    assert calc_m_score("0.00") == 1
    assert calc_m_score("10.00") == 2
    assert calc_m_score("50.00") == 2
    assert calc_m_score("50.01") == 3
    assert calc_m_score("200.00") == 3
    assert calc_m_score("200.01") == 4
    assert calc_m_score("500.00") == 4
    assert calc_m_score("500.01") == 5


def test_compute_rfm_customer_vip():
    base_row = {
        "customer_id": 1,
        "booking_count": 5,
        "total_revenue": "350.00",
        "avg_spending": "70.00",
        "first_booking_date": "2026-05-01",
        "last_booking_date": "2026-07-20",
        "days_since_last_booking": 3,
        "favorite_hotel_id": 10,
        "favorite_location": "Da Nang",
        "as_of_date": "2026-07-23",
        "data_version": "sprint1",
    }
    result = compute_rfm(base_row)

    # 11 cột gốc không đổi
    for key, val in base_row.items():
        assert result[key] == val

    # 8 cột RFM mở rộng
    assert result["recency_days"] == 3
    assert result["frequency_cnt"] == 5
    assert result["monetary_amt"] == "350.00"
    assert result["r_score"] == 5
    assert result["f_score"] == 4
    assert result["m_score"] == 4
    assert result["rfm_code"] == "R5F4M4"
    assert result["rfm_sum"] == 13


def test_compute_rfm_customer_new_no_booking():
    base_row = {
        "customer_id": 2,
        "booking_count": 0,
        "total_revenue": "0",
        "avg_spending": None,
        "first_booking_date": None,
        "last_booking_date": None,
        "days_since_last_booking": None,
        "favorite_hotel_id": None,
        "favorite_location": None,
        "as_of_date": "2026-07-23",
        "data_version": "sprint1",
    }
    result = compute_rfm(base_row)

    assert result["recency_days"] is None
    assert result["frequency_cnt"] == 0
    assert result["monetary_amt"] == "0"
    assert result["r_score"] == 1
    assert result["f_score"] == 1
    assert result["m_score"] == 1
    assert result["rfm_code"] == "R1F1M1"
    assert result["rfm_sum"] == 3
