"""Snapshot loader for the S2-ANL-03 Dashboard.

The dashboard is driven by a single configured run id, ``SCORE_DATASET_RUN_ID``. From
that it reads:

* the published Customer Score Dataset rows (segment + RFM scores), and
* the run's ``score_dataset_result.json`` report, from which it takes the authoritative
  ``source_run_id`` lineage link.

Revenue is not carried on the Score Dataset, so ``total_revenue`` is traced back to the
Sprint 1 Customer Feature Dataset of that exact ``source_run_id`` -- the same snapshot
that produced the scores. Revenue is never re-derived or guessed here.

Low-level readers, id coercion and the not-ready/corrupt error classes are reused from
``api.repository`` so the two artifact-backed services share one reading/lineage
contract instead of duplicating it.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from customer_intelligence.api.repository import (
    ScoreCorrupt,
    ScoreNotReady,
    _index_by_customer_id,
    _read_json_list,
    _read_score_report,
    _validate_score_checksum,
    _validate_score_rows,
)

# Re-exported so callers (app, tests) can catch the shared error types without also
# importing from api.repository.
__all__ = ["ScoreNotReady", "ScoreCorrupt", "DashboardSnapshot", "RevenueSource", "DashboardRepository"]


@dataclass(frozen=True)
class RevenueSource:
    """Where the Revenue Distribution numbers come from, surfaced to the user verbatim."""

    available: bool
    run_id: str | None
    path: str | None
    note: str | None = None


@dataclass(frozen=True)
class DashboardSnapshot:
    score_run_id: str
    source_run_id: str | None
    as_of_date: str | None
    data_version: str | None
    score_rows: list[dict]
    # customer_id -> parsed total_revenue (Decimal) or None when the source row is
    # missing/blank/unparseable. Empty dict when the revenue source is unavailable.
    revenue_by_customer: dict[int, Decimal | None]
    revenue_source: RevenueSource
    loaded_at: str


def _parse_revenue(value) -> Decimal | None:
    """Parse a published total_revenue value; return None for missing/invalid, never 0."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        # Same finite/non-negative gate as the string/float branch below: a NaN or
        # negative Decimal must read as missing revenue, not flow into the aggregation.
        # is_finite() is checked first because comparing a NaN raises InvalidOperation.
        return value if value.is_finite() and value >= 0 else None
    if isinstance(value, (int, float, str)):
        text = str(value).strip()
        if not text:
            return None
        try:
            parsed = Decimal(text)
        except (InvalidOperation, ValueError):
            return None
        return parsed if parsed.is_finite() and parsed >= 0 else None
    return None


def _validate_lineage(report: dict, *, run_id: str) -> str:
    """Reject serving a dashboard from a report that cannot be traced to a source snapshot.

    Unlike the API, the dashboard has no separately configured SOURCE_RUN_ID to compare
    against; it derives source_run_id from the report itself. So the report is only
    trustworthy when it is the COMPLETE run we asked for AND carries a usable
    source_run_id -- without that link revenue cannot be traced and even Segment
    Distribution / VIP List would rest on an untraceable snapshot. Returns the stripped
    source_run_id.

    ``dataset_path`` is mandatory and must match the configured run exactly, identically
    to the API: a report that omits it (or carries null/empty) names no artifact at all,
    so the same report must not be accepted by one service and rejected by the other.
    """
    if report.get("run_id") != run_id:
        raise ScoreCorrupt("Score report run_id does not match SCORE_DATASET_RUN_ID.")
    if report.get("status") != "COMPLETE":
        raise ScoreCorrupt("Score report status is not COMPLETE.")
feature/sprint2-dashboard-reconciliation
    if report.get("dataset_path") != f"sprint2/{run_id}/customer_score_dataset.json":
        raise ScoreCorrupt("Score report dataset_path is missing or does not match the configured run.")
dev
    source_run_id = report.get("source_run_id")
    if not isinstance(source_run_id, str) or not source_run_id.strip():
        raise ScoreCorrupt("Score report source_run_id is missing, empty or not a string.")
    return source_run_id.strip()


