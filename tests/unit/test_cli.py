from datetime import date
from types import SimpleNamespace

import pytest
from pathlib import Path

from pydantic import SecretStr

from customer_intelligence.pipelines.admission import SourceMode

from customer_intelligence.cli import main
from customer_intelligence.storage.artifact_store import published_artifact_paths

# CLI wiring: Settings -> TeamAClient -> pipeline.
pytestmark = pytest.mark.integration_api


def _fake_settings():
    return SimpleNamespace(output_dir="OUT_DIR", report_dir="REPORT_DIR")


# A placeholder, not a credential: the CLI test never reaches Team A.
FAKE_API_KEY = SecretStr("test-key-not-a-real-secret")


def _fake_sprint1_settings(api_prefix: str, api_key=None, source_mode=SourceMode.live):
    return lambda: SimpleNamespace(
        team_a_base_url="https://edp-main.example",
        team_a_api_prefix=api_prefix,
        team_a_api_key=api_key,
        sprint1_source_mode=source_mode,
        team_a_timeout_seconds=7.5,
        raw_snapshot_dir="RAW_DIR",
        output_dir="OUT_DIR",
        report_dir="REPORT_DIR",
    )


@pytest.mark.parametrize(
    ("api_prefix", "api_key"),
    [
        # No key and no prefix is today's live configuration; both have to travel
        # just as reliably as the versioned, authenticated one they will become.
        ("", None),
        ("/api/v1", FAKE_API_KEY),
    ],
)
def test_cli_sprint1_passes_base_url_timeout_prefix_and_api_key(
    monkeypatch, capsys, api_prefix, api_key
):
    captured = {}

    class FakeTeamAClient:
        def __init__(self, base_url, timeout=10.0, client=None, api_prefix="", api_key=None):
            captured.update(
                base_url=base_url, timeout=timeout, api_prefix=api_prefix, api_key=api_key
            )

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_run_sprint1(client, raw_snapshot_dir, output_dir, report_dir, as_of_date, *, source_mode):
        captured.update(
            source_mode=source_mode,
            client=client,
            raw_snapshot_dir=raw_snapshot_dir,
            output_dir=output_dir,
            report_dir=report_dir,
            as_of_date=as_of_date,
        )
        return {"run_id": "sprint1-run-xyz"}

    monkeypatch.setattr(
        "customer_intelligence.cli.Settings", _fake_sprint1_settings(api_prefix, api_key)
    )
    monkeypatch.setattr("customer_intelligence.cli.TeamAClient", FakeTeamAClient)
    monkeypatch.setattr("customer_intelligence.cli.run_sprint1", fake_run_sprint1)
    monkeypatch.setattr(
        "sys.argv",
        ["customer-intelligence", "run-sprint1", "--as-of-date", "2026-08-21"],
    )

    main()

    assert captured["base_url"] == "https://edp-main.example"
    assert captured["timeout"] == 7.5
    assert captured["api_prefix"] == api_prefix
    assert captured["api_key"] is api_key
    # The CLI is the live entry point: whatever mode is configured must reach
    # the pipeline, since that is what decides whether the guard applies.
    assert captured["source_mode"] is SourceMode.live
    assert isinstance(captured["client"], FakeTeamAClient)
    assert captured["raw_snapshot_dir"] == "RAW_DIR"
    assert captured["output_dir"] == "OUT_DIR"
    assert captured["report_dir"] == "REPORT_DIR"
    assert captured["as_of_date"] == date(2026, 8, 21)
    out = capsys.readouterr().out
    assert "sprint1-run-xyz" in out
    # Whatever the CLI prints about the run, the key is not part of it.
    assert "test-key-not-a-real-secret" not in out


