"""Native Streamlit page for the Dashboard Overview."""

from customer_intelligence.dashboard.app import _current_dashboard_context, _render_overview


context = _current_dashboard_context()
_render_overview(
    context.snapshot,
    context.aggregations,
    context.distribution,
    context.revenue,
    context.theme,
)
