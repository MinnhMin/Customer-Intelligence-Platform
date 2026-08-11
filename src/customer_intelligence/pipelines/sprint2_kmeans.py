"""S2-ANL-05 (Bonus) pipeline: run the K-Means experiment over published Sprint 2 artifacts.

This is the IO + lineage boundary around the pure experiment logic in
``experiments/kmeans.py``. It reads already-published artifacts (S2-DATA-01 pre-validation,
Customer Feature Dataset, S2-DATA-03 Customer Score Dataset), validates lineage, runs the
experiment and writes experiment-scoped output. It NEVER writes to or changes the official
Customer Score Dataset, API, Dashboard or Score Formula -- outputs go under a dedicated
``sprint2/kmeans/<run_id>`` path and are runtime artifacts (not committed).
"""

import json
from datetime import date
from pathlib import Path

from customer_intelligence.api.repository import (
    _validate_score_checksum,
    _validate_score_lineage,
    _validate_score_rows,
)
from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.experiments.kmeans import (
    DEFAULT_K_MAX,
    DEFAULT_K_MIN,
    EXPERIMENT_VERSION,
    build_experiment,
)
from customer_intelligence.storage.snapshots import checksum_file, create_run_id


def _read_one(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))[0]


def _single_snapshot_metadata(rows: list[dict], *, dataset_name: str) -> tuple[str, str]:
    """Return the one (as_of_date, data_version) shared by every row, or raise.

    The rows must form one coherent snapshot: exactly one non-empty, valid as_of_date and one
    non-empty data_version across all of them. Mixed/missing/empty/invalid metadata fails fast
    with a message naming the dataset and the offending field.
    """
    if not rows:
        raise ValueError(f"{dataset_name} has no rows to read snapshot metadata from.")

    as_of_dates = {row.get("as_of_date") for row in rows}
    if len(as_of_dates) != 1:
        raise ValueError(f"{dataset_name} has mixed as_of_date values: {sorted(map(str, as_of_dates))}.")
    as_of_date = next(iter(as_of_dates))
    if not isinstance(as_of_date, str) or not as_of_date.strip():
        raise ValueError(f"{dataset_name} as_of_date must be a non-empty string, got {as_of_date!r}.")
    try:
        date.fromisoformat(as_of_date)
    except ValueError as exc:
        raise ValueError(f"{dataset_name} as_of_date is not a valid ISO date: {as_of_date!r}.") from exc

    data_versions = {row.get("data_version") for row in rows}
    if len(data_versions) != 1:
        raise ValueError(f"{dataset_name} has mixed data_version values: {sorted(map(str, data_versions))}.")
    data_version = next(iter(data_versions))
    if not isinstance(data_version, str) or not data_version.strip():
        raise ValueError(f"{dataset_name} data_version must be a non-empty string, got {data_version!r}.")

    return as_of_date, data_version


