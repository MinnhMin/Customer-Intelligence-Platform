"""Snapshot loading for Customer Intelligence API v1.

v1 serves a join of three published artifacts and never recomputes any of them:

* Source snapshot (SOURCE_RUN_ID)               -- Sprint 1 Profile + Feature Dataset
* Score snapshot (SCORE_DATASET_RUN_ID)         -- Sprint 2 Customer Score Dataset
* Recommendation snapshot (RECOMMENDATION_DATASET_RUN_ID) -- Sprint 3 dataset + report

Two things this module does that the Sprint 2 repository does not, and which are
the reason v1 does not simply reuse it:

1. It separates "not ready" from "corrupt" for the source snapshot. Sprint 2
   raises one `SourceUnavailable` for an unset run id, a missing file and an
   unreadable file alike; v1 has to answer 409 for the first two and 500 for the
   third, so it pre-checks the not-ready conditions itself and treats anything
   the loader then raises as corruption.
2. It refuses to serve a response joined across different snapshots. Each of the
   three artifacts records the lineage it descends from, and all four keys --
   source_run_id, score_dataset_run_id, as_of_date, data_version -- must agree
   before any row is projected.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from customer_intelligence.api.repository import (
    ScoreCorrupt,
    ScoreNotReady,
    ScoreSnapshot,
    SnapshotRepository,
    SourceSnapshot,
    SourceUnavailable,
)
from customer_intelligence.storage.snapshots import checksum_file

_EVIDENCE_FIELDS = frozenset(
    {"outcome", "segment", "detail", "matched_conditions", "missing_features"}
)
# Enums published in team-c-api-contract/openapi.yaml. A published row carrying a
# value outside them would be served verbatim and break the contract while still
# looking like a healthy 200, so the artifact is rejected instead.
_EVIDENCE_OUTCOMES = frozenset({"MATCHED", "NO_ELIGIBLE_RULE_MATCHED"})
_MATCHED_CONDITION_FIELDS = frozenset({"field", "operator", "expected", "actual"})
_MATCHED_CONDITION_OPERATORS = frozenset({"eq"})
_FALLBACK_RULE_ID = "SYSTEM_FALLBACK"
_FALLBACK_OUTCOME = "NO_ELIGIBLE_RULE_MATCHED"


class DataNotReady(Exception):
    """A configured run is unset, or its artifact has not been published yet."""


class ArtifactCorrupt(Exception):
    """An artifact exists but its content, checksum or lineage is inconsistent."""


@dataclass(frozen=True)
class RecommendationReportSummary:
    """Run-level counters the pipeline published alongside the dataset.

    Carried on the validated snapshot so a consumer never has to open the raw report
    dict to show them. Values are passed through exactly as published -- in particular
    ``fallback_invariant`` stays ``APPLIED``/``NOT_APPLICABLE`` and is not translated
    into a verdict, because the two mean different things and only the pipeline can say
    which applies. Fields are optional: a report written by an older pipeline may omit
    a counter, and a missing counter is not a corruption.
    """

    input_valid_count: int | None = None
    output_count: int | None = None
    quarantined_count: int | None = None
    input_partition_balanced: bool | None = None
    fallback_invariant: str | None = None
    churn_or_inactive_missing_recency_count: int | None = None
    # Ruleset provenance of the run being served. Carried here rather than read from
    # rule.yaml by a consumer: the file on disk can have moved on since the run was
    # published, so only the report can say which ruleset produced these rows.
    status: str | None = None
    ruleset_checksum: str | None = None

    @classmethod
    def from_report(cls, report: dict) -> "RecommendationReportSummary":
        reconciliation = report.get("reconciliation")
        if not isinstance(reconciliation, dict):
            reconciliation = {}
        return cls(
            input_valid_count=_optional_int(report.get("input_valid_count")),
            output_count=_optional_int(report.get("output_count")),
            quarantined_count=_optional_int(report.get("quarantined_count")),
            input_partition_balanced=(
                reconciliation.get("input_partition_balanced")
                if isinstance(reconciliation.get("input_partition_balanced"), bool)
                else None
            ),
            fallback_invariant=(
                reconciliation.get("fallback_invariant")
                if _is_nonempty_str(reconciliation.get("fallback_invariant"))
                else None
            ),
            churn_or_inactive_missing_recency_count=_optional_int(
                report.get("churn_or_inactive_missing_recency_count")
            ),
            status=report.get("status") if _is_nonempty_str(report.get("status")) else None,
            ruleset_checksum=(
                report.get("ruleset_checksum")
                if _is_nonempty_str(report.get("ruleset_checksum"))
                else None
            ),
        )


@dataclass(frozen=True)
class RecommendationSnapshot:
    run_id: str
    source_run_id: str
    score_dataset_run_id: str
    as_of_date: str
    data_version: str
    rule_version: str
    rows: dict[int, dict]
    report: RecommendationReportSummary = RecommendationReportSummary()


@dataclass(frozen=True)
class V1Snapshots:
    source: SourceSnapshot
    score: ScoreSnapshot
    recommendation: RecommendationSnapshot


def _is_nonempty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _optional_int(value) -> int | None:
    """Report counters are display-only, so a non-int reads as absent, not as corrupt."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _is_positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _read_json_list(path: Path, name: str) -> list:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError(f"{name} must be a JSON array.")
    return records


