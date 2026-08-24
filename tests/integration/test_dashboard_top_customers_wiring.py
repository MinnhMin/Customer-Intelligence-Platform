"""Revenue-ranking wiring from published artifacts through to the aggregation.

The unit tests cover the ranking rules on hand-built rows. This covers the step they
cannot: that DashboardRepository.load() feeds build_aggregations() a snapshot from which
the revenue ranking actually comes out, on artifacts a real pipeline run produced.
"""

from decimal import Decimal

import pytest

from customer_intelligence.dashboard.aggregations import build_aggregations
from customer_intelligence.dashboard.repository import DashboardRepository
from customer_intelligence.reconciliation.fixture import build_reconciliation_fixture

# Repository to aggregation wiring on published artifacts.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory):
    fixture = build_reconciliation_fixture(tmp_path_factory.mktemp("topcustomers"))
    repository = DashboardRepository(
        fixture.output_dir, fixture.report_dir, fixture.final_run_id
    )
    return repository.load()


def test_build_aggregations_exposes_the_ranking_from_a_published_snapshot(snapshot):
    aggregations = build_aggregations(snapshot)

    assert "top_customers" in aggregations
    top = aggregations["top_customers"]
    assert top.rows
    # Sprint 2 keys keep their meaning alongside the new one.
    assert aggregations["segment_distribution"].total == len(snapshot.score_rows)
    assert aggregations["vip_list"]


def test_ranking_order_matches_the_published_revenue(snapshot):
    top = build_aggregations(snapshot)["top_customers"]

    revenues = [row.total_revenue for row in top.rows]
    assert revenues == sorted(revenues, reverse=True)
    # Ties fall back to customer_id ascending, so equal amounts never render randomly.
    for earlier, later in zip(top.rows, top.rows[1:]):
        if earlier.total_revenue == later.total_revenue:
            assert earlier.customer_id < later.customer_id


def test_every_ranked_customer_carries_the_revenue_published_for_them(snapshot):
    """The ranking projects published revenue; it must not derive a number of its own."""
    top = build_aggregations(snapshot)["top_customers"]

    for row in top.rows:
        assert row.total_revenue == snapshot.revenue_by_customer[row.customer_id]
        assert isinstance(row.total_revenue, Decimal)


def test_customers_without_usable_revenue_are_excluded_and_counted(snapshot):
    top = build_aggregations(snapshot)["top_customers"]

    unknown = [
        customer_id
        for customer_id, revenue in snapshot.revenue_by_customer.items()
        if revenue is None
    ]
    ranked = {row.customer_id for row in top.rows}

    assert not (ranked & set(unknown))
    assert len(top.rows) + top.excluded_unknown_revenue == len(snapshot.score_rows)


def test_the_aggregation_carries_no_identity_out_of_the_repository(snapshot):
    """Names live on the snapshot for the render step; the ranking must not hold them."""
    top = build_aggregations(snapshot)["top_customers"]

    assert snapshot.display_names  # the fixture does publish names
    for row in top.rows:
        assert not hasattr(row, "display_name")
