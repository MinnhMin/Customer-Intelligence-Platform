"""S3-ANL-04: pure projection tests for the Sprint 3 dashboard views.

No disk, no Streamlit. Snapshots are constructed directly so each projection rule can be
exercised on its own, including the states an artifact-backed test cannot easily reach.
"""

import pytest

from customer_intelligence.api.v1.repository import (
    RecommendationReportSummary,
    RecommendationSnapshot,
)
from customer_intelligence.dashboard.aggregations import (
    build_aggregations,
    customer_detail,
    recommendation_distribution,
)
from customer_intelligence.dashboard.presentation import (
    customer_overview_rows,
    customer_rule_rows,
    recommendation_segment_rows,
    recommendation_summary_caption,
    recommendation_table_rows,
    report_fact_rows,
    rule_evidence_rows,
)
from customer_intelligence.dashboard.repository import (
    RECOMMENDATION_CORRUPT,
    RECOMMENDATION_NOT_READY,
    RECOMMENDATION_READY,
    DashboardSnapshot,
    RevenueSource,
)

# Projection fidelity of published recommendation values.
pytestmark = pytest.mark.core_dq

AS_OF = "2026-07-23"
DATA_VERSION = "sprint1"
RULE_VERSION = "1.0"

# PII the dashboard must never surface. The Score Dataset does not carry these, and the
# identity projection takes only `name`; this list is asserted against rendered output.
FORBIDDEN_VALUES = (
    "vip@example.com",
    "0900000001",
    "1990-01-01",
    "female",
    "Vietnamese",
)


def _score_row(customer_id: int, segment: str, score: int = 80) -> dict:
    return {
        "customer_id": customer_id,
        "segment": segment,
        "secondary_flags": [],
        "rule_id": f"SEG_{segment.upper().replace(' ', '_')}",
        "rule_version": "s2-segmentation-draft-v1",
        "customer_score": score,
        "recency_score": 5,
        "frequency_score": 3,
        "monetary_score": 5,
        "as_of_date": AS_OF,
        "data_version": DATA_VERSION,
        "explanation": f"Customer thuộc {segment}.",
    }


def _recommendation_row(customer_id: int, segment: str, code: str, rule_id: str) -> dict:
    fallback = rule_id == "SYSTEM_FALLBACK"
    return {
        "customer_id": customer_id,
        "segment": segment,
        "recommendation_code": code,
        "recommendation_title": code.replace("_", " ").title(),
        "rank": 1,
        "rule_id": rule_id,
        "rule_version": RULE_VERSION,
        "as_of_date": AS_OF,
        "data_version": DATA_VERSION,
        "evidence": {
            "outcome": "NO_ELIGIBLE_RULE_MATCHED" if fallback else "MATCHED",
            "segment": segment,
            "detail": "Rule matched." if not fallback else "No eligible rule.",
            "matched_conditions": (
                []
                if fallback
                else [{"field": "segment", "operator": "eq", "expected": segment, "actual": segment}]
            ),
            "missing_features": [],
        },
        "explanation": f"Gợi ý {code} cho {segment}.",
    }


def _snapshot(
    *,
    state: str = RECOMMENDATION_READY,
    reason: str | None = None,
    with_rows: bool = True,
    display_names: dict[int, str] | None = None,
) -> DashboardSnapshot:
    score_rows = [
        _score_row(1, "VIP", 90),
        _score_row(2, "Churn Risk", 40),
        _score_row(3, "New Customer", 20),
        _score_row(4, "Potential", 60),
    ]
    recommendation = None
    if state == RECOMMENDATION_READY and with_rows:
        rows = {
            1: _recommendation_row(1, "VIP", "LUXURY_PACKAGE", "REC-VIP-001"),
            2: _recommendation_row(2, "Churn Risk", "WIN_BACK_OFFER", "REC-CHURN-001"),
            3: _recommendation_row(3, "New Customer", "GENERAL_OFFER", "SYSTEM_FALLBACK"),
        }
        recommendation = RecommendationSnapshot(
            run_id="rec-run",
            source_run_id="source-run",
            score_dataset_run_id="score-run",
            as_of_date=AS_OF,
            data_version=DATA_VERSION,
            rule_version=RULE_VERSION,
            rows=rows,
            report=RecommendationReportSummary(
                input_valid_count=4,
                output_count=3,
                quarantined_count=1,
                input_partition_balanced=True,
                fallback_invariant="APPLIED",
                churn_or_inactive_missing_recency_count=0,
            ),
        )
    return DashboardSnapshot(
        score_run_id="score-run",
        source_run_id="source-run",
        as_of_date=AS_OF,
        data_version=DATA_VERSION,
        score_rows=score_rows,
        revenue_by_customer={},
        revenue_source=RevenueSource(available=False, run_id=None, path=None),
        loaded_at="2026-08-18T00:00:00+00:00",
        recommendation_state=state,
        recommendation_reason=reason,
        recommendation=recommendation,
        display_names=display_names or {1: "Demo Customer 001"},
    )