def test_cli_sprint3_recommendations_passes_run_ids_and_rules_path(monkeypatch, capsys):
    captured = {}

    def fake_run(source_run_id, score_dataset_run_id, rules_path, output_dir, report_dir):
        captured.update(
            source_run_id=source_run_id,
            score_dataset_run_id=score_dataset_run_id,
            rules_path=rules_path,
            output_dir=output_dir,
            report_dir=report_dir,
        )
        return {"run_id": "rec-run"}

    monkeypatch.setattr("customer_intelligence.cli.Settings", _fake_settings)
    monkeypatch.setattr("customer_intelligence.cli.run_sprint3_recommendations", fake_run)
    monkeypatch.setattr(
        "sys.argv",
        [
            "customer-intelligence", "run-sprint3-recommendations",
            "--source-run-id", "src-1",
            "--score-dataset-run-id", "score-1",
            "--rules-path", "rules.yaml",
        ],
    )

    main()

    assert captured == {
        "source_run_id": "src-1",
        "score_dataset_run_id": "score-1",
        "rules_path": "rules.yaml",
        "output_dir": "OUT_DIR",
        "report_dir": "REPORT_DIR",
    }
    assert "rec-run" in capsys.readouterr().out


def test_cli_sprint3_recommendations_requires_every_argument(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        ["customer-intelligence", "run-sprint3-recommendations", "--source-run-id", "src-1"],
    )
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code != 0


def test_cli_dispatches_kmeans_experiment(monkeypatch, capsys):
    captured = {}

    def fake_kmeans(source_run_id, prevalidation_run_id, score_dataset_run_id, output_dir, report_dir, *, k_min, k_max):
        captured.update(
            source_run_id=source_run_id, prevalidation_run_id=prevalidation_run_id,
            score_dataset_run_id=score_dataset_run_id, output_dir=output_dir, report_dir=report_dir,
            k_min=k_min, k_max=k_max,
        )
        return {"run_id": "kmeans-run-xyz", "recommended_k": 6}

    monkeypatch.setattr("customer_intelligence.cli.Settings", _fake_settings)
    monkeypatch.setattr(
        "customer_intelligence.pipelines.sprint2_kmeans.run_sprint2_kmeans_experiment", fake_kmeans
    )
    monkeypatch.setattr("sys.argv", [
        "customer-intelligence", "run-sprint2-kmeans-experiment",
        "--source-run-id", "SRC", "--prevalidation-run-id", "PREVAL",
        "--score-dataset-run-id", "SCORE",
    ])
    main()

    assert captured["source_run_id"] == "SRC"
    assert captured["prevalidation_run_id"] == "PREVAL"
    assert captured["score_dataset_run_id"] == "SCORE"
    assert captured["output_dir"] == "OUT_DIR" and captured["report_dir"] == "REPORT_DIR"
    assert captured["k_min"] == 2 and captured["k_max"] == 8  # defaults
    assert "kmeans-run-xyz" in capsys.readouterr().out


def test_cli_dispatches_clv_experiment(monkeypatch, capsys):
    captured = {}

    def fake_clv(source_run_id, prevalidation_run_id, output_dir, report_dir):
        captured.update(
            source_run_id=source_run_id, prevalidation_run_id=prevalidation_run_id,
            output_dir=output_dir, report_dir=report_dir,
        )
        return {"run_id": "clv-run-xyz", "formula_version": "s2-clv-simple-v1"}

    monkeypatch.setattr("customer_intelligence.cli.Settings", _fake_settings)
    monkeypatch.setattr(
        "customer_intelligence.pipelines.sprint2_clv.run_sprint2_clv_experiment", fake_clv
    )
    monkeypatch.setattr("sys.argv", [
        "customer-intelligence", "run-sprint2-clv-experiment",
        "--source-run-id", "SRC", "--prevalidation-run-id", "PREVAL",
    ])
    main()

    assert captured["source_run_id"] == "SRC"
    assert captured["prevalidation_run_id"] == "PREVAL"
    assert captured["output_dir"] == "OUT_DIR" and captured["report_dir"] == "REPORT_DIR"
    assert "clv-run-xyz" in capsys.readouterr().out


