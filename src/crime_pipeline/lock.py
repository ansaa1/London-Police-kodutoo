"""Serialize manual and scheduled imports with a PostgreSQL advisory lock.

The session holding the lock also performs the writes. If that connection drops,
the lock is released and the old import can no longer write.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from crime_pipeline import db
from crime_pipeline.config import Settings

log = logging.getLogger(__name__)

LOCK_KEY = 2026_12_06  # any constant shared by every writer of this database

INTERRUPTED = "interrupted: the process stopped before it finished"


class AlreadyRunning(Exception):
    """Another run or import holds the lock."""


@contextmanager
def exclusive(settings: Settings) -> Iterator[psycopg.Connection]:
    """Yield an autocommit session that holds the lock; write everything through it.
    Raises AlreadyRunning at once if the lock is taken (no waiting).

    With the lock taken no other run is active, so rows still STARTED belong to a run that
    died. They are marked FAILED before the new import starts."""
    with db.connect(settings, autocommit=True) as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
            raise AlreadyRunning("another run-monthly or import is running on this database")
        _close_interrupted(conn)
        yield conn
    # Closing the connection releases the lock, also when the block raised.


def _close_interrupted(conn: psycopg.Connection) -> None:
    with conn.transaction():
        imports = conn.execute(
            "UPDATE import_run SET status = 'FAILED', finished_at = clock_timestamp(), "
            "error_message = %s WHERE status = 'STARTED'",
            (INTERRUPTED,),
        ).rowcount
        runs = conn.execute(
            "UPDATE monthly_run SET status = 'FAILED', finished_at = clock_timestamp(), "
            "error_message = %s WHERE status = 'STARTED'",
            (INTERRUPTED,),
        ).rowcount
    if imports or runs:
        log.warning("closed %d import(s) and %d run(s) left STARTED by a crash", imports, runs)
