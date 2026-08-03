import json
from pathlib import Path

from customer_intelligence.datasets.export import write_json_records
from customer_intelligence.quality.audit import summarize_audit_events
from customer_intelligence.quality.prevalidation import run_prevalidation
from customer_intelligence.storage.snapshots import create_run_id


def run_sprint2_prevalidation(source_run_id: str, output_dir: Path, report_dir: Path) -> dict:
    """S2-DATA-01: pre-validation gate before S2-DATA-02 (scoring) and
    S2-C360-03 (segmentation). Reads the Sprint 1 Customer Feature Dataset
    for `source_run_id` from disk as an external artifact -- see
    quality/prevalidation.py for why it isn't trusted just because this
    same codebase produced it in Sprint 1.
    """
    feature_dataset_path = output_dir / source_run_id / "customer_feature_dataset.json"
    feature_rows = json.loads(feature_dataset_path.read_text(encoding="utf-8"))

    run_id = create_run_id()
    result = run_prevalidation(feature_rows, run_id=run_id)

    output_path = report_dir / "sprint2" / run_id / "prevalidation_result.json"
    write_json_records(output_path, [{
        "run_id": run_id,
        "source_run_id": source_run_id,
        "status": "COMPLETE",
        "input_row_count": len(feature_rows),
        "eligible_customer_ids": result.eligible_customer_ids,
        "eligible_count": len(result.eligible_customer_ids),
        "excluded": result.excluded,
        "excluded_count": len(result.excluded),
        "issue_summary": summarize_audit_events(result.audit_events),
    }])

    return {
        "run_id": run_id,
        "source_run_id": source_run_id,
        "input_row_count": len(feature_rows),
        "eligible_count": len(result.eligible_customer_ids),
        "excluded_count": len(result.excluded),
    }
