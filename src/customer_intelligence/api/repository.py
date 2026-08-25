"""Snapshot loaders for the Customer Insight API.

Two independent snapshots are served:

* Source snapshot (SOURCE_RUN_ID): the Sprint 1 Customer Profile + Feature Dataset.
  It backs /profile, decides customer existence/quarantine for /segment and /score,
  and supplies snapshot metadata for /segments. Feature availability reuses the
  S2-DATA-01 pre-validation gate rather than re-deriving eligibility rules here.
* Score snapshot (SCORE_DATASET_RUN_ID): the published Customer Score Dataset rows
  that /segment and /score read. Its absence never blocks /profile.

Each snapshot is cached and reloaded only when the mtime of any file it reads
changes, so one request always sees a consistent snapshot.
"""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from customer_intelligence.customer360.scoring import FORMULA_VERSION
from customer_intelligence.customer360.segmentation import RULE_VERSION
from customer_intelligence.quality.prevalidation import run_prevalidation
from customer_intelligence.datasets.score_dataset import _ACTIVE_COMPONENTS, _ALLOWED_SEGMENTS
from customer_intelligence.storage.snapshots import checksum_file

_PREVALIDATION_RUN_ID = "insight-api-feature-availability"


class SourceUnavailable(Exception):
    """SOURCE_RUN_ID is unset, or its Profile/Feature artifacts are missing or corrupt."""


class SourceNotReady(SourceUnavailable):
    """The source snapshot has not been published yet: no run configured, or no artifacts.

    Separate from its parent because the two mean different things to a caller. A remote
    store that has not published a snapshot yet -- or a runtime started before the first
    publication -- is a normal readiness window, not a server fault. Corrupt artifacts stay
    on the parent class and keep answering INTERNAL_ERROR. Subclassing keeps every existing
    ``except SourceUnavailable`` working unchanged.
    """


class ScoreNotReady(Exception):
    """SCORE_DATASET_RUN_ID is unset or its dataset artifact is not on disk yet."""


class ScoreCorrupt(Exception):
    """The Score Dataset artifact exists but cannot be read as the expected structure."""


@dataclass(frozen=True)
class SourceSnapshot:
    source_run_id: str
    as_of_date: str | None
    data_version: str | None
    profiles: dict[int, dict]
    features: dict[int, dict]
    eligible_ids: frozenset[int]

    def feature_availability(self, customer_id: int) -> str:
        # AVAILABLE only when the row passed S2-DATA-01; a quarantined row still
        # exists in the Feature Dataset but must not be exposed as valid metrics.
        return "AVAILABLE" if customer_id in self.eligible_ids else "UNAVAILABLE_PREVALIDATION"

    def is_quarantined(self, customer_id: int) -> bool:
        return customer_id in self.profiles and customer_id not in self.eligible_ids


@dataclass(frozen=True)
class ScoreSnapshot:
    final_run_id: str
    as_of_date: str | None
    data_version: str | None
    score_rows: dict[int, dict]


