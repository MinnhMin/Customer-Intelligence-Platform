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
    FALLBACK_RULE_ID,
    RevenueDistribution,
    SegmentDistribution,
)

# VIP List UI pagination is local display only: it slices an already-ordered list, never
# touching scoring, segmentation or the business order of vip_list(). Options and default
# per the S2-ANL-03 spec.
VIP_PAGE_SIZE_OPTIONS: tuple[int, ...] = (10, 20, 50, 100)
DEFAULT_VIP_PAGE_SIZE = 20

# The revenue ranking is a "top N" table, so it opens on a short page rather than
# offering a page-size control the reader has to think about.
TOP_CUSTOMER_PAGE_SIZE = 10

# One palette shared by both charts, grouped by what the segments mean rather than by
# hue variety. A rainbow gives six equally loud colors and no reading order; this gives
# three bands the eye can sort at a glance:
#
#   value    VIP, High Value        -- blue, dark to light
#   neutral  Potential, New Customer -- blue-grey to light grey
#   risk     Inactive, Churn Risk    -- orange, then red
#
# Colour only speeds up reading. Every bar still carries its segment name on the axis and
# its count/revenue as a label, so the charts stay complete for a reader who cannot rely
# on colour. Red means Churn Risk and nothing else -- it is never a data or system alert.
#
# Order follows OFFICIAL_SEGMENTS and _segment_scale() binds these as an explicit
# domain->range, so a segment keeps its colour across both charts, across refreshes and
# regardless of the order rows arrive in.
SEGMENT_COLORS: dict[str, str] = {
    "VIP": "#1F4E9C",           # deep blue -- highest value
    "High Value": "#5B8FD4",    # lighter blue -- same family, one step down
    "Potential": "#7C8B9E",     # blue-grey -- neutral, still on the blue side
    "New Customer": "#C2C7CE",  # light grey -- clearly lighter than Potential
    "Inactive": "#E08A34",      # orange -- attention
    "Churn Risk": "#C4453C",    # red -- attention, highest urgency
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


# Sprint 1 only accepts USD and quarantines other currencies, so every published figure
# on this dashboard is USD. The unit is written next to the number rather than assumed:
# a bare "6.000" forces the reader to guess, and the currency question for production
# is still open with Team A.
CURRENCY_LABEL = "USD"
CURRENCY_SCOPE_NOTE = "USD (phạm vi Sprint 1)"


def format_money(value: Decimal) -> str:
    """Vietnamese numeric formatting without inventing a zero fractional part.

    ``Decimal('6000.00')`` becomes ``6.000`` rather than ``6,000.00``. A non-zero
    fractional part remains visible with a comma decimal separator, so
    ``Decimal('1234.5')`` becomes ``1.234,50``. This is presentation only: the Decimal
    itself remains untouched for every aggregation and chart scale.
    """
    grouped, fractional = f"{value:,.2f}".split(".")
    localized = grouped.replace(",", ".")
    return localized if fractional == "00" else f"{localized},{fractional}"


def format_usd(value: Decimal) -> str:
    """Money with its unit attached, e.g. Decimal('1234.5') -> '1.234,50 USD'."""
    return f"{format_money(value)} {CURRENCY_LABEL}"


def format_pct(value: float) -> str:
    """Percentage carrying its sign, e.g. 35.0 -> '35.0%'."""
    return f"{value:.1f}%"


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
        total_revenue=format_usd(revenue.grand_total) if revenue_available else "N/A",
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
    return (
        f"Nhóm đông nhất là {top.segment}: {format_int(top.count)} khách, "
        f"chiếm {format_pct(top.pct)} tổng số."
    )


def revenue_insight(revenue: RevenueDistribution, revenue_available: bool) -> str:
    """One sentence describing published revenue (top-revenue segment)."""
    if not revenue_available:
        return "Chưa truy vết được doanh thu nguồn từ Sprint 1 nên không thể hiển thị doanh thu."
    if revenue.grand_total == 0:
        return "Chưa ghi nhận doanh thu cho snapshot này."
    top = max(revenue.rows, key=lambda row: row.total_revenue)
    share = float(top.total_revenue) / float(revenue.grand_total) * 100.0
    # Says what the bars alone do not: how concentrated revenue is in one group.
    return (
        f"Nhóm {top.segment} mang về {format_usd(top.total_revenue)}, "
        f"tức {format_pct(share)} tổng doanh thu."
    )


def segment_table_rows(distribution: SegmentDistribution) -> list[dict]:
    """Raw Segment Distribution rows with Vietnamese column labels."""
    return [
        {"Nhóm khách hàng": row.segment, "Số khách": row.count, "Tỷ lệ": format_pct(row.pct)}
        for row in distribution.rows
    ]


def revenue_table_rows(revenue: RevenueDistribution) -> list[dict]:
    """Raw Revenue Distribution rows with Vietnamese column labels."""
    return [
        {
            "Nhóm khách hàng": row.segment,
            "Doanh thu (USD)": format_money(row.total_revenue),
            "Khách có doanh thu hợp lệ": row.revenue_customer_count,
            "Khách thiếu doanh thu": row.missing_revenue_count,
        }
        for row in revenue.rows
    ]


# The three RFM components, named once for the whole dashboard. Each label carries its
# letter because the components are published on a 1-5 scale while customer_score is
# 0-100, and a reader seeing "5" beside "83" has no other way to tell the two scales
# apart. One definition rather than one per table: the VIP list, the revenue ranking and
# the customer detail all show these same three fields, and naming them separately is
# exactly how the same component came to be "Thường xuyên" on one screen and "Tần suất"
# on another.
RFM_COMPONENT_LABELS: tuple[tuple[str, str], ...] = (
    ("recency_score", "Gần đây (R)"),
    ("frequency_score", "Tần suất (F)"),
    ("monetary_score", "Chi tiêu (M)"),
)
RECENCY_LABEL, FREQUENCY_LABEL, MONETARY_LABEL = (
    label for _field, label in RFM_COMPONENT_LABELS
)


# The exact columns each table renders. One allowlist per table rather than a shared
# union: a union only proves no unknown key appeared, while these prove each table renders
# the columns it is supposed to and no others. That matters most for the VIP table, whose
# name column is joined here -- after the reconciliation guard on aggregations["vip_list"]
# has already run, so this is the only thing standing between a stray profile field and
# the screen.
VIP_TABLE_COLUMNS: frozenset[str] = frozenset(
    {
        "Hạng",
        "Tên hiển thị",
        "Customer ID",
        "Điểm khách hàng",
        RECENCY_LABEL,
        FREQUENCY_LABEL,
        MONETARY_LABEL,
    }
)

TOP_CUSTOMER_TABLE_COLUMNS: frozenset[str] = frozenset(
    {
        "Hạng",
        "Tên hiển thị",
        "Customer ID",
        "Nhóm khách hàng",
        "Tổng doanh thu (USD)",
        "Điểm khách hàng",
    }
)

# Shown under every table that prints a score, and under the detail's R/F/M row, so the
# scales are never left for the reader to guess. Built from the labels above so renaming a
# component cannot leave the legend describing the old name.
SCORE_LEGEND = (
    f"Điểm khách hàng theo thang 0–100. {RECENCY_LABEL}, {FREQUENCY_LABEL} và "
    f"{MONETARY_LABEL} là ba thành phần RFM theo thang 1–5: lần đặt gần nhất, "
    "số lần đặt, mức chi tiêu."
)

MISSING_NAME = "Không có"


def vip_table_rows(
    vips: list[dict],
    *,
    start_rank: int = 1,
    display_names: dict[int, str] | None = None,
) -> list[dict]:
    """Shape the VIP list for display: add a 1-based rank, keep the given order.

    The input order (customer_score desc, then customer_id asc) is preserved; rank simply
    numbers that order. ``start_rank`` lets a paginated page keep the customer's rank within
    the full list (e.g. page 2 with size 20 starts at 21).

    ``display_names`` is the narrow {customer_id: display_name} projection; a customer with
    no published name renders as "Không có" rather than blank. The technical rule id is not
    shown: SEG_VIP identifies the segmentation rule, not the segment, and printing it beside
    Vietnamese labels invites reading it as the group's name. It stays in the raw figures for
    anyone auditing.
    """
    names = display_names or {}
    return [
        {
            "Hạng": rank,
            "Tên hiển thị": names.get(row.get("customer_id"), MISSING_NAME),
            "Customer ID": row.get("customer_id"),
            "Điểm khách hàng": row.get("customer_score"),
            RECENCY_LABEL: row.get("recency_score"),
            FREQUENCY_LABEL: row.get("frequency_score"),
            MONETARY_LABEL: row.get("monetary_score"),
        }
        for rank, row in enumerate(vips, start=start_rank)
    ]


def top_customer_table_rows(
    rows, *, start_rank: int = 1, display_names: dict[int, str] | None = None
) -> list[dict]:
    """Shape the revenue ranking for display, preserving the given order.

    The name is joined here rather than carried on the aggregation, matching the VIP
    table. Identity therefore reaches the screen through exactly one layer, which is the
    layer these allowlists guard.
    """
    names = display_names or {}
    return [
        {
            "Hạng": rank,
            "Tên hiển thị": names.get(row.customer_id, MISSING_NAME),
            "Customer ID": row.customer_id,
            "Nhóm khách hàng": row.segment,
            "Tổng doanh thu (USD)": format_money(row.total_revenue),
            "Điểm khách hàng": row.customer_score,
        }
        for rank, row in enumerate(rows, start=start_rank)
    ]


def top_customers_caption(top_customers) -> str:
    """State the ranking's scope, including anyone it could not rank."""
    ranked = len(top_customers.rows)
    text = (
        f"{format_int(ranked)} khách được xếp hạng theo tổng doanh thu giảm dần "
        "(doanh thu Sprint 1: giao dịch thanh toán thành công, phạm vi USD hiện tại)."
    )
    if top_customers.excluded_unknown_revenue:
        text += (
            f" {format_int(top_customers.excluded_unknown_revenue)} khách không xếp hạng "
            "được vì doanh thu không xác định; số này không được tính bằng 0."
        )
    return text


@dataclass(frozen=True)
class Page:
    """One page of an already-ordered list, plus the labels/flags the UI renders pagination from.

    Pure slice: whatever business order the caller passed in is preserved -- paging only
    windows the list, never reorders it. Row type is up to the caller; the VIP list passes
    dicts and the revenue ranking passes TopCustomer, because paging is about position. ``page`` is already clamped into ``[1, total_pages]``; ``start_index`` /
    ``end_index`` are 1-based inclusive positions in the full list (both 0 when empty).
    """

    rows: list
    total: int
    page: int
    total_pages: int
    page_size: int
    start_index: int
    end_index: int
    has_prev: bool
    has_next: bool
    # What the rows are, for the range label. Two tables share this paginator and they
    # count different things: naming the VIP list's noun in both would have the revenue
    # ranking claim its 100 rows were all VIPs.
    noun: str = "khách VIP"

    @property
    def range_label(self) -> str:
        if self.total == 0:
            return f"Không có {self.noun} nào để hiển thị."
        return f"Hiển thị {self.start_index}–{self.end_index} / {self.total} {self.noun}"

    @property
    def page_label(self) -> str:
        return f"Trang {self.page} / {self.total_pages}"


def paginate(rows: list, page: int, page_size: int, *, noun: str = "dòng") -> Page:
    """Window an already-ordered list to one page, clamping ``page`` into range.

    ``rows`` must already carry its business order; this only slices, so the order can
    never change. Works for any row type -- the VIP list passes dicts, the revenue ranking
    passes TopCustomer -- because paging is about position, not about what a row holds.

    A non-positive or out-of-range ``page`` (e.g. a stale page number after the list
    shrank) is clamped to the nearest valid page, so the slice can never index out of
    bounds. ``page_size`` must be a positive integer.
    """
    if page_size <= 0:
        raise ValueError("page_size must be a positive integer.")
    total = len(rows)
    total_pages = max(1, math.ceil(total / page_size))
    page = max(1, min(page, total_pages))
    start = (page - 1) * page_size
    end = min(start + page_size, total)
    return Page(
        rows=rows[start:end],
        noun=noun,
        total=total,
        page=page,
        total_pages=total_pages,
        page_size=page_size,
        start_index=start + 1 if total else 0,
        end_index=end,
        has_prev=page > 1,
        has_next=page < total_pages,
    )


def paginate_vips(vips: list, page: int, page_size: int, *, noun: str = "khách VIP") -> Page:
    """VIP-list paging. A thin wrapper over paginate(), kept so the Sprint 2 contract and
    its tests keep the name and the default wording they were accepted with."""
    return paginate(vips, page, page_size, noun=noun)


# --- Sprint 3: recommendation views -------------------------------------------------

# Shown verbatim. `fallback_invariant` in particular is passed through as APPLIED /
# NOT_APPLICABLE rather than rendered as a verdict: only the pipeline knows whether the
# invariant applied to a run, and "NOT_APPLICABLE" is a normal state for an approved
# ruleset that is not canonical v1, not a failure.
REPORT_FACT_LABELS: tuple[tuple[str, str], ...] = (
    ("input_valid_count", "Số dòng đầu vào hợp lệ"),
    ("output_count", "Số dòng đã publish"),
    ("quarantined_count", "Số dòng bị quarantine"),
    ("input_partition_balanced", "Cân bằng phân hoạch đầu vào"),
    ("fallback_invariant", "Fallback invariant"),
    ("churn_or_inactive_missing_recency_count", "Churn/Inactive thiếu recency"),
)


# Column allowlists for the two distribution tables. The technical codes they carry --
# recommendation code and rule id -- stay verbatim; only the column headings are in the
# reader's language, so a Vietnamese heading is never mistaken for the code itself.
RECOMMENDATION_TABLE_COLUMNS: frozenset[str] = frozenset(
    {"Gợi ý", "Mã gợi ý", "Mã quy tắc gợi ý", "Số khách", "Tỷ lệ (%)"}
)

RECOMMENDATION_SEGMENT_COLUMNS: frozenset[str] = frozenset(
    {"Nhóm khách hàng", "Mã quy tắc gợi ý", "Số khách"}
)


def recommendation_table_rows(distribution) -> list[dict]:
    """One row per published recommendation code, in the distribution's own order."""
    return [
        {
            "Gợi ý": row.recommendation_title or row.recommendation_code or "n/a",
            "Mã gợi ý": row.recommendation_code or "n/a",
            "Mã quy tắc gợi ý": row.rule_id or "n/a",
            "Số khách": row.count,
            "Tỷ lệ (%)": round(row.pct, 1),
        }
        for row in distribution.rows
    ]


def recommendation_segment_rows(distribution) -> list[dict]:
    """Segment x rule counts, flattened for display. Counted from published rows only."""
    rows = []
    for segment in sorted(distribution.by_segment):
        for rule_id in sorted(distribution.by_segment[segment]):
            rows.append(
                {
                    "Nhóm khách hàng": segment,
                    "Mã quy tắc gợi ý": rule_id,
                    "Số khách": distribution.by_segment[segment][rule_id],
                }
            )
    return rows


def report_fact_rows(report) -> list[dict]:
    """Run-level counters exactly as the pipeline published them.

    Values are not thresholded, colour-coded or reworded here; a missing counter shows
    as "n/a" rather than 0, because absent and zero are different facts.
    """
    rows = []
    for field_name, label in REPORT_FACT_LABELS:
        value = getattr(report, field_name, None)
        rows.append({"Chỉ số": label, "Giá trị": "n/a" if value is None else str(value)})
    return rows


def recommendation_summary_caption(distribution) -> str:
    """Matched vs fallback, stated as counts rather than as a quality judgement."""
    if distribution.total == 0:
        return "Recommendation Dataset không có dòng nào."
    matched_pct = distribution.matched_count / distribution.total * 100.0
    fallback_pct = distribution.fallback_count / distribution.total * 100.0
    return (
        f"{distribution.total} khách có gợi ý đã publish: "
        f"{distribution.matched_count} khớp quy tắc ({matched_pct:.1f}%), "
        f"{distribution.fallback_count} dùng gợi ý dự phòng {FALLBACK_RULE_ID} "
        f"({fallback_pct:.1f}%)."
    )




# --- Sprint 3: customer detail --------------------------------------------------------

# What the detail view prints where a published value is absent. Four different words,
# because they are four different facts and collapsing them would state something the
# artifacts do not:
#
#   UNKNOWN_VALUE      the value is not published, or could not be traced at all
#   NO_VALID_BOOKING   last_booking_date is published as null -- no valid booking exists
#   UNKNOWN_FAVORITE   favorite_hotel_id is published as null -- no favourite was derived
#   UNKNOWN_LOCATION   a favourite hotel exists but Sprint 1 could not map its location
#
# None of them is ever 0: "khong xac dinh" and "bang 0" are the distinction the whole
# revenue layer already rests on, and the detail view keeps it.
UNKNOWN_VALUE = "Không xác định"
NO_VALID_BOOKING = "Chưa có lần đặt hợp lệ"
UNKNOWN_FAVORITE = "Chưa xác định"
UNKNOWN_LOCATION = "Địa điểm chưa xác định"
NO_PUBLISHED_RECOMMENDATION = "Không có gợi ý đã publish"

# Both detail tables are Trường/Giá trị pairs; the field allowlists below are what make
# each one provable.
CUSTOMER_DETAIL_COLUMNS: frozenset[str] = frozenset({"Trường", "Giá trị"})

# The exact rows the headline block renders, in order. An allowlist rather than a loose
# dict build: this is the layer that decides what reaches the screen, so a field that is
# not named here cannot be shown, and a test can assert the set has not grown.
CUSTOMER_OVERVIEW_FIELDS: tuple[str, ...] = (
    "Tên hiển thị",
    "Mã khách hàng",
    "Nhóm khách hàng",
    "Điểm khách hàng (thang 0–100)",
    "Tổng doanh thu (USD)",
    "Số lần đặt phòng",
    "Lần đặt gần nhất",
    "Khách sạn yêu thích (mã · địa điểm)",
    "Loại gợi ý chính (không phải voucher)",
    "Lý do gợi ý",
)

CUSTOMER_RULE_FIELDS: tuple[str, ...] = (
    "Mã quy tắc phân nhóm",
    "Phiên bản quy tắc phân nhóm",
    "Mã quy tắc gợi ý",
    "Phiên bản quy tắc gợi ý",
)

# Segmentation publishes ["VIP"] when a customer met the VIP value condition but was
# assigned a different primary segment; otherwise []. The raw field name says nothing to a
# reader, and an empty list rendered as "(trống)" invites the question "trống nghĩa là
# gì". So the flag is stated as a sentence when present, and the row is omitted entirely
# when absent -- no row is the honest rendering of "there is no secondary signal".
SECONDARY_FLAGS_FIELD = "Tín hiệu bổ sung"


def secondary_flags_sentence(flags) -> str | None:
    """The published secondary flags in words, or None when the customer has none."""
    if not isinstance(flags, list):
        return None
    named = [str(flag).strip() for flag in flags if str(flag).strip()]
    if not named:
        return None
    return f"Đồng thời thỏa điều kiện {', '.join(named)}; không thay đổi nhóm chính."

SEGMENTATION_EXPLANATION_LABEL = "Lý do phân nhóm"

# The customer picker renders "<id> - <tên>". ASCII hyphen is deliberate: readers can
# type the same character to search, unlike the visually similar em dash.
CUSTOMER_OPTION_SEPARATOR = " - "
CUSTOMER_SEARCH_LABEL = "Tìm theo mã hoặc tên khách hàng"


def customer_option_label(customer_id: int, display_names: dict[int, str] | None = None) -> str:
    """One entry of the customer picker: published id first, projected name second.

    The id leads because it is what a bug report, a reconciliation run and the v1 API all
    quote; the name follows because it is what a reader recognises.

    The name comes from the same narrow {customer_id: display_name} projection the tables
    use. No other Customer Profile field is read to build it, so the picker cannot become
    the one place raw profile data reaches the screen.
    """
    names = display_names or {}
    return f"{customer_id}{CUSTOMER_OPTION_SEPARATOR}{names.get(customer_id, MISSING_NAME)}"


def _or_unknown(value) -> str:
    """Render a published value; anything absent reads as unknown, never as a substitute."""
    if value is None:
        return UNKNOWN_VALUE
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) if value else "(trống)"
    text = str(value).strip()
    return text or UNKNOWN_VALUE


