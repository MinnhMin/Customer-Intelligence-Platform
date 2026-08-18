import json
import os
from pathlib import Path

from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.datasets.recommendation_dataset import (
    build_recommendation_dataset,
)
from customer_intelligence.quality.recommendation_validation_report import (
    build_recommendation_validation_report,
)
from customer_intelligence.recommendations import (
    RuleProcessor,
    load_rules,
    ruleset_fingerprint,
)
from customer_intelligence.storage.snapshots import checksum_file, create_run_id


CANONICAL_V1_RULES_ENV_VAR = "CANONICAL_V1_RULES_PATH"

_PACKAGE_CANONICAL_V1_RULES_PATH = (
    Path(__file__).parents[1]
    / "recommendations"
    / "recommendation_rules_v1.yaml"
)

CANONICAL_V1_VERSION = "1.0"

INVARIANT_APPLIED = "APPLIED"
INVARIANT_NOT_APPLICABLE = "NOT_APPLICABLE"


def canonical_v1_rules_path() -> Path:
    override = os.environ.get(CANONICAL_V1_RULES_ENV_VAR)
    return Path(override) if override else _PACKAGE_CANONICAL_V1_RULES_PATH


def canonical_v1_fingerprint() -> str:
    """Fingerprint of the packaged YAML source-of-truth.

    Derived from the artifact rather than pinned as a literal so it cannot
    drift away from the file it describes. A missing baseline is raised rather
    than treated as "invariant not applicable": silently skipping the check is
    exactly the failure mode the invariant exists to catch.
    """
    path = canonical_v1_rules_path()
    if not path.exists():
        raise ValueError(
            f"Canonical v1 ruleset baseline not found at {path}. Set "
            f"{CANONICAL_V1_RULES_ENV_VAR} to the baseline shipped with this "
            "deployment; the canonical-v1 fallback invariant cannot be "
            "evaluated without it."
        )
    baseline = load_rules(path)
    # A deployment can relocate the baseline but cannot redefine what "canonical
    # v1" means: any other version is a different contract, and comparing
    # against it would silently retarget the invariant.
    if baseline["version"] != CANONICAL_V1_VERSION:
        raise ValueError(
            f"Canonical v1 ruleset baseline at {path} declares version "
            f"'{baseline['version']}', not '{CANONICAL_V1_VERSION}'."
        )
    return ruleset_fingerprint(baseline)


def _read_json_list(path: Path, name: str) -> list[dict]:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError(f"{name} must contain a JSON array.")
    return records


def _read_score_report(report_dir: Path, score_dataset_run_id: str) -> dict:
    path = report_dir / "sprint2" / score_dataset_run_id / "score_dataset_result.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or len(records) != 1:
        raise ValueError("score_dataset_result.json must contain exactly one report object.")
    return records[0]


def _gate_score_report(
    report: dict,
    dataset_path: Path,
    *,
    source_run_id: str,
    score_dataset_run_id: str,
) -> None:
    """Refuse to build on a Score Dataset that Sprint 2 did not publish cleanly."""
    if report.get("status") != "COMPLETE":
        raise ValueError(
            f"Score dataset run {score_dataset_run_id} is not COMPLETE."
        )
    if report.get("run_id") != score_dataset_run_id:
        raise ValueError("Score dataset report run_id does not match the requested run.")
    if report.get("source_run_id") != source_run_id:
        raise ValueError(
            f"Score dataset run {score_dataset_run_id} belongs to source_run_id "
            f"{report.get('source_run_id')}, not {source_run_id}."
        )
    expected_path = f"sprint2/{score_dataset_run_id}/customer_score_dataset.json"
    if report.get("dataset_path") != expected_path:
        raise ValueError("Score dataset report dataset_path does not match the requested run.")
    expected_checksum = report.get("dataset_checksum")
    if not expected_checksum:
        raise ValueError("Score dataset report has no dataset_checksum.")
    if checksum_file(dataset_path) != expected_checksum:
        raise ValueError(
            f"Score dataset artifact for run {score_dataset_run_id} does not match "
            "the checksum recorded in its report."
        )


