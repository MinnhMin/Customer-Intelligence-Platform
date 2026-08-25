"""Run and publish the complete production Customer Intelligence pipeline."""

import os
from datetime import date
from pathlib import Path
from typing import Any

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.config import Settings
from customer_intelligence.pipelines.admission import today_in_snapshot_timezone
from customer_intelligence.pipelines.sprint1 import run_sprint1
from customer_intelligence.pipelines.sprint2 import (
    run_sprint2_prevalidation,
    run_sprint2_score_dataset,
    run_sprint2_scoring,
    run_sprint2_segmentation,
    run_sprint2_validation_report,
)
from customer_intelligence.pipelines.sprint3 import (
    canonical_v1_rules_path,
    run_sprint3_recommendations,
    run_sprint3_validation_report,
)
from customer_intelligence.reconciliation.runner import run_for_snapshot
from customer_intelligence.storage.artifact_store import PublishedRuns, S3ArtifactStore


def _workspace_root(settings: Settings) -> Path:
    return Path(
        os.path.commonpath(
            [
                str(settings.raw_snapshot_dir),
                str(settings.output_dir),
                str(settings.report_dir),
            ]
        )
    )


def run_production_pipeline(
    settings: Settings,
    *,
    client: TeamAClient | None = None,
    store: Any | None = None,
    as_of_date: date | None = None,
    rules_path: Path | None = None,
) -> PublishedRuns:
    """Publish one complete Team A -> Recommendation snapshot.

    Every stage writes beneath the configured local workspace. The remote pointer is
    updated only by ``store.publish`` after all lineage and validation gates pass.
    """
    if store is None:
        if not settings.artifact_bucket:
            raise ValueError("ARTIFACT_BUCKET is required for the production pipeline.")
        store = S3ArtifactStore(
            settings.artifact_bucket,
            settings.artifact_prefix,
            endpoint_url=settings.artifact_endpoint_url,
        )

    owns_client = client is None
    if client is None:
        client = TeamAClient(
            settings.team_a_base_url,
            settings.team_a_timeout_seconds,
            api_prefix=settings.team_a_api_prefix,
            api_key=settings.team_a_api_key,
        )

    try:
        source = run_sprint1(
            client,
            settings.raw_snapshot_dir,
            settings.output_dir,
            settings.report_dir,
            as_of_date or today_in_snapshot_timezone(),
            source_mode=settings.sprint1_source_mode,
        )
        prevalidation = run_sprint2_prevalidation(source["run_id"], settings.output_dir, settings.report_dir)
        scoring = run_sprint2_scoring(
            source["run_id"], prevalidation["run_id"], settings.output_dir, settings.report_dir
        )
        segmentation = run_sprint2_segmentation(
            source["run_id"], prevalidation["run_id"], settings.output_dir, settings.report_dir
        )
        score = run_sprint2_score_dataset(
            source["run_id"],
            prevalidation["run_id"],
            scoring["run_id"],
            segmentation["run_id"],
            settings.output_dir,
            settings.report_dir,
        )
        reconciliation, reconciliation_report_path = run_for_snapshot(
            settings.output_dir, settings.report_dir, source["run_id"], score["run_id"]
        )
        if not reconciliation.passed:
            failed_checks = ", ".join(check.name for check in reconciliation.failed_checks())
            raise RuntimeError(
                f"reconciliation failed; refusing to publish ({failed_checks}). "
                f"Report: {reconciliation_report_path}"
            )
        run_sprint2_validation_report(
            source["run_id"], prevalidation["run_id"], score["run_id"], settings.output_dir, settings.report_dir
        )
        recommendation = run_sprint3_recommendations(
            source["run_id"],
            score["run_id"],
            rules_path or canonical_v1_rules_path(),
            settings.output_dir,
            settings.report_dir,
        )
        run_sprint3_validation_report(
            source["run_id"],
            score["run_id"],
            recommendation["run_id"],
            rules_path or canonical_v1_rules_path(),
            settings.output_dir,
            settings.report_dir,
        )
        runs = PublishedRuns(
            source_run_id=source["run_id"],
            score_dataset_run_id=score["run_id"],
            recommendation_dataset_run_id=recommendation["run_id"],
        )
        store.publish(_workspace_root(settings), runs)
        return runs
    finally:
        if owns_client:
            client.close()


def main() -> None:
    print(run_production_pipeline(Settings()).model_dump())


if __name__ == "__main__":
    main()
