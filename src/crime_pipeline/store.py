"""Database reads and writes of one import. importer writes through it; monthly only uses
active_sha256 to find the new files.

Every function writes on the autocommit session that holds the lock (lock.exclusive).
STARTED and the file identity (type, period, checksum) are statements of their own and FAILED
is a transaction of its own after the rollback, so they survive a failed import. The period
is replaced in one explicit transaction together with SUCCESS.

finished_at is clock_timestamp(): now() is the start of the transaction, so the time of
DELETE and COPY would be missing from the duration of a successful import.
"""

from collections.abc import Iterable, Mapping, Set
from datetime import date

import psycopg

from crime_pipeline.validate import (
    CRIME_COLUMNS,
    OUTCOME_COLUMNS,
    STOP_SEARCH_COLUMNS,
    Counts,
    FileRejected,
    Finding,
    Source,
    Validated,
)

# File type -> table and its period column; the rows of validate come in the column order.
TARGETS = {
    "street": ("crime", "month", CRIME_COLUMNS),
    "outcomes": ("outcome", "month", OUTCOME_COLUMNS),
    "stop_search": ("stop_search", "period", STOP_SEARCH_COLUMNS),
}


def start_run(
    conn: psycopg.Connection, file_name: str, monthly_run_id: int | None = None
) -> int:
    return conn.execute(
        "INSERT INTO import_run (monthly_run_id, file_name, status) "
        "VALUES (%s, %s, 'STARTED') RETURNING id",
        (monthly_run_id, file_name),
    ).fetchone()[0]


def identify_run(
    conn: psycopg.Connection,
    run_id: int,
    file_type: str,
    period: date,
    sha256: str,
    size: int,
) -> None:
    """Store type, period and checksum. The composite foreign key needs the period before COPY."""
    conn.execute(
        "UPDATE import_run SET file_type = %s, period = %s, file_sha256 = %s, "
        "file_size_bytes = %s WHERE id = %s",
        (file_type, period, sha256, size, run_id),
    )


def active_sha256(conn: psycopg.Connection, file_type: str, period: date) -> str | None:
    """Checksum of the active import: the latest SUCCESS of this file type and period."""
    row = conn.execute(
        "SELECT file_sha256 FROM import_run WHERE file_type = %s AND period = %s "
        "AND status = 'SUCCESS' ORDER BY id DESC LIMIT 1",
        (file_type, period),
    ).fetchone()
    return row[0] if row else None


def active_import(conn: psycopg.Connection, file_type: str, period: date) -> tuple[int, int] | None:
    """Id and rows loaded of the active import (latest SUCCESS) of this file type and period."""
    return conn.execute(
        "SELECT id, rows_loaded FROM import_run WHERE file_type = %s AND period = %s "
        "AND status = 'SUCCESS' ORDER BY id DESC LIMIT 1",
        (file_type, period),
    ).fetchone()


def finish_run(
    conn: psycopg.Connection,
    run_id: int,
    status: str,
    error: str | None = None,
    counts: Counts | None = None,
    rejected: FileRejected | None = None,
) -> None:
    """End a run outside the data transaction: SKIPPED, or FAILED after the rollback with
    the reason and the counts known at the time of failure. For a FATAL check, the findings
    so far (up to 5 examples per check) and the FATAL check itself go to the quality log."""
    with conn.transaction():
        _finish(conn, run_id, status, error, counts)
        if rejected:
            examples = [
                (f.check_id, f.severity, e.line_number, e.column, e.value, e.reason)
                for f in rejected.findings.values() for e in f.examples
            ]
            examples.append((rejected.check_id, "FATAL", None, None, None, rejected.reason))
            fatal = Finding(rejected.check_id, "FATAL", 1, [])
            _write_quality(conn, run_id, [*rejected.findings.values(), fatal], examples)


def _finish(
    conn: psycopg.Connection, run_id: int, status: str, error: str | None, c: Counts | None
) -> None:
    conn.execute(
        "UPDATE import_run SET status = %s, finished_at = clock_timestamp(), error_message = %s, "
        "rows_read = %s, rows_asb = %s, rows_rejected = %s, rows_duplicates_removed = %s, "
        "rows_loaded = %s WHERE id = %s",
        (status, error,
         c and c.read, c and c.asb, c and c.rejected, c and c.duplicates_removed, c and c.loaded,
         run_id),
    )


def _write_quality(
    conn: psycopg.Connection, run_id: int, findings: Iterable[Finding], examples: list[tuple]
) -> None:
    """examples: (check_id, severity, line_number, column, value, reason)."""
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO quality_count (import_run_id, check_id, severity, count) "
            "VALUES (%s, %s, %s, %s)",
            [(run_id, f.check_id, f.severity, f.count) for f in findings],
        )
        cur.executemany(
            "INSERT INTO quality_example (import_run_id, check_id, severity, line_number, "
            "column_name, value, reason) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [(run_id, *example) for example in examples],
        )


def known_categories(conn: psycopg.Connection) -> Mapping[str, Set[str]]:
    """Known values of the mapping tables; other values are logged as unknown_category."""
    return {
        "crime_type": {row[0] for row in conn.execute("SELECT crime_type FROM crime_type")},
        "outcome_type": {row[0] for row in conn.execute("SELECT outcome_type FROM outcome_type")},
        "search_outcome": {row[0] for row in conn.execute("SELECT outcome FROM search_outcome")},
    }


def replace_period(
    conn: psycopg.Connection, run_id: int, source: Source, validated: Validated
) -> None:
    """Delete the period of this file type, copy the new rows and mark the run SUCCESS,
    in one transaction."""
    table, period_column, row_columns = TARGETS[source.file_type]
    counts = validated.counts
    with conn.transaction():
        conn.execute(f"DELETE FROM {table} WHERE {period_column} = %s", (source.period,))
        columns = ", ".join(("import_run_id", *row_columns))
        with conn.cursor().copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
            for row in validated.rows:
                copy.write_row((run_id, *row))
        # Keep every rejected row and up to five examples per warning or fix.
        examples = [
            (r.check_id, "REJECT", r.line_number, r.column, r.value, r.reason)
            for r in validated.rejected
        ] + [
            (f.check_id, f.severity, e.line_number, e.column, e.value, e.reason)
            for f in validated.findings.values() if f.severity in ("WARN", "FIX")
            for e in f.examples
        ]
        _write_quality(conn, run_id, validated.findings.values(), examples)
        conn.execute(
            "UPDATE import_run SET status = 'SUCCESS', finished_at = clock_timestamp(), "
            "rows_read = %s, rows_asb = %s, rows_rejected = %s, rows_duplicates_removed = %s, "
            "rows_loaded = %s "
            "WHERE id = %s",
            (counts.read, counts.asb, counts.rejected, counts.duplicates_removed, counts.loaded,
             run_id),
        )
