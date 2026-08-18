from types import SimpleNamespace

import pytest

from customer_intelligence.cli import main


def _fake_settings():
    return SimpleNamespace(output_dir="OUT_DIR", report_dir="REPORT_DIR")


def test_cli_exposes_sprint1_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "run-sprint1" in capsys.readouterr().out


def test_cli_exposes_sprint2_prevalidation_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "run-sprint2-prevalidation" in capsys.readouterr().out


def test_cli_exposes_sprint2_segmentation_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "run-sprint2-segmentation" in capsys.readouterr().out


def test_cli_exposes_sprint2_score_dataset_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "run-sprint2-score-dataset" in capsys.readouterr().out


def test_cli_exposes_sprint2_validation_report_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "run-sprint2-validation-report" in capsys.readouterr().out


def test_cli_exposes_sprint3_recommendations_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "run-sprint3-recommendations" in capsys.readouterr().out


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


def test_cli_exposes_bonus_experiment_commands(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert "run-sprint2-kmeans-experiment" in out
    assert "run-sprint2-clv-experiment" in out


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


def test_cli_exposes_sprint3_validation_report_command(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["customer-intelligence", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    assert "run-sprint3-validation-report" in capsys.readouterr().out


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
