import argparse
from datetime import date
from pathlib import Path

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.config import Settings
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.storage.source_read_evidence import write_source_read_evidence
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_scoring,
    run_sprint2_score_dataset,
    run_sprint2_segmentation,
    run_sprint2_validation_report,
)
from customer_intelligence.pipelines.sprint3 import (
    run_sprint3_recommendations,
    run_sprint3_validation_report,
)
from customer_intelligence.pipelines.production import publish_existing_artifacts
from customer_intelligence.storage.artifact_store import PublishedRuns


def _format_publish_summary(result: dict) -> str:
    """Print the three run IDs and the six logical paths, and nothing about the bucket.

    The bucket, the prefix and the endpoint stay out of this on purpose: the operator
    running it already knows them, and the output of a command like this ends up pasted
    into tickets and chat.
    """
    runs = result["runs"]
    lines = [
        "dry run: validated locally, nothing was uploaded"
        if result["mode"] == "dry-run"
        else "published: six artifacts and the pointer are in the store",
        f"  source_run_id                 {runs['source_run_id']}",
        f"  score_dataset_run_id          {runs['score_dataset_run_id']}",
        f"  recommendation_dataset_run_id {runs['recommendation_dataset_run_id']}",
        f"  artifacts ({len(result['artifacts'])}):",
    ]
    lines.extend(f"    {path}" for path in result["artifacts"])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Customer Intelligence CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run-sprint1")
    run.add_argument("--as-of-date", type=date.fromisoformat, required=True)
    # Opt-in, and deliberately two flags rather than one: asking for a receipt
    # without saying where it belongs is the kind of half-instruction that ends
    # up writing a permanent artifact somewhere nobody looks.
    run.add_argument(
        "--write-source-read-evidence",
        action="store_true",
        help="write a source-read receipt for this run (live source mode only)",
    )
    run.add_argument(
        "--evidence-root",
        help="directory the receipt is written under, for example docs/sprint1/evidence",
    )
    run2 = subparsers.add_parser("run-sprint2-prevalidation")
    run2.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 output to validate")
    run3 = subparsers.add_parser("run-sprint2-scoring")
    run3.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 output to score")
    run3.add_argument("--prevalidation-run-id", required=True, help="run_id of the S2-DATA-01 prevalidation result")
    run4 = subparsers.add_parser("run-sprint2-segmentation")
    run4.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 output to segment")
    run4.add_argument("--prevalidation-run-id", required=True, help="run_id of the S2-DATA-01 prevalidation result")
    run5 = subparsers.add_parser("run-sprint2-score-dataset")
    run5.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 source snapshot")
    run5.add_argument("--prevalidation-run-id", required=True, help="run_id of the S2-DATA-01 result")
    run5.add_argument("--scoring-run-id", required=True, help="run_id of the S2-DATA-02 result")
    run5.add_argument("--segmentation-run-id", required=True, help="run_id of the S2-C360-03 result")
    run6 = subparsers.add_parser("run-sprint2-validation-report")
    run6.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 source snapshot")
    run6.add_argument("--prevalidation-run-id", required=True, help="run_id of the S2-DATA-01 result")
    run6.add_argument("--score-dataset-run-id", required=True, help="run_id of the S2-DATA-03 result")
    run7 = subparsers.add_parser(
        "run-sprint2-kmeans-experiment",
        help="S2-ANL-05 bonus: K-Means clustering experiment vs rule-based segments (needs the 'experiment' extra).",
    )
    run7.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 source snapshot")
    run7.add_argument("--prevalidation-run-id", required=True, help="run_id of the S2-DATA-01 result")
    run7.add_argument("--score-dataset-run-id", required=True, help="run_id of the S2-DATA-03 result")
    run7.add_argument("--k-min", type=int, default=2, help="smallest K to try (default: 2).")
    run7.add_argument("--k-max", type=int, default=8, help="largest K to try (default: 8).")
    run8 = subparsers.add_parser(
        "run-sprint2-clv-experiment",
        help="S2-ANL-06 bonus: simple exploratory CLV estimate (historical + 12-month projection).",
    )
    run8.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 source snapshot")
    run8.add_argument("--prevalidation-run-id", required=True, help="run_id of the S2-DATA-01 result")
    run9 = subparsers.add_parser(
        "run-sprint3-recommendations",
        help="S3-DATA-02: publish the Recommendation Dataset for one snapshot and ruleset.",
    )
    run9.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 source snapshot")
    run9.add_argument("--score-dataset-run-id", required=True, help="run_id of the S2-DATA-03 result")
    run9.add_argument("--rules-path", required=True, help="path to the YAML or JSON recommendation ruleset")
    run10 = subparsers.add_parser(
        "run-sprint3-validation-report",
        help="S3-DATA-03: publish the Recommendation Validation Report for one Recommendation Dataset run.",
    )
    run10.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 source snapshot")
    run10.add_argument("--score-dataset-run-id", required=True, help="run_id of the S2-DATA-03 result")
    run10.add_argument("--recommendation-run-id", required=True, help="run_id of the S3-DATA-02 result")
    run10.add_argument("--rules-path", required=True, help="path to the same YAML or JSON ruleset used for that run")
    # Publishing a snapshot that already exists is a separate operation from producing one.
    # It reads only what OUTPUT_DIR and REPORT_DIR already hold: no Team A call, no pipeline
    # stage, no recomputed metric. All three run IDs are required, so a partial snapshot
    # cannot be requested at all -- argparse rejects it before any setting is read.
    run11 = subparsers.add_parser(
        "publish-existing-artifacts",
        help=(
            "Publish three already-produced runs to the artifact store. Does not run the "
            "pipeline and does not contact Team A. Use --dry-run to validate locally first."
        ),
    )
    run11.add_argument("--source-run-id", required=True, help="run_id of the Sprint 1 source snapshot")
    run11.add_argument("--score-dataset-run-id", required=True, help="run_id of the S2-DATA-03 Score Dataset")
    run11.add_argument(
        "--recommendation-dataset-run-id",
        required=True,
        help="run_id of the S3-DATA-02 Recommendation Dataset",
    )
    run11.add_argument(
        "--dry-run",
        action="store_true",
        help="validate the local artifacts and print what would be published; contacts nothing",
    )
    args = parser.parse_args()
    settings = Settings()
    if args.command == "run-sprint1":
        if bool(args.write_source_read_evidence) != bool(args.evidence_root):
            parser.error(
                "--write-source-read-evidence and --evidence-root must be given together."
            )
        with TeamAClient(
            settings.team_a_base_url,
            settings.team_a_timeout_seconds,
            api_prefix=settings.team_a_api_prefix,
            api_key=settings.team_a_api_key,
        ) as client:
            result = run_sprint1(
                client,
                settings.raw_snapshot_dir,
                settings.output_dir,
                settings.report_dir,
                args.as_of_date,
                source_mode=settings.sprint1_source_mode,
            )
        print(result)
        if args.write_source_read_evidence:
            # Only after the run published: a receipt describes a finished read.
            print(write_source_read_evidence(
                evidence_root=Path(args.evidence_root),
                run_id=result["run_id"],
                source_mode=settings.sprint1_source_mode,
                raw_dir=settings.raw_snapshot_dir,
                output_dir=settings.output_dir,
                report_dir=settings.report_dir,
            ))
    elif args.command == "run-sprint2-prevalidation":
        print(run_sprint2_prevalidation(args.source_run_id, settings.output_dir, settings.report_dir))
    elif args.command == "run-sprint2-scoring":
        print(run_sprint2_scoring(args.source_run_id, args.prevalidation_run_id, settings.output_dir, settings.report_dir))
    elif args.command == "run-sprint2-segmentation":
        print(run_sprint2_segmentation(args.source_run_id, args.prevalidation_run_id, settings.output_dir, settings.report_dir))
    elif args.command == "run-sprint2-score-dataset":
        print(run_sprint2_score_dataset(
            args.source_run_id,
            args.prevalidation_run_id,
            args.scoring_run_id,
            args.segmentation_run_id,
            settings.output_dir,
            settings.report_dir,
        ))
    elif args.command == "run-sprint2-validation-report":
        print(run_sprint2_validation_report(
            args.source_run_id,
            args.prevalidation_run_id,
            args.score_dataset_run_id,
            settings.output_dir,
            settings.report_dir,
        ))
    elif args.command == "run-sprint2-kmeans-experiment":
        # Lazy import: the K-Means experiment needs numpy (the optional 'experiment' extra),
        # so importing it here keeps every other CLI command working without numpy installed.
        from customer_intelligence.pipelines.sprint2_kmeans import run_sprint2_kmeans_experiment
        print(run_sprint2_kmeans_experiment(
            args.source_run_id,
            args.prevalidation_run_id,
            args.score_dataset_run_id,
            settings.output_dir,
            settings.report_dir,
            k_min=args.k_min,
            k_max=args.k_max,
        ))
    elif args.command == "run-sprint2-clv-experiment":
        from customer_intelligence.pipelines.sprint2_clv import run_sprint2_clv_experiment
        print(run_sprint2_clv_experiment(
            args.source_run_id,
            args.prevalidation_run_id,
            settings.output_dir,
            settings.report_dir,
        ))
    elif args.command == "run-sprint3-recommendations":
        print(run_sprint3_recommendations(
            args.source_run_id,
            args.score_dataset_run_id,
            args.rules_path,
            settings.output_dir,
            settings.report_dir,
        ))
    elif args.command == "run-sprint3-validation-report":
        print(run_sprint3_validation_report(
            args.source_run_id,
            args.score_dataset_run_id,
            args.recommendation_run_id,
            args.rules_path,
            settings.output_dir,
            settings.report_dir,
        ))
    elif args.command == "publish-existing-artifacts":
        # PublishedRuns validates the three IDs as path-safe components before anything
        # else happens, so a malformed ID cannot become part of an object key.
        runs = PublishedRuns(
            source_run_id=args.source_run_id,
            score_dataset_run_id=args.score_dataset_run_id,
            recommendation_dataset_run_id=args.recommendation_dataset_run_id,
        )
        print(_format_publish_summary(
            publish_existing_artifacts(settings, runs, dry_run=args.dry_run)
        ))


if __name__ == "__main__":
    main()
