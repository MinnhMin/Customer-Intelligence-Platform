"""S3-ANL-04 reconciliation: Recommendation Dataset <-> API v1 <-> Dashboard.

Deliberately separate from ``reconciliation.report``. The Sprint 2 reconciliation output
is a locked contract -- its test asserts the exact list of check names -- so adding a
Sprint 3 check there would change accepted evidence. This module adds its own checks,
its own report type and its own artifact path, and touches nothing Sprint 2 produces.

What it proves: for every customer the Recommendation Dataset publishes, the three
consumers agree. The dataset is the single source; the API projects it onto the v1
contract and the Dashboard projects it onto the detail view. Neither may re-derive a
recommendation, so any disagreement is a real divergence rather than a rounding
difference.

``display_name`` is intentionally NOT compared: the Recommendation Dataset carries no
identity, and the API and Dashboard deliberately differ on a missing profile name (the
API fails the response, the Dashboard shows "no name"). See
docs/sprint3/minh/customer_intelligence_dashboard_v1_usage.md.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from customer_intelligence.dashboard.aggregations import customer_detail
from customer_intelligence.dashboard.repository import (
    RECOMMENDATION_READY,
    DashboardRepository,
    DashboardSnapshot,
)

# Fields compared across the three consumers, in the order they are reported.
COMPARED_FIELDS: tuple[str, ...] = (
    "recommendation_code",
    "recommendation_title",
    "rank",
    "rule_id",
    "rule_version",
    "segment",
    "evidence",
    "explanation",
)


@dataclass(frozen=True)
class V1ApiResult:
    status_code: int
    data: dict | None
    meta: dict


class V1ApiProbe(Protocol):
    """The one v1 route this reconciliation needs."""

    def recommendation(self, customer_id: int) -> V1ApiResult: ...


@dataclass(frozen=True)
class V1CheckResult:
    name: str
    passed: bool
    detail: str
    mismatches: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
            "mismatches": self.mismatches,
        }


@dataclass(frozen=True)
class V1ReconciliationReport:
    snapshot: dict
    checks: list[V1CheckResult]

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    def failed_checks(self) -> list[V1CheckResult]:
        return [check for check in self.checks if not check.passed]

    def to_dict(self) -> dict:
        return {
            "snapshot": self.snapshot,
            "passed": self.passed,
            "checks": [check.to_dict() for check in self.checks],
        }


def _api_recommendation(result: V1ApiResult) -> dict | None:
    """First (rank 1) recommendation from a v1 response, or None if absent."""
    if result.status_code != 200 or not isinstance(result.data, dict):
        return None
    recommendations = result.data.get("recommendations")
    if not isinstance(recommendations, list) or not recommendations:
        return None
    first = recommendations[0]
    return first if isinstance(first, dict) else None


def _dataset_view(row: dict) -> dict:
    return {
        "recommendation_code": row.get("recommendation_code"),
        "recommendation_title": row.get("recommendation_title"),
        "rank": row.get("rank"),
        "rule_id": row.get("rule_id"),
        "rule_version": row.get("rule_version"),
        "segment": row.get("segment"),
        "evidence": row.get("evidence"),
        "explanation": row.get("explanation"),
    }


def _api_view(recommendation: dict) -> dict:
    """The v1 contract renames code/title; map them back to dataset field names."""
    evidence = recommendation.get("evidence")
    segment = evidence.get("segment") if isinstance(evidence, dict) else None
    return {
        "recommendation_code": recommendation.get("code"),
        "recommendation_title": recommendation.get("title"),
        "rank": recommendation.get("rank"),
        "rule_id": recommendation.get("rule_id"),
        "rule_version": recommendation.get("rule_version"),
        "segment": segment,
        "evidence": evidence,
        "explanation": recommendation.get("explanation"),
    }


def _dashboard_view(detail_recommendation, segment: str | None) -> dict:
    return {
        "recommendation_code": detail_recommendation.recommendation_code,
        "recommendation_title": detail_recommendation.recommendation_title,
        "rank": detail_recommendation.rank,
        "rule_id": detail_recommendation.rule_id,
        "rule_version": detail_recommendation.rule_version,
        "segment": segment,
        "evidence": detail_recommendation.evidence,
        "explanation": detail_recommendation.explanation,
    }


def _check_rows(snapshot: DashboardSnapshot, api: V1ApiProbe) -> V1CheckResult:
    """Every published recommendation row must read identically in all three consumers."""
    mismatches: list[dict] = []
    rows = snapshot.recommendation.rows
    for customer_id in sorted(rows):
        dataset = _dataset_view(rows[customer_id])

        detail = customer_detail(snapshot, customer_id)
        if detail is None or detail.recommendation is None:
            mismatches.append(
                {
                    "customer_id": customer_id,
                    "field": "dashboard",
                    "detail": "Dashboard has no recommendation for a published row.",
                }
            )
            continue
        dashboard = _dashboard_view(detail.recommendation, detail.segment)

        recommendation = _api_recommendation(api.recommendation(customer_id))
        if recommendation is None:
            mismatches.append(
                {
                    "customer_id": customer_id,
                    "field": "api",
                    "detail": "API v1 returned no rank-1 recommendation for a published row.",
                }
            )
            continue
        api_view = _api_view(recommendation)

        for field_name in COMPARED_FIELDS:
            values = {
                "dataset": dataset[field_name],
                "api": api_view[field_name],
                "dashboard": dashboard[field_name],
            }
            if values["dataset"] != values["api"] or values["dataset"] != values["dashboard"]:
                mismatches.append(
                    {"customer_id": customer_id, "field": field_name, **_stringify(values)}
                )

    total = len(rows)
    return V1CheckResult(
        name="recommendation_rows_match",
        passed=not mismatches,
        detail=(
            f"{total} published recommendation rows compared across Dataset, API v1 and Dashboard."
            if not mismatches
            else f"{len(mismatches)} mismatches across {total} published rows."
        ),
        mismatches=mismatches,
    )


def _check_metadata(snapshot: DashboardSnapshot, api: V1ApiProbe) -> V1CheckResult:
    """as_of_date, data_version and rule_version must agree between snapshot and API meta."""
    mismatches: list[dict] = []
    recommendation = snapshot.recommendation
    customer_id = next(iter(sorted(recommendation.rows)), None)
    if customer_id is None:
        return V1CheckResult(
            name="metadata_matches",
            passed=False,
            detail="Recommendation Dataset published no rows, so metadata cannot be compared.",
        )

    meta = api.recommendation(customer_id).meta
    expected = {
        "as_of_date": recommendation.as_of_date,
        "data_version": recommendation.data_version,
        "rule_version": recommendation.rule_version,
    }
    for field_name, value in expected.items():
        if meta.get(field_name) != value:
            mismatches.append(
                {
                    "field": field_name,
                    "snapshot": str(value),
                    "api_meta": str(meta.get(field_name)),
                }
            )
    # The Dashboard sidebar renders these straight off the same snapshot, so agreeing with
    # the snapshot is what makes the three displays consistent.
    return V1CheckResult(
        name="metadata_matches",
        passed=not mismatches,
        detail=(
            "as_of_date, data_version and rule_version agree between snapshot and API meta."
            if not mismatches
            else f"{len(mismatches)} metadata mismatches."
        ),
        mismatches=mismatches,
    )


def _check_counts(snapshot: DashboardSnapshot) -> V1CheckResult:
    """The published row count must equal the report's output_count when it is present."""
    report = snapshot.recommendation.report
    published = len(snapshot.recommendation.rows)
    if report.output_count is None:
        return V1CheckResult(
            name="counts_match_report",
            passed=True,
            detail=f"{published} published rows; report declares no output_count to compare.",
        )
    passed = report.output_count == published
    return V1CheckResult(
        name="counts_match_report",
        passed=passed,
        detail=(
            f"Report output_count {report.output_count} matches {published} published rows."
            if passed
            else f"Report output_count {report.output_count} != {published} published rows."
        ),
    )


