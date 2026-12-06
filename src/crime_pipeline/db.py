"""PostgreSQL connections and DDL runner."""

import logging
from pathlib import Path

import psycopg

from crime_pipeline.config import Settings

log = logging.getLogger(__name__)


def connect(settings: Settings, *, autocommit: bool = False) -> psycopg.Connection:
    """Open a connection. autocommit=True is for logs that must survive a rollback."""
    return psycopg.connect(settings.conninfo, autocommit=autocommit)


def server_version(conn: psycopg.Connection) -> str:
    row = conn.execute("SHOW server_version").fetchone()
    return row[0]


def apply_sql_files(conn: psycopg.Connection, sql_dir: Path) -> list[Path]:
    """Run every *.sql file in sql_dir in name order, all in one transaction.

    The files must be idempotent (IF NOT EXISTS, CREATE OR REPLACE), so init-db
    can be run again at any time.
    """
    if not sql_dir.is_dir():
        raise FileNotFoundError(f"SQL directory not found: {sql_dir}")
    files = sorted(sql_dir.glob("*.sql"))
    with conn.transaction():
        for path in files:
            log.info("applying %s", path.name)
            conn.execute(path.read_text(encoding="utf-8"))
    return files
