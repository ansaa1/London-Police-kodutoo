"""Importing one monthly file on a fresh test database: the status and data changes for one monthly file.

Needs `docker compose up -d db` and a .env.
"""

import hashlib
from datetime import date
from pathlib import Path

import psycopg
import pytest

from crime_pipeline import db
from crime_pipeline.cli import EXIT_FAILURE, main
from crime_pipeline.config import Settings
from crime_pipeline.importer import ImportResult, import_locked
from crime_pipeline.lock import exclusive

pytestmark = pytest.mark.integration

STREET_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Crime type,Last outcome category,Context"
)
MARCH = date(2016, 3, 1)


def street_row(
    crime_id: str,
    crime_type: str = "Burglary",
    month: str = "2016-03",
    lsoa_code: str = "E01000001",
) -> str:
    return (
        f"{crime_id},{month},Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
        f"On or near Park Lane,{lsoa_code},Camden 001A,{crime_type},Under investigation,"
    )


def hex_id(n: int) -> str:
    return f"{n:064x}"


def write_march(folder: Path, rows: list[str]) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / "2016-03-london-street.csv"
    path.write_text("\n".join([STREET_HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def import_file(settings: Settings, path: Path) -> ImportResult:
    """Import one file the way the import command does: under the lock."""
    with exclusive(settings) as conn:
        return import_locked(conn, path)


@pytest.fixture
def database(fresh_database: Settings) -> Settings:
    """A fresh test database with the schema."""
    with db.connect(fresh_database) as conn:
        db.apply_sql_files(conn, fresh_database.sql_dir)
    return fresh_database


def crimes(conn: psycopg.Connection) -> list[tuple]:
    return conn.execute(
        "SELECT id, import_run_id, crime_id, month, police_force, lsoa_code, lsoa_name, crime_type "
        "FROM crime ORDER BY id"
    ).fetchall()


def import_run(conn: psycopg.Connection, run_id: int) -> dict:
    cur = conn.execute("SELECT * FROM import_run WHERE id = %s", (run_id,))
    names = [c.name for c in cur.description]
    return dict(zip(names, cur.fetchone()))


def test_valid_month_is_loaded_with_its_counts(database: Settings, tmp_path: Path):
    path = write_march(
        tmp_path, [street_row("a1"), street_row("a1"), street_row("", "Anti-social behaviour")]
    )

    result = import_file(database, path)

    assert result.status == "SUCCESS"
    with db.connect(database) as conn:
        assert [row[1:] for row in crimes(conn)] == [
            (result.run_id, "a1", MARCH, "Metropolitan Police Service", "E01000001",
             "Camden 001A", "Burglary"),
        ]
        run = import_run(conn, result.run_id)
    assert run["status"] == "SUCCESS"
    assert (run["file_type"], run["period"], run["file_name"]) == (
        "street", MARCH, "2016-03-london-street.csv",
    )
    assert run["file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert run["file_size_bytes"] == path.stat().st_size
    assert (run["rows_read"], run["rows_asb"], run["rows_rejected"],
            run["rows_duplicates_removed"], run["rows_loaded"]) == (3, 1, 0, 1, 1)
    assert run["finished_at"] is not None


def test_same_file_again_is_skipped(database: Settings, tmp_path: Path):
    """same_content_already_loaded: the same content is already the active import of this type and period."""
    path = write_march(tmp_path, [street_row("a1"), street_row("b2")])
    first = import_file(database, path)
    with db.connect(database) as conn:
        before = crimes(conn)

    second = import_file(database, path)

    assert (first.status, second.status) == ("SUCCESS", "SKIPPED")
    with db.connect(database) as conn:
        assert crimes(conn) == before
        run = import_run(conn, second.run_id)
    assert run["status"] == "SKIPPED"
    assert run["file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert run["finished_at"] is not None


def test_changed_file_for_the_same_month_replaces_the_period(database: Settings, tmp_path: Path):
    import_file(database, write_march(tmp_path / "first", [street_row("a1"), street_row("b2")]))

    second = import_file(database, write_march(tmp_path / "second", [street_row("c3")]))

    assert second.status == "SUCCESS"
    with db.connect(database) as conn:
        assert [(row[1], row[2]) for row in crimes(conn)] == [(second.run_id, "c3")]


def test_much_smaller_file_fails_and_keeps_the_loaded_month(database: Settings, tmp_path: Path):
    """sharp_drop_in_rows: a well-formed file with fewer than 50% of the rows of the active
    import of its month is stopped before the old rows are deleted, so the month and the
    year-over-year data mart stay as they were."""
    import_file(database, write_march(tmp_path / "full", [street_row(hex_id(i)) for i in range(10)]))
    with db.connect(database) as conn:
        before = crimes(conn)
        mart_before = conn.execute("SELECT * FROM mart_2_year_over_year").fetchall()
        active_id = conn.execute("SELECT max(id) FROM import_run").fetchone()[0]

    result = import_file(database, write_march(tmp_path / "cut", [street_row(hex_id(i)) for i in range(4)]))

    assert result.status == "FAILED"
    assert result.error == (
        f"4 rows to load, fewer than 50% of the 10 rows of the active street import of 2016-03 "
        f"(import {active_id}); the loaded month is kept, check the source file"
    )
    with db.connect(database) as conn:
        assert crimes(conn) == before
        assert conn.execute("SELECT * FROM mart_2_year_over_year").fetchall() == mart_before
        assert conn.execute(
            "SELECT check_id, severity FROM quality_count WHERE import_run_id = %s AND severity = 'FATAL'",
            (result.run_id,),
        ).fetchall() == [("sharp_drop_in_rows", "FATAL")]


def test_file_with_half_of_the_rows_of_the_active_import_is_loaded(database: Settings, tmp_path: Path):
    """Exactly 50% of the earlier row count is allowed."""
    import_file(database, write_march(tmp_path / "full", [street_row(hex_id(i)) for i in range(10)]))

    result = import_file(database, write_march(tmp_path / "half", [street_row(hex_id(i)) for i in range(5)]))

    assert result.status == "SUCCESS"
    with db.connect(database) as conn:
        assert len(crimes(conn)) == 5


def test_earlier_content_delivered_again_replaces_the_newer_one(database: Settings, tmp_path: Path):
    """Delivering A, then B, then A again leaves exactly the rows
    of A. same_content_already_loaded skips only content that is *actively* loaded, not any content seen before."""
    first = write_march(tmp_path / "a", [street_row("a1"), street_row("a2", "Robbery")])
    import_file(database, first)
    with db.connect(database) as conn:
        rows_of_a = [row[2:] for row in crimes(conn)]
    import_file(database, write_march(tmp_path / "b", [street_row("b1")]))

    again = import_file(database, first)

    assert again.status == "SUCCESS"
    with db.connect(database) as conn:
        assert [row[2:] for row in crimes(conn)] == rows_of_a   # same values, new surrogate keys
        assert {row[1] for row in crimes(conn)} == {again.run_id}


def test_file_rejected_before_loading_fails_and_keeps_the_period(
    database: Settings, tmp_path: Path
):
    """unexpected_header FATAL: the run is FAILED with the reason, the loaded period is untouched."""
    import_file(database, write_march(tmp_path / "first", [street_row("a1")]))
    with db.connect(database) as conn:
        before = crimes(conn)
    broken = tmp_path / "second" / "2016-03-london-street.csv"
    broken.parent.mkdir()
    swapped = STREET_HEADER.replace("Crime ID,Month", "Month,Crime ID", 1)
    broken.write_text(f"{swapped}\n{street_row('b2')}\n", encoding="utf-8")

    result = import_file(database, broken)

    assert result.status == "FAILED"
    with db.connect(database) as conn:
        assert crimes(conn) == before
        run = import_run(conn, result.run_id)
    assert run["status"] == "FAILED"
    assert run["error_message"].startswith("header ")
    assert run["finished_at"] is not None


FAIL_ON_INSERT = """
    CREATE FUNCTION fail_crime_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'injected failure: % rows of month % left',
            (SELECT count(*) FROM crime WHERE month = NEW.month), NEW.month;
    END $$;
    CREATE TRIGGER fail_crime_insert BEFORE INSERT ON crime
        FOR EACH ROW EXECUTE FUNCTION fail_crime_insert();
"""


def test_failure_after_delete_rolls_back_to_the_previous_import(database: Settings, tmp_path: Path):
    """A trigger fails the first row COPY inserts, after the DELETE of the period.
    The message shows the DELETE had run (0 rows left); the rollback must bring back
    exactly the previous import's rows, compared by value, not by count."""
    first = import_file(
        database, write_march(tmp_path / "first", [street_row("a1"), street_row("b2")])
    )
    with db.connect(database) as conn:
        before = crimes(conn)
        conn.execute(FAIL_ON_INSERT)
        conn.commit()

    result = import_file(database, write_march(tmp_path / "second", [street_row("c3")]))

    assert result.status == "FAILED"
    with db.connect(database) as conn:
        after = crimes(conn)
        run = import_run(conn, result.run_id)
    assert run["status"] == "FAILED"
    first_line, *context = run["error_message"].splitlines()
    assert first_line == "RaiseException: injected failure: 0 rows of month 2016-03-01 left"
    assert any(line.startswith("COPY crime, line 1:") for line in context)
    assert after == before
    assert {row[1] for row in after} == {first.run_id}


def test_cli_imports_every_file_and_fails_if_one_failed(database: Settings, tmp_path: Path):
    good = write_march(tmp_path / "good", [street_row("a1")])
    bad = tmp_path / "bad" / "london-street.csv"  # unrecognized_file_name: no period in the name
    bad.parent.mkdir()
    bad.write_text(f"{STREET_HEADER}\n{street_row('b2')}\n", encoding="utf-8")

    assert main(["import", str(bad), str(good)]) == EXIT_FAILURE

    with db.connect(database) as conn:
        assert [row[2] for row in crimes(conn)] == ["a1"]
        statuses = conn.execute("SELECT file_name, status FROM import_run ORDER BY id").fetchall()
    assert statuses == [("london-street.csv", "FAILED"), ("2016-03-london-street.csv", "SUCCESS")]


CHECKPOINT_DURING_COPY = """
    CREATE TABLE copy_checkpoint (at timestamptz NOT NULL);
    CREATE FUNCTION record_copy_checkpoint() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        PERFORM pg_sleep(0.05);
        INSERT INTO copy_checkpoint VALUES (clock_timestamp());
        RETURN NEW;
    END $$;
    CREATE TRIGGER record_copy_checkpoint BEFORE INSERT ON crime
        FOR EACH ROW EXECUTE FUNCTION record_copy_checkpoint();
"""


def test_finished_at_includes_the_time_of_delete_and_copy(database: Settings, tmp_path: Path):
    """A trigger records a checkpoint during COPY after a short delay. finished_at must not be
    earlier: with now() it would be the start of the data transaction."""
    with db.connect(database) as conn:
        conn.execute(CHECKPOINT_DURING_COPY)
        conn.commit()

    result = import_file(database, write_march(tmp_path, [street_row("a1")]))

    assert result.status == "SUCCESS"
    with db.connect(database) as conn:
        checkpoint = conn.execute("SELECT max(at) FROM copy_checkpoint").fetchone()[0]
        run = import_run(conn, result.run_id)
    assert checkpoint is not None
    assert run["finished_at"] >= checkpoint


OUTCOMES_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Outcome type"
)


def write_outcomes(folder: Path, crime_ids: list[str]) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / "2016-03-london-outcomes.csv"
    rows = [
        f"{i},2016-03,Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
        f"On or near Park Lane,E01000001,Camden 001A,Suspect charged"
        for i in crime_ids
    ]
    path.write_text("\n".join([OUTCOMES_HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def test_outcomes_replace_only_the_outcomes_of_the_period(database: Settings, tmp_path: Path):
    street = import_file(database, write_march(tmp_path / "street", [street_row("a1")]))
    import_file(database, write_outcomes(tmp_path / "first", ["a1", "a1"]))

    second = import_file(database, write_outcomes(tmp_path / "second", ["b2"]))

    assert second.status == "SUCCESS"
    with db.connect(database) as conn:
        outcomes = conn.execute(
            "SELECT import_run_id, crime_id, month, outcome_type FROM outcome ORDER BY id"
        ).fetchall()
        assert [(row[1], row[2]) for row in crimes(conn)] == [(street.run_id, "a1")]
        assert import_run(conn, second.run_id)["file_type"] == "outcomes"
    assert outcomes == [(second.run_id, "b2", MARCH, "Suspect charged")]


SEARCH_HEADER = (
    "Type,Date,Part of a policing operation,Policing operation,Latitude,Longitude,Gender,"
    "Age range,Self-defined ethnicity,Officer-defined ethnicity,Legislation,Object of search,"
    "Outcome,Outcome linked to object of search,Removal of more than just outer clothing"
)


def test_stop_and_search_file_is_loaded_as_stop_search(database: Settings, tmp_path: Path):
    """unrecognized_file_name: the file name says stop-and-search, the database type is stop_search."""
    path = tmp_path / "2016-03-london-stop-and-search.csv"
    row = (
        "Person search,2016-03-02T10:00:00+00:00,False,,51.5,-0.1,Male,18-24,,White,"
        "Misuse of Drugs Act 1971 (section 23),,Suspect arrested,True,False"
    )
    path.write_text(f"{SEARCH_HEADER}\n{row}\n", encoding="utf-8")

    result = import_file(database, path)

    assert result.status == "SUCCESS"
    with db.connect(database) as conn:
        searches = conn.execute(
            "SELECT import_run_id, period, object_of_search, outcome FROM stop_search"
        ).fetchall()
        assert import_run(conn, result.run_id)["file_type"] == "stop_search"
    assert searches == [(result.run_id, MARCH, None, "Suspect arrested")]


@pytest.mark.parametrize("content", [None, b""], ids=["missing file", "empty file"])
def test_missing_or_empty_file_fails(database: Settings, tmp_path: Path, content):
    """file_missing_or_empty FATAL: the file exists and is larger than 0 bytes."""
    path = tmp_path / "2016-03-london-street.csv"
    if content is not None:
        path.write_bytes(content)

    result = import_file(database, path)

    assert result.status == "FAILED"
    assert result.error.startswith("file ")


def quality(conn: psycopg.Connection, run_id: int) -> tuple[set, list]:
    counts = set(conn.execute(
        "SELECT check_id, severity, count FROM quality_count WHERE import_run_id = %s", (run_id,)
    ).fetchall())
    examples = conn.execute(
        "SELECT check_id, severity, line_number, column_name, value FROM quality_example "
        "WHERE import_run_id = %s ORDER BY check_id, line_number", (run_id,)
    ).fetchall()
    return counts, examples


def test_successful_import_logs_every_check_with_its_examples(database: Settings, tmp_path: Path):
    """Keep every rejected row and up to five examples per warning or fix."""
    rows = [
        street_row(hex_id(2), month="2016-04"),                 # 2 invalid_month
        *[street_row("") for _ in range(6)],                     # 3-8 missing_crime_id
        street_row(hex_id(9), lsoa_code="X123"),                 # 9 invalid_lsoa_code
        *[street_row("", "Anti-social behaviour")] * 7,          # 10-16 asb_not_loaded
        *[street_row(hex_id(100 + i)) for i in range(92)],
    ]

    result = import_file(database, write_march(tmp_path, rows))

    assert result.status == "SUCCESS"
    with db.connect(database) as conn:
        counts, examples = quality(conn, result.run_id)
    assert counts == {
        ("asb_not_loaded", "INFO", 7), ("missing_crime_id", "WARN", 6),
        ("invalid_month", "REJECT", 1), ("invalid_lsoa_code", "FIX", 1),
    }
    assert examples == [
        ("invalid_lsoa_code", "FIX", 9, "LSOA code", "X123"),
        ("invalid_month", "REJECT", 2, "Month", "2016-04"),
        ("missing_crime_id", "WARN", 3, "Crime ID", ""),
        ("missing_crime_id", "WARN", 4, "Crime ID", ""),
        ("missing_crime_id", "WARN", 5, "Crime ID", ""),
        ("missing_crime_id", "WARN", 6, "Crime ID", ""),
        ("missing_crime_id", "WARN", 7, "Crime ID", ""),
    ]


def test_failed_import_logs_counts_examples_and_the_fatal_check(database: Settings, tmp_path: Path):
    """Too many rejected rows: the run fails; the findings so far are logged with up to 5
    examples per check, and the check that stopped the file is logged as FATAL."""
    rows = [
        street_row(hex_id(2), month="2016-04"),                 # 2 invalid_month
        street_row(hex_id(3), month=""),                        # 3 invalid_month
        *[street_row("") for _ in range(6)],                     # 4-9 missing_crime_id
        *[street_row(hex_id(100 + i)) for i in range(92)],
    ]

    result = import_file(database, write_march(tmp_path, rows))

    assert result.status == "FAILED"
    with db.connect(database) as conn:
        counts, examples = quality(conn, result.run_id)
        assert crimes(conn) == []
    assert counts == {
        ("missing_crime_id", "WARN", 6), ("invalid_month", "REJECT", 2),
        ("too_many_rejected_rows", "FATAL", 1),
    }
    assert [(e[0], e[2]) for e in examples] == [
        ("invalid_month", 2), ("invalid_month", 3),
        ("missing_crime_id", 4), ("missing_crime_id", 5), ("missing_crime_id", 6),
        ("missing_crime_id", 7), ("missing_crime_id", 8),
        ("too_many_rejected_rows", None),
    ]


def test_file_check_failure_logs_only_the_fatal_check(database: Settings, tmp_path: Path):
    path = tmp_path / "2016-03-london-street.csv"
    swapped = STREET_HEADER.replace("Crime ID,Month", "Month,Crime ID", 1)
    path.write_text(f"{swapped}\n{street_row('a1')}\n", encoding="utf-8")

    result = import_file(database, path)

    with db.connect(database) as conn:
        counts, examples = quality(conn, result.run_id)
    assert counts == {("unexpected_header", "FATAL", 1)}
    assert examples == [("unexpected_header", "FATAL", None, None, None)]


BREAK_BALANCE_ON_SUCCESS = """
    CREATE FUNCTION break_balance() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        NEW.rows_loaded := NEW.rows_loaded + 1;
        RETURN NEW;
    END $$;
    CREATE TRIGGER break_balance BEFORE UPDATE ON import_run
        FOR EACH ROW WHEN (NEW.status = 'SUCCESS') EXECUTE FUNCTION break_balance();
"""


def test_broken_balance_rolls_back_the_whole_import(database: Settings, tmp_path: Path):
    """row_balance: the CHECK on SUCCESS is the guard; breaking it must undo data and quality log."""
    with db.connect(database) as conn:
        conn.execute(BREAK_BALANCE_ON_SUCCESS)
        conn.commit()

    result = import_file(
        database, write_march(tmp_path, [street_row("a1"), street_row("", "Anti-social behaviour")])
    )

    assert result.status == "FAILED"
    assert "import_run_balance_check" in result.error
    with db.connect(database) as conn:
        assert crimes(conn) == []
        assert quality(conn, result.run_id) == (set(), [])


def test_outcomes_are_imported_although_the_street_file_of_the_month_failed(
    database: Settings, tmp_path: Path
):
    """An outcome file can load even if the crime file for its month fails."""
    broken = tmp_path / "street" / "2016-03-london-street.csv"
    broken.parent.mkdir()
    broken.write_text(f"{STREET_HEADER}\n", encoding="utf-8")  # no_records: header only

    street = import_file(database, broken)
    outcomes = import_file(database, write_outcomes(tmp_path / "outcomes", [hex_id(1)]))

    assert (street.status, outcomes.status) == ("FAILED", "SUCCESS")
    with db.connect(database) as conn:
        assert conn.execute("SELECT crime_id FROM outcome").fetchall() == [(hex_id(1),)]