def format_feature_revenue(features) -> str:
    """Published total_revenue with its unit.

    A published 0 is a real figure and prints as "0 USD"; a missing one prints as
    unknown. Turning the second into the first would report money that was never traced
    as money confirmed to be zero.
    """
    if features is None or features.total_revenue is None:
        return UNKNOWN_VALUE
    return format_usd(features.total_revenue)


def format_booking_count(features) -> str:
    """Published booking_count. 0 is a real count; missing is not 0."""
    if features is None or features.booking_count is None:
        return UNKNOWN_VALUE
    return format_int(features.booking_count)


def format_last_booking_date(features) -> str:
    """Published last_booking_date.

    A published null means Sprint 1 found no booking in the valid scope -- a fact worth
    stating in words. No feature row at all is a different thing and stays unknown.
    """
    if features is None:
        return UNKNOWN_VALUE
    return features.last_booking_date or NO_VALID_BOOKING


def format_favorite_hotel(features) -> str:
    """Published favourite hotel as its id plus location, and never as a hotel name.

    Sprint 1 and the v1 contract guarantee the hotel id and the location only; no
    published artifact on this path carries a hotel name, so the view prints the code it
    has rather than inventing a label for it. A hotel id whose location Sprint 1 could not
    map still shows the id, with the location named as unmapped -- dropping the id would
    hide a fact the artifact does publish.
    """
    if features is None:
        return UNKNOWN_VALUE
    if features.favorite_hotel_id is None:
        return UNKNOWN_FAVORITE
    location = features.favorite_location or UNKNOWN_LOCATION
    return f"Mã khách sạn {features.favorite_hotel_id} · {location}"


