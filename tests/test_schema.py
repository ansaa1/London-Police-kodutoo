"""init-db on a fresh, empty test database (needs `docker compose up -d db` and a .env).

1. Run init-db on an empty database.
2. Change one mapping, as an analyst might do later.
3. Run init-db again: the schema (keys, constraints, indexes, views) and the seed rows
   must be unchanged, and the changed mapping must survive.
"""

import psycopg
import pytest

from crime_pipeline import db
from crime_pipeline.cli import EXIT_OK, main
from crime_pipeline.config import Settings

pytestmark = pytest.mark.integration

SEED_COUNTS = {"crime_type": 13, "outcome_type": 23, "search_outcome": 8}

SCHEMA_SNAPSHOT = """
    SELECT 'column', table_name || '.' || column_name || ' ' || data_type || ' ' || is_nullable
    FROM information_schema.columns WHERE table_schema = 'public'
    UNION ALL
    SELECT 'constraint', conrelid::regclass || '.' || conname || ' ' || pg_get_constraintdef(oid)
    FROM pg_constraint WHERE connamespace = 'public'::regnamespace
    UNION ALL
    SELECT 'index', indexdef FROM pg_indexes WHERE schemaname = 'public'
    UNION ALL
    SELECT 'view', table_name FROM information_schema.views WHERE table_schema = 'public'
    ORDER BY 1, 2
"""


def snapshot(conn: psycopg.Connection) -> list[tuple[str, str]]:
    return conn.execute(SCHEMA_SNAPSHOT).fetchall()


def seed_counts(conn: psycopg.Connection) -> dict[str, int]:
    return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in SEED_COUNTS}


def category(conn: psycopg.Connection, outcome_type: str) -> str:
    return conn.execute(
        "SELECT category FROM outcome_type WHERE outcome_type = %s", (outcome_type,)
    ).fetchone()[0]


def test_init_db_twice_keeps_schema_seeds_and_later_changes(fresh_database: Settings):
    assert main(["init-db"]) == EXIT_OK
    with db.connect(fresh_database, autocommit=True) as conn:
        schema_before = snapshot(conn)
        assert seed_counts(conn) == SEED_COUNTS
        conn.execute(
            "UPDATE outcome_type SET category = 'other' "
            "WHERE outcome_type = 'Defendant sent to Crown Court'"
        )

    assert main(["init-db"]) == EXIT_OK
    with db.connect(fresh_database, autocommit=True) as conn:
        assert snapshot(conn) == schema_before
        assert seed_counts(conn) == SEED_COUNTS
        assert category(conn, "Defendant sent to Crown Court") == "other"
        assert category(conn, "Suspect charged") == "charged"


SUCCESS_RUN = """
    INSERT INTO import_run (file_type, period, file_name, file_sha256, status,
                            rows_read, rows_asb, rows_rejected, rows_duplicates_removed, rows_loaded)
    VALUES ('outcomes', '2016-03-01', 'x.csv', repeat('a', 64), 'SUCCESS', %s, %s, %s, %s, %s)
"""


def test_success_needs_all_counters_and_balance(fresh_database: Settings):
    """row_balance in the database: a missing counter must not slip through as UNKNOWN."""
    assert main(["init-db"]) == EXIT_OK
    with db.connect(fresh_database, autocommit=True) as conn:
        conn.execute(SUCCESS_RUN, (10, 0, 1, 0, 9))  # a group that does not occur is 0
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(SUCCESS_RUN, (10, None, 1, 0, 9))
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(SUCCESS_RUN, (10, 0, 1, 0, 8))


def test_composite_key_rejects_row_from_another_period(fresh_database: Settings):
    """The database refuses a data row whose month differs from its import's period."""
    assert main(["init-db"]) == EXIT_OK
    with db.connect(fresh_database, autocommit=True) as conn:
        run_id = conn.execute(
            "INSERT INTO import_run (file_type, period, file_name, status) "
            "VALUES ('street', '2016-03-01', 'x.csv', 'STARTED') RETURNING id"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO crime (import_run_id, month) VALUES (%s, '2016-03-01')", (run_id,)
        )
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO crime (import_run_id, month) VALUES (%s, '2016-04-01')", (run_id,)
            )