class DashboardRepository:
    """Loads a consistent dashboard snapshot from published artifacts on disk.

    Each ``load()`` reads fresh from disk so a refresh always reflects the current
    ``SCORE_DATASET_RUN_ID`` and current artifact content; all three dashboard sections
    are then built from the one returned snapshot.
    """

    def __init__(self, output_dir: Path, report_dir: Path, score_dataset_run_id: str | None):
        self._output_dir = Path(output_dir)
        self._report_dir = Path(report_dir)
        self._score_run_id = (score_dataset_run_id or "").strip() or None

    def _score_paths(self) -> tuple[Path, Path]:
        dataset = self._output_dir / "sprint2" / self._score_run_id / "customer_score_dataset.json"
        report = self._report_dir / "sprint2" / self._score_run_id / "score_dataset_result.json"
        return dataset, report

    def load(self) -> DashboardSnapshot:
        if self._score_run_id is None:
            raise ScoreNotReady("SCORE_DATASET_RUN_ID is not configured.")
        dataset_path, report_path = self._score_paths()
        if not dataset_path.is_file():
            raise ScoreNotReady(f"Customer Score Dataset run '{self._score_run_id}' is not available on disk.")
        if not report_path.is_file():
            # A published dataset without its result report has broken lineage, not a
            # not-yet-ready run.
            raise ScoreCorrupt(f"Customer Score Dataset run '{self._score_run_id}' is missing its result report.")

        try:
            report = _read_score_report(report_path)
            source_run_id = _validate_lineage(report, run_id=self._score_run_id)
            score_records = _read_json_list(dataset_path)
        except (OSError, ValueError, TypeError) as exc:
            # json.JSONDecodeError is a subclass of ValueError, caught here too.
            raise ScoreCorrupt(f"Customer Score Dataset run '{self._score_run_id}' is unreadable: {exc}") from exc

        # Identity check: the dataset on disk must be exactly the artifact this run's report
        # published. A schema-valid but stale/replaced/copied-from-another-run file is
        # rejected here, using the same sha256 file checksum the pipeline wrote.
        try:
            _validate_score_checksum(dataset_path, report, run_id=self._score_run_id)
        except (OSError, ValueError, TypeError) as exc:
            raise ScoreCorrupt(str(exc)) from exc

        # Full schema validation on the published rows: a malformed dataset must raise,
        # never render with only a warning. Every row must also belong to this run.
        try:
            as_of_date, data_version = _validate_score_rows(score_records, run_id=self._score_run_id)
        except (ValueError, TypeError) as exc:
            raise ScoreCorrupt(str(exc)) from exc

        revenue_by_customer, revenue_source = self._load_revenue(source_run_id)

        return DashboardSnapshot(
            score_run_id=self._score_run_id,
            source_run_id=source_run_id,
            as_of_date=as_of_date,
            data_version=data_version,
            score_rows=score_records,
            revenue_by_customer=revenue_by_customer,
            revenue_source=revenue_source,
            loaded_at=datetime.now(timezone.utc).isoformat(),
        )

    def _load_revenue(self, source_run_id: str | None) -> tuple[dict[int, Decimal | None], RevenueSource]:
        """Best-effort revenue trace to the Sprint 1 Feature Dataset of source_run_id.

        A missing/broken revenue source does not fail the whole dashboard: segment
        distribution and VIP list stand on the score dataset alone. Instead the
        Revenue Distribution section is told, transparently, that revenue is unavailable.
        """
        rel_path = None
        if source_run_id is None:
            note = "Score report has no source_run_id; cannot trace Sprint 1 revenue."
            return {}, RevenueSource(available=False, run_id=None, path=None, note=note)

        feature_path = self._output_dir / source_run_id / "customer_feature_dataset.json"
        rel_path = f"{source_run_id}/customer_feature_dataset.json"
        if not feature_path.is_file():
            note = f"Sprint 1 Feature Dataset for source_run_id '{source_run_id}' was not found on disk."
            return {}, RevenueSource(available=False, run_id=source_run_id, path=rel_path, note=note)

        try:
            feature_records = _read_json_list(feature_path)
            indexed = _index_by_customer_id(feature_records, dataset_name="Customer Feature Dataset")
        except (OSError, ValueError, TypeError) as exc:
            note = f"Sprint 1 Feature Dataset for source_run_id '{source_run_id}' is unreadable: {exc}"
            return {}, RevenueSource(available=False, run_id=source_run_id, path=rel_path, note=note)

        revenue_by_customer = {cid: _parse_revenue(row.get("total_revenue")) for cid, row in indexed.items()}
        source = RevenueSource(
            available=True,
            run_id=source_run_id,
            path=rel_path,
            note="Revenue is Sprint 1 published total_revenue joined by customer_id on the score run's source snapshot.",
        )
        return revenue_by_customer, source
