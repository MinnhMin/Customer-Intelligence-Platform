"""S2-ANL-03 Streamlit Dashboard.

Run with:
    streamlit run src/customer_intelligence/dashboard/app.py

This module is the only place in the dashboard package that imports Streamlit/Altair. All
loading and aggregation lives in ``repository`` and ``aggregations`` (Streamlit-free and
unit-tested); the pure display helpers live in ``presentation``. The app reads
``SCORE_DATASET_RUN_ID`` from .env/environment via Settings, loads one consistent snapshot
per run, and builds every section from it. On any load error it shows a friendly message
and stops -- it never renders stale data as if valid.

This file is presentation only: it changes no reading, validation, checksum, lineage,
scoring or segmentation logic, and holds no simulated data.
"""

from dataclasses import dataclass
from html import escape

import altair as alt
import streamlit as st

from customer_intelligence.config import Settings
from customer_intelligence.storage.published import hydrate_published_settings_or_unready
from customer_intelligence.dashboard.aggregations import (
    OFFICIAL_SEGMENTS,
    build_aggregations,
    customer_detail,
)
from customer_intelligence.dashboard.presentation import (
    CURRENCY_SCOPE_NOTE,
    CUSTOMER_RECOMMENDATION_EXPLANATION_HEADING,
    CUSTOMER_SEARCH_LABEL,
    DEFAULT_VIP_PAGE_SIZE,
    OFFER_CODE_SCOPE_NOTE,
    RECOMMENDATION_DISTRIBUTION_HEADING,
    RULE_EVIDENCE_HEADING,
    RULESET_PROVENANCE_HEADING,
    RUN_METRICS_HEADING,
    SCORE_LEGEND,
    SEGMENT_COLORS,
    SEGMENTATION_EXPLANATION_LABEL,
    TOP_CUSTOMER_PAGE_SIZE,
    VIP_PAGE_SIZE_OPTIONS,
    axis_domain_max,
    customer_overview_rows,
    customer_option_label,
    customer_recommendation_business_explanation,
    customer_rfm_components,
    customer_rule_rows,
    fallback_evidence_rows,
    format_money,
    is_fallback,
    kpi_values,
    paginate,
    paginate_vips,
    recommendation_segment_rows,
    recommendation_summary_caption,
    recommendation_table_rows,
    report_fact_rows,
    revenue_insight,
    revenue_table_rows,
    rule_evidence_rows,
    ruleset_provenance_rows,
    segment_insight,
    segment_table_rows,
    top_customer_table_rows,
    top_customers_caption,
    vip_table_rows,
)
from customer_intelligence.dashboard.repository import (
    RECOMMENDATION_CORRUPT,
    RECOMMENDATION_READY,
    DashboardRepository,
    DashboardSnapshot,
    ScoreCorrupt,
    ScoreNotReady,
)

_CSS = """
<style>
  .block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1320px; }
  div[data-testid="stMetricValue"] { font-size: 1.75rem; }
  div[data-testid="stMetricLabel"] { opacity: 0.75; }
  h2, h3, h4 { letter-spacing: 0.2px; }
  /* Business context should remain visually secondary without becoming difficult to read.
     Intentionally no color: it inherits the active Streamlit theme's normal text color. */
  .dashboard-context {
    font-size: 0.875rem;
    line-height: 1.45;
    margin: 0.25rem 0 0.5rem;
  }
  /* These are ordinary same-origin links, deliberately not Streamlit navigation links.
     A browser document load starts a new Streamlit session, which prevents a previously
     rendered screen's DOM tail from surviving a screen change in the hosted frontend. */
  .dashboard-nav-link {
    color: inherit;
    display: block;
    padding: 0.6rem 0.75rem;
    border: 1px solid rgba(49, 51, 63, 0.2);
    border-radius: 0.5rem;
    margin: 0.45rem 0;
    text-align: center;
    text-decoration: none;
  }
  .dashboard-nav-link:hover { border-color: rgba(255, 75, 75, 0.7); }
  .dashboard-nav-link--active {
    background: rgb(255, 75, 75);
    border-color: rgb(255, 75, 75);
    color: white;
    font-weight: 600;
  }
  /* A customer search can match the whole dataset. Keep its native menu compact and
     scrollable rather than letting a long list cover the Customer Detail screen. */
  div[data-baseweb="popover"] [role="listbox"] {
    max-height: 16rem !important;
    overflow-y: auto !important;
  }
</style>
"""


