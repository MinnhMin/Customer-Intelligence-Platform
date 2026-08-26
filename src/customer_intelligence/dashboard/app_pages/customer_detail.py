"""Native Streamlit page for a single customer detail."""

from customer_intelligence.dashboard.app import _current_dashboard_context, _render_customer_detail


context = _current_dashboard_context()
_render_customer_detail(context.snapshot)