def _gate_prevalidation(
    report_dir: Path,
    prevalidation_run_id,
    *,
    source_run_id: str,
    score_dataset_run_id: str,
) -> str:
    """Close the lineage chain the score report claims back to S2-DATA-01.

    The Score Dataset report names the pre-validation run it descends from, but
    naming it is not evidence: without this gate a report could carry a null,
    stale or foreign `prevalidation_run_id` and the Recommendation Dataset would
    publish that unverified claim as its own lineage.
    """
    if not isinstance(prevalidation_run_id, str) or not prevalidation_run_id.strip():
        raise ValueError(
            f"Score dataset run {score_dataset_run_id} records no prevalidation_run_id; "
            "its lineage back to S2-DATA-01 cannot be established."
        )

    path = report_dir / "sprint2" / prevalidation_run_id / "prevalidation_result.json"
    if not path.exists():
        raise ValueError(
            f"Pre-validation result for run {prevalidation_run_id} was not found at {path}."
        )
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or len(records) != 1:
        raise ValueError("prevalidation_result.json must contain exactly one report object.")
    prevalidation = records[0]

    if prevalidation.get("status") != "COMPLETE":
        raise ValueError(f"Pre-validation run {prevalidation_run_id} is not COMPLETE.")
    if prevalidation.get("run_id") != prevalidation_run_id:
        raise ValueError("Pre-validation result run_id does not match the requested run.")
    if prevalidation.get("source_run_id") != source_run_id:
        raise ValueError(
            f"Pre-validation run {prevalidation_run_id} belongs to source_run_id "
            f"{prevalidation.get('source_run_id')}, not {source_run_id}."
        )
    return prevalidation_run_id


