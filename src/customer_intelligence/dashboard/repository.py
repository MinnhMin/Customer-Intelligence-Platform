"""Snapshot loader for the S2-ANL-03 Dashboard.

The dashboard is driven by a single configured run id, ``SCORE_DATASET_RUN_ID``. From
that it reads:

* the published Customer Score Dataset rows (segment + RFM scores), and
* the run's ``score_dataset_result.json`` report, from which it takes the authoritative
  ``source_run_id`` lineage link.

Revenue is not carried on the Score Dataset, so ``total_revenue`` is traced back to the
Sprint 1 Customer Feature Dataset of that exact ``source_run_id`` -- the same snapshot
that produced the scores. Revenue is never re-derived or guessed here. The same read also
projects the four other published facts the customer detail view shows
(``booking_count``, ``last_booking_date``, ``favorite_hotel_id``, ``favorite_location``);
nothing wider than that projection reaches the snapshot.

Low-level readers, id coercion and the not-ready/corrupt error classes are reused from
``api.repository`` so the two artifact-backed services share one reading/lineage
contract instead of duplicating it.
"""

from dataclasses import dataclass, field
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
from customer_intelligence.api.v1.repository import (
    ArtifactCorrupt,
    DataNotReady,
    RecommendationSnapshot,
    V1SnapshotRepository,
)
from customer_intelligence.storage.snapshots import checksum_file

# Re-exported so callers (app, tests) can catch the shared error types without also
# importing from api.repository.
__all__ = [
    "ScoreNotReady",
    "ScoreCorrupt",
    "CustomerFeatures",
    "DashboardSnapshot",
    "RevenueSource",
    "DashboardRepository",
    "RECOMMENDATION_READY",
    "RECOMMENDATION_NOT_READY",
    "RECOMMENDATION_CORRUPT",
]

# Recommendation availability, reported rather than raised. Unlike the Score Dataset --
# which the whole dashboard stands on -- a Recommendation fault must degrade only the
# Sprint 3 views, so load() returns one of these states instead of propagating.
RECOMMENDATION_READY = "READY"
RECOMMENDATION_NOT_READY = "NOT_READY"
RECOMMENDATION_CORRUPT = "CORRUPT"


@dataclass(frozen=True)
class RevenueSource:
    """Where the Revenue Distribution numbers come from, surfaced to the user verbatim."""

    available: bool
    run_id: str | None
    path: str | None
    note: str | None = None


@dataclass(frozen=True)
class CustomerFeatures:
    """The five Sprint 1 Feature Dataset facts the customer detail view may show.

    A projection, not a row: the published Feature Dataset also carries ``avg_spending``,
    ``days_since_last_booking``, ``first_booking_date`` and snapshot metadata, none of
    which this view shows. Taking only these five at the repository boundary means the
    raw Feature Dataset never reaches the snapshot or the UI, the same way
    ``display_names`` keeps the raw Customer Profile out.

    Every field is optional, and ``None`` means "not published / not usable" -- never
    zero. ``total_revenue`` in particular distinguishes a published ``0`` (a real figure)
    from a missing one, which is the distinction the whole revenue layer already rests on.
    """

    total_revenue: Decimal | None
    booking_count: int | None
    last_booking_date: str | None
    favorite_hotel_id: int | None
    favorite_location: str | None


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
    # Sprint 3 recommendation layer. `recommendation` is None unless the state is READY,
    # so a NOT_READY/CORRUPT run can never render rows from an earlier good load.
    recommendation_state: str = RECOMMENDATION_NOT_READY
    recommendation_reason: str | None = None
    recommendation: RecommendationSnapshot | None = None
    # Minimal identity projection {customer_id: display_name} from the Sprint 1 Customer
    # Profile of this snapshot's source_run_id. Deliberately narrow: no other profile
    # field (gender, nationality, created_at, updated_at, email, phone, birthday) is
    # carried, so nothing beyond customer_id and display_name can reach the UI.
    display_names: dict[int, str] = field(default_factory=dict)
    # customer_id -> the five-field Sprint 1 projection above, for customers present in
    # the Feature Dataset of this snapshot's source_run_id. A customer absent here has no
    # published feature row to show; the detail view says so rather than showing zeros.
    features: dict[int, CustomerFeatures] = field(default_factory=dict)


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