def _read_report(path: Path) -> dict:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise ValueError("recommendation_dataset_result.json must contain exactly one report object.")
    return records[0]


def _validate_report(report: dict, dataset_path: Path, *, run_id: str) -> None:
    if report.get("status") != "COMPLETE":
        raise ValueError("Recommendation report status is not COMPLETE.")
    if report.get("run_id") != run_id:
        raise ValueError("Recommendation report run_id does not match RECOMMENDATION_DATASET_RUN_ID.")
    for field_name in ("source_run_id", "score_dataset_run_id"):
        if not _is_nonempty_str(report.get(field_name)):
            raise ValueError(f"Recommendation report {field_name} is missing or empty.")
    expected_path = f"sprint3/{run_id}/customer_recommendation_dataset.json"
    if report.get("dataset_path") != expected_path:
        raise ValueError("Recommendation report dataset_path does not match the configured run.")
    expected_checksum = report.get("dataset_checksum")
    if not _is_nonempty_str(expected_checksum):
        raise ValueError("Recommendation report has no dataset_checksum.")
    if checksum_file(dataset_path) != expected_checksum:
        raise ValueError(
            f"Recommendation Dataset run '{run_id}' checksum does not match its report; "
            "the file was modified or is from a different run."
        )


def _recommendation_digests(dataset_path: Path, report_path: Path) -> dict[str, str]:
    return {
        "recommendation dataset": checksum_file(dataset_path),
        "recommendation report": checksum_file(report_path),
    }


def _validate_evidence(evidence, row_segment: str, *, customer_id: int) -> None:
    """Check evidence against the published schema, not just its key set.

    The API serves these values verbatim, so an out-of-enum `outcome` or a
    malformed `matched_conditions` entry would leave as a schema-invalid 200.
    """
    if not isinstance(evidence, dict) or set(evidence) != _EVIDENCE_FIELDS:
        raise ValueError(
            f"customer_id {customer_id}: evidence must carry exactly {sorted(_EVIDENCE_FIELDS)}."
        )
    if evidence["outcome"] not in _EVIDENCE_OUTCOMES:
        raise ValueError(
            f"customer_id {customer_id}: evidence.outcome {evidence['outcome']!r} is not one of "
            f"{sorted(_EVIDENCE_OUTCOMES)}."
        )
    if not _is_nonempty_str(evidence["detail"]):
        raise ValueError(f"customer_id {customer_id}: evidence.detail must be a non-empty string.")

    segment = evidence["segment"]
    if segment is not None and not isinstance(segment, str):
        raise ValueError(f"customer_id {customer_id}: evidence.segment must be a string or null.")
    if segment is not None and segment != row_segment:
        raise ValueError(
            f"customer_id {customer_id}: evidence.segment {segment!r} does not match the row segment "
            f"{row_segment!r}."
        )

    matched_conditions = evidence["matched_conditions"]
    if not isinstance(matched_conditions, list):
        raise ValueError(f"customer_id {customer_id}: evidence.matched_conditions must be an array.")
    for condition in matched_conditions:
        if not isinstance(condition, dict) or set(condition) != _MATCHED_CONDITION_FIELDS:
            raise ValueError(
                f"customer_id {customer_id}: each matched_condition must carry exactly "
                f"{sorted(_MATCHED_CONDITION_FIELDS)}."
            )
        if condition["operator"] not in _MATCHED_CONDITION_OPERATORS:
            raise ValueError(
                f"customer_id {customer_id}: matched_condition.operator {condition['operator']!r} "
                f"is not one of {sorted(_MATCHED_CONDITION_OPERATORS)}."
            )
        for key in ("field", "expected", "actual"):
            if not isinstance(condition[key], str):
                raise ValueError(f"customer_id {customer_id}: matched_condition.{key} must be a string.")

    missing_features = evidence["missing_features"]
    if not isinstance(missing_features, list) or not all(isinstance(f, str) for f in missing_features):
        raise ValueError(
            f"customer_id {customer_id}: evidence.missing_features must be an array of strings."
        )