def format_primary_recommendation(recommendation) -> str:
    """The published recommendation, title first with its code kept verbatim beside it."""
    if recommendation is None:
        return NO_PUBLISHED_RECOMMENDATION
    title = recommendation.recommendation_title
    code = recommendation.recommendation_code
    if title and code:
        return f"{title} ({code})"
    return _or_unknown(title or code)


def format_recommendation_reason(recommendation) -> str:
    """The explanation exactly as the pipeline published it.

    The dashboard never composes a reason of its own from revenue, favourite hotel or any
    other feature: an explanation the artifact does not contain would be a claim about how
    the rule decided, made by a layer that did not decide anything.
    """
    if recommendation is None:
        return NO_PUBLISHED_RECOMMENDATION
    return _or_unknown(recommendation.explanation)


def customer_overview_rows(detail) -> list[dict]:
    """The customer's headline facts, one published value per row.

    Identity and score come from the Customer Score Dataset and the narrow name
    projection, the five published facts from the Sprint 1 Feature Dataset (revenue,
    booking count, last booking date, favourite hotel id and its location), the
    recommendation from the Recommendation Dataset. Nothing is computed here.
    """
    features = detail.features
    recommendation = detail.recommendation
    values = (
        detail.display_name or MISSING_NAME,
        str(detail.customer_id),
        _or_unknown(detail.segment),
        _or_unknown(detail.customer_score),
        format_feature_revenue(features),
        format_booking_count(features),
        format_last_booking_date(features),
        format_favorite_hotel(features),
        format_primary_recommendation(recommendation),
        format_recommendation_reason(recommendation),
    )
    return [
        {"Trường": label, "Giá trị": value}
        for label, value in zip(CUSTOMER_OVERVIEW_FIELDS, values)
    ]


