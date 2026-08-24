"""Build deterministic, synthetic artifacts for the Render demo services."""

import argparse
import json
import tempfile
from pathlib import Path

from customer_intelligence.reconciliation.fixture import build_reconciliation_fixture
from customer_intelligence.pipelines.sprint3 import run_sprint3_recommendations
from customer_intelligence.storage.snapshots import checksum_file


SOURCE_RUN_ID = "render-demo-source-v1"
SCORE_RUN_ID = "render-demo-score-v1"
RECOMMENDATION_RUN_ID = "render-demo-recommendation-v1"
PREVALIDATION_RUN_ID = "render-demo-prevalidation-v1"
RULES_PATH = Path(__file__).resolve().parents[1] / "docs" / "sprint3" / "vuong020304" / "recommendation_rules_v1.yaml"


def _read_records(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_records(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


def build(destination: Path) -> None:
    if destination.exists():
        raise ValueError(f"Refusing to overwrite existing destination: {destination}")

    with tempfile.TemporaryDirectory(prefix="customer-intelligence-render-") as temp_dir:
        fixture = build_reconciliation_fixture(Path(temp_dir))
        source_dir = fixture.output_dir / fixture.source_run_id

        profiles = [
            {
                "customer_id": row["customer_id"],
                "name": f"Demo Customer {row['customer_id']:03d}",
                "gender": row.get("gender"),
                "nationality": row.get("nationality"),
                "created_at": row.get("created_at"),
                "updated_at": row.get("updated_at"),
            }
            for row in _read_records(source_dir / "customer_dataset.json")
        ]
        features = _read_records(source_dir / "customer_feature_dataset.json")
        score_rows = _read_records(
            fixture.output_dir / "sprint2" / fixture.final_run_id / "customer_score_dataset.json"
        )
        for row in score_rows:
            row["run_id"] = SCORE_RUN_ID
            row["source_run_id"] = SOURCE_RUN_ID

        output_dir = destination / "output"
        report_dir = destination / "reports"
        _write_records(output_dir / SOURCE_RUN_ID / "customer_dataset.json", profiles)
        _write_records(output_dir / SOURCE_RUN_ID / "customer_feature_dataset.json", features)
        score_path = output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json"
        _write_records(score_path, score_rows)

        report = _read_records(
            fixture.report_dir / "sprint2" / fixture.final_run_id / "score_dataset_result.json"
        )[0]
        prevalidation = _read_records(
            fixture.report_dir
            / "sprint2"
            / report["prevalidation_run_id"]
            / "prevalidation_result.json"
        )[0]
        prevalidation.update(
            run_id=PREVALIDATION_RUN_ID,
            source_run_id=SOURCE_RUN_ID,
        )
        _write_records(
            report_dir
            / "sprint2"
            / PREVALIDATION_RUN_ID
            / "prevalidation_result.json",
            [prevalidation],
        )
        report.update(
            run_id=SCORE_RUN_ID,
            source_run_id=SOURCE_RUN_ID,
            prevalidation_run_id=PREVALIDATION_RUN_ID,
            scoring_run_id="render-demo-scoring-v1",
            segmentation_run_id="render-demo-segmentation-v1",
            dataset_path=f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
            dataset_checksum=checksum_file(score_path),
        )
        _write_records(report_dir / "sprint2" / SCORE_RUN_ID / "score_dataset_result.json", [report])

        recommendation = run_sprint3_recommendations(
            SOURCE_RUN_ID,
            SCORE_RUN_ID,
            RULES_PATH,
            output_dir,
            report_dir,
        )
        recommendation_rows = _read_records(
            output_dir
            / "sprint3"
            / recommendation["run_id"]
            / "customer_recommendation_dataset.json"
        )
        for row in recommendation_rows:
            row["run_id"] = RECOMMENDATION_RUN_ID
        recommendation_path = (
            output_dir
            / "sprint3"
            / RECOMMENDATION_RUN_ID
            / "customer_recommendation_dataset.json"
        )
        _write_records(recommendation_path, recommendation_rows)

        recommendation_report = _read_records(
            report_dir
            / "sprint3"
            / recommendation["run_id"]
            / "recommendation_dataset_result.json"
        )[0]
        recommendation_report.update(
            run_id=RECOMMENDATION_RUN_ID,
            source_run_id=SOURCE_RUN_ID,
            prevalidation_run_id=PREVALIDATION_RUN_ID,
            score_dataset_run_id=SCORE_RUN_ID,
            dataset_path=(
                f"sprint3/{RECOMMENDATION_RUN_ID}/customer_recommendation_dataset.json"
            ),
            dataset_checksum=checksum_file(recommendation_path),
        )
        _write_records(
            report_dir
            / "sprint3"
            / RECOMMENDATION_RUN_ID
            / "recommendation_dataset_result.json",
            [recommendation_report],
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build synthetic artifacts for the Render demo.")
    parser.add_argument("--destination", type=Path, default=Path("deploy/render/demo_artifacts"))
    args = parser.parse_args()
    build(args.destination)


if __name__ == "__main__":
    main()
