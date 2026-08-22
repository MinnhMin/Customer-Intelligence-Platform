"""Revenue ranking for the Dashboard, and the guard on what reaches the screen.

The Sprint 2 VIP list is deliberately untouched by this feature. Its fields and order are
already locked by test_vip_list_filters_and_sorts, which asserts the exact key set of a
vip_list() row -- widening VIP_FIELDS would fail there -- so this module only covers what
the revenue ranking itself adds.
"""

from decimal import Decimal

import pytest

from customer_intelligence.dashboard.aggregations import (
    top_customers_by_revenue,
    vip_list,
)
from customer_intelligence.dashboard.presentation import (
    MISSING_NAME,
    TOP_CUSTOMER_PAGE_SIZE,
    TOP_CUSTOMER_TABLE_COLUMNS,
    VIP_TABLE_COLUMNS,
    paginate,
    top_customer_table_rows,
    top_customers_caption,
    vip_table_rows,
)

# Revenue ranking rules and the identity boundary.
pytestmark = pytest.mark.core_dq

AS_OF = "2026-07-23"


def _score_row(customer_id: int, segment: str = "VIP", score: int = 80) -> dict:
    return {
        "customer_id": customer_id,
        "segment": segment,
        "customer_score": score,
        "recency_score": 5,
        "frequency_score": 3,
        "monetary_score": 4,
        "rule_id": f"SEG_{segment.upper().replace(' ', '_')}",
        "as_of_date": AS_OF,
        "secondary_flags": [],
        "rule_version": "s2-segmentation-draft-v1",
        "explanation": "…",
    }


def test_ranking_is_revenue_descending():
    rows = [_score_row(1), _score_row(2), _score_row(3)]
    revenue = {1: Decimal("100.00"), 2: Decimal("2500.00"), 3: Decimal("900.00")}

    result = top_customers_by_revenue(rows, revenue)

    assert [row.customer_id for row in result.rows] == [2, 3, 1]


def test_equal_revenue_breaks_on_customer_id_ascending():
    """Same convention as vip_list() and favorite_hotel_id, so ties never render randomly."""
    rows = [_score_row(7), _score_row(3), _score_row(5)]
    revenue = {7: Decimal("500"), 3: Decimal("500"), 5: Decimal("500")}

    result = top_customers_by_revenue(rows, revenue)

    assert [row.customer_id for row in result.rows] == [3, 5, 7]


def test_zero_revenue_is_a_real_value_and_stays_in_the_ranking():
    rows = [_score_row(1), _score_row(2)]
    revenue = {1: Decimal("0"), 2: Decimal("10")}

    result = top_customers_by_revenue(rows, revenue)

    assert [row.customer_id for row in result.rows] == [2, 1]
    assert result.rows[1].total_revenue == Decimal("0")
    assert result.excluded_unknown_revenue == 0


def test_unknown_revenue_is_excluded_and_counted_not_ranked_as_zero():
    """Sprint 2 already refuses to read missing revenue as 0; the ranking must agree."""
    rows = [_score_row(1), _score_row(2), _score_row(3)]
    revenue = {1: Decimal("50"), 2: None, 3: Decimal("0")}

    result = top_customers_by_revenue(rows, revenue)

    assert [row.customer_id for row in result.rows] == [1, 3]
    assert result.excluded_unknown_revenue == 1
    assert 2 not in {row.customer_id for row in result.rows}


def test_customer_absent_from_the_revenue_source_counts_as_unknown():
    result = top_customers_by_revenue([_score_row(1)], {})

    assert result.rows == []
    assert result.excluded_unknown_revenue == 1


def test_caption_reports_the_excluded_customers_without_calling_them_zero():
    rows = [_score_row(1), _score_row(2)]
    result = top_customers_by_revenue(rows, {1: Decimal("5"), 2: None})

    caption = top_customers_caption(result)

    assert "1 khách" in caption
    assert "không xác định" in caption
    assert "không được tính bằng 0" in caption


def test_display_name_is_joined_and_missing_names_fall_back_safely():
    rows = [_score_row(1), _score_row(2)]
    revenue = {1: Decimal("10"), 2: Decimal("20")}

    result = top_customers_by_revenue(rows, revenue)
    table = top_customer_table_rows(result.rows, display_names={2: "Khách hàng số 2"})

    assert table[0]["Tên hiển thị"] == "Khách hàng số 2"
    assert table[1]["Tên hiển thị"] == MISSING_NAME


def test_pagination_keeps_absolute_rank_across_pages():
    rows = [_score_row(i) for i in range(1, 26)]
    revenue = {i: Decimal(str(1000 - i)) for i in range(1, 26)}
    result = top_customers_by_revenue(rows, revenue)

    page_two = paginate(result.rows, 2, TOP_CUSTOMER_PAGE_SIZE)
    table = top_customer_table_rows(page_two.rows, start_rank=page_two.start_index)

    assert page_two.page == 2
    assert [row["Hạng"] for row in table] == list(range(11, 21))


def test_each_table_renders_exactly_its_own_columns():
    """Exact shape per table, not a shared union: a union only proves nothing unknown
    appeared, while this proves each table renders what it is meant to and no more. The
    name join happens after the Sprint 2 aggregation guard, so this is the last thing
    between a stray profile field and the screen."""
    rows = [_score_row(1), _score_row(2)]
    revenue = {1: Decimal("10"), 2: Decimal("20")}
    names = {1: "Khách hàng số 1"}

    top = top_customer_table_rows(
        top_customers_by_revenue(rows, revenue).rows, display_names=names
    )
    vips = vip_table_rows(vip_list(rows), display_names=names)

    for row in top:
        assert set(row) == TOP_CUSTOMER_TABLE_COLUMNS
    for row in vips:
        assert set(row) == VIP_TABLE_COLUMNS

    for forbidden in ("email", "phone", "birthday", "date_of_birth", "gender", "nationality"):
        assert forbidden not in repr(top) + repr(vips)


def test_aggregation_holds_no_identity():
    """Names reach the screen through presentation only, the layer the allowlists guard."""
    result = top_customers_by_revenue([_score_row(1)], {1: Decimal("10")})

    assert not hasattr(result.rows[0], "display_name")
    assert set(result.rows[0].__dataclass_fields__) == {
        "customer_id",
        "segment",
        "total_revenue",
        "customer_score",
    }
