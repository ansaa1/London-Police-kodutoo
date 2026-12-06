import pytest

from crime_pipeline.cli import EXIT_FAILURE, EXIT_OK, main


def test_help_lists_all_commands(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for command in ("db-check", "init-db", "import", "run-monthly", "schedule", "report"):
        assert command in out


def test_missing_config_fails_with_exit_code(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env here
    for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
        monkeypatch.delenv(name, raising=False)
    assert main(["db-check"]) == EXIT_FAILURE


def test_unreachable_database_fails_with_exit_code(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POSTGRES_USER", "u")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p")
    monkeypatch.setenv("POSTGRES_DB", "d")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "1")  # nothing listens here
    assert main(["db-check"]) == EXIT_FAILURE


@pytest.mark.integration
def test_db_check_connects():
    """Smoke test: needs `docker compose up -d db` and a .env in the repo root."""
    assert main(["db-check"]) == EXIT_OK


@pytest.mark.integration
def test_init_db_is_repeatable():
    assert main(["init-db"]) == EXIT_OK
    assert main(["init-db"]) == EXIT_OK
