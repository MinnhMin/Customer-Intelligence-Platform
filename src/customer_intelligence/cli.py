import argparse
from datetime import date

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.config import Settings
from customer_intelligence.pipelines.sprint1 import run_sprint1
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Customer Intelligence CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run-sprint1")
    run.add_argument("--as-of-date", type=date.fromisoformat, required=True)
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
    args = parser.parse_args()
    settings = Settings()
    if args.command == "run-sprint1":
        with TeamAClient(
            settings.team_a_base_url,
            settings.team_a_timeout_seconds,
            api_prefix=settings.team_a_api_prefix,
            api_key=settings.team_a_api_key,
        ) as client:
            print(run_sprint1(
                client,
                settings.raw_snapshot_dir,
                settings.output_dir,
                settings.report_dir,
                args.as_of_date,
                source_mode=settings.sprint1_source_mode,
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


if __name__ == "__main__":
    main()