def customer_rfm_components(detail) -> list[tuple[str, str]]:
    """The three published RFM components as (label, value) pairs for the metric row."""
    return [
        (label, _or_unknown(getattr(detail, field_name, None)))
        for field_name, label in RFM_COMPONENT_LABELS
    ]


def customer_rule_rows(detail) -> list[dict]:
    """The two rule families side by side, labelled so they cannot be read as one.

    Segmentation and recommendation each publish their own rule id and version, on
    different artifacts and under keys that happen to share names. Naming both in one
    table is what stops a reader quoting the segmentation version as the recommendation's.
    """
    recommendation = detail.recommendation
    values = (
        _or_unknown(detail.segmentation_rule_id),
        _or_unknown(detail.segmentation_rule_version),
        _or_unknown(recommendation.rule_id if recommendation is not None else None),
        _or_unknown(recommendation.rule_version if recommendation is not None else None),
    )
    rows = [
        {"Trường": label, "Giá trị": value}
        for label, value in zip(CUSTOMER_RULE_FIELDS, values)
    ]
    secondary = secondary_flags_sentence(detail.secondary_flags)
    if secondary is not None:
        rows.append({"Trường": SECONDARY_FLAGS_FIELD, "Giá trị": secondary})
    return rows


# --- Sprint 3: rule evidence ----------------------------------------------------------

