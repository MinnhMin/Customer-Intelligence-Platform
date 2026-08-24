import json
from pathlib import Path

from customer_intelligence.customer360.scoring import FORMULA_VERSION, run_scoring
from customer_intelligence.customer360.segmentation import RULE_VERSION as SEGMENTATION_RULE_VERSION, run_segmentation
from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.datasets.score_dataset import build_customer_score_dataset
from customer_intelligence.quality.audit import summarize_audit_events
from customer_intelligence.quality.prevalidation import run_prevalidation
from customer_intelligence.quality.validation_report import build_sprint2_validation_report
from customer_intelligence.storage.snapshots import checksum_file, create_run_id


def run_sprint2_prevalidation(source_run_id: str, output_dir: Path, report_dir: Path) -> dict:
    """S2-DATA-01: pre-validation gate before S2-DATA-02 (scoring) and
    S2-C360-03 (segmentation). Reads the Sprint 1 Customer Feature Dataset
    and Data Quality Report for `source_run_id` from disk as external
    artifacts -- see quality/prevalidation.py for why it isn't trusted just
    because this same codebase produced it in Sprint 1.
    """
    feature_dataset_path = output_dir / source_run_id / "customer_feature_dataset.json"
    feature_rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))

    dq_report_path = report_dir / source_run_id / "data_quality_report.json"
    source_issue_summary = json.loads(dq_report_path.read_text(encoding="utf-8"))[0]["issue_summary"]

    run_id = create_run_id()
    result = run_prevalidation(feature_rows, run_id=run_id, source_issue_summary=source_issue_summary)

    output_path = report_dir / "sprint2" / run_id / "prevalidation_result.json"
    write_json_records(output_path, [{
        "run_id": run_id,
        "source_run_id": source_run_id,
        "status": "REJECTED" if result.batch_rejected else "COMPLETE",
        "batch_rejection_reason": result.batch_rejection_reason,
        "feature_dataset_checksum": checksum_file(feature_dataset_path),
        "input_row_count": len(feature_rows),
        "eligible_customer_ids": result.eligible_customer_ids,
        "eligible_count": len(result.eligible_customer_ids),
        "excluded": result.excluded,
        "excluded_count": len(result.excluded),
        "issue_summary": summarize_audit_events(result.audit_events),
        "carried_forward_issues": result.carried_forward_issues,
    }])

    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "status": "REJECTED" if result.batch_rejected else "COMPLETE",
        "input_row_count": len(feature_rows),
        "eligible_count": len(result.eligible_customer_ids),
        "excluded_count": len(result.excluded),
    }


def run_sprint2_scoring(source_run_id: str, prevalidation_run_id: str, output_dir: Path, report_dir: Path) -> dict:
    """S2-DATA-02: RFM-only scoring pipeline per
    docs/sprint2/minh/score_formula.md `sprint2-score-rfm-v1`. Only scores
    customers that `S2-DATA-01` (prevalidation_run_id) marked eligible;
    excluded rows are carried through unchanged as `skipped`, never scored.
    """
    prevalidation_path = report_dir / "sprint2" / prevalidation_run_id / "prevalidation_result.json"
    prevalidation = json.loads(prevalidation_path.read_text(encoding="utf-8"))[0]
    if prevalidation.get("status") != "COMPLETE":
        raise ValueError(f"Cannot score pre-validation run {prevalidation_run_id}: status is not COMPLETE.")
    if prevalidation.get("source_run_id") != source_run_id:
        raise ValueError(
            f"Pre-validation run {prevalidation_run_id} belongs to source_run_id "
            f"{prevalidation.get('source_run_id')}, not {source_run_id}."
        )

    feature_dataset_path = output_dir / source_run_id / "customer_feature_dataset.json"
    expected_checksum = prevalidation.get("feature_dataset_checksum")
    if not expected_checksum:
        raise ValueError(
            f"Pre-validation run {prevalidation_run_id} has no feature_dataset_checksum."
        )
    if checksum_file(feature_dataset_path) != expected_checksum:
        raise ValueError(
            f"Feature Dataset for source_run_id {source_run_id} does not match "
            "the checksum recorded during pre-validation."
        )
    feature_rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))

    run_id = create_run_id()
    result = run_scoring(
        feature_rows,
        prevalidation["eligible_customer_ids"],
        prevalidation["excluded"],
        run_id=run_id,
        source_run_id=source_run_id,
    )

    output_path = report_dir / "sprint2" / run_id / "scoring_result.json"
    write_json_records(output_path, [{
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "status": "COMPLETE",
        "formula_version": FORMULA_VERSION,
        "scored_count": len(result.scores),
        "skipped_count": len(result.skipped),
        "scores": result.scores,
        "skipped": result.skipped,
    }])

    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "scored_count": len(result.scores),
        "skipped_count": len(result.skipped),
    }


