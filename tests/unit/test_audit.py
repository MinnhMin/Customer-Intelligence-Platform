import pytest

from customer_intelligence.quality.audit import build_audit_event, summarize_audit_events

# Data quality event summarisation.
pytestmark = pytest.mark.core_dq


def test_summarize_groups_by_event_type_with_count_and_examples():
    events = [
        build_audit_event(run_id="run-1", customer_id=i, event_type="invalid_email", event_category="data_quality_issue")
        for i in range(1, 6)
    ] + [
        build_audit_event(run_id="run-1", customer_id=10, event_type="invalid_phone", event_category="data_quality_issue"),
    ]

    summary = summarize_audit_events(events, max_examples=3)

    assert summary["invalid_email"]["count"] == 5
    assert len(summary["invalid_email"]["examples"]) == 3
    assert summary["invalid_phone"]["count"] == 1
    assert len(summary["invalid_phone"]["examples"]) == 1


def test_summarize_empty_events_returns_empty_summary():
    assert summarize_audit_events([]) == {}