# One heading for both shapes below. "Bằng chứng áp dụng quy tắc" covers a rule that
# matched and a fallback that matched nothing; calling it "bằng chứng khớp quy tắc" would
# make the fallback block claim a match that never happened.
RULE_EVIDENCE_HEADING = "Bằng chứng áp dụng quy tắc"

EVIDENCE_TABLE_COLUMNS: frozenset[str] = frozenset(
    {"Điều kiện", "Giá trị yêu cầu", "Giá trị thực tế", "Kết quả"}
)

# Fact names the Rule Processor can cite in a matched condition, in the reader's words.
# An unmapped field prints as published rather than being guessed at: a wrong label on an
# unknown fact is worse than the raw name.
EVIDENCE_FIELD_LABELS: dict[str, str] = {
    "segment": "Nhóm khách hàng",
    "customer_score": "Điểm khách hàng",
    "recency_score": RECENCY_LABEL,
    "frequency_score": FREQUENCY_LABEL,
    "monetary_score": MONETARY_LABEL,
    "days_since_last_booking": "Số ngày từ lần đặt gần nhất",
    "as_of_date": "Ngày dữ liệu",
}

# `eq` is the only operator the v1 contract admits today. Under it the column heading
# "Giá trị yêu cầu" already says the relationship, so the cell carries the expected value
# alone -- "VIP", not "= VIP". Any other operator is printed verbatim beside the value
# instead of being translated: if the contract later admits ranges or set membership, a
# guessed Vietnamese wording would misstate the condition, while the published operator
# cannot.
EQ_OPERATOR = "eq"