def _render_business_context(text: str) -> None:
    """Render concise business context in the theme's normal text color.

    ``st.caption`` is too faint for explanatory statements that Marketing needs to read,
    while ``st.write`` uses body-text sizing. Escaping keeps the helper safe if a future
    published value is included in the statement.
    """
    st.markdown(
        f'<p class="dashboard-context">{escape(text)}</p>',
        unsafe_allow_html=True,
    )


def load_snapshot() -> DashboardSnapshot:
    """Read config fresh (so a changed run id / .env is picked up) and load one snapshot.

    Deliberately uncached. Streamlit reruns this on every interaction and on the refresh
    button, which is exactly what makes the Recommendation views safe: when the current
    run becomes unavailable or corrupt, there is no memoised snapshot left for the UI to
    fall back on, so recommendations from an earlier good run cannot reappear. Adding
    @st.cache_data here would look like an optimisation and would silently reintroduce
    that stale-read window.
    """
    settings = hydrate_published_settings_or_unready(Settings())
    repository = DashboardRepository(
        output_dir=settings.output_dir,
        report_dir=settings.report_dir,
        score_dataset_run_id=settings.score_dataset_run_id,
        recommendation_dataset_run_id=settings.recommendation_dataset_run_id,
    )
    return repository.load()


def _theme_colors() -> dict[str, str]:
    """Axis label/grid colors that read well in both light and dark themes.

    Only neutral chrome (labels, gridlines) adapts; the segment fill palette stays fixed so
    a segment's identity color is the same regardless of theme.
    """
    try:
        is_dark = st.context.theme.type == "dark"
    except Exception:  # older Streamlit without st.context
        is_dark = False
    if is_dark:
        return {"label": "#c3c2b7", "grid": "#2c2c2a"}
    return {"label": "#52514e", "grid": "#e1e0d9"}


def _segment_scale() -> alt.Scale:
    return alt.Scale(domain=list(SEGMENT_COLORS), range=list(SEGMENT_COLORS.values()))


def _render_header(snapshot: DashboardSnapshot | None = None) -> None:
    left, right = st.columns([0.78, 0.22])
    with left:
        st.markdown("## Customer Intelligence")
        # One line instead of a paragraph: the full explanation of what the dashboard does
        # and does not recompute belongs in the Dashboard Guide, not above every screen.
        as_of = snapshot.as_of_date if snapshot is not None else None
        _render_business_context(
            f"Dữ liệu ngày {as_of or 'n/a'} · {CURRENCY_SCOPE_NOTE} · "
            "chỉ đọc, không tính lại điểm"
        )
    with right:
        st.write("")
        # Neutral, not primary: refreshing re-reads published files. Nothing is written,
        # nothing is destroyed, so the button should not carry the theme's alert colour.
        # Named for what it re-reads: published artifacts. This is the only reload control
        # on the dashboard -- there is deliberately no "reload rules" button, because the
        # dashboard never reads a ruleset file (see _render_recommendation_view).
        if st.button("Làm mới dữ liệu đã publish", width="stretch"):
            # A rerun re-reads config and artifacts from disk; nothing is cached across runs.
            st.rerun()


VIEW_OVERVIEW = "Tổng quan"
VIEW_RECOMMENDATION = "Kết quả gợi ý"
VIEW_CUSTOMER = "Chi tiết khách hàng"
_VIEW_KEY = "active_view"
_VIEW_PATHS = {
    VIEW_OVERVIEW: "/",
    VIEW_RECOMMENDATION: "/recommendations",
    VIEW_CUSTOMER: "/customer_detail",
}


