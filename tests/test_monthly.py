"""run_monthly on a fresh test database (seam S-3): which files of the input folder are
imported, the result of the run and the state of the database, checked together.

Needs `docker compose up -d db` and a .env.
"""

from dataclasses import replace
from datetime import UTC, datetime, time
from pathlib import Path

import psycopg
import pytest

from crime_pipeline import db
from crime_pipeline.cli import EXIT_FAILURE, EXIT_OK, main
from crime_pipeline.config import Settings
from crime_pipeline.lock import INTERRUPTED, AlreadyRunning, exclusive
from crime_pipeline.monthly import RETRY_DELAYS, run_monthly, run_monthly_with_retry
from crime_pipeline.schedule import tick

pytestmark = pytest.mark.integration

STREET_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Crime type,Last outcome category,Context"
)
OUTCOMES_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Outcome type"
)


def street(folder: Path, month: str, crime_ids: list[str]) -> Path:
    rows = [
        f"{i},{month},Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
        f"On or near Park Lane,E01000001,Camden 001A,Burglary,Under investigation,"
        for i in crime_ids
    ]
    return write(folder / f"{month}-london-street.csv", [STREET_HEADER, *rows])


def outcomes(folder: Path, month: str, crime_ids: list[str]) -> Path:
    rows = [
        f"{i},{month},Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
        f"On or near Park Lane,E01000001,Camden 001A,Suspect charged"
        for i in crime_ids
    ]
    return write(folder / f"{month}-london-outcomes.csv", [OUTCOMES_HEADER, *rows])


