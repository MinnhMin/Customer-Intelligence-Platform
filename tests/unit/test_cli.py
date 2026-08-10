import pytest

from customer_intelligence.cli import main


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
