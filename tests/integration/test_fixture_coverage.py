"""Fixture coverage: the Team B metric contract, read off a real Sprint 1 -> 3 run.

The reconciliation fixture is built with its opt-in ``pending + paid`` customer and pushed
through the real pipeline, so the three metrics below come from published artifacts rather
than from a helper called in isolation. The same workspace then shows the edge case costs the
fixture none of its coverage: six segments, five recommendation rules and SYSTEM_FALLBACK.

Everything here is synthetic and generated in code -- no Team A seed, no live call, no
artifact written outside the test workspace.
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from customer_intelligence.pipelines.sprint3 import run_sprint3_recommendations
from customer_intelligence.reconciliation.fixture import (
    EXPECTED_COUNTS,
    EXPECTED_DISTRIBUTION,
    PENDING_PAID_BOOKING_AMOUNT,
    PENDING_PAID_CUSTOMER_ID,
    PENDING_PAID_SEGMENT,
    PENDING_PAID_TRANSACTION_AMOUNT,
    build_reconciliation_fixture,
    validate_generated,
)

# Metric contract over published artifacts plus the fixture's own coverage guarantee.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

ROOT = Path(__file__).resolve().parents[2]
RULES_PATH = ROOT / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"

# The five enabled rules of recommendation_rules_v1; SYSTEM_FALLBACK is the ruleset fallback,
# applied when no rule matches (the fixture's New Customers).
EXPECTED_RULE_IDS = {
    "REC-CHURN-001",
    "REC-VIP-001",
    "REC-HIGH-VALUE-001",
    "REC-INACTIVE-001",
    "REC-POTENTIAL-001",
}
FALLBACK_RULE_ID = "SYSTEM_FALLBACK"
EXPECTED_SEGMENTS = {
    "VIP",
    "High Value",
    "Potential",
    "New Customer",
    "Churn Risk",
    "Inactive",
}


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    """Sprint 1 -> Sprint 2 fixture including the edge case, then a real Sprint 3 run."""
    base_dir = tmp_path_factory.mktemp("fixture-coverage")
    fixture = build_reconciliation_fixture(base_dir, include_pending_paid_customer=True)
    recommendation = run_sprint3_recommendations(
        fixture.source_run_id,
        fixture.final_run_id,
        RULES_PATH,
        fixture.output_dir,
        fixture.report_dir,
    )
    return {
        "base_dir": base_dir,
        "fixture": fixture,
        "recommendation_run_id": recommendation["run_id"],
    }


def _feature_row(workspace, customer_id: int) -> dict:
    fixture = workspace["fixture"]
    rows = _read_json(
        fixture.output_dir / fixture.source_run_id / "customer_feature_dataset.json"
    )
    return next(row for row in rows if row["customer_id"] == customer_id)


def _score_rows(workspace) -> list[dict]:
    fixture = workspace["fixture"]
    return _read_json(
        fixture.output_dir / "sprint2" / fixture.final_run_id / "customer_score_dataset.json"
    )


def _recommendation_rows(workspace) -> list[dict]:
    fixture = workspace["fixture"]
    return _read_json(
        fixture.output_dir
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "customer_recommendation_dataset.json"
    )


def test_pending_paid_source_records_are_the_case_the_contract_is_about(workspace):
    """The raw snapshot really holds one pending Booking with a paid Transaction on it."""
    fixture = workspace["fixture"]
    raw_dir = fixture.raw_dir / fixture.source_run_id
    bookings = _read_json(raw_dir / "bookings.json")["pages"][0]["data"]
    transactions = _read_json(raw_dir / "transactions.json")["pages"][0]["data"]

    customer_bookings = [
        booking for booking in bookings if booking["customer_id"] == PENDING_PAID_CUSTOMER_ID
    ]
    assert len(customer_bookings) == 1
    booking = customer_bookings[0]
    assert booking["status"] == "pending"
    assert booking["total_amount"] == PENDING_PAID_BOOKING_AMOUNT

    transaction = next(t for t in transactions if t["booking_id"] == booking["id"])
    assert transaction["status"] == "paid"
    assert transaction["amount"] == PENDING_PAID_TRANSACTION_AMOUNT
    assert transaction["currency"] == "USD"
    # Paid before as_of_date, so the payment is inside the snapshot and the booking is left
    # out of Booking Count Scope by its status alone.
    assert date.fromisoformat(transaction["created_at"][:10]) < fixture.as_of_date
    # The two amounts differ on purpose: an assertion on total_revenue can only hold if the
    # value came from the Transaction rather than from Booking.total_amount.
    assert Decimal(transaction["amount"]) != Decimal(booking["total_amount"])


def test_pending_paid_customer_publishes_the_team_b_metric_contract(workspace):
    """Booking Count Scope drops the pending booking; Paid Transaction Scope keeps the payment."""
    row = _feature_row(workspace, PENDING_PAID_CUSTOMER_ID)

    assert row["booking_count"] == 0
    assert row["total_revenue"] == PENDING_PAID_TRANSACTION_AMOUNT
    assert row["avg_spending"] == PENDING_PAID_TRANSACTION_AMOUNT
    # Revenue exists without a booking in scope, so the booking-date metrics stay null.
    assert row["last_booking_date"] is None
    assert row["days_since_last_booking"] is None


def test_pending_paid_customer_is_not_quarantined_by_the_pipeline(workspace):
    """A pending parent booking is not a data quality issue; the customer stays in every stage."""
    fixture = workspace["fixture"]
    dq_report = _read_json(
        fixture.report_dir / fixture.source_run_id / "data_quality_report.json"
    )[0]
    score_report = _read_json(
        fixture.report_dir / "sprint2" / fixture.final_run_id / "score_dataset_result.json"
    )[0]
    prevalidation = _read_json(
        fixture.report_dir
        / "sprint2"
        / score_report["prevalidation_run_id"]
        / "prevalidation_result.json"
    )[0]
    recommendation_report = _read_json(
        fixture.report_dir
        / "sprint3"
        / workspace["recommendation_run_id"]
        / "recommendation_dataset_result.json"
    )[0]

    assert dq_report["quarantined_transaction_count"] == 0
    assert dq_report["quarantined_booking_count"] == 0
    assert dq_report["quarantined_customer_count"] == 0

    assert PENDING_PAID_CUSTOMER_ID in prevalidation["eligible_customer_ids"]
    assert PENDING_PAID_CUSTOMER_ID not in [
        row["customer_id"] for row in prevalidation["excluded"]
    ]
    for quarantined in (score_report["quarantined"], recommendation_report["quarantined"]):
        assert PENDING_PAID_CUSTOMER_ID not in [row["customer_id"] for row in quarantined]

    assert PENDING_PAID_CUSTOMER_ID in {row["customer_id"] for row in _score_rows(workspace)}
    assert PENDING_PAID_CUSTOMER_ID in {
        row["customer_id"] for row in _recommendation_rows(workspace)
    }


def test_fixture_still_covers_six_segments_five_rules_and_the_fallback(workspace):
    """The edge case is additive: it takes nothing away from the coverage the fixture exists for."""
    score_rows = _score_rows(workspace)
    distribution: dict[str, int] = {}
    for row in score_rows:
        distribution[row["segment"]] = distribution.get(row["segment"], 0) + 1

    assert set(distribution) == EXPECTED_SEGMENTS
    # The fixture reports the distribution its own specs imply, edge case included.
    assert distribution == workspace["fixture"].expected_distribution

    rule_ids = [row["rule_id"] for row in _recommendation_rows(workspace)]
    # Exact set, not a subset: a sixth rule nobody approved must fail here too.
    assert set(rule_ids) == EXPECTED_RULE_IDS | {FALLBACK_RULE_ID}
    assert rule_ids.count(FALLBACK_RULE_ID) >= 1

    # Where the edge case itself lands: no valid booking and a profile older than the New
    # Customer window leave it on the Potential fallback, so it joins an existing segment
    # instead of creating a new expectation.
    edge_score = next(
        row for row in score_rows if row["customer_id"] == PENDING_PAID_CUSTOMER_ID
    )
    assert edge_score["segment"] == PENDING_PAID_SEGMENT


def test_variant_workspace_validates_against_its_own_specs(workspace):
    """The opt-in variant is a fixture in its own right, not an unvalidatable side path."""
    fixture = workspace["fixture"]

    observed = validate_generated(fixture, workspace["base_dir"])

    assert observed["counts"] == fixture.expected_counts
    assert observed["segment_distribution"] == fixture.expected_distribution
    # And those really are the variant's own numbers, not the default fixture's constants.
    assert fixture.expected_counts != EXPECTED_COUNTS
    assert fixture.expected_distribution != EXPECTED_DISTRIBUTION