def run_sprint2_segmentation(
    source_run_id: str,
    prevalidation_run_id: str,
    output_dir: Path,
    report_dir: Path,
) -> dict:
    """S2-C360-03: segment eligible Feature Dataset rows using Customer Profiles."""
    prevalidation_path = report_dir / "sprint2" / prevalidation_run_id / "prevalidation_result.json"
    prevalidation = json.loads(prevalidation_path.read_text(encoding="utf-8"))[0]
    if prevalidation.get("status") != "COMPLETE":
        raise ValueError(
            f"Cannot segment pre-validation run {prevalidation_run_id}: status is not COMPLETE."
        )
    if prevalidation.get("source_run_id") != source_run_id:
        raise ValueError(
            f"Pre-validation run {prevalidation_run_id} belongs to source_run_id "
            f"{prevalidation.get('source_run_id')}, not {source_run_id}."
        )

    source_dir = output_dir / source_run_id
    feature_rows = json.loads((source_dir / "customer_feature_dataset.json").read_text(encoding="utf-8"))
    profile_rows = json.loads((source_dir / "customer_dataset.json").read_text(encoding="utf-8"))

    run_id = create_run_id()
    result = run_segmentation(
        feature_rows,
        profile_rows,
        prevalidation["eligible_customer_ids"],
        prevalidation["excluded"],
        run_id=run_id,
        source_run_id=source_run_id,
    )

    output_path = report_dir / "sprint2" / run_id / "segmentation_result.json"
    write_json_records(output_path, [{
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "status": "COMPLETE",
        "rule_version": SEGMENTATION_RULE_VERSION,
        "input_row_count": len(feature_rows),
        "eligible_count": len(prevalidation["eligible_customer_ids"]),
        "segmented_count": len(result.segments),
        "skipped_count": len(result.skipped),
        "segments": result.segments,
        "skipped": result.skipped,
    }])

    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "segmented_count": len(result.segments),
        "skipped_count": len(result.skipped),
    }


