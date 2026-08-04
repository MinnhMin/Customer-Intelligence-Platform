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
from pathlib import Path

from customer_intelligence.quality.prevalidation import run_prevalidation

_PREVALIDATION_RUN_ID = "insight-api-feature-availability"


class SourceUnavailable(Exception):
    """SOURCE_RUN_ID is unset, or its Profile/Feature artifacts are missing or corrupt."""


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
    if dataset_path is not None and dataset_path != f"sprint2/{run_id}/customer_score_dataset.json":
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
            raise SourceUnavailable("SOURCE_RUN_ID is not configured.")
        profile_path, feature_path = self._source_paths()
        if not profile_path.is_file() or not feature_path.is_file():
            raise SourceUnavailable(f"Source run '{self._source_run_id}' is missing Profile/Feature artifacts.")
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
