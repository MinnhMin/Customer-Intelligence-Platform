import pytest

from customer_intelligence.customer360.scoring import compute_rfm_score, run_scoring

# RFM scoring.
pytestmark = pytest.mark.core_dq


def _row(**overrides) -> dict:
    base = {
        "customer_id": 1, "booking_count": 3, "total_revenue": "320.00",
        "days_since_last_booking": 12, "as_of_date": "2026-07-23", "data_version": "sprint1",
    }
    base.update(overrides)
    return base


# score_formula.md section 7, Ví dụ 1: R=3 days, F=5 bookings, M=350.00 USD.
def test_worked_example_1_active_high_value_customer():
    row = _row(customer_id=1001, booking_count=5, total_revenue="350.00", days_since_last_booking=3)
    score = compute_rfm_score(row)
    assert score["recency_score"] == 5
    assert score["frequency_score"] == 4
    assert score["monetary_score"] == 4
    assert score["customer_score"] == 83
    assert score["engagement_score"] is None
    assert score["score_basis"] == "RFM_ONLY"
    assert score["active_components"] == ["R", "F", "M"]
    assert score["formula_version"] == "sprint2-score-rfm-v1"


# score_formula.md section 7, Ví dụ 2: no booking, recency null, total_revenue "0".
def test_worked_example_2_no_booking_customer():
    row = _row(customer_id=1002, booking_count=0, total_revenue="0", days_since_last_booking=None)
    score = compute_rfm_score(row)
    assert score["recency_score"] == 1
    assert score["frequency_score"] == 1
    assert score["monetary_score"] == 1
    assert score["customer_score"] == 0


def test_zero_point_zero_zero_monetary_scores_the_same_as_zero():
    # "0" vs "0.00" mean different things upstream (no transaction vs a
    # transaction totalling zero) but score identically -- section 3.3.
    row = _row(total_revenue="0.00")
    assert compute_rfm_score(row)["monetary_score"] == 1


def test_recency_score_boundaries():
    cases = {30: 5, 31: 4, 90: 4, 91: 3, 180: 3, 181: 2, 365: 2, 366: 1, None: 1}
    for recency_days, expected in cases.items():
        row = _row(days_since_last_booking=recency_days)
        assert compute_rfm_score(row)["recency_score"] == expected, recency_days


def test_frequency_score_boundaries():
    cases = {0: 1, 1: 2, 2: 3, 3: 3, 4: 4, 5: 4, 6: 5, 10: 5}
    for booking_count, expected in cases.items():
        row = _row(booking_count=booking_count)
        assert compute_rfm_score(row)["frequency_score"] == expected, booking_count


def test_monetary_score_boundaries():
    cases = {"0": 1, "0.01": 2, "50.00": 2, "50.01": 3, "200.00": 3, "200.01": 4, "500.00": 4, "500.01": 5}
    for total_revenue, expected in cases.items():
        row = _row(total_revenue=total_revenue)
        assert compute_rfm_score(row)["monetary_score"] == expected, total_revenue


def test_run_scoring_only_scores_eligible_rows():
    rows = [_row(customer_id=1), _row(customer_id=2, total_revenue="-5.00")]
    excluded = [{"customer_id": 2, "issue_types": ["negative_revenue"], "reasons": ["total_revenue is negative."]}]
    result = run_scoring(
        rows, eligible_customer_ids=[1], excluded=excluded,
        run_id="score-1", source_run_id="source-1",
    )
    assert [s["customer_id"] for s in result.scores] == [1]
    assert result.scores[0]["run_id"] == "score-1"
    assert result.scores[0]["source_run_id"] == "source-1"
    assert result.skipped == excluded


def test_run_scoring_with_no_eligible_rows_scores_nothing():
    rows = [_row(customer_id=1, total_revenue="-5.00")]
    excluded = [{"customer_id": 1, "issue_types": ["negative_revenue"], "reasons": ["total_revenue is negative."]}]
    result = run_scoring(
        rows, eligible_customer_ids=[], excluded=excluded,
        run_id="score-1", source_run_id="source-1",
    )
    assert result.scores == []
    assert result.skipped == excluded


def test_run_scoring_skips_invalid_recency():
    result = run_scoring(
        [_row(days_since_last_booking=-1)], eligible_customer_ids=[1], excluded=[],
        run_id="score-1", source_run_id="source-1",
    )
    assert result.scores == []
    assert result.skipped == [{
        "customer_id": 1,
        "issue_types": ["negative_recency"],
        "reasons": ["days_since_last_booking is negative."],
    }]


def test_run_scoring_skips_invalid_booking_count():
    result = run_scoring(
        [_row(booking_count="3")], eligible_customer_ids=[1], excluded=[],
        run_id="score-1", source_run_id="source-1",
    )
    assert result.scores == []
    assert result.skipped[0]["issue_types"] == ["invalid_booking_count"]


def test_run_scoring_rejects_mixed_data_versions():
    rows = [_row(customer_id=1), _row(customer_id=2, data_version="sprint2")]
    with pytest.raises(ValueError, match="data_version"):
        run_scoring(
            rows, eligible_customer_ids=[1, 2], excluded=[],
            run_id="score-1", source_run_id="source-1",
        )