def _coerce_customer_id(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        return parsed if parsed >= 1 else None
    return None


def _index_by_customer_id(records: list[dict], *, dataset_name: str) -> dict[int, dict]:
    """Build a customer_id -> row index, rejecting duplicates instead of overwriting."""
    indexed: dict[int, dict] = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError(f"{dataset_name} contains a record that is not a JSON object.")
        customer_id = _coerce_customer_id(record.get("customer_id"))
        if customer_id is None:
            raise ValueError(f"{dataset_name} contains a record with an invalid customer_id.")
        if customer_id in indexed:
            raise ValueError(f"{dataset_name} contains duplicate customer_id {customer_id}.")
        indexed[customer_id] = record
    return indexed


def _read_json_list(path: Path) -> list[dict]:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError(f"{path.name} must be a JSON array.")
    return records


def _read_score_report(path: Path) -> dict:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise ValueError("score_dataset_result.json must contain exactly one report object.")
    return records[0]


def _is_nonempty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_bounded_int(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _is_positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _is_iso_date(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _validate_score_checksum(dataset_path: Path, report: dict, *, run_id: str) -> None:
    expected_checksum = report.get("dataset_checksum")
    if not _is_nonempty_str(expected_checksum):
        raise ValueError(f"Score report for run '{run_id}' has no dataset_checksum.")
    if checksum_file(dataset_path) != expected_checksum:
        raise ValueError(
            f"Customer Score Dataset run '{run_id}' checksum does not match its report; "
            "the file was modified or is from a different run."
        )


def _validate_score_rows(records: list[dict], *, run_id: str) -> tuple[str | None, str | None]:
    """Validate the published Score Dataset before API or Dashboard reads it."""
    if not isinstance(records, list):
        raise ValueError("Customer Score Dataset must be a JSON array.")

    seen_ids: set[int] = set()
    as_of_dates: set[str] = set()
    data_versions: set[str] = set()

    for row in records:
        if not isinstance(row, dict):
            raise ValueError("Customer Score Dataset contains a record that is not a JSON object.")

        customer_id = row.get("customer_id")
        if not _is_positive_int(customer_id):
            raise ValueError(
                "Customer Score Dataset contains a record whose customer_id is not a positive integer."
            )
        if customer_id in seen_ids:
            raise ValueError(f"Customer Score Dataset contains duplicate customer_id {customer_id}.")
        seen_ids.add(customer_id)

        row_run_id = row.get("run_id")
        if not _is_nonempty_str(row_run_id):
            raise ValueError(f"customer_id {customer_id}: run_id must be a non-empty string.")
        if row_run_id != run_id:
            raise ValueError(
                f"customer_id {customer_id}: run_id '{row_run_id}' does not match "
                f"SCORE_DATASET_RUN_ID '{run_id}'."
            )

        if row.get("segment") not in _ALLOWED_SEGMENTS:
            raise ValueError(f"customer_id {customer_id}: segment must be one of the six official values.")

        for field_name in ("recency_score", "frequency_score", "monetary_score"):
            if not _is_bounded_int(row.get(field_name), 1, 5):
                raise ValueError(f"customer_id {customer_id}: {field_name} must be an integer in 1..5.")
        if not _is_bounded_int(row.get("customer_score"), 0, 100):
            raise ValueError(f"customer_id {customer_id}: customer_score must be an integer in 0..100.")

        for field_name in ("rule_id", "rule_version", "formula_version", "score_basis"):
            if not _is_nonempty_str(row.get(field_name)):
                raise ValueError(f"customer_id {customer_id}: {field_name} must be a non-empty string.")
        if row["rule_version"] != RULE_VERSION:
            raise ValueError(f"customer_id {customer_id}: rule_version must be '{RULE_VERSION}'.")
        if row["formula_version"] != FORMULA_VERSION:
            raise ValueError(f"customer_id {customer_id}: formula_version must be '{FORMULA_VERSION}'.")

        if row.get("score_basis") != "RFM_ONLY":
            raise ValueError(f"customer_id {customer_id}: score_basis must be 'RFM_ONLY'.")
        if row.get("engagement_score") is not None:
            raise ValueError(f"customer_id {customer_id}: engagement_score must be null in RFM-only scope.")
        if row.get("active_components") != _ACTIVE_COMPONENTS:
            raise ValueError(f"customer_id {customer_id}: active_components must be ['R', 'F', 'M'].")

        as_of_date = row.get("as_of_date")
        if not _is_iso_date(as_of_date):
            raise ValueError(f"customer_id {customer_id}: as_of_date is missing or not a valid ISO date.")
        if not _is_nonempty_str(row.get("data_version")):
            raise ValueError(f"customer_id {customer_id}: data_version is missing or empty.")
        as_of_dates.add(as_of_date)
        data_versions.add(row["data_version"])

    if len(as_of_dates) > 1:
        raise ValueError("Customer Score Dataset rows do not share a single as_of_date.")
    if len(data_versions) > 1:
        raise ValueError("Customer Score Dataset rows do not share a single data_version.")

    return (as_of_dates.pop() if as_of_dates else None, data_versions.pop() if data_versions else None)


def _validate_score_lineage(report: dict, *, run_id: str, source_run_id: str | None) -> None:
    """Reject serving segment/score from a run whose report shows a different source
    snapshot than the configured SOURCE_RUN_ID (misconfigured lineage)."""
    if report.get("run_id") != run_id:
        raise ValueError("Score report run_id does not match SCORE_DATASET_RUN_ID.")
    if report.get("status") != "COMPLETE":
        raise ValueError("Score report status is not COMPLETE.")
    if report.get("source_run_id") != source_run_id:
        raise ValueError("Score report source_run_id does not match SOURCE_RUN_ID.")
    dataset_path = report.get("dataset_path")
    if dataset_path != f"sprint2/{run_id}/customer_score_dataset.json":
        raise ValueError("Score report dataset_path does not match the configured run.")


def _snapshot_metadata(feature_records: list[dict]) -> tuple[str, str]:
    """Derive the single (as_of_date, data_version) the source snapshot represents."""
    as_of_dates = {row.get("as_of_date") for row in feature_records}
    data_versions = {row.get("data_version") for row in feature_records}
    if len(as_of_dates) != 1 or None in as_of_dates:
        raise ValueError("Feature Dataset does not carry a single valid as_of_date.")
    if len(data_versions) != 1 or None in data_versions:
        raise ValueError("Feature Dataset does not carry a single valid data_version.")
    return as_of_dates.pop(), data_versions.pop()


class SnapshotRepository:
    def __init__(
        self,
        output_dir: Path,
        report_dir: Path,
        source_run_id: str | None,
        score_dataset_run_id: str | None,
    ):
        self._output_dir = Path(output_dir)
        self._report_dir = Path(report_dir)
        self._source_run_id = (source_run_id or "").strip() or None
        self._score_run_id = (score_dataset_run_id or "").strip() or None
        self._source_cache: tuple[tuple, SourceSnapshot] | None = None
        self._score_cache: tuple[tuple, ScoreSnapshot] | None = None

    # --- source snapshot (Profile + Feature Dataset) ---

    def _source_paths(self) -> tuple[Path, Path]:
        source_dir = self._output_dir / self._source_run_id
        return source_dir / "customer_dataset.json", source_dir / "customer_feature_dataset.json"

    def get_source_snapshot(self) -> SourceSnapshot:
        if self._source_run_id is None:
            raise SourceNotReady("SOURCE_RUN_ID is not configured.")
        profile_path, feature_path = self._source_paths()
        if not profile_path.is_file() or not feature_path.is_file():
            raise SourceNotReady(f"Source run '{self._source_run_id}' is missing Profile/Feature artifacts.")
        key = (_mtime(profile_path), _mtime(feature_path))
        if self._source_cache is not None and self._source_cache[0] == key:
            return self._source_cache[1]
        snapshot = self._load_source(profile_path, feature_path)
        self._source_cache = (key, snapshot)
        return snapshot

    def _load_source(self, profile_path: Path, feature_path: Path) -> SourceSnapshot:
        try:
            profile_records = _read_json_list(profile_path)
            feature_records = _read_json_list(feature_path)
            profiles = _index_by_customer_id(profile_records, dataset_name="Customer Profile")
            features = _index_by_customer_id(feature_records, dataset_name="Customer Feature Dataset")
            as_of_date, data_version = _snapshot_metadata(feature_records)
            prevalidation = run_prevalidation(feature_records, run_id=_PREVALIDATION_RUN_ID)
            if prevalidation.batch_rejected:
                raise ValueError(prevalidation.batch_rejection_reason or "Feature Dataset failed pre-validation.")
            eligible_ids = frozenset(
                cid for value in prevalidation.eligible_customer_ids if (cid := _coerce_customer_id(value)) is not None
            )
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise SourceUnavailable(f"Source run '{self._source_run_id}' is unreadable: {exc}") from exc
        return SourceSnapshot(
            source_run_id=self._source_run_id,
            as_of_date=as_of_date,
            data_version=data_version,
            profiles=profiles,
            features=features,
            eligible_ids=eligible_ids,
        )

    # --- score snapshot (Customer Score Dataset) ---

    def _score_paths(self) -> tuple[Path, Path]:
        dataset = self._output_dir / "sprint2" / self._score_run_id / "customer_score_dataset.json"
        report = self._report_dir / "sprint2" / self._score_run_id / "score_dataset_result.json"
        return dataset, report

    def get_score_snapshot(self) -> ScoreSnapshot:
        if self._score_run_id is None:
            raise ScoreNotReady("SCORE_DATASET_RUN_ID is not configured.")
        dataset_path, report_path = self._score_paths()
        if not dataset_path.is_file():
            raise ScoreNotReady(f"Customer Score Dataset run '{self._score_run_id}' is not available on disk.")
        # A published dataset without its result report has broken lineage, not a
        # not-yet-ready run, so this is a 500 (ScoreCorrupt), not a 409.
        if not report_path.is_file():
            raise ScoreCorrupt(f"Customer Score Dataset run '{self._score_run_id}' is missing its result report.")
        key = (_mtime(dataset_path), _mtime(report_path))
        if self._score_cache is not None and self._score_cache[0] == key:
            return self._score_cache[1]
        snapshot = self._load_score(dataset_path, report_path)
        self._score_cache = (key, snapshot)
        return snapshot

    def _load_score(self, dataset_path: Path, report_path: Path) -> ScoreSnapshot:
        try:
            report = _read_score_report(report_path)
            _validate_score_lineage(report, run_id=self._score_run_id, source_run_id=self._source_run_id)
            score_records = _read_json_list(dataset_path)
            _validate_score_checksum(dataset_path, report, run_id=self._score_run_id)
            _validate_score_rows(score_records, run_id=self._score_run_id)
            score_rows = _index_by_customer_id(score_records, dataset_name="Customer Score Dataset")
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ScoreCorrupt(f"Customer Score Dataset run '{self._score_run_id}' is unreadable: {exc}") from exc
        as_of_date = score_records[0].get("as_of_date") if score_records else None
        data_version = score_records[0].get("data_version") if score_records else None
        return ScoreSnapshot(
            final_run_id=self._score_run_id,
            as_of_date=as_of_date,
            data_version=data_version,
            score_rows=score_rows,
        )

    # --- best-effort metadata for error envelopes (never raises) ---

    def customer_meta_best_effort(self) -> dict:
        try:
            score = self.get_score_snapshot()
            return {"as_of_date": score.as_of_date, "data_version": score.data_version, "run_id": score.final_run_id}
        except (ScoreNotReady, ScoreCorrupt):
            pass
        try:
            source = self.get_source_snapshot()
            return {"as_of_date": source.as_of_date, "data_version": source.data_version, "run_id": None}
        except SourceUnavailable:
            return {"as_of_date": None, "data_version": None, "run_id": None}

    def segments_meta_best_effort(self) -> dict:
        try:
            source = self.get_source_snapshot()
            return {"as_of_date": source.as_of_date, "data_version": source.data_version}
        except SourceUnavailable:
            return {"as_of_date": None, "data_version": None}


def _mtime(path: Path) -> int:
    return path.stat().st_mtime_ns