def run_sprint2_score_dataset(
    source_run_id: str,
    prevalidation_run_id: str,
    scoring_run_id: str,
    segmentation_run_id: str,
    output_dir: Path,
    report_dir: Path,
) -> dict:
    """S2-DATA-03: publish one validated dataset from score and segment outputs."""
    sprint2_report_dir = report_dir / "sprint2"
    prevalidation = json.loads(
        (sprint2_report_dir / prevalidation_run_id / "prevalidation_result.json").read_text(encoding="utf-8")
    )[0]
    scoring = json.loads(
        (sprint2_report_dir / scoring_run_id / "scoring_result.json").read_text(encoding="utf-8")
    )[0]
    segmentation = json.loads(
        (sprint2_report_dir / segmentation_run_id / "segmentation_result.json").read_text(encoding="utf-8")
    )[0]

    run_id = create_run_id()
    result = build_customer_score_dataset(
        prevalidation,
        scoring,
        segmentation,
        run_id=run_id,
        source_run_id=source_run_id,
        prevalidation_run_id=prevalidation_run_id,
        scoring_run_id=scoring_run_id,
        segmentation_run_id=segmentation_run_id,
    )

    dataset_path = output_dir / "sprint2" / run_id / "customer_score_dataset.json"
    write_json_records(dataset_path, result.rows)
    report_path = sprint2_report_dir / run_id / "score_dataset_result.json"
    input_row_count = prevalidation.get("input_row_count", 0)
    eligible_ids = set(prevalidation.get("eligible_customer_ids", []))
    quarantined_ids = {row.get("customer_id") for row in result.quarantined}
    eligible_quarantined_count = len(eligible_ids & quarantined_ids)
    write_json_records(report_path, [{
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "scoring_run_id": scoring_run_id,
        "segmentation_run_id": segmentation_run_id,
        "status": "COMPLETE",
        "input_row_count": input_row_count,
        "eligible_count": len(eligible_ids),
        "excluded_count": len(prevalidation.get("excluded", [])),
        "valid_count": len(result.rows),
        "quarantined_count": len(result.quarantined),
        "reconciliation": {
            "input_partition_balanced": input_row_count == len(eligible_ids) + len(prevalidation.get("excluded", [])),
            "eligible_partition_balanced": len(eligible_ids) == len(result.rows) + eligible_quarantined_count,
        },
        "dataset_path": f"sprint2/{run_id}/customer_score_dataset.json",
        "dataset_checksum": checksum_file(dataset_path),
        "reproducibility_checksum": result.reproducibility_checksum,
        "quarantined": result.quarantined,
    }])

    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "scoring_run_id": scoring_run_id,
        "segmentation_run_id": segmentation_run_id,
        "valid_count": len(result.rows),
        "quarantined_count": len(result.quarantined),
        "reproducibility_checksum": result.reproducibility_checksum,
    }


def run_sprint2_validation_report(
    source_run_id: str,
    prevalidation_run_id: str,
    score_dataset_run_id: str,
    output_dir: Path,
    report_dir: Path,
) -> dict:
    """S2-DATA-04: publish the Sprint 2 Validation Report from already-published
    S2-DATA-01/S2-DATA-03 artifacts, folding in the S2-ANL-04 reconciliation
    report when one has been generated for this score dataset run.
    """
    sprint2_report_dir = report_dir / "sprint2"
    prevalidation = json.loads(
        (sprint2_report_dir / prevalidation_run_id / "prevalidation_result.json").read_text(encoding="utf-8")
    )[0]
    score_dataset_result = json.loads(
        (sprint2_report_dir / score_dataset_run_id / "score_dataset_result.json").read_text(encoding="utf-8")
    )[0]
    dataset_rows = json.loads(
        (output_dir / "sprint2" / score_dataset_run_id / "customer_score_dataset.json").read_text(encoding="utf-8")
    )

    reconciliation_path = sprint2_report_dir / score_dataset_run_id / "reconciliation_report.json"
    reconciliation = (
        json.loads(reconciliation_path.read_text(encoding="utf-8"))[0] if reconciliation_path.exists() else None
    )

    run_id = create_run_id()
    report = build_sprint2_validation_report(
        prevalidation,
        score_dataset_result,
        dataset_rows,
        reconciliation,
        run_id=run_id,
        actual_dataset_checksum=checksum_file(
            output_dir / "sprint2" / score_dataset_run_id / "customer_score_dataset.json"
        ),
    )
    if report["source_run_id"] != source_run_id:
        raise ValueError(
            f"Pre-validation run {prevalidation_run_id} belongs to source_run_id "
            f"{report['source_run_id']}, not {source_run_id}."
        )

    write_json_records(sprint2_report_dir / run_id / "sprint2_validation_report.json", [report])
    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "prevalidation_run_id": prevalidation_run_id,
        "score_dataset_run_id": score_dataset_run_id,
        "valid_count": report["counts"]["valid_count"],
        "rejected_count": report["counts"]["rejected_count"],
        "quarantined_count": report["counts"]["quarantined_count"],
        "reconciliation_status": report["reconciliation"]["status"],
        "validation_status": report["validation_status"],
    }