def _parse_int(value, *, minimum: int) -> int | None:
    """Parse a published integer; return None for missing/invalid, never a substitute.

    ``bool`` is rejected before ``int`` because ``True`` is an ``int`` in Python and would
    otherwise read as the count 1.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= minimum else None


def _parse_text(value) -> str | None:
    """Published non-empty string, or None. A blank reads as absent, not as an empty label."""
    if isinstance(value, str) and value.strip():
        return value.strip()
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
    if report.get("dataset_path") != f"sprint2/{run_id}/customer_score_dataset.json":
        raise ScoreCorrupt("Score report dataset_path is missing or does not match the configured run.")
    source_run_id = report.get("source_run_id")
    if not isinstance(source_run_id, str) or not source_run_id.strip():
        raise ScoreCorrupt("Score report source_run_id is missing, empty or not a string.")
    return source_run_id.strip()


def _digests(paths: dict[str, Path]) -> dict[str, str | None]:
    """Content digests for torn-read detection.

    Content rather than mtime: a same-second rewrite keeps the timestamp while changing
    the rows. A file that appears or disappears mid-load also shows up, because absence
    is recorded as None rather than skipped.

    The intended operating model is that artifacts are immutable per run id and a change
    means a new run. These digests are what turn that assumption into something enforced.

    A file that cannot be digested reads as absent rather than raising. Between the
    existence check and the read there is a window in which the file can be deleted, and
    an OSError escaping here would leave load() with neither ScoreNotReady nor
    ScoreCorrupt -- the two errors the dashboard knows how to render. Recording None
    instead keeps the failure inside the comparison: an artifact that vanished mid-load
    differs from its earlier digest, which is exactly the torn read this guards against.
    """
    digests: dict[str, str | None] = {}
    for name, path in paths.items():
        try:
            digests[name] = checksum_file(path) if path.is_file() else None
        except OSError:
            digests[name] = None
    return digests


class DashboardRepository:
    """Loads a consistent dashboard snapshot from published artifacts on disk.

    Each ``load()`` reads fresh from disk so a refresh always reflects the current
    ``SCORE_DATASET_RUN_ID`` and current artifact content; all three dashboard sections
    are then built from the one returned snapshot.
    """

    def __init__(
        self,
        output_dir: Path,
        report_dir: Path,
        score_dataset_run_id: str | None,
        recommendation_dataset_run_id: str | None = None,
    ):
        self._output_dir = Path(output_dir)
        self._report_dir = Path(report_dir)
        self._score_run_id = (score_dataset_run_id or "").strip() or None
        self._recommendation_run_id = (recommendation_dataset_run_id or "").strip() or None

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

        # Digested before the first read, not after. A file replaced between the read and
        # the digest would leave this snapshot holding the old rows while the digest -- and
        # therefore every later comparison, including the recommendation gate -- described
        # the new file, so the final check would see nothing changed at all.
        digests_before = self._score_digests()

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

        # The Sprint 1 run id is only known once the report has been read, so its files
        # are digested here -- still before anything reads them, since _load_revenue below
        # is the first to touch them.
        digests_before.update(self._source_digests(source_run_id))

        # One load() opens the same artifacts more than once: revenue and identity read
        # the Sprint 1 files, and the recommendation gate re-reads Sprint 1 and Score
        # through the v1 repository. If a republish landed between two of those reads,
        # the snapshot would mix publications -- rendering score from one and validating
        # the recommendation against another -- and stay invisible, because each half is
        # individually valid. Every file this snapshot rests on is therefore compared
        # after the last read against the digest taken before the first.
        features, revenue_source = self._load_features(source_run_id)
        # Derived from the projection rather than parsed a second time, so the totals on
        # the Overview and the figure on a customer's detail can never disagree.
        revenue_by_customer = {
            customer_id: row.total_revenue for customer_id, row in features.items()
        }
        state, reason, recommendation = self._load_recommendation(source_run_id)
        display_names = self._load_display_names(source_run_id)
        digests_after = {**self._score_digests(), **self._source_digests(source_run_id)}
        changed = [
            name for name, digest in digests_after.items() if digests_before.get(name) != digest
        ]
        if changed:
            raise ScoreCorrupt(
                f"Published artifacts changed while this snapshot was being read "
                f"({', '.join(sorted(changed))}); refusing to render a snapshot that "
                "mixes two publications. Refresh to read the current run."
            )

        return DashboardSnapshot(
            score_run_id=self._score_run_id,
            source_run_id=source_run_id,
            as_of_date=as_of_date,
            data_version=data_version,
            score_rows=score_records,
            revenue_by_customer=revenue_by_customer,
            revenue_source=revenue_source,
            loaded_at=datetime.now(timezone.utc).isoformat(),
            recommendation_state=state,
            recommendation_reason=reason,
            recommendation=recommendation,
            display_names=display_names,
            features=features,
        )

    def _score_digests(self) -> dict[str, str | None]:
        dataset_path, report_path = self._score_paths()
        return _digests({"score dataset": dataset_path, "score report": report_path})

    def _source_digests(self, source_run_id: str | None) -> dict[str, str | None]:
        if source_run_id is None:
            return {}
        source_dir = self._output_dir / source_run_id
        return _digests(
            {
                "customer profile": source_dir / "customer_dataset.json",
                "feature dataset": source_dir / "customer_feature_dataset.json",
            }
        )

    def _load_recommendation(
        self, source_run_id: str | None
    ) -> tuple[str, str | None, RecommendationSnapshot | None]:
        """Resolve the Sprint 3 layer as a state, never as an exception.

        Validation is delegated wholesale to the v1 repository's public
        ``get_snapshots()``: report COMPLETE / run id / dataset path / checksum, row
        schema and rule_version consistency, source and score lineage, as_of_date and
        data_version agreement, and the membership rule that every recommendation row
        has a Score Dataset row carrying the same segment. Re-implementing any of that
        here would create a second definition of "valid Recommendation Dataset" that
        could disagree with the API while both look healthy.

        Returning a state instead of raising is the deliberate difference from the Score
        path above: the Score Dataset is what the whole dashboard stands on, whereas a
        Recommendation fault must leave the Sprint 2 views working.
        """
        if self._recommendation_run_id is None:
            return (
                RECOMMENDATION_NOT_READY,
                "RECOMMENDATION_DATASET_RUN_ID is not configured.",
                None,
            )
        if source_run_id is None:
            return (
                RECOMMENDATION_NOT_READY,
                "Score report has no source_run_id; recommendation lineage cannot be checked.",
                None,
            )
        repository = V1SnapshotRepository(
            output_dir=self._output_dir,
            report_dir=self._report_dir,
            source_run_id=source_run_id,
            score_dataset_run_id=self._score_run_id,
            recommendation_dataset_run_id=self._recommendation_run_id,
        )
        try:
            snapshots = repository.get_snapshots()
        except DataNotReady as exc:
            return RECOMMENDATION_NOT_READY, str(exc), None
        except ArtifactCorrupt as exc:
            return RECOMMENDATION_CORRUPT, str(exc), None
        return RECOMMENDATION_READY, None, snapshots.recommendation

    def _load_display_names(self, source_run_id: str | None) -> dict[int, str]:
        """Best-effort {customer_id: display_name} from the Sprint 1 Customer Profile.

        Projected here, narrowly, on purpose: the published profile also carries gender,
        nationality, created_at and updated_at, none of which the v1 contract exposes and
        none of which this dashboard may show. Taking only ``name`` at the repository
        boundary means the raw profile never reaches the snapshot or the UI at all.

        A missing or unreadable profile yields an empty mapping rather than an error --
        identity is a convenience, and losing it must not cost the user the Score views.
        """
        if source_run_id is None:
            return {}
        profile_path = self._output_dir / source_run_id / "customer_dataset.json"
        if not profile_path.is_file():
            return {}
        try:
            records = _read_json_list(profile_path)
            indexed = _index_by_customer_id(records, dataset_name="Customer Profile")
        except (OSError, ValueError, TypeError):
            return {}
        names: dict[int, str] = {}
        for customer_id, row in indexed.items():
            name = row.get("name")
            if isinstance(name, str) and name.strip():
                names[customer_id] = name.strip()
        return names

    def _load_features(
        self, source_run_id: str | None
    ) -> tuple[dict[int, CustomerFeatures], RevenueSource]:
        """Best-effort narrow projection of the Sprint 1 Feature Dataset of source_run_id.

        One read serves two consumers: the revenue layer, which sums ``total_revenue`` per
        segment, and the customer detail view, which shows five published facts. They are
        projected from the same parse of the same bytes rather than from two reads, so a
        republish cannot land between them and leave the two halves describing different
        publications.

        A missing/broken feature source does not fail the whole dashboard: segment
        distribution and VIP list stand on the score dataset alone. Instead the Revenue
        Distribution section is told, transparently, that revenue is unavailable, and the
        detail view has no feature row to show for anyone.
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

        features = {
            customer_id: CustomerFeatures(
                total_revenue=_parse_revenue(row.get("total_revenue")),
                booking_count=_parse_int(row.get("booking_count"), minimum=0),
                last_booking_date=_parse_text(row.get("last_booking_date")),
                favorite_hotel_id=_parse_int(row.get("favorite_hotel_id"), minimum=1),
                # Kept independent of favorite_hotel_id: Sprint 1 publishes a hotel id
                # with a null location when the hotel could not be mapped, and the view
                # has to be able to say exactly that.
                favorite_location=_parse_text(row.get("favorite_location")),
            )
            for customer_id, row in indexed.items()
        }
        source = RevenueSource(
            available=True,
            run_id=source_run_id,
            path=rel_path,
            note="Revenue is Sprint 1 published total_revenue joined by customer_id on the score run's source snapshot.",
        )
        return features, source