def run_sprint2_kmeans_experiment(
    source_run_id: str,
    prevalidation_run_id: str,
    score_dataset_run_id: str,
    output_dir: Path,
    report_dir: Path,
    *,
    k_min: int = DEFAULT_K_MIN,
    k_max: int = DEFAULT_K_MAX,
) -> dict:
    """Cluster the eligible feature rows and compare clusters with the published segments.

    Lineage is checked before anything runs:
      * the S2-DATA-01 pre-validation result is COMPLETE and belongs to ``source_run_id``;
      * the S2-DATA-03 score dataset report is COMPLETE and belongs to ``source_run_id``;
      * clusters are compared only against segments from THIS score dataset snapshot.
    """
    sprint2_report_dir = report_dir / "sprint2"

    prevalidation = _read_one(sprint2_report_dir / prevalidation_run_id / "prevalidation_result.json")
    if prevalidation.get("status") != "COMPLETE":
        raise ValueError(f"Pre-validation run {prevalidation_run_id} is not COMPLETE.")
    if prevalidation.get("source_run_id") != source_run_id:
        raise ValueError(
            f"Pre-validation run {prevalidation_run_id} belongs to source_run_id "
            f"{prevalidation.get('source_run_id')}, not {source_run_id}."
        )

    score_dataset_result = _read_one(
        sprint2_report_dir / score_dataset_run_id / "score_dataset_result.json"
    )
    _validate_score_lineage(
        score_dataset_result,
        run_id=score_dataset_run_id,
        source_run_id=source_run_id,
    )
    # The eligibility we cluster on comes from `prevalidation_run_id`; the segments we compare
    # against must come from a score dataset built on that SAME pre-validation run. Sharing a
    # source_run_id is not enough -- two pre-validation runs of one source can differ. Reject a
    # score dataset whose prevalidation_run_id does not match the one we were handed.
    score_prevalidation_run_id = score_dataset_result.get("prevalidation_run_id")
    if score_prevalidation_run_id != prevalidation_run_id:
        raise ValueError(
            f"Score dataset run {score_dataset_run_id} was built from prevalidation_run_id "
            f"{score_prevalidation_run_id!r}, but the experiment was given prevalidation_run_id "
            f"{prevalidation_run_id!r}; eligibility and segments must share one pre-validation run."
        )

    feature_dataset_path = output_dir / source_run_id / "customer_feature_dataset.json"
    expected_checksum = prevalidation.get("feature_dataset_checksum")
    if not isinstance(expected_checksum, str) or not expected_checksum:
        raise ValueError(f"Pre-validation run {prevalidation_run_id} has no feature_dataset_checksum.")
    if checksum_file(feature_dataset_path) != expected_checksum:
        raise ValueError(
            f"Feature Dataset checksum does not match pre-validation run {prevalidation_run_id}; "
            "the file was modified or is from a different run."
        )
    feature_rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))
    score_dataset_path = output_dir / "sprint2" / score_dataset_run_id / "customer_score_dataset.json"
    _validate_score_checksum(score_dataset_path, score_dataset_result, run_id=score_dataset_run_id)
    score_rows = json.loads(score_dataset_path.read_text(encoding="utf-8"))
    _validate_score_rows(score_rows, run_id=score_dataset_run_id)

    segment_by_customer = {row["customer_id"]: row["segment"] for row in score_rows}

    # The rows we actually cluster (eligible Feature Dataset rows) and the segments we compare
    # against (Customer Score Dataset rows) must each be one coherent snapshot, AND the two must
    # describe the same snapshot -- otherwise the experiment would blend different feature
    # definitions/as-of dates. Validate each side, then require they match.
    eligible_ids = set(prevalidation.get("eligible_customer_ids", []))
    eligible_feature_rows = [row for row in feature_rows if row.get("customer_id") in eligible_ids]
    feature_as_of_date, feature_data_version = _single_snapshot_metadata(
        eligible_feature_rows, dataset_name="Feature Dataset eligible rows"
    )
    score_as_of_date, score_data_version = _single_snapshot_metadata(
        score_rows, dataset_name="Customer Score Dataset"
    )
    if feature_as_of_date != score_as_of_date:
        raise ValueError(
            "Feature Dataset and Customer Score Dataset as_of_date do not match: "
            f"{feature_as_of_date!r} vs {score_as_of_date!r}."
        )
    if feature_data_version != score_data_version:
        raise ValueError(
            "Feature Dataset and Customer Score Dataset data_version do not match: "
            f"{feature_data_version!r} vs {score_data_version!r}."
        )
    as_of_date = feature_as_of_date
    data_version = feature_data_version

    experiment = build_experiment(
        feature_rows,
        prevalidation.get("eligible_customer_ids", []),
        segment_by_customer,
        source_run_id=source_run_id,
        score_dataset_run_id=score_dataset_run_id,
        as_of_date=as_of_date,
        data_version=data_version,
        k_min=k_min,
        k_max=k_max,
    )

    run_id = create_run_id()
    assignments_path = output_dir / "sprint2" / "kmeans" / run_id / "cluster_assignments.json"
    report_path = sprint2_report_dir / "kmeans" / run_id / "kmeans_experiment_report.json"
    write_json_records(assignments_path, experiment.assignments)
    write_json_records(report_path, [{"run_id": run_id, **experiment.report}])

    return {
        "run_id": run_id,
        "experiment_version": EXPERIMENT_VERSION,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "score_dataset_run_id": score_dataset_run_id,
        "n_customers": experiment.report["n_customers"],
        "recommended_k": experiment.report["recommended_k"],
        "reproducibility_checksum": experiment.report["reproducibility_checksum"],
        "assignments_path": f"sprint2/kmeans/{run_id}/cluster_assignments.json",
        "report_path": f"sprint2/kmeans/{run_id}/kmeans_experiment_report.json",
    }
