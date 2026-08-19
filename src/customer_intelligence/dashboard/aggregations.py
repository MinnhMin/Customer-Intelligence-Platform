"""Pure aggregations for the S2-ANL-03 Dashboard.

These functions take a loaded snapshot (or its parts) and return plain dataclasses; they
have no Streamlit, disk or config dependency. Keeping them pure lets the S2-ANL-04
reconciliation task reuse the exact same counts, revenue totals and VIP set that the
dashboard displays, so dataset/Dashboard/API can be reconciled against one source of
aggregation truth.
"""

from dataclasses import dataclass
from decimal import Decimal

from customer_intelligence.dashboard.repository import (
    RECOMMENDATION_READY,
    CustomerFeatures,
    DashboardSnapshot,
)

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


# Recommendation fields projected for the detail view. Explicitly listed rather than
# spread: a Recommendation Dataset row carries BOTH the recommendation `rule_id` /
# `rule_version` / `explanation` and the segmentation ones under different keys, so a
# blind copy would silently show one where the other is meant.
RECOMMENDATION_DETAIL_FIELDS: tuple[str, ...] = (
    "recommendation_code",
    "recommendation_title",
    "rank",
    "rule_id",
    "rule_version",
    "evidence",
    "explanation",
)

FALLBACK_RULE_ID = "SYSTEM_FALLBACK"


@dataclass(frozen=True)
class RecommendationCount:
    recommendation_code: str | None
    recommendation_title: str | None
    rule_id: str | None
    count: int
    pct: float


@dataclass(frozen=True)
class RecommendationDistribution:
    rows: list[RecommendationCount]
    total: int
    matched_count: int
    fallback_count: int
    # segment -> rule_id -> count, so a reader can see which rule served which segment
    # without the dashboard deriving any rule mapping of its own.
    by_segment: dict[str, dict[str, int]]


@dataclass(frozen=True)
class RecommendationDetail:
    recommendation_code: str | None
    recommendation_title: str | None
    rank: int | None
    rule_id: str | None
    rule_version: str | None
    evidence: dict | None
    explanation: str | None


@dataclass(frozen=True)
class CustomerDetail:
    """One customer's published view. Identity is customer_id plus display_name only."""

    customer_id: int
    display_name: str | None
    segment: str | None
    customer_score: int | None
    recency_score: int | None
    frequency_score: int | None
    monetary_score: int | None
    segmentation_rule_id: str | None
    segmentation_rule_version: str | None
    segmentation_explanation: str | None
    secondary_flags: list | None
    # The five published Sprint 1 facts, or None when this customer has no row in the
    # Feature Dataset of the snapshot's source run (or that dataset is unavailable). None
    # is not the same as a row of nulls: one means "not published for this customer", the
    # other means "published as unknown", and the view distinguishes them.
    features: CustomerFeatures | None
    recommendation: RecommendationDetail | None
    # Why `recommendation` is None: the Sprint 3 layer is unavailable, or this customer
    # has no published row in it. Stated rather than inferred, so the view never implies
    # a recommendation that was not published.
    recommendation_note: str | None


def recommendation_distribution(recommendation_rows: list[dict]) -> RecommendationDistribution:
    """Count published recommendations by code, ordered by count desc then code asc.

    Everything here is counted from the published rows; no rule is re-evaluated and no
    recommendation is inferred for a customer that has none.
    """
    counts: dict[tuple, int] = {}
    by_segment: dict[str, dict[str, int]] = {}
    matched = 0
    fallback = 0

    for row in recommendation_rows:
        key = (row.get("recommendation_code"), row.get("recommendation_title"), row.get("rule_id"))
        counts[key] = counts.get(key, 0) + 1
        if row.get("rule_id") == FALLBACK_RULE_ID:
            fallback += 1
        else:
            matched += 1
        segment = row.get("segment")
        if isinstance(segment, str):
            per_rule = by_segment.setdefault(segment, {})
            rule_id = row.get("rule_id")
            if isinstance(rule_id, str):
                per_rule[rule_id] = per_rule.get(rule_id, 0) + 1

    total = len(recommendation_rows)
    rows = [
        RecommendationCount(
            recommendation_code=code,
            recommendation_title=title,
            rule_id=rule_id,
            count=count,
            pct=(count / total * 100.0) if total else 0.0,
        )
        for (code, title, rule_id), count in counts.items()
    ]
    rows.sort(key=lambda item: (-item.count, str(item.recommendation_code)))
    return RecommendationDistribution(
        rows=rows,
        total=total,
        matched_count=matched,
        fallback_count=fallback,
        by_segment=by_segment,
    )