def _render_sidebar(snapshot: DashboardSnapshot, selected_view: str) -> None:
    """Render full-document navigation and snapshot metadata in the sidebar."""

    with st.sidebar:
        st.markdown("### Màn hình")
        for view, path in _VIEW_PATHS.items():
            active_class = " dashboard-nav-link--active" if view == selected_view else ""
            st.markdown(
                f'<a class="dashboard-nav-link{active_class}" href="{path}" '
                f'target="_self">{escape(view)}</a>',
                unsafe_allow_html=True,
            )

        # Left in the open: what a reader acts on. Run ids, versions and timestamps are
        # audit detail -- needed for reconciliation, not for reading today's numbers --
        # so they move into the expander below and stop competing for attention.
        st.metric("Ngày dữ liệu (as_of_date)", snapshot.as_of_date or "n/a")
        st.markdown(f"**Trạng thái Recommendation:** `{snapshot.recommendation_state}`")
        st.write(f"Sáu segment chính thức: {', '.join(OFFICIAL_SEGMENTS)}")

        recommendation_run_id = (
            snapshot.recommendation.run_id if snapshot.recommendation is not None else None
        )
        rule_version = (
            snapshot.recommendation.rule_version if snapshot.recommendation is not None else None
        )
        with st.expander("Nguồn dữ liệu", expanded=False):
            st.markdown(
                f"""
- **run_id (Customer Score Dataset):** `{snapshot.score_run_id}`
- **source_run_id (Sprint 1):** `{snapshot.source_run_id or 'n/a'}`
- **run_id (Recommendation Dataset):** `{recommendation_run_id or 'n/a'}`
- **data_version:** `{snapshot.data_version or 'n/a'}`
- **rule_version (recommendation):** `{rule_version or 'n/a'}`
- **Thời điểm làm mới:** `{snapshot.loaded_at}`
"""
            )
            if (
                snapshot.recommendation_state != RECOMMENDATION_READY
                and snapshot.recommendation_reason
            ):
                # Collapsing this copy does not hide the fault: the same reason is shown
                # in the body by _render_recommendation_unavailable(), on the Overview and
                # on both recommendation views. Here it sits with the run ids, which is
                # what someone diagnosing the run needs beside it.
                st.write(snapshot.recommendation_reason)
def _render_recommendation_unavailable(snapshot: DashboardSnapshot) -> None:
    """One message for both unavailable states, naming which one and why."""
    if snapshot.recommendation_state == RECOMMENDATION_CORRUPT:
        st.error(
            "Recommendation Dataset của run hiện tại không dùng được: nội dung, checksum "
            "hoặc lineage không nhất quán. Không hiển thị recommendation nào."
        )
    else:
        st.info(
            "Recommendation Dataset chưa sẵn sàng cho run hiện tại. "
            "Các màn hình Sprint 2 phía dưới vẫn dùng Customer Score Dataset hợp lệ."
        )
    if snapshot.recommendation_reason:
        st.write(snapshot.recommendation_reason)


def _render_recommendation_view(snapshot: DashboardSnapshot, distribution) -> None:
    """Distribution of the published recommendations, plus which ruleset produced them.

    Not a rule administration screen: nothing here reads, edits or reloads a ruleset file.
    The provenance block below states which ruleset the *served run* was produced with, as
    that run's own report recorded it -- reading `rule.yaml` from disk instead would show
    whatever the file says today, which may have moved on since the run was published.
    """
    st.markdown(f"## {VIEW_RECOMMENDATION}")
    if distribution is None:
        _render_recommendation_unavailable(snapshot)
        return

    with st.container(border=True):
        st.markdown(f"#### {RULESET_PROVENANCE_HEADING}")
        st.dataframe(
            ruleset_provenance_rows(snapshot.recommendation),
            hide_index=True,
            width="stretch",
        )
        st.write(
            "Lấy từ recommendation_dataset_result.json của run đang phục vụ, không đọc "
            "rule.yaml hiện tại: file quy tắc có thể đã đổi sau khi run được publish."
        )

    st.write("")
    with st.container(border=True):
        st.markdown(f"#### {RECOMMENDATION_DISTRIBUTION_HEADING}")
        _render_business_context(recommendation_summary_caption(distribution))
        _render_business_context(OFFER_CODE_SCOPE_NOTE)
        st.dataframe(
            recommendation_table_rows(distribution), hide_index=True, width="stretch"
        )

    st.write("")
    left, right = st.columns(2)
    with left, st.container(border=True):
        st.markdown("#### Theo nhóm khách hàng và quy tắc")
        st.dataframe(
            recommendation_segment_rows(distribution), hide_index=True, width="stretch"
        )
    with right, st.container(border=True):
        st.markdown(f"#### {RUN_METRICS_HEADING}")
        # Displayed exactly as published: no threshold, no colour, no reinterpretation.
        # `fallback_invariant` in particular stays APPLIED / NOT_APPLICABLE.
        st.dataframe(
            report_fact_rows(snapshot.recommendation.report),
            hide_index=True,
            width="stretch",
        )
        st.write(
            "Các giá trị trên lấy nguyên văn từ recommendation_dataset_result.json của run "
            "đang phục vụ; Dashboard không đặt ngưỡng hay diễn giải lại."
        )


_CUSTOMER_PICKER_KEY = "customer_detail_id"
_CUSTOMER_SELECTED_KEY = "customer_detail_selected_id"
_CUSTOMER_SELECTION_RUN_KEY = "customer_detail_selected_snapshot"


