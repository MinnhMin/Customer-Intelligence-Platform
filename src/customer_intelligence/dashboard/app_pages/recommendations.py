"""Native Streamlit page for published recommendations."""

from customer_intelligence.dashboard.app import (
    _current_dashboard_context,
    _render_recommendation_view,
)


context = _current_dashboard_context()
_render_recommendation_view(
    context.snapshot,
    context.aggregations["recommendation_distribution"],
)
