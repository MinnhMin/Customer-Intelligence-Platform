"""CLI for the S3-ANL-04 reconciliation: Recommendation Dataset <-> API v1 <-> Dashboard.

Mirrors the Sprint 2 runner (``reconciliation.runner``) but writes its own Sprint 3
report, because the Sprint 2 report is a locked contract. Run it from a workspace that
already has a fixture and a published Sprint 3 run:

    python -m customer_intelligence.reconciliation.runner_v1 \\
        --workspace-dir data/reconciliation_fixture \\
        --recommendation-run-id <recommendation_run_id>

Exit codes match the Sprint 2 runner: 0 reconciled, 1 mismatches found, 2 the run could
not be attempted.
"""

import argparse
import json
from secrets import token_urlsafe
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from customer_intelligence.api.app import create_app
from customer_intelligence.api.auth import API_KEY_HEADER
from customer_intelligence.config import Settings
from customer_intelligence.dashboard.repository import (
    DashboardRepository,
    ScoreCorrupt,
    ScoreNotReady,
)
from customer_intelligence.reconciliation.fixture import (
    MANIFEST_FILENAME,
    _fixture_manifest_problems,
)
from customer_intelligence.reconciliation.v1 import (
    V1ApiResult,
    V1ReconciliationReport,
    reconcile_v1,
    write_v1_reconciliation_report,
)


class RunnerV1Error(RuntimeError):
    """Raised when the workspace or configuration cannot be used to reconcile."""


class TestClientV1ApiProbe:
    """Calls the real v1 route in-process through FastAPI's TestClient (no network)."""

    def __init__(self, client: TestClient):
        self._client = client

    def recommendation(self, customer_id: int) -> V1ApiResult:
        response = self._client.get(f"/v1/customer/{customer_id}/recommendation")
        body = response.json()
        return V1ApiResult(response.status_code, body.get("data"), body.get("meta") or {})


def _load_manifest(workspace_dir: Path) -> dict:
    """Load and fully validate the fixture manifest.

    Uses the same validator as the Sprint 2 runner rather than a looser check of its
    own: evidence produced from a workspace that is not the reconciliation fixture --
    wrong marker, wrong manifest version, wrong row counts -- would be a PASS that
    proves nothing, and a weaker gate here than in Sprint 2 is exactly how that slips
    through.
    """
    manifest_path = workspace_dir / MANIFEST_FILENAME
    if not manifest_path.is_file():
        raise RunnerV1Error(
            f"No {MANIFEST_FILENAME} in {workspace_dir}; generate the fixture first."
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError) as exc:
        raise RunnerV1Error(f"{manifest_path} is unreadable: {exc}") from exc
    problems = _fixture_manifest_problems(manifest)
    if problems:
        raise RunnerV1Error(
            f"{manifest_path} is not a valid fixture manifest: {problems[0]}."
        )
    return manifest


def run(workspace_dir: Path, recommendation_run_id: str | None = None) -> tuple[V1ReconciliationReport, Path]:
    """Reconcile the Sprint 3 layer for a workspace and write the evidence report.

    ``recommendation_run_id`` falls back to ``RECOMMENDATION_DATASET_RUN_ID`` from the
    environment, so a deployment that already configures the API needs no extra flag.
    """
    workspace_dir = Path(workspace_dir)
    manifest = _load_manifest(workspace_dir)
    run_id = (recommendation_run_id or Settings().recommendation_dataset_run_id or "").strip()
    if not run_id:
        raise RunnerV1Error(
            "No recommendation run id: pass --recommendation-run-id or set "
            "RECOMMENDATION_DATASET_RUN_ID."
        )

    output_dir = workspace_dir / "output"
    report_dir = workspace_dir / "reports"
    # The API is protected even in-process; use a throwaway key rather than the
    # hosted inbound secret, which the pipeline must not need.
    local_api_key = SecretStr(token_urlsafe(32))
    settings = Settings(
        output_dir=output_dir,
        report_dir=report_dir,
        source_run_id=manifest["source_run_id"],
        score_dataset_run_id=manifest["score_dataset_run_id"],
        recommendation_dataset_run_id=run_id,
        customer_intelligence_api_key=local_api_key,
    )
    repository = DashboardRepository(
        output_dir, report_dir, manifest["score_dataset_run_id"], run_id
    )
    headers = {API_KEY_HEADER: local_api_key.get_secret_value()}
    api = TestClientV1ApiProbe(TestClient(create_app(settings), headers=headers))

    report = reconcile_v1(repository, api)
    report_path = write_v1_reconciliation_report(report, report_dir, run_id)
    return report, report_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Reconcile the Recommendation Dataset, the v1 API and the Dashboard for one "
            "published Sprint 3 run."
        )
    )
    parser.add_argument(
        "--workspace-dir",
        required=True,
        help="Fixture workspace containing output/, reports/ and the fixture manifest.",
    )
    parser.add_argument(
        "--recommendation-run-id",
        default=None,
        help="Published Recommendation Dataset run id (default: RECOMMENDATION_DATASET_RUN_ID).",
    )
    args = parser.parse_args(argv)

    try:
        report, report_path = run(Path(args.workspace_dir), args.recommendation_run_id)
    except (RunnerV1Error, OSError) as exc:
        print(f"ERROR: {exc}")
        return 2
    except (ScoreNotReady, ScoreCorrupt) as exc:
        # The Score Dataset is the dashboard's fatal dependency; without it there is
        # nothing to reconcile, so this is "could not run", not "found a mismatch".
        print(f"ERROR: Customer Score Dataset is unusable: {exc}")
        return 2

    print(f"Report: {report_path}")
    if report.passed:
        print("PASS: Recommendation Dataset, API v1 and Dashboard agree.")
        return 0

    print("FAIL: reconciliation found mismatches.")
    for check in report.failed_checks():
        print(f"  - {check.name}: {check.detail}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