def _remember_customer_selection() -> None:
    """Keep the selected id when this view is temporarily not rendered."""
    st.session_state[_CUSTOMER_SELECTED_KEY] = st.session_state.get(_CUSTOMER_PICKER_KEY)


def _snapshot_identity(snapshot: DashboardSnapshot) -> tuple[str | None, str | None, str | None]:
    """The published lineage that makes a remembered customer selection safe to reuse."""
    recommendation_run_id = (
        snapshot.recommendation.run_id if snapshot.recommendation is not None else None
    )
    return snapshot.source_run_id, snapshot.score_run_id, recommendation_run_id


def _render_customer_search(snapshot: DashboardSnapshot, customer_ids: list[int]) -> int | None:
    """Return one customer chosen from the native searchable dropdown.

    A selectbox filters its visible options while the reader types, then returns only the
    selected id. This keeps the query, suggestions and chosen value in one compact native
    control -- no Enter-to-apply text input or separate row of suggestion buttons.

    The labels expose only ``customer_id`` and the narrow ``display_names`` projection.
    ``index=None`` is intentional: detail stays empty until the reader selects someone.
    A separate session-state key preserves that choice while the reader briefly opens a
    different dashboard view; the choice is discarded if a newly loaded snapshot changes
    any lineage run id.
    """
    snapshot_identity = _snapshot_identity(snapshot)
    if st.session_state.get(_CUSTOMER_SELECTION_RUN_KEY) != snapshot_identity:
        st.session_state.pop(_CUSTOMER_PICKER_KEY, None)
        st.session_state.pop(_CUSTOMER_SELECTED_KEY, None)
        st.session_state[_CUSTOMER_SELECTION_RUN_KEY] = snapshot_identity

    remembered = st.session_state.get(_CUSTOMER_SELECTED_KEY)
    if remembered not in customer_ids:
        remembered = None
        st.session_state.pop(_CUSTOMER_SELECTED_KEY, None)
    if _CUSTOMER_PICKER_KEY not in st.session_state and remembered is not None:
        # Widget state is removed when its view is not rendered. Re-seed it before the
        # selectbox is built so returning to Customer Detail restores the same choice.
        st.session_state[_CUSTOMER_PICKER_KEY] = remembered

    picker_column, _unused_column = st.columns((3, 2))
    with picker_column:
        return st.selectbox(
            CUSTOMER_SEARCH_LABEL,
            options=customer_ids,
            index=None,
            format_func=lambda customer_id: customer_option_label(
                customer_id, snapshot.display_names
            ),
            placeholder="Nhập mã hoặc tên khách hàng",
            # Default fuzzy matching treats "43" as a match for "34". Customer lookup
            # must respect the typed order, so use a case-insensitive substring instead.
            filter_mode="contains",
            key=_CUSTOMER_PICKER_KEY,
            on_change=_remember_customer_selection,
        )