def test_cli_dispatches_sprint3_validation_report(monkeypatch, capsys):
    captured = {}

    def fake_run(source_run_id, score_dataset_run_id, recommendation_run_id, rules_path, output_dir, report_dir):
        captured.update(
            source_run_id=source_run_id,
            score_dataset_run_id=score_dataset_run_id,
            recommendation_run_id=recommendation_run_id,
            rules_path=rules_path,
            output_dir=output_dir,
            report_dir=report_dir,
        )
        return {"run_id": "validation-rec-xyz", "validation_status": "PASS"}

    monkeypatch.setattr("customer_intelligence.cli.Settings", _fake_settings)
    monkeypatch.setattr("customer_intelligence.cli.run_sprint3_validation_report", fake_run)
    monkeypatch.setattr(
        "sys.argv",
        [
            "customer-intelligence", "run-sprint3-validation-report",
            "--source-run-id", "src-1",
            "--score-dataset-run-id", "score-1",
            "--recommendation-run-id", "rec-1",
            "--rules-path", "rules.yaml",
        ],
    )

    main()

    assert captured == {
        "source_run_id": "src-1",
        "score_dataset_run_id": "score-1",
        "recommendation_run_id": "rec-1",
        "rules_path": "rules.yaml",
        "output_dir": "OUT_DIR",
        "report_dir": "REPORT_DIR",
    }
    assert "validation-rec-xyz" in capsys.readouterr().out


def test_cli_exposes_every_subcommand(monkeypatch, capsys):
    """One --help run covers the whole subcommand list.

    This replaces eight tests that each ran the same --help and asserted one name;
    listing them together also closes the gap that run-sprint2-scoring was never
    asserted at all.
    """
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    for command in (
        "run-sprint1",
        "run-sprint2-prevalidation",
        "run-sprint2-scoring",
        "run-sprint2-segmentation",
        "run-sprint2-score-dataset",
        "run-sprint2-validation-report",
        "run-sprint2-kmeans-experiment",
        "run-sprint2-clv-experiment",
        "run-sprint3-recommendations",
        "run-sprint3-validation-report",
    ):
        assert command in out


# --- opt-in source-read evidence -------------------------------------------
#
# A receipt is a permanent Git artifact, so producing one is deliberate: both
# flags together, live source mode, and only after the run published.


def _sprint1_argv(*extra):
    return ["customer-intelligence", "run-sprint1", "--as-of-date", "2026-08-21", *extra]


def _stub_sprint1(monkeypatch, captured, source_mode=SourceMode.live):
    class FakeTeamAClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(
        "customer_intelligence.cli.Settings", _fake_sprint1_settings("", None, source_mode)
    )
    monkeypatch.setattr("customer_intelligence.cli.TeamAClient", FakeTeamAClient)
    monkeypatch.setattr(
        "customer_intelligence.cli.run_sprint1",
        lambda *_args, **_kwargs: {"run_id": "run-1"},
    )
    monkeypatch.setattr(
        "customer_intelligence.cli.write_source_read_evidence",
        lambda **kwargs: captured.update(kwargs) or "receipt-path",
    )


def test_a_plain_run_writes_no_receipt(monkeypatch, capsys):
    """Without the flags, nothing about evidence happens at all."""
    captured = {}
    _stub_sprint1(monkeypatch, captured)
    monkeypatch.setattr("sys.argv", _sprint1_argv())

    main()

    assert captured == {}
    assert "receipt-path" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "extra",
    [
        ["--write-source-read-evidence"],
        ["--evidence-root", "somewhere"],
    ],
)
def test_the_two_evidence_flags_must_be_given_together(monkeypatch, extra):
    captured = {}
    _stub_sprint1(monkeypatch, captured)
    monkeypatch.setattr("sys.argv", _sprint1_argv(*extra))

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code != 0
    assert captured == {}