def write(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def settings(fresh_database: Settings, tmp_path: Path) -> Settings:
    """A fresh test database with the schema; DATA_DIR is a temporary folder."""
    with db.connect(fresh_database) as conn:
        db.apply_sql_files(conn, fresh_database.sql_dir)
    return replace(fresh_database, data_dir=tmp_path)


def incoming(settings: Settings) -> Path:
    return settings.data_dir / "incoming"


def runs(conn: psycopg.Connection) -> list[tuple]:
    return conn.execute(
        "SELECT monthly_run_id, file_name, status FROM import_run ORDER BY id"
    ).fetchall()


def monthly_run(conn: psycopg.Connection, run_id: int) -> tuple:
    return conn.execute(
        "SELECT status, finished_at IS NOT NULL, error_message FROM monthly_run WHERE id = %s",
        (run_id,),
    ).fetchone()


def test_new_files_are_imported_by_month_street_first(settings: Settings):
    folder = incoming(settings)
    outcomes(folder, "2016-04", ["b2"])
    street(folder, "2016-04", ["b2"])
    outcomes(folder, "2016-03", ["a1"])
    street(folder, "2016-03", ["a1"])

    result = run_monthly(settings)

    assert result.status == "SUCCESS"
    assert [r.status for r in result.imports] == ["SUCCESS"] * 4
    with db.connect(settings) as conn:
        assert runs(conn) == [
            (result.run_id, "2016-03-london-street.csv", "SUCCESS"),
            (result.run_id, "2016-03-london-outcomes.csv", "SUCCESS"),
            (result.run_id, "2016-04-london-street.csv", "SUCCESS"),
            (result.run_id, "2016-04-london-outcomes.csv", "SUCCESS"),
        ]
        assert monthly_run(conn, result.run_id) == ("SUCCESS", True, None)


def test_unchanged_folder_gives_no_new_data_and_imports_nothing(settings: Settings):
    """E1-B: a file whose checksum is the active import of its type and month (K1.2) is not
    a candidate. NO_NEW_DATA proves that the monthly check happened (N3.5)."""
    street(incoming(settings), "2016-03", ["a1"])
    run_monthly(settings)

    second = run_monthly(settings)

    assert (second.status, second.imports) == ("NO_NEW_DATA", [])
    with db.connect(settings) as conn:
        assert [r[0] for r in runs(conn)] == [second.run_id - 1]
        assert monthly_run(conn, second.run_id) == ("NO_NEW_DATA", True, None)


def test_empty_folder_gives_no_new_data(settings: Settings):
    incoming(settings).mkdir()

    result = run_monthly(settings)

    assert (result.status, result.imports) == ("NO_NEW_DATA", [])


def test_changed_file_of_a_loaded_month_is_imported_again(settings: Settings):
    """N3.3: a new version of a loaded month replaces it."""
    street(incoming(settings), "2016-03", ["a1"])
    run_monthly(settings)
    street(incoming(settings), "2016-03", ["c3"])

    result = run_monthly(settings)

    assert [(r.status) for r in result.imports] == ["SUCCESS"]
    with db.connect(settings) as conn:
        assert conn.execute("SELECT crime_id FROM crime").fetchall() == [("c3",)]


def test_failed_file_does_not_stop_the_others_and_gets_a_new_chance(settings: Settings):
    """N3.5: the run is FAILED, the other files are loaded, and the next run tries only the
    failed file again, because it has no successful import."""
    folder = incoming(settings)
    write(folder / "2016-03-london-street.csv", [STREET_HEADER])  # K2.4: header only
    outcomes(folder, "2016-03", ["a1"])

    first = run_monthly(settings)
    again = run_monthly(settings)  # unchanged: the failed file is tried again, it may be transient
    street(folder, "2016-03", ["a1"])  # the corrected delivery
    fixed = run_monthly(settings)

    assert first.status == "FAILED"
    assert [r.status for r in first.imports] == ["FAILED", "SUCCESS"]
    assert [r.status for r in again.imports] == ["FAILED"]
    assert fixed.status == "SUCCESS"
    with db.connect(settings) as conn:
        assert runs(conn)[2:] == [
            (again.run_id, "2016-03-london-street.csv", "FAILED"),
            (fixed.run_id, "2016-03-london-street.csv", "SUCCESS"),
        ]
        assert monthly_run(conn, first.run_id) == ("FAILED", True, None)


def test_only_visible_csv_files_are_read_and_a_bad_name_fails_without_stopping_the_run(
    settings: Settings,
):
    """C30 (user decision): only visible .csv files are files of the source. A CSV whose name
    has no valid type and month cannot be checked against the active imports, so it goes to
    the import and fails there (K1.3) with the reason; the next file is still imported."""
    folder = incoming(settings)
    write(folder / "2016-13-london-street.csv", [STREET_HEADER])  # month 13: K1.3
    write(folder / "notes.csv", ["something"])
    write(folder / "notes.txt", ["not a csv"])
    write(folder / ".hidden.csv", ["hidden"])
    write(folder / ".DS_Store", ["finder"])
    street(folder, "2016-03", ["a1"])

    result = run_monthly(settings)

    assert result.status == "FAILED"
    with db.connect(settings) as conn:
        assert [r[1:] for r in runs(conn)] == [
            ("2016-03-london-street.csv", "SUCCESS"),
            ("2016-13-london-street.csv", "FAILED"),
            ("notes.csv", "FAILED"),
        ]
        errors = conn.execute(
            "SELECT error_message FROM import_run WHERE status = 'FAILED' ORDER BY id"
        ).fetchall()
    assert [e[0].split(":")[0] for e in errors] == ["K1.3", "K1.3"]


def test_missing_input_folder_fails_the_run(settings: Settings):
    """A wrong DATA_DIR must not look like a month without new data."""
    result = run_monthly(settings)

    assert (result.status, result.imports) == ("FAILED", [])
    with db.connect(settings) as conn:
        status, finished, error = monthly_run(conn, result.run_id)
    assert (status, finished) == ("FAILED", True)
    assert error == f"input folder {incoming(settings)} does not exist"


def test_second_run_while_one_is_running_is_refused(settings: Settings):
    """N3.4 (3): two runs never import at the same time. The second one writes nothing."""
    street(incoming(settings), "2016-03", ["a1"])

    with exclusive(settings), pytest.raises(AlreadyRunning):
        run_monthly(settings)

    with db.connect(settings) as conn:
        assert conn.execute("SELECT count(*) FROM monthly_run").fetchone()[0] == 0
        assert runs(conn) == []


def test_manual_import_is_refused_during_a_run(settings: Settings):
    path = street(incoming(settings), "2016-03", ["a1"])

    with exclusive(settings):
        assert main(["import", str(path)]) == EXIT_FAILURE

    with db.connect(settings) as conn:
        assert runs(conn) == []


def test_rows_left_started_by_a_crash_are_closed_and_the_file_is_imported(settings: Settings):
    """D4-A leaves STARTED behind when the process dies. Under the lock no other run is
    active, so the next run marks those rows FAILED and the file is new again."""
    street(incoming(settings), "2016-03", ["a1"])
    with db.connect(settings) as conn:
        crashed = conn.execute(
            "INSERT INTO monthly_run (status) VALUES ('STARTED') RETURNING id"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO import_run (monthly_run_id, file_name, status) "
            "VALUES (%s, '2016-03-london-street.csv', 'STARTED')",
            (crashed,),
        )
        conn.commit()

    result = run_monthly(settings)

    assert result.status == "SUCCESS"
    message = "interrupted: still STARTED when a later run began"
    with db.connect(settings) as conn:
        assert monthly_run(conn, crashed) == ("FAILED", True, message)
        assert conn.execute(
            "SELECT status, finished_at IS NOT NULL, error_message FROM import_run "
            "WHERE monthly_run_id = %s", (crashed,)
        ).fetchall() == [("FAILED", True, message)]
        assert runs(conn)[1:] == [(result.run_id, "2016-03-london-street.csv", "SUCCESS")]


def test_cli_run_monthly_exits_with_1_only_when_the_run_failed(settings: Settings, monkeypatch):
    """Cron and Docker see a failed month in the exit code; NO_NEW_DATA is a normal result."""
    monkeypatch.setenv("DATA_DIR", str(settings.data_dir))
    street(incoming(settings), "2016-03", ["a1"])

    assert main(["run-monthly"]) == EXIT_OK
    assert main(["run-monthly"]) == EXIT_OK
    write(incoming(settings) / "2016-04-london-street.csv", [STREET_HEADER])
    assert main(["run-monthly"]) == EXIT_FAILURE

    with db.connect(settings) as conn:
        statuses = conn.execute("SELECT status FROM monthly_run ORDER BY id").fetchall()
    assert statuses == [("SUCCESS",), ("NO_NEW_DATA",), ("FAILED",)]


def test_scheduler_runs_once_for_a_due_month_and_catches_up_after_downtime(settings: Settings):
    """tick runs run-monthly when the latest due time has no run since it, so a scheduler
    that was down on the due day catches up when it starts; the next tick does nothing."""
    street(incoming(settings), "2016-03", ["a1"])
    now = datetime.now(UTC)
    settings = replace(settings, schedule_day=1, schedule_time=time(0, 0))

    first_wait = tick(settings, now)
    second_wait = tick(settings, now)

    with db.connect(settings) as conn:
        assert conn.execute("SELECT status FROM monthly_run").fetchall() == [("SUCCESS",)]
    assert 0 < second_wait <= 3600 and 0 < first_wait <= 3600


WRITES_UNDER_LOCK = """
    CREATE TABLE write_check (tbl text NOT NULL, holds_lock boolean NOT NULL);
    CREATE FUNCTION record_write_check() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        INSERT INTO write_check
        SELECT TG_TABLE_NAME, EXISTS (
            SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()
        );
        RETURN NEW;
    END $$;
    CREATE TRIGGER record_write_check BEFORE INSERT OR UPDATE ON monthly_run
        FOR EACH ROW EXECUTE FUNCTION record_write_check();
    CREATE TRIGGER record_write_check BEFORE INSERT OR UPDATE ON import_run
        FOR EACH ROW EXECUTE FUNCTION record_write_check();
    CREATE TRIGGER record_write_check BEFORE INSERT ON crime
        FOR EACH ROW EXECUTE FUNCTION record_write_check();
"""


def test_every_write_of_a_run_comes_from_the_session_that_holds_the_lock(settings: Settings):
    """C35-C36 (user decision): if the writes used another connection than the lock, a broken
    lock connection would let a new run start while the old one still writes."""
    street(incoming(settings), "2016-03", ["a1"])
    with db.connect(settings) as conn:
        conn.execute(WRITES_UNDER_LOCK)
        conn.commit()

    assert run_monthly(settings).status == "SUCCESS"

    with db.connect(settings) as conn:
        checks = conn.execute("SELECT tbl, holds_lock FROM write_check").fetchall()
    assert {tbl for tbl, _ in checks} == {"monthly_run", "import_run", "crime"}
    assert all(holds for _, holds in checks), checks


KILL_SESSION_ONCE = """
    CREATE SEQUENCE kill_once;
    CREATE FUNCTION kill_session_once() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        -- nextval is not rolled back, so only the first attempt loses its connection
        IF nextval('kill_once') = 1 THEN
            PERFORM pg_terminate_backend(pg_backend_pid());
        END IF;
        RETURN NEW;
    END $$;
    CREATE TRIGGER kill_session_once BEFORE INSERT ON crime
        FOR EACH ROW EXECUTE FUNCTION kill_session_once();
"""


def test_lost_connection_during_an_import_reaches_the_retry_of_the_run(settings: Settings):
    """C37 (user decision): a lost connection inside import_file is not a FAILED file but a
    transient failure: run-monthly is started again, closes what the broken attempt left
    STARTED and imports the file."""
    street(incoming(settings), "2016-03", ["a1"])
    with db.connect(settings) as conn:
        conn.execute(KILL_SESSION_ONCE)
        conn.commit()
    slept = []

    result = run_monthly_with_retry(settings, sleep=slept.append)

    assert (result.status, slept) == ("SUCCESS", [RETRY_DELAYS[0]])
    with db.connect(settings) as conn:
        assert conn.execute(
            "SELECT status, error_message FROM monthly_run ORDER BY id"
        ).fetchall() == [("FAILED", INTERRUPTED), ("SUCCESS", None)]
        assert [r[1:] for r in runs(conn)] == [
            ("2016-03-london-street.csv", "FAILED"),
            ("2016-03-london-street.csv", "SUCCESS"),
        ]
        assert conn.execute("SELECT crime_id FROM crime").fetchall() == [("a1",)]


def test_scheduler_retries_a_crashed_run_but_not_a_finished_run_with_failed_files(
    settings: Settings,
):
    """C40 (user decision): a month is checked once a run has finished, even if a file needs
    fixing. A run that died (STARTED, later closed as interrupted) leaves the month due."""
    settings = replace(settings, schedule_day=1, schedule_time=time(0, 0))
    now = datetime.now(UTC)
    with db.connect(settings) as conn:
        conn.execute("INSERT INTO monthly_run (status) VALUES ('STARTED')")  # crashed run
        conn.commit()
    write(incoming(settings) / "2016-03-london-street.csv", [STREET_HEADER])  # K2.4: FAILED

    tick(settings, now)  # due: the crashed run does not count
    tick(settings, now)  # not due: the run finished, its file needs fixing

    with db.connect(settings) as conn:
        assert conn.execute(
            "SELECT status, error_message FROM monthly_run ORDER BY id"
        ).fetchall() == [("FAILED", INTERRUPTED), ("FAILED", None)]