MATCHED_RESULT = "Khớp"

FALLBACK_EVIDENCE_FIELDS: tuple[str, ...] = (
    "Gợi ý dự phòng",
    "Lý do fallback",
    "Feature thiếu",
)


def _required_value(operator, expected) -> str:
    """The condition's expected value, carrying its operator only when it is not `eq`."""
    if operator == EQ_OPERATOR:
        return _or_unknown(expected)
    return f"{_or_unknown(operator)} {_or_unknown(expected)}"


def is_fallback(recommendation) -> bool:
    """Whether this row is the published SYSTEM_FALLBACK, not a rule that matched."""
    return recommendation is not None and recommendation.rule_id == FALLBACK_RULE_ID


CUSTOMER_RECOMMENDATION_EXPLANATION_HEADING = "Vì sao khách này nhận gợi ý này?"


def customer_recommendation_business_explanation(detail) -> str | None:
    """State the published decision path without re-evaluating a rule or score.

    A customer segment is a Sprint 2 classification. An offer is a separate Sprint 3
    action selected from the published recommendation row; presenting those roles in one
    short sentence prevents a reader from treating an offer code as a customer label.
    """
    recommendation = detail.recommendation
    if recommendation is None:
        return None

    segment = _or_unknown(detail.segment)
    offer = _or_unknown(recommendation.recommendation_title)
    code = _or_unknown(recommendation.recommendation_code)
    rule_id = _or_unknown(recommendation.rule_id)

    if is_fallback(recommendation):
        return (
            f"Khách thuộc nhóm `{segment}`. Recommendation Dataset không ghi nhận rule "
            f"đủ điều kiện nào khớp, nên áp dụng `{offer}` (`{code}`) theo `{rule_id}`. "
            "Đây là loại offer định hướng, chưa phải voucher, chiến dịch hoặc mức ưu đãi cụ thể."
        )

    return (
        f"Khách thuộc nhóm `{segment}`. Recommendation Dataset ghi nhận rule `{rule_id}` "
        f"đã khớp, nên gợi ý `{offer}` (`{code}`). Các điều kiện đã khớp nằm ở bảng bên "
        "dưới. Đây là loại offer định hướng, chưa phải voucher, chiến dịch hoặc mức ưu đãi cụ thể."
    )


