"""Import report (N4): the report views and the report command.

Needs `docker compose up -d db` and a .env.
"""

from dataclasses import replace
from datetime import date
from pathlib import Path

import psycopg
import pytest

from crime_pipeline import db
from crime_pipeline.cli import EXIT_FAILURE, EXIT_OK, EXIT_REPORT_FAILED, main
from crime_pipeline.config import Settings
from crime_pipeline.importer import ImportResult, import_locked
from crime_pipeline.lock import exclusive
from crime_pipeline.monthly import run_monthly

pytestmark = pytest.mark.integration

STREET_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Crime type,Last outcome category,Context"
)
OUTCOMES_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Outcome type"
)
MARCH = date(2016, 3, 1)


def street_row(crime_id: str, month: str = "2016-03", lsoa_name: str = "Camden 001A") -> str:
    return (
        f"{crime_id},{month},Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
        f"On or near Park Lane,E01000001,{lsoa_name},Burglary,Under investigation,"
    )


def write(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def street(folder: Path, rows: list[str], month: str = "2016-03") -> Path:
    return write(folder / f"{month}-london-street.csv", [STREET_HEADER, *rows])


def outcomes(folder: Path, crime_ids: list[str], month: str = "2016-03") -> Path:
    rows = [
        f"{i},{month},Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
        f"On or near Park Lane,E01000001,Camden 001A,Suspect charged"
        for i in crime_ids
    ]
    return write(folder / f"{month}-london-outcomes.csv", [OUTCOMES_HEADER, *rows])


def import_file(settings: Settings, path: Path) -> ImportResult:
    """Import one file the way the import command does: under the lock."""
    with exclusive(settings) as conn:
        return import_locked(conn, path)


@pytest.fixture
def settings(fresh_database: Settings, tmp_path: Path) -> Settings:
    """A fresh test database with the schema; DATA_DIR is a temporary folder."""
    with db.connect(fresh_database) as conn:
        db.apply_sql_files(conn, fresh_database.sql_dir)
    return replace(fresh_database, data_dir=tmp_path)


def view(conn: psycopg.Connection, sql: str, *params) -> list[dict]:
    cur = conn.execute(sql, params)
    names = [c.name for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


# Report views


def test_import_history_of_a_month_marks_the_active_import_and_replacements(
    settings: Settings, tmp_path: Path
):
    """Every attempt is a row. Active is the latest SUCCESS of the file
    type and month; a later FAILED or SKIPPED attempt does not change it. "Replaced" is true
    for a SUCCESS that replaced an earlier SUCCESS of the same type and month."""
    first = import_file(settings, street(tmp_path / "1", [street_row("a1"), street_row("b2")]))
    skipped = import_file(settings, street(tmp_path / "1", [street_row("a1"), street_row("b2")]))
    second = import_file(settings, street(tmp_path / "2", [street_row("c3")]))
    failed = import_file(settings, street(tmp_path / "3", []))  # no_records: header only

    with db.connect(settings) as conn:
        rows = view(
            conn,
            "SELECT import_run_id, status, is_active, replaced_previous, rows_loaded, "
            "rows_in_table, rows_consistent FROM report_import "
            "WHERE data_month = %s AND file_type = 'street' ORDER BY import_run_id",
            MARCH,
        )

    assert [(r["import_run_id"], r["status"], r["is_active"], r["replaced_previous"])
            for r in rows] == [
        (first.run_id, "SUCCESS", False, False),
        (skipped.run_id, "SKIPPED", False, False),
        (second.run_id, "SUCCESS", True, True),
        (failed.run_id, "FAILED", False, False),
    ]
    # Check consistency only for the active import. The rows of a replaced
    # import are deleted, so its rows_loaded is history, not today's row count.
    assert [(r["rows_loaded"], r["rows_in_table"], r["rows_consistent"]) for r in rows] == [
        (2, None, None), (None, None, None), (1, 1, True), (None, None, None),
    ]


def test_consistency_check_finds_a_table_that_differs_from_the_import_log(settings: Settings):
    imported = import_file(settings, street(settings.data_dir, [street_row("a1"), street_row("b2")]))
    with db.connect(settings) as conn:
        conn.execute("DELETE FROM crime WHERE crime_id = 'b2'")
        conn.commit()
        rows = view(
            conn,
            "SELECT rows_loaded, rows_in_table, rows_consistent FROM report_import "
            "WHERE import_run_id = %s",
            imported.run_id,
        )
    assert rows == [{"rows_loaded": 2, "rows_in_table": 1, "rows_consistent": False}]


def test_run_log_shows_each_run_with_files_by_status_and_the_loaded_volume(settings: Settings):
    """The run log includes runs with no new data and infrastructure failures. Volume
    counts only successful imports: a FAILED file loaded nothing."""
    street(settings.incoming_dir, [])  # no_records: FAILED
    outcomes(settings.incoming_dir, ["a1", "b2", "c3"])
    first = run_monthly(settings)
    second = run_monthly(settings)
    settings_without_input = replace(settings, data_dir=settings.data_dir / "missing")
    third = run_monthly(settings_without_input)

    with db.connect(settings) as conn:
        rows = view(
            conn,
            "SELECT run_id, status, files_total, files_success, files_skipped, files_failed, "
            "rows_read, rows_loaded, error_message FROM report_run ORDER BY run_id",
        )

    assert rows == [
        {"run_id": first.run_id, "status": "FAILED", "files_total": 2, "files_success": 1,
         "files_skipped": 0, "files_failed": 1, "rows_read": 3, "rows_loaded": 3,
         "error_message": None},
        {"run_id": second.run_id, "status": "FAILED", "files_total": 1, "files_success": 0,
         "files_skipped": 0, "files_failed": 1, "rows_read": 0, "rows_loaded": 0,
         "error_message": None},
        {"run_id": third.run_id, "status": "FAILED", "files_total": 0, "files_success": 0,
         "files_skipped": 0, "files_failed": 0, "rows_read": 0, "rows_loaded": 0,
         "error_message": f"input folder {settings.data_dir / 'missing' / 'incoming'} does not exist"},
    ]


def test_quality_views_carry_the_run_month_and_file_of_each_finding(settings: Settings):
    street(settings.incoming_dir, [street_row(f"{i:064x}", lsoa_name="Camdne 001A") for i in range(7)])
    result = run_monthly(settings)

    with db.connect(settings) as conn:
        counts = view(
            conn,
            "SELECT monthly_run_id, data_month, file_type, file_name, check_id, severity, count "
            "FROM report_quality",
        )
        examples = view(
            conn,
            "SELECT monthly_run_id, data_month, file_name, check_id, line_number, value "
            "FROM report_quality_example ORDER BY line_number",
        )

    assert counts == [
        {"monthly_run_id": result.run_id, "data_month": MARCH, "file_type": "street",
         "file_name": "2016-03-london-street.csv", "check_id": "unknown_area", "severity": "WARN",
         "count": 7},
    ]
    assert [(e["check_id"], e["line_number"], e["value"]) for e in examples] == [
        ("unknown_area", n, "Camdne 001A") for n in range(2, 7)
    ]
    assert {(e["monthly_run_id"], e["data_month"]) for e in examples} == {(result.run_id, MARCH)}


# Report command


def unknown_area_rows(start: int, n: int, month: str = "2016-03") -> list[str]:
    """unknown_area WARN: the area of the LSOA name is not known."""
    return [
        street_row(f"{i:064x}", month, lsoa_name="Camdne 001A") for i in range(start, start + n)
    ]


@pytest.fixture
def cli_env(settings: Settings, monkeypatch) -> Settings:
    monkeypatch.setenv("DATA_DIR", str(settings.data_dir))
    return settings


def test_month_report_is_printed_and_written_and_rebuilding_updates_the_same_file(
    cli_env: Settings, capsys
):
    first_import = import_file(cli_env, street(cli_env.data_dir / "1", [street_row("a1")]))

    assert main(["report", "--month", "2016-03"]) == EXIT_OK
    first = capsys.readouterr().out
    second_import = import_file(cli_env, street(cli_env.data_dir / "2", [street_row("b2")]))
    assert main(["report", "--month", "2016-03"]) == EXIT_OK
    second = capsys.readouterr().out

    reports = cli_env.data_dir / "reports"
    assert [p.name for p in reports.iterdir()] == ["month-2016-03.md"]
    assert (reports / "month-2016-03.md").read_text(encoding="utf-8") == second
    assert first.startswith("# Import report: data month 2016-03\n")
    def import_rows(report: str) -> list[str]:
        section = report.split("## Imports")[1].split("##")[0]
        return [line for line in section.splitlines() if line.startswith("| ")][1:]  # no header

    def starts(rows: list[str], prefixes: list[str]) -> bool:
        return len(rows) == len(prefixes) and all(map(str.startswith, rows, prefixes))

    line = "| {} | – | 2016-03-london-street.csv | SUCCESS | {} |"
    assert starts(import_rows(first), [line.format(first_import.run_id, "yes")])
    assert starts(import_rows(second), [
        line.format(first_import.run_id, "no"), line.format(second_import.run_id, "yes"),
    ])


def test_month_report_shows_history_quality_examples_and_consistency(cli_env: Settings, capsys):
    first = import_file(cli_env, street(cli_env.data_dir / "1", unknown_area_rows(0, 4)))
    second = import_file(cli_env, street(cli_env.data_dir / "2", unknown_area_rows(10, 4)))

    assert main(["report", "--month", "2016-03"]) == EXIT_OK
    out = capsys.readouterr().out

    # Imports: every attempt, the active one and the replacement marked.
    assert (f"| {first.run_id} | – | 2016-03-london-street.csv | SUCCESS | no | no "
            "| 4 | 0 | 0 | 0 | 4 | – | |") in out
    assert (f"| {second.run_id} | – | 2016-03-london-street.csv | SUCCESS | yes | yes "
            "| 4 | 0 | 0 | 0 | 4 | 4 | |") in out
    # Quality: cases per check and import; at most 5 examples per check in the whole report,
    # with the total number of cases.
    assert f"| {first.run_id} | 2016-03-london-street.csv | unknown_area | WARN | 4 |" in out
    assert f"| {second.run_id} | 2016-03-london-street.csv | unknown_area | WARN | 4 |" in out
    assert "unknown_area (WARN): 8 cases, 5 examples shown" in out
    assert out.count("| Camdne 001A |") == 5
    assert "Active imports: rows loaded = rows in the table (1 of 1 consistent)." in out


def test_month_report_notes_crimes_that_failed_while_outcomes_were_loaded(
    cli_env: Settings, capsys
):
    import_file(cli_env, street(cli_env.data_dir, []))  # no_records: FAILED
    import_file(cli_env, outcomes(cli_env.data_dir, ["a1"]))

    assert main(["report", "--month", "2016-03"]) == EXIT_OK
    out = capsys.readouterr().out

    assert ("- 2016-03: the latest street import FAILED, the crimes of this month are not "
            "loaded. Its outcomes are loaded") in out


def test_a_file_type_missing_after_the_previous_month_is_warned_about(cli_env: Settings, capsys):
    """Street and outcomes were loaded for February, only outcomes come for March: the run
    stays SUCCESS, and both reports warn about a possibly incomplete delivery. No warning for
    stop and search, which the previous month did not have either."""
    street(cli_env.incoming_dir, [street_row("a1", month="2016-02")], month="2016-02")
    outcomes(cli_env.incoming_dir, ["a1"], month="2016-02")
    assert main(["run-monthly"]) == EXIT_OK
    outcomes(cli_env.incoming_dir, ["a1"], month="2016-03")
    capsys.readouterr()

    assert main(["run-monthly"]) == EXIT_OK
    run = capsys.readouterr().out
    assert main(["report", "--month", "2016-03"]) == EXIT_OK
    month = capsys.readouterr().out

    warning = ("- 2016-03: no successful street import, although 2016-02 had one. "
               "The delivery may be incomplete.")
    assert "- Status: **SUCCESS**" in run
    assert warning in run and warning in month
    assert "stop_search" not in run.split("## Notes")[1].split("##")[0]


def test_month_report_names_an_import_whose_table_rows_differ(cli_env: Settings, capsys):
    imported = import_file(cli_env, street(cli_env.data_dir, [street_row("a1"), street_row("b2")]))
    with db.connect(cli_env) as conn:
        conn.execute("DELETE FROM crime WHERE crime_id = 'b2'")
        conn.commit()

    assert main(["report", "--month", "2016-03"]) == EXIT_OK
    out = capsys.readouterr().out

    assert "Active imports: rows loaded = rows in the table (0 of 1 consistent)." in out
    assert (f"- **Import {imported.run_id} (2016-03-london-street.csv): loaded 2, "
            "in the table 1.**") in out


def test_run_monthly_writes_a_run_report_also_for_failed_and_no_new_data_runs(
    cli_env: Settings, capsys
):
    """One summary per run: status, files per status, volume, quality and
    errors. NO_NEW_DATA and FAILED runs get a report too (the report is written after the result is saved)."""
    street(cli_env.incoming_dir, [])  # no_records: FAILED
    outcomes(cli_env.incoming_dir, ["a1", "b2"])

    assert main(["run-monthly"]) == EXIT_FAILURE
    failed_run = capsys.readouterr().out
    (cli_env.incoming_dir / "2016-03-london-street.csv").unlink()
    assert main(["run-monthly"]) == EXIT_OK
    no_new_data = capsys.readouterr().out

    reports = cli_env.data_dir / "reports"
    assert sorted(p.name for p in reports.iterdir()) == ["run-1.md", "run-2.md"]
    assert (reports / "run-1.md").read_text(encoding="utf-8") == failed_run
    assert failed_run.startswith("# Import report: run 1\n")
    assert "- Status: **FAILED**" in failed_run
    assert "| SUCCESS | 1 |\n| SKIPPED | 0 |\n| FAILED | 1 |\n| Total | 2 |" in failed_run
    # The column label states that the total covers successful imports.
    assert ("| File type | Files | Rows read by successful imports | ASB | Rejected | "
            "Duplicates removed | Loaded |") in failed_run
    assert "| outcomes | 1 | 2 | 0 | 0 | 0 | 2 |\n| Total | 1 | 2 | 0 | 0 | 0 | 2 |" in failed_run
    assert "| 2016-03-london-street.csv | 2016-03 | the file has a header but no records" in failed_run
    assert "- 2016-03: the latest street import FAILED" in failed_run
    assert "| no_records | FATAL | 1 |" in failed_run
    assert "- Status: **NO_NEW_DATA**" in no_new_data
    assert "Nothing was loaded." in no_new_data


def test_run_report_shows_at_most_five_examples_per_check_over_all_files(
    cli_env: Settings, capsys
):
    street(cli_env.incoming_dir, unknown_area_rows(0, 4), month="2016-03")
    street(cli_env.incoming_dir, unknown_area_rows(10, 4, "2016-04"), month="2016-04")

    assert main(["run-monthly"]) == EXIT_OK
    out = capsys.readouterr().out

    assert "| unknown_area | WARN | 8 |" in out
    assert "- unknown_area (WARN): 8 cases, 5 examples shown" in out
    assert out.count("| Camdne 001A |") == 5


def test_report_failure_is_shown_apart_and_the_run_keeps_its_result(
    cli_env: Settings, capsys
):
    """The report is built after the import result is saved; if the file
    cannot be written, that error is shown on its own and the data and status stay."""
    street(cli_env.incoming_dir, [street_row("a1")])
    (cli_env.data_dir / "reports").write_text("a file where the folder should be")

    assert main(["run-monthly"]) == EXIT_REPORT_FAILED

    with db.connect(cli_env) as conn:
        assert conn.execute("SELECT status FROM monthly_run").fetchall() == [("SUCCESS",)]
        assert conn.execute("SELECT crime_id FROM crime").fetchall() == [("a1",)]
    captured = capsys.readouterr()
    assert "monthly run 1: SUCCESS, but the run report could not be written" in captured.err
    assert captured.out == ""


@pytest.fixture
def unreadable_incoming(cli_env: Settings):
    """An input folder that exists but cannot be listed: run-monthly stops with an error
    after its monthly_run row is written."""
    street(cli_env.incoming_dir, [street_row("a1")])
    cli_env.incoming_dir.chmod(0)
    yield cli_env
    cli_env.incoming_dir.chmod(0o755)


def test_a_run_stopped_by_an_error_gets_its_report_and_keeps_its_error(
    unreadable_incoming: Settings, capsys
):
    """The run is saved as FAILED after the error and the database is
    reachable, so its run report is built. The original error and exit code 1 stay."""
    assert main(["run-monthly"]) == EXIT_FAILURE

    err = capsys.readouterr().err
    assert "run-monthly failed" in err
    assert "PermissionError" in err
    report = (unreadable_incoming.data_dir / "reports" / "run-1.md").read_text(encoding="utf-8")
    assert "- Status: **FAILED**" in report
    assert "- Run error: PermissionError: [Errno 13] Permission denied" in report


def test_a_stopped_run_whose_report_also_fails_keeps_its_own_error(
    unreadable_incoming: Settings, capsys
):
    (unreadable_incoming.data_dir / "reports").write_text("a file where the folder should be")

    assert main(["run-monthly"]) == EXIT_FAILURE

    err = capsys.readouterr().err
    assert "monthly run 1: FAILED, and the run report could not be written" in err
    assert "run-monthly failed" in err
    assert "PermissionError" in err
    with db.connect(unreadable_incoming) as conn:
        assert conn.execute("SELECT status FROM monthly_run").fetchall() == [("FAILED",)]


def test_run_report_can_be_built_again_and_an_unknown_run_fails(cli_env: Settings, capsys):
    street(cli_env.incoming_dir, [street_row("a1")])
    main(["run-monthly"])
    first = capsys.readouterr().out

    assert main(["report", "--run", "1"]) == EXIT_OK
    assert capsys.readouterr().out.split("\n", 3)[3] == first.split("\n", 3)[3]  # after "Created"
    assert main(["report", "--run", "99"]) == EXIT_FAILURE