def _stringify(values: dict) -> dict:
    return {key: json.dumps(value, ensure_ascii=False, sort_keys=True, default=str) for key, value in values.items()}


def reconcile_v1(repository: DashboardRepository, api: V1ApiProbe) -> V1ReconciliationReport:
    """Reconcile the Sprint 3 layer across Dataset, API v1 and Dashboard.

    Raises the Dashboard repository's ScoreNotReady/ScoreCorrupt when the snapshot itself
    cannot be loaded. A loadable snapshot whose Recommendation layer is unavailable yields
    a report with a failing check rather than an exception -- that is a finding, not a
    crash.
    """
    snapshot = repository.load()
    base = {
        "score_run_id": snapshot.score_run_id,
        "source_run_id": snapshot.source_run_id,
        "recommendation_state": snapshot.recommendation_state,
    }

    if snapshot.recommendation_state != RECOMMENDATION_READY or snapshot.recommendation is None:
        return V1ReconciliationReport(
            snapshot=base,
            checks=[
                V1CheckResult(
                    name="recommendation_available",
                    passed=False,
                    detail=snapshot.recommendation_reason or "Recommendation Dataset is unavailable.",
                )
            ],
        )

    snapshot_info = {
        **base,
        "recommendation_run_id": snapshot.recommendation.run_id,
        "as_of_date": snapshot.recommendation.as_of_date,
        "data_version": snapshot.recommendation.data_version,
        "rule_version": snapshot.recommendation.rule_version,
        "published_row_count": len(snapshot.recommendation.rows),
    }
    checks = [
        V1CheckResult(
            name="recommendation_available",
            passed=True,
            detail=f"Recommendation Dataset run '{snapshot.recommendation.run_id}' is READY.",
        ),
        _check_counts(snapshot),
        _check_rows(snapshot, api),
        _check_metadata(snapshot, api),
    ]
    return V1ReconciliationReport(snapshot=snapshot_info, checks=checks)


def write_v1_reconciliation_report(
    report: V1ReconciliationReport, report_dir: Path, run_id: str
) -> Path:
    """Write the Sprint 3 evidence report next to the run's other Sprint 3 artifacts."""
    path = Path(report_dir) / "sprint3" / run_id / "reconciliation_v1_report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path