def _validate_fallback_semantics(row: dict, *, customer_id: int) -> None:
    rule_is_fallback = row["rule_id"] == _FALLBACK_RULE_ID
    outcome_is_fallback = row["evidence"]["outcome"] == _FALLBACK_OUTCOME
    if rule_is_fallback != outcome_is_fallback:
        raise ValueError(
            f"customer_id {customer_id}: fallback rule_id and evidence.outcome disagree."
        )


def _validate_rows(rows: list, report: dict, *, run_id: str) -> tuple[str, str, str]:
    """Validate the published rows and return their single (as_of_date, data_version, rule_version)."""
    output_count = report.get("output_count")
    if not isinstance(output_count, int) or isinstance(output_count, bool) or output_count != len(rows):
        raise ValueError(
            f"Recommendation report output_count {output_count!r} does not match "
            f"the {len(rows)} rows in the dataset."
        )

    seen: set[int] = set()
    as_of_dates: set[str] = set()
    data_versions: set[str] = set()
    rule_versions: set[str] = set()

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Recommendation Dataset contains a record that is not a JSON object.")
        customer_id = row.get("customer_id")
        if not _is_positive_int(customer_id):
            raise ValueError("Recommendation Dataset contains a record whose customer_id is not a positive integer.")
        if customer_id in seen:
            raise ValueError(f"Recommendation Dataset contains duplicate customer_id {customer_id}.")
        seen.add(customer_id)

        if row.get("run_id") != run_id:
            raise ValueError(
                f"customer_id {customer_id}: row run_id does not match RECOMMENDATION_DATASET_RUN_ID."
            )
        if row.get("rank") != 1:
            raise ValueError(f"customer_id {customer_id}: rank must be 1 in the v1 contract.")

        for field_name in ("recommendation_code", "recommendation_title", "rule_id",
                           "rule_version", "explanation", "as_of_date", "data_version"):
            if not _is_nonempty_str(row.get(field_name)):
                raise ValueError(f"customer_id {customer_id}: {field_name} must be a non-empty string.")

        if not _is_nonempty_str(row.get("segment")):
            raise ValueError(f"customer_id {customer_id}: segment must be a non-empty string.")

        _validate_evidence(row.get("evidence"), row["segment"], customer_id=customer_id)
        _validate_fallback_semantics(row, customer_id=customer_id)

        as_of_dates.add(row["as_of_date"])
        data_versions.add(row["data_version"])
        rule_versions.add(row["rule_version"])

    if len(as_of_dates) > 1:
        raise ValueError("Recommendation Dataset rows do not share a single as_of_date.")
    if len(data_versions) > 1:
        raise ValueError("Recommendation Dataset rows do not share a single data_version.")
    if len(rule_versions) > 1:
        raise ValueError("Recommendation Dataset rows do not share a single rule_version.")

    for field_name in ("as_of_date", "data_version", "rule_version"):
        if not _is_nonempty_str(report.get(field_name)):
            raise ValueError(f"Recommendation report {field_name} is missing or empty.")

    if not rows:
        # An empty published dataset has no row metadata to serve from, so the
        # report's own values are used and lineage stays checkable.
        return report["as_of_date"], report["data_version"], report["rule_version"]

    as_of_date, data_version, rule_version = as_of_dates.pop(), data_versions.pop(), rule_versions.pop()
    # The report is what downstream audits read; if it disagrees with the rows it
    # describes, neither can be trusted to identify the batch or the ruleset.
    for label, from_rows, from_report in (
        ("as_of_date", as_of_date, report["as_of_date"]),
        ("data_version", data_version, report["data_version"]),
        ("rule_version", rule_version, report["rule_version"]),
    ):
        if from_rows != from_report:
            raise ValueError(
                f"Recommendation report {label} {from_report!r} does not match the dataset rows' "
                f"{from_rows!r}."
            )
    return as_of_date, data_version, rule_version


