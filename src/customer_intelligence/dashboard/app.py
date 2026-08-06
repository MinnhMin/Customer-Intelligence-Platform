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

import altair as alt
import streamlit as st

from customer_intelligence.config import Settings
from customer_intelligence.dashboard.aggregations import OFFICIAL_SEGMENTS, build_aggregations
from customer_intelligence.dashboard.presentation import (
    DEFAULT_VIP_PAGE_SIZE,
    SEGMENT_COLORS,
    VIP_PAGE_SIZE_OPTIONS,
    axis_domain_max,
    kpi_values,
    paginate_vips,
    revenue_insight,
    revenue_table_rows,
    segment_insight,
    segment_table_rows,
    vip_table_rows,
)
from customer_intelligence.dashboard.repository import (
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
</style>
"""


def load_snapshot() -> DashboardSnapshot:
    """Read config fresh (so a changed run id / .env is picked up) and load one snapshot."""
    settings = Settings()
    repository = DashboardRepository(
        output_dir=settings.output_dir,
        report_dir=settings.report_dir,
        score_dataset_run_id=settings.score_dataset_run_id,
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


def _render_header() -> None:
    left, right = st.columns([0.78, 0.22])
    with left:
        st.markdown("## Customer Intelligence Overview")
        st.caption(
            "Bảng điều khiển chỉ đọc (read-only), tổng hợp trực tiếp từ Customer Score "
            "Dataset đã publish. Dashboard không tính lại segment hay điểm số; mọi con số "
            "đều lấy nguyên từ dữ liệu đã kiểm định."
        )
    with right:
        st.write("")
        if st.button("Làm mới dữ liệu", use_container_width=True, type="primary"):
            # A rerun re-reads config and artifacts from disk; nothing is cached across runs.
            st.rerun()


def _render_sidebar(snapshot: DashboardSnapshot) -> None:
    with st.sidebar:
        st.markdown("### Thông tin snapshot dữ liệu")
        st.metric("Ngày dữ liệu (as_of_date)", snapshot.as_of_date or "n/a")
        st.markdown(
            f"""
- **run_id (Customer Score Dataset):** `{snapshot.score_run_id}`
- **source_run_id (Sprint 1):** `{snapshot.source_run_id or 'n/a'}`
- **data_version:** `{snapshot.data_version or 'n/a'}`
- **Thời điểm làm mới:** `{snapshot.loaded_at}`
"""
        )
        st.caption(f"Sáu segment chính thức: {', '.join(OFFICIAL_SEGMENTS)}")


def _render_kpis(distribution, revenue, revenue_available: bool) -> None:
    kpi = kpi_values(distribution, revenue, revenue_available)
    col1, col2, col3, col4 = st.columns(4)
    with col1, st.container(border=True):
        st.metric("Khách hàng được chấm điểm", kpi.total_customers)
    with col2, st.container(border=True):
        st.metric("Tổng doanh thu", kpi.total_revenue)
        if not revenue_available:
            st.caption("Chưa truy vết được dữ liệu nguồn nên không hiển thị doanh thu.")
    with col3, st.container(border=True):
        st.metric("Khách hàng VIP", kpi.vip_customers)
    with col4, st.container(border=True):
        st.metric("Khách nguy cơ rời bỏ", kpi.churn_customers)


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
    return (bars + labels).properties(title="Phân bố khách hàng theo segment", height=300).configure_view(strokeWidth=0)


def _revenue_chart(revenue, theme: dict[str, str]) -> alt.LayerChart:
    data = [
        {"Segment": row.segment, "revenue": float(row.total_revenue), "counted": row.revenue_customer_count}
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
        title="Tổng doanh thu",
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
            alt.Tooltip("revenue:Q", title="Doanh thu", format=",.2f"),
            alt.Tooltip("counted:Q", title="Số khách tính doanh thu"),
        ],
    )
    labels = base.mark_text(align="left", dx=6, fontSize=12, color=theme["label"]).encode(
        x=x, y=y, text=alt.Text("revenue:Q", format=",.0f"),
    )
    return (bars + labels).properties(title="Doanh thu theo segment", height=300).configure_view(strokeWidth=0)


def _render_analysis(distribution, revenue, snapshot: DashboardSnapshot, theme: dict[str, str]) -> None:
    left, right = st.columns(2)

    with left, st.container(border=True):
        st.markdown("#### Segment Distribution")
        st.altair_chart(_segment_chart(distribution, theme), use_container_width=True)
        st.caption(segment_insight(distribution))
        if distribution.unexpected_segments:
            st.warning(f"Có segment ngoài sáu giá trị chính thức: {distribution.unexpected_segments}")
        with st.expander("Xem bảng chi tiết"):
            st.dataframe(segment_table_rows(distribution), hide_index=True, use_container_width=True)

    with right, st.container(border=True):
        st.markdown("#### Revenue by Segment")
        if snapshot.revenue_source.available:
            st.altair_chart(_revenue_chart(revenue, theme), use_container_width=True)
            st.caption(revenue_insight(revenue, True))
            if revenue.missing_revenue_count:
                st.caption(
                    f"{revenue.missing_revenue_count} khách không có doanh thu nguồn hợp lệ "
                    "và đã được loại khỏi tổng (không tính bằng 0)."
                )
            with st.expander("Xem bảng chi tiết"):
                st.dataframe(revenue_table_rows(revenue), hide_index=True, use_container_width=True)
        else:
            st.info(
                "Không hiển thị Revenue by Segment vì không truy vết được dữ liệu doanh thu "
                "nguồn từ Sprint 1. Doanh thu không được hiển thị bằng 0 để tránh gây hiểu nhầm."
            )
            if snapshot.revenue_source.note:
                st.caption(snapshot.revenue_source.note)


# Session-state keys for the VIP List pagination (current page + chosen page size).
_VIP_PAGE_KEY = "vip_list_page"
_VIP_PAGE_SIZE_KEY = "vip_list_page_size"


def _reset_vip_page() -> None:
    """Changing the page size restarts paging from page 1 (row 21 of size 20 is not row 21
    of size 50). Runs as the selectbox on_change callback, before the script reruns."""
    st.session_state[_VIP_PAGE_KEY] = 1


def _go_prev_vip_page() -> None:
    st.session_state[_VIP_PAGE_KEY] = st.session_state.get(_VIP_PAGE_KEY, 1) - 1


def _go_next_vip_page() -> None:
    st.session_state[_VIP_PAGE_KEY] = st.session_state.get(_VIP_PAGE_KEY, 1) + 1


def _render_vip(vips: list[dict]) -> None:
    with st.container(border=True):
        st.markdown("### Khách VIP cần ưu tiên")
        if not vips:
            # No VIPs: keep the existing message and render no pagination controls.
            st.info("Chưa có khách hàng VIP nào trong snapshot hiện tại.")
            return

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

        st.caption(
            f"{page.total} khách VIP, xếp theo customer score giảm dần, "
            "sau đó theo customer ID tăng dần."
        )
        st.caption(page.range_label)
        # use_container_width (not width="stretch"): the project supports streamlit>=1.40,
        # where width="stretch" is not available yet; this keeps the Dashboard working across
        # the whole declared dependency range.
        st.dataframe(
            vip_table_rows(page.rows, start_rank=page.start_index),
            hide_index=True,
            use_container_width=True,
        )

        prev_col, page_col, next_col = st.columns([0.25, 0.5, 0.25])
        # use_container_width keeps these buttons compatible with streamlit>=1.40 (see note
        # on the VIP dataframe above); width="stretch" is not available at that minimum.
        with prev_col:
            st.button(
                "Trang trước",
                disabled=not page.has_prev,
                on_click=_go_prev_vip_page,
                use_container_width=True,
            )
        with page_col:
            st.markdown(page.page_label)
        with next_col:
            st.button(
                "Trang sau",
                disabled=not page.has_next,
                on_click=_go_next_vip_page,
                use_container_width=True,
            )


def main() -> None:
    st.set_page_config(page_title="Customer Intelligence Overview", layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)

    _render_header()

    try:
        snapshot = load_snapshot()
    except ScoreNotReady as exc:
        st.error(f"Dữ liệu chưa sẵn sàng: {exc}")
        st.info(
            "Đặt SCORE_DATASET_RUN_ID trong .env trỏ tới một run đã publish "
            "(data/output/sprint2/<run_id>/customer_score_dataset.json), rồi bấm Làm mới dữ liệu."
        )
        return
    except ScoreCorrupt as exc:
        st.error(f"Không đọc được Customer Score Dataset: {exc}")
        st.info("Artifact hiện tại không hợp lệ hoặc lineage/checksum không khớp; không hiển thị dữ liệu.")
        return

    aggregations = build_aggregations(snapshot)
    distribution = aggregations["segment_distribution"]
    revenue = aggregations["revenue_distribution"]
    theme = _theme_colors()

    _render_sidebar(snapshot)

    st.write("")
    _render_kpis(distribution, revenue, snapshot.revenue_source.available)
    st.write("")
    _render_analysis(distribution, revenue, snapshot, theme)
    st.write("")
    _render_vip(aggregations["vip_list"])


# Streamlit (>=1.10) runs the target script with __name__ == "__main__", so this guard
# both drives `streamlit run ... app.py` and keeps a plain import side-effect-free.
if __name__ == "__main__":
    main()
