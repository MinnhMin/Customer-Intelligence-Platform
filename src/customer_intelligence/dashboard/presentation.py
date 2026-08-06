"""Streamlit-free presentation helpers for the S2-ANL-03 Dashboard.

Pure formatting, KPI values, one-line insights and table shaping. These derive entirely
from the aggregations already computed in ``aggregations.py`` -- they never recompute a
score or segment, never re-derive revenue and add no business logic. Keeping them free of
Streamlit lets them be unit-tested and keeps ``app.py`` focused on layout only.

All user-facing text is Vietnamese, matching the dashboard UI.
"""

import math
from dataclasses import dataclass
from decimal import Decimal

from customer_intelligence.dashboard.aggregations import (
    OFFICIAL_SEGMENTS,
    RevenueDistribution,
    SegmentDistribution,
)

# VIP List UI pagination is local display only: it slices an already-ordered list, never
# touching scoring, segmentation or the business order of vip_list(). Options and default
# per the S2-ANL-03 spec.
VIP_PAGE_SIZE_OPTIONS: tuple[int, ...] = (10, 20, 50, 100)
DEFAULT_VIP_PAGE_SIZE = 20

# One consistent, readable palette shared by every chart. Each of the six segments gets a
# distinct hue so any two are easy to tell apart on both charts -- in particular Potential
# (violet) and New Customer (amber), the segments currently carrying real data, read very
# differently side by side. VIP is a positive teal and Churn Risk a warning red; High Value
# blue, Inactive slate-gray. Deliberately not a rainbow. Order follows OFFICIAL_SEGMENTS,
# and _segment_scale() binds these as an explicit domain->range so each segment keeps its
# color across both charts and across refreshes.
SEGMENT_COLORS: dict[str, str] = {
    "VIP": "#0F9D8B",          # teal / green -- high value, positive
    "High Value": "#3B6FB6",   # blue
    "Potential": "#7868C8",    # violet
    "New Customer": "#E9A23B",  # amber
    "Inactive": "#8B95A1",     # slate gray
    "Churn Risk": "#D95D4D",   # red -- attention
}


@dataclass(frozen=True)
class KpiValues:
    """Pre-formatted headline numbers for the KPI cards."""

    total_customers: str
    total_revenue: str  # formatted money, or "N/A" when revenue could not be traced
    vip_customers: str
    churn_customers: str
    revenue_available: bool


def axis_domain_max(values, *, factor: float = 1.15, minimum: float = 1.0) -> float:
    """Quantitative axis upper bound that leaves headroom past the largest bar.

    Charts print a value label just to the right of each bar; without extra room the label
    on the longest bar would be clipped at the axis edge. Returning ``peak * factor`` (with
    a positive floor when every value is zero) gives that room. Pure and deterministic so
    the headroom can be asserted in tests. Does not change data, tooltips or ordering.
    """
    peak = max((float(value) for value in values), default=0.0)
    if peak <= 0:
        return minimum
    return peak * factor


def format_money(value: Decimal) -> str:
    """Group thousands with two decimals, e.g. Decimal('1234.5') -> '1,234.50'."""
    return f"{value:,.2f}"


def format_int(value: int) -> str:
    """Group thousands, e.g. 1234 -> '1,234'."""
    return f"{value:,}"


def _count_by_segment(distribution: SegmentDistribution) -> dict[str, int]:
    return {row.segment: row.count for row in distribution.rows}


def kpi_values(
    distribution: SegmentDistribution,
    revenue: RevenueDistribution,
    revenue_available: bool,
) -> KpiValues:
    """Headline KPIs. Revenue shows 'N/A' (never 0) when the source could not be traced."""
    counts = _count_by_segment(distribution)
    return KpiValues(
        total_customers=format_int(distribution.total),
        total_revenue=format_money(revenue.grand_total) if revenue_available else "N/A",
        vip_customers=format_int(counts.get("VIP", 0)),
        churn_customers=format_int(counts.get("Churn Risk", 0)),
        revenue_available=revenue_available,
    )


def segment_insight(distribution: SegmentDistribution) -> str:
    """One sentence describing the published segment mix (largest segment)."""
    if distribution.total == 0:
        return "Chưa có khách hàng nào được chấm điểm trong snapshot này."
    top = max(distribution.rows, key=lambda row: row.count)
    if top.count == 0:
        return "Chưa có khách hàng nào thuộc sáu segment chính thức."
    return f"Segment đông nhất: {top.segment} với {format_int(top.count)} khách ({top.pct:.1f}%)."


