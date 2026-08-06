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
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from customer_intelligence.api.repository import (
    ScoreCorrupt,
    ScoreNotReady,
    _index_by_customer_id,
    _read_json_list,
    _read_score_report,
)
from customer_intelligence.datasets.score_dataset import _ACTIVE_COMPONENTS, _ALLOWED_SEGMENTS
from customer_intelligence.storage.snapshots import checksum_file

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
        return value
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
    """
    if report.get("run_id") != run_id:
        raise ScoreCorrupt("Score report run_id does not match SCORE_DATASET_RUN_ID.")
    if report.get("status") != "COMPLETE":
        raise ScoreCorrupt("Score report status is not COMPLETE.")
    dataset_path = report.get("dataset_path")
    if dataset_path is not None and dataset_path != f"sprint2/{run_id}/customer_score_dataset.json":
        raise ScoreCorrupt("Score report dataset_path does not match the configured run.")
    source_run_id = report.get("source_run_id")
    if not isinstance(source_run_id, str) or not source_run_id.strip():
        raise ScoreCorrupt("Score report source_run_id is missing, empty or not a string.")
    return source_run_id.strip()


def _is_nonempty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_bounded_int(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _is_positive_int(value) -> bool:
    # Strict: a string like "1" is rejected. The published dataset must carry a real int
    # customer_id, otherwise revenue lookup (int keys) and VIP sorting silently misbehave.
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _is_iso_date(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _validate_score_rows(records: list[dict], *, run_id: str) -> tuple[str | None, str | None]:
    """Validate the published Customer Score Dataset schema before it is rendered.

    This does not recompute scoring or segmentation; it only asserts that the published
    artifact matches the S2-DATA-03 contract (ranges, RFM-only scope, allowed segments,
    consistent snapshot metadata) and that every row belongs to ``run_id`` so a dashboard
    never renders a malformed or wrong-run dataset with only a warning. Returns the single
    (as_of_date, data_version) the dataset represents (both None for an empty dataset).
    Raises ScoreCorrupt on any violation.
    """
    if not isinstance(records, list):
        raise ScoreCorrupt("Customer Score Dataset must be a JSON array.")

    seen_ids: set[int] = set()
    as_of_dates: set[str] = set()
    data_versions: set[str] = set()

    for row in records:
        if not isinstance(row, dict):
            raise ScoreCorrupt("Customer Score Dataset contains a record that is not a JSON object.")

        customer_id = row.get("customer_id")
        if not _is_positive_int(customer_id):
            raise ScoreCorrupt(
                "Customer Score Dataset contains a record whose customer_id is not a positive integer "
                "(a string like '1' is rejected)."
            )
        if customer_id in seen_ids:
            raise ScoreCorrupt(f"Customer Score Dataset contains duplicate customer_id {customer_id}.")
        seen_ids.add(customer_id)

        row_run_id = row.get("run_id")
        if not _is_nonempty_str(row_run_id):
            raise ScoreCorrupt(f"customer_id {customer_id}: run_id must be a non-empty string.")
        if row_run_id != run_id:
            raise ScoreCorrupt(
                f"customer_id {customer_id}: run_id '{row_run_id}' does not match SCORE_DATASET_RUN_ID '{run_id}'."
            )

        if row.get("segment") not in _ALLOWED_SEGMENTS:
            raise ScoreCorrupt(f"customer_id {customer_id}: segment must be one of the six official values.")

        for field_name in ("recency_score", "frequency_score", "monetary_score"):
            if not _is_bounded_int(row.get(field_name), 1, 5):
                raise ScoreCorrupt(f"customer_id {customer_id}: {field_name} must be an integer in 1..5.")
        if not _is_bounded_int(row.get("customer_score"), 0, 100):
            raise ScoreCorrupt(f"customer_id {customer_id}: customer_score must be an integer in 0..100.")

        for field_name in ("rule_id", "rule_version", "formula_version", "score_basis"):
            if not _is_nonempty_str(row.get(field_name)):
                raise ScoreCorrupt(f"customer_id {customer_id}: {field_name} must be a non-empty string.")

        # Current published scope is RFM-only (S2-DATA-03 / score_formula.md).
        if row.get("score_basis") != "RFM_ONLY":
            raise ScoreCorrupt(f"customer_id {customer_id}: score_basis must be 'RFM_ONLY' in the current scope.")
        if row.get("engagement_score") is not None:
            raise ScoreCorrupt(f"customer_id {customer_id}: engagement_score must be null in RFM-only scope.")
        if row.get("active_components") != _ACTIVE_COMPONENTS:
            raise ScoreCorrupt(f"customer_id {customer_id}: active_components must be ['R', 'F', 'M'].")

        as_of_date = row.get("as_of_date")
        if not _is_iso_date(as_of_date):
            raise ScoreCorrupt(f"customer_id {customer_id}: as_of_date is missing or not a valid ISO date.")
        if not _is_nonempty_str(row.get("data_version")):
            raise ScoreCorrupt(f"customer_id {customer_id}: data_version is missing or empty.")
        as_of_dates.add(as_of_date)
        data_versions.add(row.get("data_version"))

    if len(as_of_dates) > 1:
        raise ScoreCorrupt("Customer Score Dataset rows do not share a single as_of_date.")
    if len(data_versions) > 1:
        raise ScoreCorrupt("Customer Score Dataset rows do not share a single data_version.")

    return (as_of_dates.pop() if as_of_dates else None, data_versions.pop() if data_versions else None)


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
        expected_checksum = report.get("dataset_checksum")
        if not _is_nonempty_str(expected_checksum):
            raise ScoreCorrupt(f"Score report for run '{self._score_run_id}' has no dataset_checksum.")
        if checksum_file(dataset_path) != expected_checksum:
            raise ScoreCorrupt(
                f"Customer Score Dataset run '{self._score_run_id}' checksum does not match its report; "
                "the file was modified or is from a different run."
            )

        # Full schema validation on the published rows: a malformed dataset must raise,
        # never render with only a warning. Every row must also belong to this run.
        as_of_date, data_version = _validate_score_rows(score_records, run_id=self._score_run_id)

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
