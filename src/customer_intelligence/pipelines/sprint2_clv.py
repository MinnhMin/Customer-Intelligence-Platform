"""S2-ANL-06 (Bonus) pipeline: run the simple CLV experiment over published Sprint 2 artifacts.

IO + lineage boundary around the pure logic in ``experiments/clv.py``. Reads the S2-DATA-01
pre-validation result and the Sprint 1 Customer Feature Dataset, validates lineage, computes
the CLV simple estimate and writes experiment-scoped output. It NEVER reads or writes the
Customer Score Dataset, and never touches the API, Dashboard or Score Formula -- output goes
under a dedicated ``sprint2/clv/<run_id>`` path (runtime artifact, not committed).

Core calculation depends only on SOURCE_RUN_ID (Feature Dataset) and PREVALIDATION_RUN_ID
(eligibility) -- deliberately NOT on the Customer Score Dataset.
"""

import json
from pathlib import Path

from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.experiments.clv import FORMULA_VERSION, build_clv_experiment
from customer_intelligence.storage.snapshots import checksum_file, create_run_id


def _read_one(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))[0]


def run_sprint2_clv_experiment(
    source_run_id: str,
    prevalidation_run_id: str,
    output_dir: Path,
    report_dir: Path,
) -> dict:
    """Estimate simple CLV for every eligible customer of ``prevalidation_run_id``.

    Lineage is checked before anything runs: the S2-DATA-01 pre-validation result must be
    COMPLETE and belong to ``source_run_id``. The Customer Score Dataset is intentionally not
    consulted -- CLV depends only on the Feature Dataset and the eligibility list.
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

    eligible_ids = set(prevalidation.get("eligible_customer_ids", []))
    eligible_rows = [row for row in feature_rows if row.get("customer_id") in eligible_ids]
    as_of_dates = {row.get("as_of_date") for row in eligible_rows}
    if len(as_of_dates) > 1:
        raise ValueError("Feature Dataset eligible rows have inconsistent as_of_date values.")
    as_of_date = next(iter(as_of_dates), None) if eligible_rows else None
    # The eligible rows must be one coherent snapshot: exactly one non-empty data_version.
    # A mix (or a null/empty version) would silently blend different feature definitions into
    # one experiment, so fail fast instead of writing data_version = null.
    data_versions = {row.get("data_version") for row in eligible_rows}
    if len(data_versions) != 1 or not next(iter(data_versions)):
        raise ValueError("Feature Dataset eligible rows must share one non-empty data_version.")
    data_version = next(iter(data_versions))

    experiment = build_clv_experiment(
        feature_rows,
        prevalidation.get("eligible_customer_ids", []),
        source_run_id=source_run_id,
        prevalidation_run_id=prevalidation_run_id,
        as_of_date=as_of_date,
        data_version=data_version,
    )

    run_id = create_run_id()
    output_path = output_dir / "sprint2" / "clv" / run_id / "customer_clv_simple.json"
    report_path = sprint2_report_dir / "clv" / run_id / "clv_experiment_report.json"
    write_json_records(output_path, experiment.rows)
    write_json_records(report_path, [{"run_id": run_id, **experiment.report}])

    return {
        "run_id": run_id,
        "formula_version": FORMULA_VERSION,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "eligible_customer_count": experiment.report["eligible_customer_count"],
        "projected_customer_count": experiment.report["projected_customer_count"],
        "reproducibility_checksum": experiment.report["reproducibility_checksum"],
        "output_path": f"sprint2/clv/{run_id}/customer_clv_simple.json",
        "report_path": f"sprint2/clv/{run_id}/clv_experiment_report.json",
    }