def customer_detail(snapshot: DashboardSnapshot, customer_id: int) -> CustomerDetail | None:
    """Project one customer from the published Score row, its Sprint 1 features and its
    recommendation if any.

    Returns None when the customer is not in the score snapshot. The score half always
    renders, so a missing or faulty Recommendation Dataset costs the reader the
    recommendation block only, and a missing Feature Dataset costs only the five feature
    fields. Nothing here is recomputed: every value is read off a published row.
    """
    score_row = next(
        (row for row in snapshot.score_rows if row.get("customer_id") == customer_id), None
    )
    if score_row is None:
        return None

    recommendation = None
    if snapshot.recommendation_state != RECOMMENDATION_READY or snapshot.recommendation is None:
        note = snapshot.recommendation_reason or "Recommendation Dataset is not available."
    else:
        row = snapshot.recommendation.rows.get(customer_id)
        if row is None:
            note = (
                "This customer has no published row in Recommendation Dataset run "
                f"'{snapshot.recommendation.run_id}'."
            )
        else:
            note = None
            recommendation = RecommendationDetail(
                recommendation_code=row.get("recommendation_code"),
                recommendation_title=row.get("recommendation_title"),
                rank=row.get("rank"),
                rule_id=row.get("rule_id"),
                rule_version=row.get("rule_version"),
                evidence=row.get("evidence"),
                explanation=row.get("explanation"),
            )

    return CustomerDetail(
        customer_id=customer_id,
        display_name=snapshot.display_names.get(customer_id),
        segment=score_row.get("segment"),
        customer_score=score_row.get("customer_score"),
        recency_score=score_row.get("recency_score"),
        frequency_score=score_row.get("frequency_score"),
        monetary_score=score_row.get("monetary_score"),
        segmentation_rule_id=score_row.get("rule_id"),
        segmentation_rule_version=score_row.get("rule_version"),
        segmentation_explanation=score_row.get("explanation"),
        secondary_flags=score_row.get("secondary_flags"),
        features=snapshot.features.get(customer_id),
        recommendation=recommendation,
        recommendation_note=note,
    )


@dataclass(frozen=True)
class TopCustomer:
    """One row of the revenue ranking. A typed projection, never a raw profile.

    Carries no identity: the display name is joined at render time, so this aggregation
    -- like vip_list() -- never holds a customer's name.
    """

    customer_id: int
    segment: str | None
    total_revenue: Decimal
    customer_score: int | None


@dataclass(frozen=True)
class TopCustomers:
    rows: list[TopCustomer]
    # Customers whose published revenue could not be read. Reported rather than folded
    # into the ranking as zero: unknown revenue and no revenue are different facts, and
    # Sprint 2 already refuses to treat one as the other.
    excluded_unknown_revenue: int


def top_customers_by_revenue(
    score_rows: list[dict],
    revenue_by_customer: dict[int, Decimal | None],
) -> TopCustomers:
    """Rank published customers by Sprint 1 total_revenue, highest first.

    This is the "top customers" view, distinct from the VIP list: it ranks on money, not
    on customer score, so a high-scoring customer with little revenue sits low here and a
    non-VIP with large revenue sits high. Neither table replaces the other.

    A customer with no usable revenue is excluded and counted, not ranked as zero.
    ``total_revenue == 0`` is a real published value and stays in the ranking.

    Ties break on customer_id ascending, matching the ordering convention already used by
    vip_list() and favorite_hotel_id, so equal values always render in the same order.
    """
    rows: list[TopCustomer] = []
    excluded = 0

    for row in score_rows:
        customer_id = row.get("customer_id")
        if not isinstance(customer_id, int) or isinstance(customer_id, bool):
            continue
        revenue = revenue_by_customer.get(customer_id)
        if revenue is None:
            excluded += 1
            continue
        rows.append(
            TopCustomer(
                customer_id=customer_id,
                segment=row.get("segment"),
                total_revenue=revenue,
                customer_score=row.get("customer_score"),
            )
        )

    rows.sort(key=lambda item: (-item.total_revenue, item.customer_id))
    return TopCustomers(rows=rows, excluded_unknown_revenue=excluded)


def build_aggregations(snapshot: DashboardSnapshot) -> dict:
    """Convenience bundle so a caller (dashboard or reconciliation) builds every section
    from one snapshot in a single call.

    ``top_customers`` and ``recommendation_distribution`` were added after Sprint 2. The
    three Sprint 2 keys and their values are unchanged, so existing callers -- including
    the Sprint 2 reconciliation -- keep exactly the same behaviour.
    """
    recommendation = None
    if snapshot.recommendation_state == RECOMMENDATION_READY and snapshot.recommendation is not None:
        recommendation = recommendation_distribution(list(snapshot.recommendation.rows.values()))
    return {
        "segment_distribution": segment_distribution(snapshot.score_rows),
        "revenue_distribution": revenue_distribution(snapshot.score_rows, snapshot.revenue_by_customer),
        "vip_list": vip_list(snapshot.score_rows),
        "top_customers": top_customers_by_revenue(
            snapshot.score_rows, snapshot.revenue_by_customer
        ),
        "recommendation_distribution": recommendation,
    }