def _render_customer_detail(snapshot: DashboardSnapshot) -> None:
    st.markdown("## Chi tiết khách hàng")

    # Customer ids always come from the Score snapshot, so this view keeps working when
    # the Recommendation layer is unavailable.
    customer_ids = sorted(
        row["customer_id"]
        for row in snapshot.score_rows
        if isinstance(row.get("customer_id"), int) and not isinstance(row.get("customer_id"), bool)
    )
    if not customer_ids:
        st.info("Snapshot hiện tại không có khách hàng nào.")
        return

    selected = _render_customer_search(snapshot, customer_ids)
    if selected is None:
        return

    detail = customer_detail(snapshot, selected)
    if detail is None:
        # The chosen id came from this snapshot's own ids, so this is only reachable if the
        # snapshot changed under the selection -- say so rather than render a blank screen.
        st.info("Không tìm thấy khách hàng này trong snapshot hiện tại.")
        return

    with st.container(border=True):
        st.markdown(f"### Khách hàng `{detail.customer_id}`")
        # Identity is deliberately limited to customer_id and display_name; no other
        # profile field is carried on the snapshot to be shown here, and the five Sprint 1
        # facts below are a projection, not the Feature Dataset row.
        st.dataframe(customer_overview_rows(detail), hide_index=True, width="stretch")
        if detail.recommendation is None and detail.recommendation_note:
            st.write(detail.recommendation_note)

        st.write("")
        for column, (label, value) in zip(st.columns(3), customer_rfm_components(detail)):
            with column:
                st.metric(label, value)
        st.write(SCORE_LEGEND)

    st.write("")
    with st.container(border=True):
        st.markdown("### Quy tắc đã áp dụng")
        st.dataframe(customer_rule_rows(detail), hide_index=True, width="stretch")
        if detail.segmentation_explanation:
            st.markdown(f"**{SEGMENTATION_EXPLANATION_LABEL}:** {detail.segmentation_explanation}")

        recommendation = detail.recommendation
        if recommendation is None:
            st.info(detail.recommendation_note or "Không có gợi ý đã publish.")
            return

        st.write("")
        with st.container(border=True):
            st.markdown(f"#### {CUSTOMER_RECOMMENDATION_EXPLANATION_HEADING}")
            # This summary explains the published decision path; it does not rerun
            # segmentation or recommendation logic inside the dashboard.
            st.write(customer_recommendation_business_explanation(detail))

        st.write("")
        st.markdown(f"#### {RULE_EVIDENCE_HEADING}")
        if is_fallback(recommendation):
            # No "Khớp" table for a fallback: it matched no rule, and a four-column
            # evidence table would assert a match the artifact does not record.
            st.dataframe(
                fallback_evidence_rows(recommendation),
                hide_index=True,
                width="stretch",
            )
            st.write(
                f"`{recommendation.rule_id}` là gợi ý dự phòng đã publish khi không quy "
                "tắc nào đủ điều kiện cho khách này, không phải chỗ trống."
            )
            return
        evidence = rule_evidence_rows(recommendation)
        if evidence:
            st.dataframe(evidence, hide_index=True, width="stretch")
        else:
            st.write("Run này không ghi điều kiện khớp nào cho khách hàng trên.")


def _render_kpis(distribution, revenue, revenue_available: bool) -> None:
    kpi = kpi_values(distribution, revenue, revenue_available)
    col1, col2, col3, col4 = st.columns(4)
    with col1, st.container(border=True):
        st.metric("Số khách hàng", kpi.total_customers)
    with col2, st.container(border=True):
        st.metric("Tổng doanh thu (USD)", kpi.total_revenue)
        if not revenue_available:
            st.write("Chưa truy vết được dữ liệu nguồn nên không hiển thị doanh thu.")
    with col3, st.container(border=True):
        st.metric("Khách VIP", kpi.vip_customers)
    with col4, st.container(border=True):
        st.metric("Khách có nguy cơ rời bỏ", kpi.churn_customers)


def _segment_chart(distribution, theme: dict[str, str]) -> alt.LayerChart:
    data = [{"Segment": row.segment, "count": row.count, "pct": row.pct} for row in distribution.rows]
    base = alt.Chart(alt.Data(values=data))
    y = alt.Y(
        "Segment:N",
        sort=list(OFFICIAL_SEGMENTS),
        title=None,
        axis=alt.Axis(labelColor=theme["label"], domain=False, ticks=False),
    )
    x = alt.X(
        "count:Q",
        title="Số khách hàng",
        # Headroom on the right so the value label on the longest bar is not clipped.
        scale=alt.Scale(domain=[0, axis_domain_max(row["count"] for row in data)]),
        axis=alt.Axis(
            gridColor=theme["grid"], labelColor=theme["label"], titleColor=theme["label"],
            domain=False, ticks=False, tickMinStep=1,
        ),
    )
    bars = base.mark_bar(cornerRadiusEnd=3, height=26).encode(
        x=x, y=y,
        color=alt.Color("Segment:N", scale=_segment_scale(), legend=None),
        tooltip=[
            alt.Tooltip("Segment:N", title="Segment"),
            alt.Tooltip("count:Q", title="Số khách"),
            alt.Tooltip("pct:Q", title="Tỷ lệ %", format=".1f"),
        ],
    )
    labels = base.mark_text(align="left", dx=6, fontSize=12, color=theme["label"]).encode(
        x=x, y=y, text=alt.Text("count:Q"),
    )
    return (bars + labels).properties(title="Phân bố khách hàng theo nhóm", height=300).configure_view(strokeWidth=0)


