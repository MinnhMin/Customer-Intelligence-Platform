"""Run the S2-ANL-04 reconciliation against a generated fixture workspace (runtime + CLI).

    python -m customer_intelligence.reconciliation.runner --workspace-dir data/reconciliation_fixture

Reads the fixture manifest, points a real Insight API (FastAPI ``TestClient`` -- the whole
route/API stack, no uvicorn needed), the Dashboard ``DashboardRepository`` and a disk-backed
``FileSourceProbe`` at the same snapshot, runs :func:`reconcile`, and writes the evidence
report to ``<workspace>/reports/sprint2/<SCORE_DATASET_RUN_ID>/reconciliation_report.json``.

FastAPI/TestClient live only here; ``reconciliation.report`` stays Streamlit- and
FastAPI-free. Exit code: 0 when the report PASSes, non-zero on FAIL, an invalid
manifest/artifact, or a runtime error.
"""

from __future__ import annotations

import argparse
import json
from secrets import token_urlsafe
import sys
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
    DEFAULT_WORKSPACE_DIR,
    MANIFEST_FILENAME,
    _fixture_manifest_problems,
)
from customer_intelligence.reconciliation.report import (
    ApiResult,
    ReconciliationReport,
    reconcile,
    write_reconciliation_report,
)
from customer_intelligence.reconciliation.source import FileSourceProbe


class RunnerError(RuntimeError):
    """Raised when the workspace/manifest cannot be used to run reconciliation."""


class _TestClientApiProbe:
    """Runtime ApiProbe backed by a FastAPI TestClient (calls the real Sprint 2 routes)."""

    def __init__(self, client: TestClient):
        self._client = client

    def _call(self, path: str) -> ApiResult:
        response = self._client.get(path)
        body = response.json()
        return ApiResult(
            response.status_code,
            body.get("data"),
            body.get("meta") or {},
            body.get("error"),
        )

    def profile(self, customer_id: int) -> ApiResult:
        return self._call(f"/customer/{customer_id}/profile")

    def segment(self, customer_id: int) -> ApiResult:
        return self._call(f"/customer/{customer_id}/segment")

    def score(self, customer_id: int) -> ApiResult:
        return self._call(f"/customer/{customer_id}/score")

    def segments(self) -> ApiResult:
        return self._call("/segments")


def _load_manifest(workspace_dir: Path) -> dict:
    manifest_path = workspace_dir / MANIFEST_FILENAME
    if not manifest_path.is_file():
        raise RunnerError(
            f"No {MANIFEST_FILENAME} in {workspace_dir}; generate the fixture first."
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError) as exc:
        raise RunnerError(f"{manifest_path} is unreadable: {exc}") from exc
    problems = _fixture_manifest_problems(manifest)
    if problems:
        raise RunnerError(
            f"{manifest_path} is not a valid fixture manifest: {problems[0]}."
        )
    return manifest


def run_for_snapshot(
    output_dir: Path,
    report_dir: Path,
    source_run_id: str,
    score_dataset_run_id: str,
) -> tuple[ReconciliationReport, Path]:
    """Reconcile one published source/score pair without a fixture manifest."""
    output_dir = Path(output_dir)
    report_dir = Path(report_dir)
    # The API is protected even in-process; use a throwaway key rather than the
    # hosted inbound secret, which the pipeline must not need.
    local_api_key = SecretStr(token_urlsafe(32))
    settings = Settings(
        output_dir=output_dir,
        report_dir=report_dir,
        source_run_id=source_run_id,
        score_dataset_run_id=score_dataset_run_id,
        artifact_bucket="",
        customer_intelligence_api_key=local_api_key,
    )
    repository = DashboardRepository(output_dir, report_dir, score_dataset_run_id)
    headers = {API_KEY_HEADER: local_api_key.get_secret_value()}
    api = _TestClientApiProbe(TestClient(create_app(settings), headers=headers))
    try:
        source = FileSourceProbe(output_dir, source_run_id)
    except (OSError, ValueError) as exc:
        raise RunnerError(
            f"Source snapshot for run '{source_run_id}' is unreadable: {exc}"
        ) from exc

    report = reconcile(repository, api, source)
    report_path = write_reconciliation_report(report, report_dir, score_dataset_run_id)
    return report, report_path


def run(workspace_dir: Path) -> tuple[ReconciliationReport, Path]:
    """Run reconciliation for the fixture in ``workspace_dir`` and write the evidence report.

    Raises RunnerError for an invalid manifest or an unreadable source snapshot, or the
    Dashboard repo's ScoreNotReady/ScoreCorrupt for an unreadable score snapshot.
    """
    workspace_dir = Path(workspace_dir)
    manifest = _load_manifest(workspace_dir)

    output_dir = workspace_dir / "output"
    report_dir = workspace_dir / "reports"
    source_run_id = manifest["source_run_id"]
    score_run_id = manifest["score_dataset_run_id"]

    return run_for_snapshot(output_dir, report_dir, source_run_id, score_run_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m customer_intelligence.reconciliation.runner",
        description="Run S2-ANL-04 reconciliation over a fixture or published snapshot.",
    )
    parser.add_argument(
        "--workspace-dir",
        default=str(DEFAULT_WORKSPACE_DIR),
        help="Fixture workspace (default: data/reconciliation_fixture).",
    )
    parser.add_argument("--output-dir", help="published dataset directory for an explicit snapshot run")
    parser.add_argument("--report-dir", help="published report directory for an explicit snapshot run")
    parser.add_argument("--source-run-id", help="Sprint 1 source run ID for an explicit snapshot run")
    parser.add_argument("--score-dataset-run-id", help="Sprint 2 score dataset run ID for an explicit snapshot run")
    args = parser.parse_args(argv)

    try:
        explicit_run = args.source_run_id or args.score_dataset_run_id
        if explicit_run:
            if not (args.source_run_id and args.score_dataset_run_id):
                parser.error("--source-run-id and --score-dataset-run-id must be given together.")
            if not (args.output_dir and args.report_dir):
                parser.error("--output-dir and --report-dir are required for an explicit snapshot run.")
            report, report_path = run_for_snapshot(
                Path(args.output_dir),
                Path(args.report_dir),
                args.source_run_id,
                args.score_dataset_run_id,
            )
        else:
            if args.output_dir or args.report_dir:
                parser.error("--output-dir and --report-dir require explicit run IDs.")
            report, report_path = run(Path(args.workspace_dir))
    except (RunnerError, ScoreNotReady, ScoreCorrupt, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    status = "PASS" if report.passed else "FAIL"
    print(
        "\n".join(
            [
                f"Reconciliation {status}",
                f"SOURCE_RUN_ID={report.snapshot['source_run_id']}",
                f"SCORE_DATASET_RUN_ID={report.snapshot['run_id']}",
                f"report: {report_path}",
            ]
        )
    )
    if not report.passed:
        for check in report.failed_checks():
            print(
                f"FAILED check: {check.name} ({len(check.differences)} difference(s))",
                file=sys.stderr,
            )
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