def rule_evidence_rows(recommendation) -> list[dict]:
    """Published matched conditions as the four-column evidence table.

    Built only from ``evidence.matched_conditions``: no condition is re-evaluated and none
    is added, so the table can only ever restate what the run recorded. A fallback matched
    nothing and returns [] -- see fallback_evidence_rows() for what is shown instead.
    """
    if recommendation is None or is_fallback(recommendation):
        return []
    evidence = recommendation.evidence
    if not isinstance(evidence, dict):
        return []
    matched = evidence.get("matched_conditions")
    if not isinstance(matched, list):
        return []
    rows = []
    for condition in matched:
        if not isinstance(condition, dict):
            continue
        field_name = condition.get("field")
        operator = condition.get("operator")
        rows.append(
            {
                "Điều kiện": EVIDENCE_FIELD_LABELS.get(field_name, _or_unknown(field_name)),
                "Giá trị yêu cầu": _required_value(operator, condition.get("expected")),
                "Giá trị thực tế": _or_unknown(condition.get("actual")),
                "Kết quả": MATCHED_RESULT,
            }
        )
    return rows


def fallback_evidence_rows(recommendation) -> list[dict]:
    """What a fallback publishes in place of a match.

    No "Khớp" row is produced. SYSTEM_FALLBACK is the recommendation given when no rule
    was eligible, so a table of matched conditions would assert something the artifact
    explicitly does not say. The published fallback reason is shown verbatim, and the
    missing features only when the run recorded any.
    """
    if not is_fallback(recommendation):
        return []
    evidence = recommendation.evidence if isinstance(recommendation.evidence, dict) else {}
    rows = [
        {"Trường": FALLBACK_EVIDENCE_FIELDS[0], "Giá trị": FALLBACK_RULE_ID},
        {"Trường": FALLBACK_EVIDENCE_FIELDS[1], "Giá trị": _or_unknown(evidence.get("detail"))},
    ]
    missing = evidence.get("missing_features")
    if isinstance(missing, list) and missing:
        rows.append(
            {
                "Trường": FALLBACK_EVIDENCE_FIELDS[2],
                "Giá trị": ", ".join(str(item) for item in missing),
            }
        )
    return rows