def test_distribution_counts_matched_and_fallback_from_published_rows():
    snapshot = _snapshot()

    distribution = recommendation_distribution(list(snapshot.recommendation.rows.values()))

    assert distribution.total == 3
    assert distribution.matched_count == 2
    assert distribution.fallback_count == 1
    assert {row.recommendation_code for row in distribution.rows} == {
        "LUXURY_PACKAGE",
        "WIN_BACK_OFFER",
        "GENERAL_OFFER",
    }
    assert distribution.by_segment["New Customer"] == {"SYSTEM_FALLBACK": 1}


def test_customer_detail_projects_matched_recommendation_without_mixing_rule_fields():
    """The dataset row carries segmentation and recommendation rule ids under different
    keys; the projection must not swap them."""
    detail = customer_detail(_snapshot(), 1)

    assert detail.customer_id == 1
    assert detail.display_name == "Demo Customer 001"
    assert detail.segmentation_rule_id == "SEG_VIP"
    assert detail.segmentation_rule_version == "s2-segmentation-draft-v1"
    assert detail.recommendation.rule_id == "REC-VIP-001"
    assert detail.recommendation.rule_version == RULE_VERSION
    assert detail.recommendation.evidence["outcome"] == "MATCHED"
    assert detail.recommendation_note is None


def test_customer_detail_reports_fallback_as_a_published_recommendation():
    detail = customer_detail(_snapshot(), 3)

    assert detail.recommendation.rule_id == "SYSTEM_FALLBACK"
    assert detail.recommendation.evidence["outcome"] == "NO_ELIGIBLE_RULE_MATCHED"
    assert detail.recommendation_note is None


def test_customer_without_a_published_row_says_so_instead_of_inventing_one():
    detail = customer_detail(_snapshot(), 4)

    assert detail.segment == "Potential"
    assert detail.recommendation is None
    assert "no published row" in detail.recommendation_note


@pytest.mark.parametrize("state", [RECOMMENDATION_NOT_READY, RECOMMENDATION_CORRUPT])
def test_customer_detail_keeps_score_half_when_recommendation_is_unavailable(state):
    """Degrade is local: the score half must still render for every customer."""
    snapshot = _snapshot(state=state, reason="artifact missing", with_rows=False)

    detail = customer_detail(snapshot, 1)

    assert detail.segment == "VIP"
    assert detail.customer_score == 90
    assert detail.recommendation is None
    assert detail.recommendation_note == "artifact missing"


def test_build_aggregations_keeps_sprint2_keys_and_nulls_recommendation_when_unavailable():
    aggregations = build_aggregations(_snapshot(state=RECOMMENDATION_NOT_READY, with_rows=False))

    assert aggregations["segment_distribution"].total == 4
    assert aggregations["vip_list"][0]["customer_id"] == 1
    assert aggregations["recommendation_distribution"] is None


def test_report_facts_are_rendered_verbatim_including_fallback_invariant():
    """APPLIED / NOT_APPLICABLE are pipeline states, not a verdict the dashboard may reword."""
    snapshot = _snapshot()

    rows = report_fact_rows(snapshot.recommendation.report)
    values = {row["Chỉ số"]: row["Giá trị"] for row in rows}

    assert values["Fallback invariant"] == "APPLIED"
    assert values["Số dòng đầu vào hợp lệ"] == "4"
    assert values["Số dòng đã publish"] == "3"
    assert values["Số dòng bị quarantine"] == "1"
    assert values["Cân bằng phân hoạch đầu vào"] == "True"


def test_absent_report_counter_reads_as_na_not_zero():
    rows = report_fact_rows(RecommendationReportSummary())

    assert {row["Giá trị"] for row in rows} == {"n/a"}


def test_rendered_rows_contain_no_pii():
    snapshot = _snapshot(display_names={1: "Demo Customer 001"})
    distribution = recommendation_distribution(list(snapshot.recommendation.rows.values()))
    detail = customer_detail(snapshot, 1)

    rendered = repr(
        [
            recommendation_table_rows(distribution),
            recommendation_segment_rows(distribution),
            recommendation_summary_caption(distribution),
            customer_overview_rows(detail),
            customer_rule_rows(detail),
            rule_evidence_rows(detail.recommendation),
        ]
    )

    for forbidden in FORBIDDEN_VALUES:
        assert forbidden not in rendered
    for field_name in ("email", "phone", "birthday", "date_of_birth", "nationality", "gender"):
        assert field_name not in rendered