def _revenue_chart(revenue, theme: dict[str, str]) -> alt.LayerChart:
    data = [
        {
            "Segment": row.segment,
            "revenue": float(row.total_revenue),
            "revenue_display": format_money(row.total_revenue),
            "counted": row.revenue_customer_count,
        }
        for row in revenue.rows
    ]
    base = alt.Chart(alt.Data(values=data))
    y = alt.Y(
        "Segment:N",
        sort=list(OFFICIAL_SEGMENTS),
        title=None,
        axis=alt.Axis(labelColor=theme["label"], domain=False, ticks=False),
    )
    x = alt.X(
        "revenue:Q",
        title="Tổng doanh thu (USD)",
        # Headroom on the right so the value label on the longest bar is not clipped.
        scale=alt.Scale(domain=[0, axis_domain_max(row["revenue"] for row in data)]),
        axis=alt.Axis(
            gridColor=theme["grid"], labelColor=theme["label"], titleColor=theme["label"],
            domain=False, ticks=False,
        ),
    )
    bars = base.mark_bar(cornerRadiusEnd=3, height=26).encode(
        x=x, y=y,
        color=alt.Color("Segment:N", scale=_segment_scale(), legend=None),
        tooltip=[
            alt.Tooltip("Segment:N", title="Segment"),
            alt.Tooltip("revenue_display:N", title="Doanh thu (USD)"),
            alt.Tooltip("counted:Q", title="Số khách tính doanh thu"),
        ],
    )
    labels = base.mark_text(align="left", dx=6, fontSize=12, color=theme["label"]).encode(
        x=x, y=y, text="revenue_display:N",
    )
    return (
        (bars + labels)
        .properties(title="Doanh thu theo nhóm (USD)", height=300)
        .configure_view(strokeWidth=0)
        .configure(
            locale={
                "number": {
                    "decimal": ",",
                    "thousands": ".",
                    "grouping": [3],
                    "currency": ["", ""],
                }
            }
        )
    )


def _render_analysis(distribution, revenue, snapshot: DashboardSnapshot, theme: dict[str, str]) -> None:
    left, right = st.columns(2)

    with left, st.container(border=True):
        st.markdown("#### Khách hàng theo nhóm")
        st.altair_chart(_segment_chart(distribution, theme), width="stretch")
        _render_business_context(segment_insight(distribution))
        if distribution.unexpected_segments:
            st.warning(f"Có segment ngoài sáu giá trị chính thức: {distribution.unexpected_segments}")
        with st.expander("Xem số liệu gốc"):
            st.dataframe(segment_table_rows(distribution), hide_index=True, width="stretch")

    with right, st.container(border=True):
        st.markdown("#### Doanh thu theo nhóm")
        if snapshot.revenue_source.available:
            st.altair_chart(_revenue_chart(revenue, theme), width="stretch")
            _render_business_context(revenue_insight(revenue, True))
            if revenue.missing_revenue_count:
                st.write(
                    f"{revenue.missing_revenue_count} khách không có doanh thu nguồn hợp lệ "
                    "và đã được loại khỏi tổng (không tính bằng 0)."
                )
            with st.expander("Xem số liệu gốc"):
                st.dataframe(revenue_table_rows(revenue), hide_index=True, width="stretch")
        else:
            st.info(
                "Không hiển thị Revenue by Segment vì không truy vết được dữ liệu doanh thu "
                "nguồn từ Sprint 1. Doanh thu không được hiển thị bằng 0 để tránh gây hiểu nhầm."
            )
            if snapshot.revenue_source.note:
                st.write(snapshot.revenue_source.note)


# Session-state keys for the VIP List pagination (current page + chosen page size).
_VIP_PAGE_KEY = "vip_list_page"
_TOP_PAGE_KEY = "top_customers_page"
_VIP_PAGE_SIZE_KEY = "vip_list_page_size"


def _reset_vip_page() -> None:
    """Changing the page size restarts paging from page 1 (row 21 of size 20 is not row 21
    of size 50). Runs as the selectbox on_change callback, before the script reruns."""
    st.session_state[_VIP_PAGE_KEY] = 1


def _go_prev_vip_page() -> None:
    st.session_state[_VIP_PAGE_KEY] = st.session_state.get(_VIP_PAGE_KEY, 1) - 1


def _go_next_vip_page() -> None:
    st.session_state[_VIP_PAGE_KEY] = st.session_state.get(_VIP_PAGE_KEY, 1) + 1