class V1SnapshotRepository:
    """Loads and cross-checks the three snapshots the v1 routes serve."""

    def __init__(
        self,
        output_dir: Path,
        report_dir: Path,
        source_run_id: str | None,
        score_dataset_run_id: str | None,
        recommendation_dataset_run_id: str | None,
    ):
        self._output_dir = Path(output_dir)
        self._report_dir = Path(report_dir)
        self._source_run_id = (source_run_id or "").strip() or None
        self._score_run_id = (score_dataset_run_id or "").strip() or None
        self._recommendation_run_id = (recommendation_dataset_run_id or "").strip() or None
        self._inner = SnapshotRepository(
            output_dir=output_dir,
            report_dir=report_dir,
            source_run_id=source_run_id,
            score_dataset_run_id=score_dataset_run_id,
        )
        self._cache: tuple[tuple, RecommendationSnapshot] | None = None

    # --- source: split Sprint 2's single exception into not-ready vs corrupt ---

    def _source_paths(self) -> tuple[Path, Path]:
        source_dir = self._output_dir / (self._source_run_id or "")
        return source_dir / "customer_dataset.json", source_dir / "customer_feature_dataset.json"

    def get_source_snapshot(self) -> SourceSnapshot:
        if self._source_run_id is None:
            raise DataNotReady("SOURCE_RUN_ID is not configured.")
        profile_path, feature_path = self._source_paths()
        if not profile_path.is_file() or not feature_path.is_file():
            raise DataNotReady(f"Source run '{self._source_run_id}' has not been published yet.")
        try:
            return self._inner.get_source_snapshot()
        except SourceUnavailable as exc:
            # Config and files were just verified present, so anything left is
            # unreadable or structurally invalid content.
            raise ArtifactCorrupt(str(exc)) from exc

    def get_score_snapshot(self) -> ScoreSnapshot:
        try:
            return self._inner.get_score_snapshot()
        except ScoreNotReady as exc:
            raise DataNotReady(str(exc)) from exc
        except ScoreCorrupt as exc:
            raise ArtifactCorrupt(str(exc)) from exc

    # --- recommendation snapshot (Sprint 3) ---

    def _recommendation_paths(self) -> tuple[Path, Path]:
        run_id = self._recommendation_run_id or ""
        dataset = self._output_dir / "sprint3" / run_id / "customer_recommendation_dataset.json"
        report = self._report_dir / "sprint3" / run_id / "recommendation_dataset_result.json"
        return dataset, report

    def get_recommendation_snapshot(self) -> RecommendationSnapshot:
        if self._recommendation_run_id is None:
            raise DataNotReady("RECOMMENDATION_DATASET_RUN_ID is not configured.")
        dataset_path, report_path = self._recommendation_paths()
        if not dataset_path.is_file():
            raise DataNotReady(
                f"Recommendation Dataset run '{self._recommendation_run_id}' has not been published yet."
            )
        # A published dataset without its report has broken lineage rather than
        # being not-yet-ready, so it is corruption.
        if not report_path.is_file():
            raise ArtifactCorrupt(
                f"Recommendation Dataset run '{self._recommendation_run_id}' is missing its result report."
            )
        try:
            digests_before = _recommendation_digests(dataset_path, report_path)
        except OSError as exc:
            raise ArtifactCorrupt(
                f"Recommendation Dataset run '{self._recommendation_run_id}' is unreadable: {exc}"
            ) from exc
        key = (_mtime(dataset_path), _mtime(report_path))
        if self._cache is not None and self._cache[0] == key:
            return self._cache[1]
        snapshot = self._load_recommendation(dataset_path, report_path)
        try:
            digests_after = _recommendation_digests(dataset_path, report_path)
        except OSError as exc:
            raise ArtifactCorrupt(
                f"Recommendation Dataset run '{self._recommendation_run_id}' changed while it was being read: {exc}"
            ) from exc
        changed = [
            name
            for name, digest in digests_after.items()
            if digests_before.get(name) != digest
        ]
        if changed:
            raise ArtifactCorrupt(
                f"Recommendation Dataset run '{self._recommendation_run_id}' changed while it was being read "
                f"({', '.join(sorted(changed))}); refusing to render a torn snapshot."
            )
        self._cache = (key, snapshot)
        return snapshot

    def _load_recommendation(self, dataset_path: Path, report_path: Path) -> RecommendationSnapshot:
        run_id = self._recommendation_run_id
        try:
            report = _read_report(report_path)
            _validate_report(report, dataset_path, run_id=run_id)
            rows = _read_json_list(dataset_path, "Recommendation Dataset")
            as_of_date, data_version, rule_version = _validate_rows(rows, report, run_id=run_id)
            indexed = {row["customer_id"]: row for row in rows}
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ArtifactCorrupt(
                f"Recommendation Dataset run '{run_id}' is unreadable: {exc}"
            ) from exc
        return RecommendationSnapshot(
            run_id=run_id,
            source_run_id=report["source_run_id"],
            score_dataset_run_id=report["score_dataset_run_id"],
            as_of_date=as_of_date,
            data_version=data_version,
            rule_version=rule_version,
            rows=indexed,
            report=RecommendationReportSummary.from_report(report),
        )

    # --- the three-way consistency gate every v1 route goes through ---

    def get_snapshots(self) -> V1Snapshots:
        """Return the three snapshots only when they describe the same batch.

        A response joined from two different snapshots would be internally
        plausible and externally wrong, so a mismatch is corruption, not a
        not-ready state.
        """
        source = self.get_source_snapshot()
        score = self.get_score_snapshot()
        recommendation = self.get_recommendation_snapshot()

        if recommendation.source_run_id != source.source_run_id:
            raise ArtifactCorrupt(
                f"Recommendation run '{recommendation.run_id}' descends from source_run_id "
                f"'{recommendation.source_run_id}', not the configured '{source.source_run_id}'."
            )
        if recommendation.score_dataset_run_id != score.final_run_id:
            raise ArtifactCorrupt(
                f"Recommendation run '{recommendation.run_id}' descends from score_dataset_run_id "
                f"'{recommendation.score_dataset_run_id}', not the configured '{score.final_run_id}'."
            )
        for label, value in (("as_of_date", "as_of_date"), ("data_version", "data_version")):
            values = {
                getattr(source, value),
                getattr(score, value),
                getattr(recommendation, value),
            }
            if len(values) != 1:
                raise ArtifactCorrupt(
                    f"Source, Score and Recommendation snapshots disagree on {label}: {sorted(map(str, values))}."
                )

        # Every recommendation is evaluated from a Score Dataset row, so each
        # published row must have one, carrying the same segment. A row without a
        # score row was produced from something this run does not describe, and a
        # row whose segment disagrees was chosen for a customer the score run
        # describes differently. Both are checked rather than recomputed, so v1
        # still never derives a segment of its own -- and both condemn the whole
        # artifact, not just that customer: a dataset containing rows the score
        # run cannot account for is not trustworthy for any customer in it.
        for customer_id, row in recommendation.rows.items():
            score_row = score.score_rows.get(customer_id)
            if score_row is None:
                raise ArtifactCorrupt(
                    f"customer_id {customer_id}: Recommendation Dataset row has no corresponding "
                    f"Customer Score Dataset row in run '{score.final_run_id}'."
                )
            if row["segment"] != score_row["segment"]:
                raise ArtifactCorrupt(
                    f"customer_id {customer_id}: Recommendation Dataset segment {row['segment']!r} "
                    f"does not match the Customer Score Dataset segment {score_row['segment']!r}."
                )
        return V1Snapshots(source=source, score=score, recommendation=recommendation)

    # --- best-effort meta for error envelopes (never raises) ---

    def meta_best_effort(self) -> dict:
        """Snapshot metadata for an error response, as far as it can be resolved."""
        as_of_date = data_version = rule_version = None
        try:
            recommendation = self.get_recommendation_snapshot()
            return {
                "as_of_date": recommendation.as_of_date,
                "data_version": recommendation.data_version,
                "rule_version": recommendation.rule_version,
            }
        except (DataNotReady, ArtifactCorrupt):
            pass
        try:
            score = self.get_score_snapshot()
            as_of_date, data_version = score.as_of_date, score.data_version
        except (DataNotReady, ArtifactCorrupt):
            try:
                source = self.get_source_snapshot()
                as_of_date, data_version = source.as_of_date, source.data_version
            except (DataNotReady, ArtifactCorrupt):
                pass
        return {"as_of_date": as_of_date, "data_version": data_version, "rule_version": rule_version}


def _mtime(path: Path) -> int:
    return path.stat().st_mtime_ns