def revenue_insight(revenue: RevenueDistribution, revenue_available: bool) -> str:
    """One sentence describing published revenue (top-revenue segment)."""
    if not revenue_available:
        return "Chưa truy vết được doanh thu nguồn từ Sprint 1 nên không thể hiển thị doanh thu."
    if revenue.grand_total == 0:
        return "Chưa ghi nhận doanh thu cho snapshot này."
    top = max(revenue.rows, key=lambda row: row.total_revenue)
    return f"Doanh thu cao nhất đến từ segment {top.segment} ({format_money(top.total_revenue)})."


def segment_table_rows(distribution: SegmentDistribution) -> list[dict]:
    """Raw Segment Distribution rows with Vietnamese column labels."""
    return [
        {"Segment": row.segment, "Số khách": row.count, "Tỷ lệ %": round(row.pct, 2)}
        for row in distribution.rows
    ]


def revenue_table_rows(revenue: RevenueDistribution) -> list[dict]:
    """Raw Revenue Distribution rows with Vietnamese column labels."""
    return [
        {
            "Segment": row.segment,
            "Doanh thu": format_money(row.total_revenue),
            "Số khách tính doanh thu": row.revenue_customer_count,
            "Khách thiếu doanh thu": row.missing_revenue_count,
        }
        for row in revenue.rows
    ]


def vip_table_rows(vips: list[dict], *, start_rank: int = 1) -> list[dict]:
    """Shape the VIP list for display: add a 1-based rank, keep the given order, no PII.

    The input order (customer_score desc, then customer_id asc) is preserved; rank simply
    numbers that order. ``start_rank`` lets a paginated page keep the customer's rank within
    the full list (e.g. page 2 with size 20 starts at 21). Only non-PII score fields shown.
    """
    return [
        {
            "Hạng": rank,
            "Customer ID": row.get("customer_id"),
            "Customer Score": row.get("customer_score"),
            "R": row.get("recency_score"),
            "F": row.get("frequency_score"),
            "M": row.get("monetary_score"),
            "Rule": row.get("rule_id"),
        }
        for rank, row in enumerate(vips, start=start_rank)
    ]


@dataclass(frozen=True)
class VipPage:
    """One page of the VIP list plus the labels/flags the UI needs to render pagination.

    Pure slice of an already-ordered VIP list: the business order (customer_score desc, then
    customer_id asc) from ``vip_list()`` is preserved -- pagination only windows it, never
    reorders it. ``page`` is already clamped into ``[1, total_pages]``; ``start_index`` /
    ``end_index`` are 1-based inclusive positions in the full list (both 0 when empty).
    """

    rows: list[dict]
    total: int
    page: int
    total_pages: int
    page_size: int
    start_index: int
    end_index: int
    has_prev: bool
    has_next: bool

    @property
    def range_label(self) -> str:
        if self.total == 0:
            return "Không có khách VIP nào để hiển thị."
        return f"Hiển thị {self.start_index}–{self.end_index} / {self.total} khách VIP"

    @property
    def page_label(self) -> str:
        return f"Trang {self.page} / {self.total_pages}"


def paginate_vips(vips: list[dict], page: int, page_size: int) -> VipPage:
    """Window an already-ordered VIP list to one page, clamping ``page`` into range.

    ``vips`` must already carry the business order from ``vip_list()``; this only slices it,
    so the order can never change. A non-positive or out-of-range ``page`` (e.g. a stale page
    number after the VIP list shrank) is clamped to the nearest valid page, so the slice can
    never index out of bounds. ``page_size`` must be a positive integer.
    """
    if page_size <= 0:
        raise ValueError("page_size must be a positive integer.")
    total = len(vips)
    total_pages = max(1, math.ceil(total / page_size))
    page = max(1, min(page, total_pages))
    start = (page - 1) * page_size
    end = min(start + page_size, total)
    return VipPage(
        rows=vips[start:end],
        total=total,
        page=page,
        total_pages=total_pages,
        page_size=page_size,
        start_index=start + 1 if total else 0,
        end_index=end,
        has_prev=page > 1,
        has_next=page < total_pages,
    )