def _render_vip(vips: list[dict], display_names: dict[int, str]) -> None:
    with st.container(border=True):
        st.markdown("### Danh sách khách VIP")
        if not vips:
            # No VIPs: keep the existing message and render no pagination controls.
            st.info("Chưa có khách hàng VIP nào trong snapshot hiện tại.")
            return

        # The page-size control only earns its space once there is more than one page to
        # size. Below that it is a widget that cannot change anything on screen.
        page_size = DEFAULT_VIP_PAGE_SIZE
        if len(vips) > DEFAULT_VIP_PAGE_SIZE:
            size_col, _spacer = st.columns([0.3, 0.7])
            with size_col:
                page_size = st.selectbox(
                    "Số dòng mỗi trang",
                    options=VIP_PAGE_SIZE_OPTIONS,
                    index=VIP_PAGE_SIZE_OPTIONS.index(DEFAULT_VIP_PAGE_SIZE),
                    key=_VIP_PAGE_SIZE_KEY,
                    on_change=_reset_vip_page,
                )

        # Clamp the stored page against the current list/size, then persist the clamped value
        # so a shrunk VIP list or a stale page number self-corrects to a valid page.
        page = paginate_vips(vips, st.session_state.get(_VIP_PAGE_KEY, 1), page_size)
        st.session_state[_VIP_PAGE_KEY] = page.page

        st.write(f"{page.total} khách VIP, xếp theo điểm khách hàng giảm dần.")
        if page.total_pages > 1:
            st.write(page.range_label)
        st.dataframe(
            vip_table_rows(page.rows, start_rank=page.start_index, display_names=display_names),
            hide_index=True,
            width="stretch",
        )
        st.write(SCORE_LEGEND)
        if page.total_pages == 1:
            # Nothing to page through; the controls below would only ever be disabled.
            return

        prev_col, page_col, next_col = st.columns([0.25, 0.5, 0.25])
        # Explicit keys, matching top_prev/top_next on the revenue table. Without a key,
        # st.button identifies itself by hashing its render parameters (label, type, width,
        # ...), and both paginators render the same two labels in the same container -- so
        # the VIP buttons stay distinct from the Top Customers ones only because the latter
        # happen to carry keys. Naming both pairs makes the two states disjoint by
        # declaration, and pins each button's identity to its name rather than to its
        # styling: restyling one table can then no longer silently rebind its page state.
        with prev_col:
            st.button(
                "Trang trước",
                key="vip_prev",
                disabled=not page.has_prev,
                on_click=_go_prev_vip_page,
                width="stretch",
            )
        with page_col:
            st.markdown(page.page_label)
        with next_col:
            st.button(
                "Trang sau",
                key="vip_next",
                disabled=not page.has_next,
                on_click=_go_next_vip_page,
                width="stretch",
            )


def _go_prev_top_page() -> None:
    st.session_state[_TOP_PAGE_KEY] = st.session_state.get(_TOP_PAGE_KEY, 1) - 1


def _go_next_top_page() -> None:
    st.session_state[_TOP_PAGE_KEY] = st.session_state.get(_TOP_PAGE_KEY, 1) + 1


def _render_top_customers(top_customers, display_names: dict[int, str]) -> None:
    """Rank customers by published revenue.

    Deliberately a table of its own rather than extra columns on the VIP list: the two
    answer different questions ("who scores highest" vs "who spends most") and a customer
    can rank high in one and low in the other. Merging them would lose one of the two.
    """
    with st.container(border=True):
        st.markdown("### Khách hàng theo tổng doanh thu")
        if not top_customers.rows:
            st.info(
                "Chưa xếp hạng được khách hàng nào theo doanh thu trong snapshot hiện tại."
            )
            if top_customers.excluded_unknown_revenue:
                _render_business_context(top_customers_caption(top_customers))
            return

        page = paginate(
            top_customers.rows,
            st.session_state.get(_TOP_PAGE_KEY, 1),
            TOP_CUSTOMER_PAGE_SIZE,
            noun="khách",
        )
        st.session_state[_TOP_PAGE_KEY] = page.page

        _render_business_context(top_customers_caption(top_customers))
        if page.total_pages > 1:
            st.write(page.range_label)
        st.dataframe(
            top_customer_table_rows(
                page.rows, start_rank=page.start_index, display_names=display_names
            ),
            hide_index=True,
            width="stretch",
        )
        st.write(SCORE_LEGEND)
        if page.total_pages == 1:
            return

        prev_col, page_col, next_col = st.columns([0.25, 0.5, 0.25])
        with prev_col:
            st.button(
                "Trang trước",
                key="top_prev",
                disabled=not page.has_prev,
                on_click=_go_prev_top_page,
                width="stretch",
            )
        with page_col:
            st.markdown(page.page_label)
        with next_col:
            st.button(
                "Trang sau",
                key="top_next",
                disabled=not page.has_next,
                on_click=_go_next_top_page,
                width="stretch",
            )