def run_sprint3_recommendations(
    source_run_id: str,
    score_dataset_run_id: str,
    rules_path: str | Path,
    output_dir: Path,
    report_dir: Path,
) -> dict:
    """S3-DATA-02: publish the Recommendation Dataset for one snapshot and ruleset.

    Reads only already-published artifacts: the Sprint 1 Customer Profile and
    Feature Dataset for `source_run_id`, and the Sprint 2 Customer Score Dataset
    for `score_dataset_run_id`. Scores and segments are consumed as published --
    nothing is recomputed here.
    """
    source_dir = output_dir / source_run_id
    profile_rows = _read_json_list(source_dir / "customer_dataset.json", "Customer Profile")
    feature_rows = _read_json_list(
        source_dir / "customer_feature_dataset.json", "Customer Feature Dataset"
    )

    score_dataset_path = (
        output_dir / "sprint2" / score_dataset_run_id / "customer_score_dataset.json"
    )
    score_report = _read_score_report(report_dir, score_dataset_run_id)
    _gate_score_report(
        score_report,
        score_dataset_path,
        source_run_id=source_run_id,
        score_dataset_run_id=score_dataset_run_id,
    )
    score_rows = _read_json_list(score_dataset_path, "Customer Score Dataset")
    prevalidation_run_id = _gate_prevalidation(
        report_dir,
        score_report.get("prevalidation_run_id"),
        source_run_id=source_run_id,
        score_dataset_run_id=score_dataset_run_id,
    )

    input_valid_count = score_report.get("valid_count")
    if input_valid_count != len(score_rows):
        raise ValueError(
            f"Score dataset artifact has {len(score_rows)} rows but its report records "
            f"valid_count {input_valid_count}."
        )

    # Fingerprint and evaluate the same parsed object, so the lineage record
    # cannot describe a different config than the one that produced the rows.
    ruleset = load_rules(rules_path)
    ruleset_checksum = ruleset_fingerprint(ruleset)
    processor = RuleProcessor()
    processor.activate_ruleset(ruleset)

    run_id = create_run_id()
    result = build_recommendation_dataset(
        profile_rows,
        feature_rows,
        score_rows,
        processor,
        run_id=run_id,
        source_run_id=source_run_id,
        prevalidation_run_id=prevalidation_run_id,
        score_dataset_run_id=score_dataset_run_id,
        rule_version=ruleset["version"],
        ruleset_checksum=ruleset_checksum,
        fallback_personas={
            item["persona"] for item in ruleset["excluded_personas"]
        },
    )

    output_count = len(result.rows)
    quarantined_count = len(result.quarantined)
    if input_valid_count != output_count + quarantined_count:
        raise ValueError(
            f"Reconciliation failed: input_valid_count {input_valid_count} != "
            f"output_count {output_count} + quarantined_count {quarantined_count}."
        )

    # Recorded alongside the decision so an auditor can re-derive why the
    # invariant was applied or skipped without guessing which baseline ran.
    canonical_checksum = canonical_v1_fingerprint()
    invariant_status = INVARIANT_NOT_APPLICABLE
    if ruleset_checksum == canonical_checksum:
        invariant_status = INVARIANT_APPLIED
        fallback_ids = set(result.fallback_customer_ids)
        unmatched_ids = set(result.unmatched_segment_customer_ids)
        if fallback_ids != unmatched_ids:
            raise ValueError(
                "Canonical v1 fallback invariant failed: customers on SYSTEM_FALLBACK "
                f"{sorted(fallback_ids)} do not equal customers in excluded_personas "
                f"{sorted(unmatched_ids)}."
            )

    dataset_path = output_dir / "sprint3" / run_id / "customer_recommendation_dataset.json"
    write_json_records(dataset_path, result.rows)

    relative_dataset_path = f"sprint3/{run_id}/customer_recommendation_dataset.json"
    write_json_records(report_dir / "sprint3" / run_id / "recommendation_dataset_result.json", [{
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "score_dataset_run_id": score_dataset_run_id,
        "status": "COMPLETE",
        "as_of_date": result.as_of_date,
        "data_version": result.data_version,
        "rule_version": ruleset["version"],
        "ruleset_checksum": ruleset_checksum,
        "canonical_v1_checksum": canonical_checksum,
        "input_valid_count": input_valid_count,
        "output_count": output_count,
        "quarantined_count": quarantined_count,
        "reconciliation": {
            "input_partition_balanced": input_valid_count == output_count + quarantined_count,
            "fallback_invariant": invariant_status,
        },
        "churn_or_inactive_missing_recency_count": result.missing_recency_count,
        "dataset_path": relative_dataset_path,
        "dataset_checksum": checksum_file(dataset_path),
        "reproducibility_checksum": result.reproducibility_checksum,
        "quarantined": result.quarantined,
    }])

    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "score_dataset_run_id": score_dataset_run_id,
        "rule_version": ruleset["version"],
        "ruleset_checksum": ruleset_checksum,
        "input_valid_count": input_valid_count,
        "output_count": output_count,
        "quarantined_count": quarantined_count,
        "churn_or_inactive_missing_recency_count": result.missing_recency_count,
        "fallback_invariant": invariant_status,
        "reproducibility_checksum": result.reproducibility_checksum,
    }


