"""Structured Dataset <-> API <-> Dashboard reconciliation (S2-ANL-04).

``reconcile()`` loads one Dashboard snapshot, rebuilds the three Dashboard sections with
the Dashboard's own ``build_aggregations()`` (no re-implemented formula), and cross-checks
them against values computed straight from the published Customer Score Dataset and against
the live Customer Insight API. Every expected value is derived from the running
dataset/API; nothing is hard-coded.

The result is a fully structured :class:`ReconciliationReport` -- per-check pass/fail with
expected, actual and per-field/per-customer differences -- so a failure is debuggable and a
false PASS is impossible. The module is Streamlit-free and free of any FastAPI/test-client
import: the caller passes an :class:`ApiProbe` (e.g. one backed by a FastAPI test client),
so neither the Dashboard nor the API depends on reconciliation or test-only code.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from customer_intelligence.api.segments_catalog import (
    SEGMENT_CATALOG,
    SEGMENT_CATALOG_VERSION,
)
from customer_intelligence.dashboard.aggregations import (
    OFFICIAL_SEGMENTS,
    VIP_FIELDS,
    build_aggregations,
)
from customer_intelligence.dashboard.repository import (
    DashboardRepository,
    DashboardSnapshot,
)
from customer_intelligence.datasets.export import write_json_records

# Percentage of a segment is count/total*100; comparing two float paths needs a tolerance.
PCT_TOLERANCE = 1e-9

# PII that must never appear in any Insight payload or the Dashboard VIP list (spec S2.7).
_PII_FIELDS = ("email", "phone", "birthday", "date_of_birth")

# Score Dataset fields the API /segment and /score payloads must echo exactly.
# /segment echoes customer_score (the total normalized RFM score) alongside the segment;
# the R/F/M breakdown and formula metadata remain exclusive to /score.
_SEGMENT_FIELDS = (
    "customer_id",
    "segment",
    "customer_score",
    "secondary_flags",
    "rule_id",
    "rule_version",
    "explanation",
    "as_of_date",
    "data_version",
)
_SCORE_FIELDS = (
    "customer_id",
    "recency_score",
    "frequency_score",
    "monetary_score",
    "engagement_score",
    "customer_score",
    "score_basis",
    "active_components",
    "formula_version",
    "as_of_date",
    "data_version",
)
# /profile identity fields the Sprint 2 contract exposes (S2.7 excludes email/phone/birthday).
_PROFILE_FIELDS = (
    "customer_id",
    "name",
    "gender",
    "nationality",
    "created_at",
    "updated_at",
)
# /profile feature fields, all sourced from the Customer Feature Dataset.
_FEATURE_FIELDS = (
    "booking_count",
    "total_revenue",
    "avg_spending",
    "last_booking_date",
    "days_since_last_booking",
    "favorite_hotel_id",
    "favorite_location",
)


@dataclass(frozen=True)
class ApiResult:
    """One Insight API call, decoded into the Sprint 2 response envelope."""

    status_code: int
    data: dict | None
    meta: dict
    error: dict | None


@runtime_checkable
class ApiProbe(Protocol):
    """Live Insight API, abstracted so the module needs no FastAPI/test-client import."""

    def profile(self, customer_id: int) -> ApiResult: ...
    def segment(self, customer_id: int) -> ApiResult: ...
    def score(self, customer_id: int) -> ApiResult: ...
    def segments(self) -> ApiResult: ...


@runtime_checkable
class SourceProbe(Protocol):
    """Sprint 1 source snapshot (Customer Profile + Feature Dataset) for the score run's
    ``source_run_id``, abstracted so reconciliation reads expected identity/features from the
    source artifacts without re-implementing the pipeline. ``profile_row`` / ``feature_row``
    return the raw dataset rows (or None); ``feature_available`` is the pre-validation
    eligibility that decides ``feature_availability`` on /profile."""

    def profile_row(self, customer_id: int) -> dict | None: ...
    def feature_row(self, customer_id: int) -> dict | None: ...
    def feature_available(self, customer_id: int) -> bool: ...


@dataclass(frozen=True)
class Difference:
    """One debuggable mismatch: which field (of which customer) disagreed, and how."""

    field: str
    expected: Any
    actual: Any
    customer_id: int | None = None


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    expected: Any
    actual: Any
    differences: list[Difference] = field(default_factory=list)


@dataclass(frozen=True)
class ReconciliationReport:
    snapshot: dict
    checks: list[CheckResult]

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    def failed_checks(self) -> list[CheckResult]:
        return [check for check in self.checks if not check.passed]

    def to_dict(self) -> dict:
        """JSON-serializable view (Decimal -> str) for writing a run report."""
        return {
            "snapshot": self.snapshot,
            "passed": self.passed,
            "checks": [
                {
                    "name": check.name,
                    "passed": check.passed,
                    "expected": _jsonable(check.expected),
                    "actual": _jsonable(check.actual),
                    "differences": [
                        {
                            "customer_id": diff.customer_id,
                            "field": diff.field,
                            "expected": _jsonable(diff.expected),
                            "actual": _jsonable(diff.actual),
                        }
                        for diff in check.differences
                    ],
                }
                for check in self.checks
            ],
        }


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _representatives(score_rows: list[dict]) -> dict[str, int]:
    """Lowest customer_id present for each segment that has any customer."""
    reps: dict[str, int] = {}
    for row in sorted(score_rows, key=lambda r: r["customer_id"]):
        reps.setdefault(row["segment"], row["customer_id"])
    return reps


def _check_segment_distribution(
    snapshot: DashboardSnapshot, aggregations: dict
) -> CheckResult:
    """Dashboard Segment Distribution == counts/percentages computed from the dataset."""
    rows = snapshot.score_rows
    total = len(rows)
    expected_counts = Counter(row["segment"] for row in rows)
    expected = {
        segment: expected_counts.get(segment, 0) for segment in OFFICIAL_SEGMENTS
    }

    distribution = aggregations["segment_distribution"]
    actual = {row.segment: row.count for row in distribution.rows}
    actual_pct = {row.segment: row.pct for row in distribution.rows}

    differences: list[Difference] = []
    for segment in OFFICIAL_SEGMENTS:
        if actual.get(segment) != expected[segment]:
            differences.append(
                Difference(f"count[{segment}]", expected[segment], actual.get(segment))
            )
        expected_pct = (expected[segment] / total * 100.0) if total else 0.0
        if abs(actual_pct.get(segment, 0.0) - expected_pct) > PCT_TOLERANCE:
            differences.append(
                Difference(f"pct[{segment}]", expected_pct, actual_pct.get(segment))
            )
    if distribution.total != total:
        differences.append(Difference("total", total, distribution.total))
    pct_sum = sum(actual_pct.values())
    if total and abs(pct_sum - 100.0) > PCT_TOLERANCE:
        differences.append(Difference("pct_sum", 100.0, pct_sum))

    return CheckResult(
        name="segment_distribution_vs_dataset",
        passed=not differences,
        expected={"counts": expected, "total": total},
        actual={"counts": actual, "total": distribution.total},
        differences=differences,
    )


def _source_revenue(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        revenue = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return revenue if revenue.is_finite() and revenue >= 0 else None


def _check_revenue_distribution(
    snapshot: DashboardSnapshot, aggregations: dict, source: SourceProbe
) -> CheckResult:
    """Dashboard Revenue by Segment == Sprint 1 total_revenue summed per segment (Decimal)."""
    expected_totals: dict[str, Decimal] = {segment: Decimal(0) for segment in OFFICIAL_SEGMENTS}
    source_missing = 0
    differences: list[Difference] = []
    for row in snapshot.score_rows:
        segment = row["segment"]
        if segment not in expected_totals:
            continue
        customer_id = row["customer_id"]
        feature_row = source.feature_row(customer_id) or {}
        raw_revenue = feature_row.get("total_revenue")
        revenue = _source_revenue(raw_revenue)
        if revenue is not None:
            expected_totals[segment] += revenue
        else:
            source_missing += 1
            differences.append(
                Difference(
                    "revenue.source_value",
                    "finite non-negative Decimal",
                    raw_revenue,
                    customer_id,
                )
            )
    expected_grand = sum(expected_totals.values(), Decimal(0))

    revenue = aggregations["revenue_distribution"]
    actual_totals = {row.segment: row.total_revenue for row in revenue.rows}

    for segment in OFFICIAL_SEGMENTS:
        if actual_totals.get(segment) != expected_totals[segment]:
            differences.append(
                Difference(
                    f"revenue[{segment}]",
                    expected_totals[segment],
                    actual_totals.get(segment),
                )
            )
    if revenue.grand_total != expected_grand:
        differences.append(
            Difference("grand_total", expected_grand, revenue.grand_total)
        )
    if revenue.missing_revenue_count != source_missing:
        differences.append(
            Difference(
                "missing_revenue_count",
                source_missing,
                revenue.missing_revenue_count,
            )
        )

    return CheckResult(
        name="revenue_distribution_vs_source",
        passed=not differences,
        expected={"per_segment": expected_totals, "grand_total": expected_grand},
        actual={
            "per_segment": actual_totals,
            "grand_total": revenue.grand_total,
            "missing_revenue_count": revenue.missing_revenue_count,
        },
        differences=differences,
    )


def _check_vip_list(snapshot: DashboardSnapshot, aggregations: dict) -> CheckResult:
    """VIP list holds exactly and only VIP customers, ordered score desc then id asc, no PII."""
    expected_rows = sorted(
        (row for row in snapshot.score_rows if row["segment"] == "VIP"),
        key=lambda row: (-row["customer_score"], row["customer_id"]),
    )
    expected_ids = [row["customer_id"] for row in expected_rows]

    actual = aggregations["vip_list"]
    actual_ids = [row["customer_id"] for row in actual]

    differences: list[Difference] = []
    if actual_ids != expected_ids:
        differences.append(Difference("order", expected_ids, actual_ids))
    if set(actual_ids) != set(expected_ids):
        differences.append(
            Difference("membership", sorted(expected_ids), sorted(actual_ids))
        )
    allowed = set(VIP_FIELDS)
    for row in actual:
        leaked = [key for key in row if key in _PII_FIELDS or key not in allowed]
        if leaked:
            differences.append(
                Difference(
                    "pii_or_unexpected_field", [], leaked, row.get("customer_id")
                )
            )

    return CheckResult(
        name="vip_list_vs_dataset",
        passed=not differences,
        expected={"ids_in_order": expected_ids},
        actual={"ids_in_order": actual_ids},
        differences=differences,
    )


def _diff_fields(
    payload: dict, dataset_row: dict, fields, prefix: str, customer_id: int
) -> list[Difference]:
    differences: list[Difference] = []
    for field_name in fields:
        expected = dataset_row.get(field_name)
        actual = payload.get(field_name)
        if actual != expected:
            differences.append(
                Difference(f"{prefix}.{field_name}", expected, actual, customer_id)
            )
    return differences


def _diff_profile(
    result: ApiResult, source: SourceProbe, customer_id: int
) -> list[Difference]:
    """Full /profile reconciliation: identity, feature_availability, features, PII."""
    if result.status_code != 200 or result.data is None:
        return [Difference("profile.status_code", 200, result.status_code, customer_id)]

    differences: list[Difference] = []
    data = result.data
    profile = data.get("profile") or {}

    # Identity: every contract-allowed field vs the source Customer Profile row.
    expected_profile = source.profile_row(customer_id) or {}
    differences += _diff_fields(
        profile, expected_profile, _PROFILE_FIELDS, "profile", customer_id
    )
    leaked = [key for key in _PII_FIELDS if key in profile]
    if leaked:
        differences.append(Difference("profile.pii_leak", [], leaked, customer_id))

    # feature_availability vs the pre-validation eligibility of the source feature row.
    expected_availability = (
        "AVAILABLE"
        if source.feature_available(customer_id)
        else "UNAVAILABLE_PREVALIDATION"
    )
    actual_availability = data.get("feature_availability")
    if actual_availability != expected_availability:
        differences.append(
            Difference(
                "profile.feature_availability",
                expected_availability,
                actual_availability,
                customer_id,
            )
        )

    actual_features = data.get("features")
    if expected_availability == "AVAILABLE":
        expected_features = source.feature_row(customer_id) or {}
        if actual_features is None:
            differences.append(
                Difference(
                    "profile.features",
                    {f: expected_features.get(f) for f in _FEATURE_FIELDS},
                    None,
                    customer_id,
                )
            )
        else:
            differences += _diff_fields(
                actual_features,
                expected_features,
                _FEATURE_FIELDS,
                "profile.features",
                customer_id,
            )
    elif actual_features is not None:
        # Not-available must be null features -- never null/0 masquerading as valid data.
        differences.append(
            Difference("profile.features", None, actual_features, customer_id)
        )

    return differences


def _check_api_vs_dataset(
    snapshot: DashboardSnapshot, api: ApiProbe, source: SourceProbe
) -> CheckResult:
    """API profile/segment/score for a representative of ALL six official segments match
    dataset + source. Missing or extra/unofficial segment coverage fails the check even when
    every checked endpoint agrees (S2-ANL-04 requires a representative of each segment)."""
    rows_by_id = {row["customer_id"]: row for row in snapshot.score_rows}
    representatives = _representatives(snapshot.score_rows)
    differences: list[Difference] = []
    checked: dict[str, int] = {}

    present = set(representatives)
    missing = [segment for segment in OFFICIAL_SEGMENTS if segment not in present]
    extra = sorted(
        segment for segment in present if segment not in set(OFFICIAL_SEGMENTS)
    )
    if missing or extra:
        differences.append(
            Difference(
                "representatives.segment_coverage",
                list(OFFICIAL_SEGMENTS),
                {"present": sorted(present), "missing": missing, "extra": extra},
            )
        )

    for segment, customer_id in sorted(representatives.items()):
        checked[segment] = customer_id
        dataset_row = rows_by_id[customer_id]

        segment_result = api.segment(customer_id)
        if segment_result.status_code != 200 or segment_result.data is None:
            differences.append(
                Difference(
                    "segment.status_code", 200, segment_result.status_code, customer_id
                )
            )
        else:
            differences += _diff_fields(
                segment_result.data,
                dataset_row,
                _SEGMENT_FIELDS,
                "segment",
                customer_id,
            )

        score_result = api.score(customer_id)
        if score_result.status_code != 200 or score_result.data is None:
            differences.append(
                Difference(
                    "score.status_code", 200, score_result.status_code, customer_id
                )
            )
        else:
            differences += _diff_fields(
                score_result.data, dataset_row, _SCORE_FIELDS, "score", customer_id
            )

        differences += _diff_profile(api.profile(customer_id), source, customer_id)

    return CheckResult(
        name="api_vs_dataset",
        passed=not differences,
        expected={
            "required_segments": list(OFFICIAL_SEGMENTS),
            "representatives": checked,
        },
        actual={"representatives": checked},
        differences=differences,
    )


def _check_segments_catalog(
    api: ApiProbe, source: SourceProbe, snapshot: DashboardSnapshot
) -> CheckResult:
    """GET /segments returns the six official segments per the catalog contract, with metadata.

    Verifies HTTP 200 + envelope, exactly the six official segments (no missing/extra/duplicate),
    each entry's precedence_rank/is_fallback/business_role matching the existing SEGMENT_CATALOG
    (no new business rules invented here), and /segments metadata: segment_catalog_version, plus
    as_of_date/data_version which the endpoint sources from the Sprint 1 source snapshot.
    """
    differences: list[Difference] = []
    result = api.segments()

    if result.status_code != 200 or not isinstance(result.data, dict):
        differences.append(Difference("segments.status_code", 200, result.status_code))
        return CheckResult(
            "segments_catalog_vs_contract",
            False,
            {"official_segments": list(OFFICIAL_SEGMENTS)},
            {"status_code": result.status_code},
            differences,
        )

    segments = result.data.get("segments")
    if not isinstance(segments, list):
        differences.append(
            Difference(
                "segments.payload", "list of segment entries", type(segments).__name__
            )
        )
        return CheckResult(
            "segments_catalog_vs_contract",
            False,
            {"official_segments": list(OFFICIAL_SEGMENTS)},
            {"segments": segments},
            differences,
        )

    actual_names = [
        entry.get("segment") for entry in segments if isinstance(entry, dict)
    ]
    present = set(actual_names)
    missing = [segment for segment in OFFICIAL_SEGMENTS if segment not in present]
    extra = sorted(name for name in present if name not in set(OFFICIAL_SEGMENTS))
    duplicates = sorted({name for name in actual_names if actual_names.count(name) > 1})
    if missing or extra or duplicates or len(actual_names) != len(OFFICIAL_SEGMENTS):
        differences.append(
            Difference(
                "segments.coverage",
                list(OFFICIAL_SEGMENTS),
                {
                    "present": actual_names,
                    "missing": missing,
                    "extra": extra,
                    "duplicates": duplicates,
                },
            )
        )

    # Each returned entry must match the existing catalog contract (no invented rules).
    actual_by_name = {
        entry.get("segment"): entry for entry in segments if isinstance(entry, dict)
    }
    for entry in SEGMENT_CATALOG:
        actual_entry = actual_by_name.get(entry["segment"])
        if actual_entry is None:
            continue  # already reported via coverage
        for field_name in ("precedence_rank", "is_fallback", "business_role"):
            if actual_entry.get(field_name) != entry[field_name]:
                differences.append(
                    Difference(
                        f"segments[{entry['segment']}].{field_name}",
                        entry[field_name],
                        actual_entry.get(field_name),
                    )
                )

    # Metadata: catalog version + source-snapshot as_of_date/data_version (endpoint semantics).
    if result.meta.get("segment_catalog_version") != SEGMENT_CATALOG_VERSION:
        differences.append(
            Difference(
                "segments.meta.segment_catalog_version",
                SEGMENT_CATALOG_VERSION,
                result.meta.get("segment_catalog_version"),
            )
        )
    representatives = _representatives(snapshot.score_rows)
    if representatives:
        feature_row = source.feature_row(min(representatives.values())) or {}
        for field_name in ("as_of_date", "data_version"):
            if result.meta.get(field_name) != feature_row.get(field_name):
                differences.append(
                    Difference(
                        f"segments.meta.{field_name}",
                        feature_row.get(field_name),
                        result.meta.get(field_name),
                    )
                )

    return CheckResult(
        name="segments_catalog_vs_contract",
        passed=not differences,
        expected={
            "official_segments": list(OFFICIAL_SEGMENTS),
            "segment_catalog_version": SEGMENT_CATALOG_VERSION,
        },
        actual={
            "segments": actual_names,
            "segment_catalog_version": result.meta.get("segment_catalog_version"),
        },
        differences=differences,
    )


def _diff_meta(
    endpoint: str,
    customer_id: int,
    meta: dict,
    expected: dict,
    differences: list[Difference],
) -> None:
    for name, expected_value in expected.items():
        actual = meta.get(name)
        if actual != expected_value:
            differences.append(
                Difference(
                    f"{endpoint}.meta.{name}", expected_value, actual, customer_id
                )
            )


def _check_metadata_consistency(
    snapshot: DashboardSnapshot, api: ApiProbe, source: SourceProbe
) -> CheckResult:
    """run_id / source_run_id / as_of_date / data_version agree across dataset, API, Dashboard.

    Per-endpoint run_id semantics: /profile carries the *source* run id (Sprint 1), while
    /segment and /score carry the *score dataset* run id.
    """
    differences: list[Difference] = []

    # Dataset (rows) vs Dashboard snapshot.
    row_run_ids = {row.get("run_id") for row in snapshot.score_rows}
    if snapshot.score_rows and row_run_ids != {snapshot.score_run_id}:
        differences.append(
            Difference("dataset.run_id", snapshot.score_run_id, sorted(row_run_ids))
        )
    row_as_of = {row.get("as_of_date") for row in snapshot.score_rows}
    if snapshot.score_rows and row_as_of != {snapshot.as_of_date}:
        differences.append(
            Difference("dataset.as_of_date", snapshot.as_of_date, sorted(row_as_of))
        )
    row_versions = {row.get("data_version") for row in snapshot.score_rows}
    if snapshot.score_rows and row_versions != {snapshot.data_version}:
        differences.append(
            Difference(
                "dataset.data_version", snapshot.data_version, sorted(row_versions)
            )
        )

    if not snapshot.source_run_id:
        differences.append(
            Difference("dashboard.source_run_id", "non-empty", snapshot.source_run_id)
        )

    # API meta per endpoint, for a representative of every segment.
    score_meta = {
        "run_id": snapshot.score_run_id,
        "as_of_date": snapshot.as_of_date,
        "data_version": snapshot.data_version,
    }
    for _segment, customer_id in sorted(_representatives(snapshot.score_rows).items()):
        feature_row = source.feature_row(customer_id) or {}
        profile_meta_expected = {
            "run_id": snapshot.source_run_id,
            "as_of_date": feature_row.get("as_of_date"),
            "data_version": feature_row.get("data_version"),
        }
        _diff_meta(
            "profile",
            customer_id,
            api.profile(customer_id).meta,
            profile_meta_expected,
            differences,
        )
        _diff_meta(
            "segment",
            customer_id,
            api.segment(customer_id).meta,
            score_meta,
            differences,
        )
        _diff_meta(
            "score", customer_id, api.score(customer_id).meta, score_meta, differences
        )

    return CheckResult(
        name="metadata_consistency",
        passed=not differences,
        expected={
            "score_run_id": snapshot.score_run_id,
            "source_run_id": snapshot.source_run_id,
            "as_of_date": snapshot.as_of_date,
            "data_version": snapshot.data_version,
        },
        actual={
            "score_run_id": snapshot.score_run_id,
            "source_run_id": snapshot.source_run_id,
            "as_of_date": snapshot.as_of_date,
            "data_version": snapshot.data_version,
        },
        differences=differences,
    )


def reconcile(
    repository: DashboardRepository, api: ApiProbe, source: SourceProbe
) -> ReconciliationReport:
    """Load one snapshot and reconcile Dataset <-> API <-> Dashboard.

    ``source`` supplies the Sprint 1 profile/feature expected values for the score run's
    ``source_run_id``. Raises the Dashboard repository's own ScoreNotReady/ScoreCorrupt if
    the snapshot is not loadable; a loadable-but-inconsistent snapshot yields a report with
    failing checks rather than an exception.
    """
    snapshot = repository.load()
    aggregations = build_aggregations(snapshot)

    checks = [
        _check_segment_distribution(snapshot, aggregations),
        _check_revenue_distribution(snapshot, aggregations, source),
        _check_vip_list(snapshot, aggregations),
        _check_api_vs_dataset(snapshot, api, source),
        _check_segments_catalog(api, source, snapshot),
        _check_metadata_consistency(snapshot, api, source),
    ]

    return ReconciliationReport(
        snapshot={
            "run_id": snapshot.score_run_id,
            "source_run_id": snapshot.source_run_id,
            "as_of_date": snapshot.as_of_date,
            "data_version": snapshot.data_version,
            "valid_row_count": len(snapshot.score_rows),
        },
        checks=checks,
    )


def write_reconciliation_report(
    report: ReconciliationReport, report_dir: Path, run_id: str
) -> Path:
    """Write the report JSON under the run's report dir (runtime artifact, not committed)."""
    path = Path(report_dir) / "sprint2" / run_id / "reconciliation_report.json"
    write_json_records(path, [report.to_dict()])
    return path