def test_both_flags_together_ask_the_writer_for_a_receipt(monkeypatch, tmp_path, capsys):
    captured = {}
    _stub_sprint1(monkeypatch, captured)
    monkeypatch.setattr(
        "sys.argv",
        _sprint1_argv("--write-source-read-evidence", "--evidence-root", str(tmp_path)),
    )

    main()

    assert captured["evidence_root"] == Path(str(tmp_path))
    assert captured["run_id"] == "run-1"
    assert captured["source_mode"] is SourceMode.live
    assert "receipt-path" in capsys.readouterr().out


@pytest.mark.parametrize("mode", [SourceMode.fixture, SourceMode.backtest])
def test_a_non_live_run_reaches_the_writer_which_refuses_it(monkeypatch, tmp_path, mode):
    """The CLI does not second-guess the rule; it hands the mode over and the
    writer is the single place that decides."""
    captured = {}
    _stub_sprint1(monkeypatch, captured, source_mode=mode)
    monkeypatch.setattr(
        "sys.argv",
        _sprint1_argv("--write-source-read-evidence", "--evidence-root", str(tmp_path)),
    )

    main()

    assert captured["source_mode"] is mode


# --- publish-existing-artifacts ---------------------------------------------------------


@pytest.mark.parametrize("dry_run", [False, True])
def test_cli_publish_existing_artifacts_passes_all_three_run_ids(monkeypatch, capsys, dry_run):
    captured = {}

    def fake_publish(settings, runs, *, dry_run):
        captured.update(settings=settings, runs=runs, dry_run=dry_run)
        return {
            "mode": "dry-run" if dry_run else "publish",
            "published": not dry_run,
            "runs": runs.model_dump(),
            "artifacts": list(published_artifact_paths(runs)),
        }

    monkeypatch.setattr("customer_intelligence.cli.Settings", _fake_settings)
    monkeypatch.setattr("customer_intelligence.cli.publish_existing_artifacts", fake_publish)
    argv = [
        "customer-intelligence", "publish-existing-artifacts",
        "--source-run-id", "src-1",
        "--score-dataset-run-id", "score-1",
        "--recommendation-dataset-run-id", "rec-1",
    ]
    monkeypatch.setattr("sys.argv", argv + (["--dry-run"] if dry_run else []))

    main()

    assert captured["runs"].source_run_id == "src-1"
    assert captured["runs"].score_dataset_run_id == "score-1"
    assert captured["runs"].recommendation_dataset_run_id == "rec-1"
    assert captured["dry_run"] is dry_run

    out = capsys.readouterr().out
    # The three run IDs and all six logical paths are printed, so the operator can check
    # what was selected before or after the fact.
    for run_id in ("src-1", "score-1", "rec-1"):
        assert run_id in out
    for path in published_artifact_paths(captured["runs"]):
        assert path in out
    assert ("nothing was uploaded" in out) is dry_run


@pytest.mark.parametrize(
    ("label", "omit"),
    [
        ("no source run", "--source-run-id"),
        ("no score dataset run", "--score-dataset-run-id"),
        ("no recommendation dataset run", "--recommendation-dataset-run-id"),
    ],
)
def test_cli_publish_existing_artifacts_refuses_a_partial_snapshot(monkeypatch, label, omit):
    """A snapshot is three runs or nothing, and argparse rejects it before any setting loads."""
    called = []

    def fake_publish(*args, **kwargs):  # pragma: no cover - must never run
        called.append(args)

    def exploding_settings():  # pragma: no cover - must never run
        raise AssertionError("Settings were read for an incomplete command line")

    monkeypatch.setattr("customer_intelligence.cli.Settings", exploding_settings)
    monkeypatch.setattr("customer_intelligence.cli.publish_existing_artifacts", fake_publish)
    flags = {
        "--source-run-id": "src-1",
        "--score-dataset-run-id": "score-1",
        "--recommendation-dataset-run-id": "rec-1",
    }
    argv = ["customer-intelligence", "publish-existing-artifacts"]
    for flag, value in flags.items():
        if flag != omit:
            argv += [flag, value]
    monkeypatch.setattr("sys.argv", argv)

    with pytest.raises(SystemExit) as raised:
        main()

    assert raised.value.code == 2
    assert called == []