def run_sprint3_validation_report(
    source_run_id: str,
    score_dataset_run_id: str,
    recommendation_run_id: str,
    rules_path: str | Path,
    output_dir: Path,
    report_dir: Path,
) -> dict:
    """S3-DATA-03: publish the Recommendation Validation Report for one
    already-generated Recommendation Dataset run (S3-DATA-02).

    Reloads the same ruleset used to generate that run (by content, not just
    by path) so coverage/fallback checks are evaluated against the exact
    contract that produced the dataset, not whatever currently lives at
    `rules_path`.
    """
    sprint3_report_dir = report_dir / "sprint3"
    recommendation_report_path = (
        sprint3_report_dir / recommendation_run_id / "recommendation_dataset_result.json"
    )
    recommendation_records = json.loads(
        recommendation_report_path.read_text(encoding="utf-8")
    )
    if (
        not isinstance(recommendation_records, list)
        or len(recommendation_records) != 1
        or not isinstance(recommendation_records[0], dict)
    ):
        raise ValueError(
            "recommendation_dataset_result.json must contain exactly one report object."
        )
    recommendation_result = recommendation_records[0]
    if recommendation_result.get("status") != "COMPLETE":
        raise ValueError(
            f"Recommendation run {recommendation_run_id} is not COMPLETE."
        )
    if recommendation_result.get("run_id") != recommendation_run_id:
        raise ValueError(
            "Recommendation report run_id does not match the requested run."
        )
    if recommendation_result.get("source_run_id") != source_run_id:
        raise ValueError(
            f"Recommendation run {recommendation_run_id} belongs to source_run_id "
            f"{recommendation_result.get('source_run_id')}, not {source_run_id}."
        )
    if recommendation_result.get("score_dataset_run_id") != score_dataset_run_id:
        raise ValueError(
            f"Recommendation run {recommendation_run_id} belongs to score_dataset_run_id "
            f"{recommendation_result.get('score_dataset_run_id')}, not {score_dataset_run_id}."
        )

    ruleset = load_rules(rules_path)
    ruleset_checksum = ruleset_fingerprint(ruleset)
    if ruleset_checksum != recommendation_result.get("ruleset_checksum"):
        raise ValueError(
            f"Ruleset at {rules_path} (checksum {ruleset_checksum}) does not match the "
            f"ruleset_checksum {recommendation_result.get('ruleset_checksum')} recorded for "
            f"recommendation run {recommendation_run_id}."
        )

    dataset_path = output_dir / "sprint3" / recommendation_run_id / "customer_recommendation_dataset.json"
    expected_dataset_path = f"sprint3/{recommendation_run_id}/customer_recommendation_dataset.json"
    if recommendation_result.get("dataset_path") != expected_dataset_path:
        raise ValueError(
            "Recommendation report dataset_path does not match the requested run."
        )
    expected_checksum = recommendation_result.get("dataset_checksum")
    if not isinstance(expected_checksum, str) or not expected_checksum:
        raise ValueError("Recommendation report has no dataset_checksum.")
    if checksum_file(dataset_path) != expected_checksum:
        raise ValueError(
            f"Recommendation Dataset run {recommendation_run_id} checksum does not match its report."
        )

    dataset_rows = _read_json_list(dataset_path, "Customer Recommendation Dataset")
    output_count = recommendation_result.get("output_count")
    if (
        not isinstance(output_count, int)
        or isinstance(output_count, bool)
        or output_count != len(dataset_rows)
    ):
        raise ValueError(
            f"Recommendation report output_count {output_count!r} does not match "
            f"the {len(dataset_rows)} rows in the dataset."
        )

    feature_rows = _read_json_list(
        output_dir / source_run_id / "customer_feature_dataset.json",
        "Customer Feature Dataset",
    )
    features_by_customer_id = {
        row["customer_id"]: row
        for row in feature_rows
        if isinstance(row, dict) and "customer_id" in row
    }
    evaluation_facts = {
        row["customer_id"]: {
            "days_since_last_booking": features_by_customer_id.get(
                row["customer_id"], {}
            ).get("days_since_last_booking")
        }
        for row in dataset_rows
        if isinstance(row, dict) and "customer_id" in row
    }

    run_id = create_run_id()
    report = build_recommendation_validation_report(
        recommendation_result,
        dataset_rows,
        ruleset,
        run_id=run_id,
        evaluation_facts=evaluation_facts,
    )

    write_json_records(sprint3_report_dir / run_id / "recommendation_validation_report.json", [report])
    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "score_dataset_run_id": score_dataset_run_id,
        "recommendation_run_id": recommendation_run_id,
        "validation_status": report["validation_status"],
        "finding_count": len(report["findings"]),
    }