# --- Sprint 3: ruleset provenance -----------------------------------------------------

# The three blocks of the recommendation screen, named here rather than inline in app.py
# so the screen's vocabulary lives in one place. The screen itself is "Kết quả gợi ý":
# the distribution is only one of the three things it answers, and naming the whole screen
# after the rules would suggest a reader can edit or reload them, which they cannot.
RULESET_PROVENANCE_HEADING = "Bộ quy tắc đã dùng cho lần chạy"
RECOMMENDATION_DISTRIBUTION_HEADING = "Phân bố gợi ý"
RUN_METRICS_HEADING = "Chỉ số của run"
OFFER_CODE_SCOPE_NOTE = (
    "Mã gợi ý chỉ mô tả loại offer đã được Recommendation Dataset chọn; "
    "không phải mã voucher, mã chiến dịch hoặc ưu đãi cụ thể để khách hàng sử dụng."
)

RULESET_PROVENANCE_FIELDS: tuple[str, ...] = (
    "Recommendation Dataset run ID",
    "Phiên bản quy tắc gợi ý (rule_version)",
    "ruleset_checksum",
    "Trạng thái run",
)


def ruleset_provenance_rows(recommendation) -> list[dict]:
    """Which ruleset produced the run being served, read from that run's own report.

    Deliberately not read from rule.yaml on disk: that file can have been edited, or the
    ruleset replaced entirely, since the run was published. Only the report can say which
    ruleset these rows came out of, so showing the current file here would let the screen
    claim a provenance the data does not have.
    """
    report = getattr(recommendation, "report", None)
    values = (
        _or_unknown(getattr(recommendation, "run_id", None)),
        _or_unknown(getattr(recommendation, "rule_version", None)),
        _or_unknown(getattr(report, "ruleset_checksum", None)),
        _or_unknown(getattr(report, "status", None)),
    )
    return [
        {"Trường": label, "Giá trị": value}
        for label, value in zip(RULESET_PROVENANCE_FIELDS, values)
    ]
