"""Pure aggregations for the S2-ANL-03 Dashboard.

These functions take a loaded snapshot (or its parts) and return plain dataclasses; they
have no Streamlit, disk or config dependency. Keeping them pure lets the S2-ANL-04
reconciliation task reuse the exact same counts, revenue totals and VIP set that the
dashboard displays, so dataset/Dashboard/API can be reconciled against one source of
aggregation truth.
"""

from dataclasses import dataclass
from decimal import Decimal

from customer_intelligence.dashboard.repository import DashboardSnapshot

# Display order for the six official segments (VIP first). This is the presentation order
# requested for the dashboard; it is a superset check against the segmentation contract.
OFFICIAL_SEGMENTS: tuple[str, ...] = (
    "VIP",
    "High Value",
    "Potential",
    "New Customer",
    "Inactive",
    "Churn Risk",
)

# Fields shown for each VIP customer. All come from the Score Dataset, which carries no
# PII (no email/phone/birthday), so the VIP list is PII-free by construction.
VIP_FIELDS: tuple[str, ...] = (
    "customer_id",
    "customer_score",
    "recency_score",
    "frequency_score",
    "monetary_score",
    "rule_id",
    "as_of_date",
)


@dataclass(frozen=True)
class SegmentCount:
    segment: str
    count: int
    pct: float


@dataclass(frozen=True)
class SegmentDistribution:
    rows: list[SegmentCount]
    total: int
    # Segments present in the data that are not among the six official values. Empty for a
    # validated dataset; surfaced (not silently dropped) so an integrity issue is visible.
    unexpected_segments: dict[str, int]


@dataclass(frozen=True)
class SegmentRevenue:
    segment: str
    total_revenue: Decimal
    revenue_customer_count: int  # customers whose revenue was found and summed
    missing_revenue_count: int   # customers in this segment with no usable revenue


@dataclass(frozen=True)
class RevenueDistribution:
    rows: list[SegmentRevenue]
    grand_total: Decimal
    missing_revenue_count: int


def segment_distribution(score_rows: list[dict]) -> SegmentDistribution:
    """Count customers per segment across all six official segments (zeros included)."""
    counts: dict[str, int] = {segment: 0 for segment in OFFICIAL_SEGMENTS}
    unexpected: dict[str, int] = {}
    for row in score_rows:
        segment = row.get("segment")
        if segment in counts:
            counts[segment] += 1
        else:
            unexpected[segment] = unexpected.get(segment, 0) + 1

    total = len(score_rows)
    rows = [
        SegmentCount(
            segment=segment,
            count=counts[segment],
            pct=(counts[segment] / total * 100.0) if total else 0.0,
        )
        for segment in OFFICIAL_SEGMENTS
    ]
    return SegmentDistribution(rows=rows, total=total, unexpected_segments=unexpected)


def revenue_distribution(
    score_rows: list[dict],
    revenue_by_customer: dict[int, Decimal | None],
) -> RevenueDistribution:
    """Sum published revenue per segment, tracking customers whose revenue is missing.

    Revenue for a customer is the Sprint 1 ``total_revenue`` looked up by ``customer_id``.
    A customer with no usable revenue is counted in ``missing_revenue_count`` and
    contributes nothing to the sum, rather than being assumed to be zero revenue.
    """
    totals: dict[str, Decimal] = {segment: Decimal("0") for segment in OFFICIAL_SEGMENTS}
    counted: dict[str, int] = {segment: 0 for segment in OFFICIAL_SEGMENTS}
    missing: dict[str, int] = {segment: 0 for segment in OFFICIAL_SEGMENTS}

    for row in score_rows:
        segment = row.get("segment")
        if segment not in totals:
            continue
        customer_id = row.get("customer_id")
        revenue = revenue_by_customer.get(customer_id) if isinstance(customer_id, int) else None
        if revenue is None:
            missing[segment] += 1
        else:
            totals[segment] += revenue
            counted[segment] += 1

    rows = [
        SegmentRevenue(
            segment=segment,
            total_revenue=totals[segment],
            revenue_customer_count=counted[segment],
            missing_revenue_count=missing[segment],
        )
        for segment in OFFICIAL_SEGMENTS
    ]
    grand_total = sum(totals.values(), Decimal("0"))
    return RevenueDistribution(
        rows=rows,
        grand_total=grand_total,
        missing_revenue_count=sum(missing.values()),
    )


def vip_list(score_rows: list[dict]) -> list[dict]:
    """VIP customers only, projected to non-PII fields, sorted by score desc then id asc."""
    vips = [
        {field: row.get(field) for field in VIP_FIELDS}
        for row in score_rows
        if row.get("segment") == "VIP"
    ]
    vips.sort(key=lambda row: (-_as_int(row.get("customer_score")), _as_int(row.get("customer_id"))))
    return vips


def _as_int(value) -> int:
    """Sort-key coercion: treat a missing/non-int score or id as 0 so sorting never raises."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def build_aggregations(snapshot: DashboardSnapshot) -> dict:
    """Convenience bundle so a caller (dashboard or reconciliation) builds all three
    sections from one snapshot in a single call."""
    return {
        "segment_distribution": segment_distribution(snapshot.score_rows),
        "revenue_distribution": revenue_distribution(snapshot.score_rows, snapshot.revenue_by_customer),
        "vip_list": vip_list(snapshot.score_rows),
    }
