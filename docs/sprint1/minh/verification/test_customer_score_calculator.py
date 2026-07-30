import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from customer_score_calculator import (
    RFM_SUM_MAX,
    RFM_SUM_MIN,
    TIER_BANDS,
    calc_customer_tier,
    compute_customer_score,
    sensitivity,
)


def _rfm_row(r, f, m, **overrides):
    base = {
        "customer_id": 1, "r_score": r, "f_score": f, "m_score": m,
        "rfm_code": f"R{r}F{f}M{m}", "rfm_sum": r + f + m,
    }
    base.update(overrides)
    return base


def test_tier_table_covers_every_rfm_sum_exactly_once():
    # customer_score_definition.md section 3: the three bands must partition
    # 3..15 -- a gap would make calc_customer_tier raise on a valid customer,
    # an overlap would make the tier depend on TIER_BANDS ordering.
    for rfm_sum in range(RFM_SUM_MIN, RFM_SUM_MAX + 1):
        matches = [band.name for band in TIER_BANDS if band.min_sum <= rfm_sum <= band.max_sum]
        assert len(matches) == 1, f"rfm_sum={rfm_sum} matched {matches}"


def test_calc_customer_tier_maps_band_boundaries():
    assert calc_customer_tier(3) == "Bronze"
    assert calc_customer_tier(6) == "Bronze"
    assert calc_customer_tier(7) == "Silver"
    assert calc_customer_tier(9) == "Silver"
    assert calc_customer_tier(10) == "Gold"
    assert calc_customer_tier(15) == "Gold"


def test_calc_customer_tier_rejects_sum_outside_valid_range():
    with pytest.raises(ValueError):
        calc_customer_tier(RFM_SUM_MIN - 1)
    with pytest.raises(ValueError):
        calc_customer_tier(RFM_SUM_MAX + 1)


def test_gold_is_reachable_without_spending():
    # customer_score_definition.md example 2 (case-02): 8 bookings but only
    # 5.00 USD still scores Gold, because rfm_sum weights f_score and m_score
    # equally. Recorded as a business rule question in section 6.4.
    row = compute_customer_score(_rfm_row(4, 5, 2, booking_count=8, total_revenue="5.00"))
    assert row["customer_tier"] == "Gold"
    assert row["rfm_sum"] == 11
    assert "Gold [10..15]" in row["score_explanation"]


def test_highest_revenue_customer_still_scores_bronze():
    # customer_score_definition.md example 4 (case-17): decision D3 keeps a paid
    # future booking out of Booking Count Scope, so the customer who paid the
    # most in the dataset lands in the lowest tier. Section 6.6.
    row = compute_customer_score(_rfm_row(1, 1, 3, booking_count=0, total_revenue="120.00"))
    assert row["customer_tier"] == "Bronze"
    assert row["rfm_sum"] == 5


def test_scoring_only_appends_columns():
    # customer_score_definition.md section 1.2: the 11 Sprint 1 columns and the
    # 8 RFM columns of S1-ANL-04 must survive scoring untouched.
    base = _rfm_row(5, 3, 3, booking_count=3, total_revenue="120.00")
    row = compute_customer_score(base)
    for key, value in base.items():
        assert row[key] == value
    assert set(row) - set(base) == {"customer_tier", "score_explanation"}


def test_sensitivity_conserves_customer_count_per_cutoff():
    rows = [{"rfm_sum": value} for value in [3, 5, 7, 8, 8, 9, 10, 11, 11, 11]]
    for split in sensitivity(rows, gold_cutoffs=(9, 10, 11, 12)):
        assert split.gold + split.silver + split.bronze == len(rows)


def test_sensitivity_gold_count_shrinks_as_cutoff_rises():
    rows = [{"rfm_sum": value} for value in [3, 5, 7, 8, 8, 9, 10, 11, 11, 11]]
    gold_counts = [split.gold for split in sensitivity(rows, gold_cutoffs=(9, 10, 11, 12))]
    assert gold_counts == sorted(gold_counts, reverse=True)