def _render_overview(
    snapshot: DashboardSnapshot,
    aggregations: dict,
    distribution,
    revenue,
    theme: dict[str, str],
) -> None:
    """Render the Overview page: KPIs, analysis, Top Customers and the VIP list."""
    st.write("")
    if snapshot.recommendation_state != RECOMMENDATION_READY:
        # Sprint 2 content below stands on the Score Dataset alone, so the dashboard says
        # what is missing and keeps going instead of stopping.
        _render_recommendation_unavailable(snapshot)
        st.write("")
    _render_kpis(distribution, revenue, snapshot.revenue_source.available)
    st.write("")
    _render_analysis(distribution, revenue, snapshot, theme)
    st.write("")
    _render_top_customers(aggregations["top_customers"], snapshot.display_names)
    st.write("")
    _render_vip(aggregations["vip_list"], snapshot.display_names)


@dataclass(frozen=True)
class DashboardViewContext:
    """One published snapshot and its derived display values for a native page run."""

    snapshot: DashboardSnapshot
    aggregations: dict
    distribution: object
    revenue: object
    theme: dict[str, str]


_VIEW_CONTEXT_KEY = "dashboard_view_context"


def _current_dashboard_context() -> DashboardViewContext:
    """Return the context prepared by the entrypoint before its selected page runs."""

    context = st.session_state.get(_VIEW_CONTEXT_KEY)
    # The entrypoint runs as ``__main__`` while a file page imports this module by package
    # name, so ``isinstance`` would compare two otherwise identical dataclass definitions.
    # Session State is the cross-page boundary here; only a missing context is invalid.
    if context is None:
        raise RuntimeError("Dashboard page ran without an entrypoint view context.")
    return context


def _record_selected_view(selected_view: str) -> None:
    """Remember the selected page and reset Overview pagination only on a view change."""

    previous_view = st.session_state.get(_VIEW_KEY)
    if previous_view is not None and previous_view != selected_view:
        st.session_state[_VIP_PAGE_KEY] = 1
    st.session_state[_VIEW_KEY] = selected_view


def main() -> None:
    st.set_page_config(page_title="Customer Intelligence Overview", layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)

    try:
        snapshot = load_snapshot()
    except ScoreNotReady as exc:
        _render_header()
        st.error(f"Dữ liệu chưa sẵn sàng: {exc}")
        st.info(
            "Đặt SCORE_DATASET_RUN_ID trong .env trỏ tới một run đã publish "
            "(data/output/sprint2/<run_id>/customer_score_dataset.json), rồi bấm Làm mới dữ liệu."
        )
        return
    except ScoreCorrupt as exc:
        _render_header()
        st.error(f"Không đọc được Customer Score Dataset: {exc}")
        st.info("Artifact hiện tại không hợp lệ hoặc lineage/checksum không khớp; không hiển thị dữ liệu.")
        return

    # Rendered once the snapshot is known so the header can state its as_of_date; the two
    # failure paths above render a bare header first so the page is never untitled.
    _render_header(snapshot)
    aggregations = build_aggregations(snapshot)
    st.session_state[_VIEW_CONTEXT_KEY] = DashboardViewContext(
        snapshot=snapshot,
        aggregations=aggregations,
        distribution=aggregations["segment_distribution"],
        revenue=aggregations["revenue_distribution"],
        theme=_theme_colors(),
    )

    pages = [
        (
            VIEW_OVERVIEW,
            st.Page("app_pages/overview.py", title=VIEW_OVERVIEW, default=True),
        ),
        (
            VIEW_RECOMMENDATION,
            st.Page(
                "app_pages/recommendations.py",
                title=VIEW_RECOMMENDATION,
                url_path="recommendations",
            ),
        ),
        (
            VIEW_CUSTOMER,
            st.Page(
                "app_pages/customer_detail.py",
                title=VIEW_CUSTOMER,
                url_path="customer_detail",
            ),
        ),
    ]
    current_page = st.navigation([page for _, page in pages], position="hidden")
    selected_view = next(view for view, page in pages if page is current_page)
    _record_selected_view(selected_view)

    _render_sidebar(snapshot, selected_view)
    current_page.run()


# Streamlit (>=1.10) runs the target script with __name__ == "__main__", so this guard
# both drives `streamlit run ... app.py` and keeps a plain import side-effect-free.
if __name__ == "__main__":
    main()
