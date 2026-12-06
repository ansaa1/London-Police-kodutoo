"""Import one monthly file: the life cycle of decision D4-A.

STARTED (own transaction) -> K1.1 file exists -> K1.3 identity -> K1.2 SKIPPED ->
validate -> replace the period, quality log and SUCCESS (one transaction).
On failure: ROLLBACK, then FAILED with the quality log so far (own transaction).

All of it runs on one autocommit session that holds the lock (lock.exclusive): STARTED is
its own statement, the data is one explicit transaction, FAILED a new one after the
rollback. A lost connection is not a FAILED file: it is raised, so that run-monthly can
retry the run (5d).
"""

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import psycopg

from crime_pipeline import lock, store
from crime_pipeline.config import Settings
from crime_pipeline.validate import Counts, FileRejected, Source, validate

log = logging.getLogger(__name__)

# K1.3, decision D1-A: YYYY-MM-london-<type>.csv; the database names stop-and-search stop_search.
FILE_NAME = re.compile(r"(\d{4}-\d{2})-london-(street|outcomes|stop-and-search)\.csv")
FILE_TYPES = {"street": "street", "outcomes": "outcomes", "stop-and-search": "stop_search"}


@dataclass(frozen=True)
class ImportResult:
    run_id: int
    status: str
    counts: Counts | None = None
    error: str | None = None


def import_file(settings: Settings, path: Path) -> ImportResult:
    """Import one monthly file under the lock and return how it ended."""
    with lock.exclusive(settings) as conn:
        return import_locked(conn, path)


def import_locked(
    conn: psycopg.Connection, path: Path, monthly_run_id: int | None = None
) -> ImportResult:
    """Import one monthly file on conn, the autocommit session that holds the lock.
    monthly_run_id links the import to the automatic run that started it."""
    run_id = store.start_run(conn, path.name, monthly_run_id)
    try:
        if not path.is_file():
            raise FileRejected("K1.1", f"file {path} does not exist")
        data = path.read_bytes()
        if not data:
            raise FileRejected("K1.1", f"file {path.name} is empty")
        source = identify(path)
        sha256 = hashlib.sha256(data).hexdigest()
        store.identify_run(conn, run_id, source.file_type, source.period, sha256, len(data))
        if store.active_sha256(conn, source.file_type, source.period) == sha256:
            store.finish_run(conn, run_id, "SKIPPED")
            log.info("%s: SKIPPED, same content is already loaded (K1.2)", path.name)
            return ImportResult(run_id, "SKIPPED")
        validated = validate(path, source, store.known_categories(conn))
        store.replace_period(conn, run_id, source, validated)
    except Exception as exc:
        if conn.broken or conn.closed:
            raise  # lost connection: transient, for the retry of run-monthly (5d)
        # The data transaction is rolled back by now; FAILED is written on its own.
        rejected = exc if isinstance(exc, FileRejected) else None
        counts = rejected.counts if rejected else None
        error = str(exc) if rejected else f"{type(exc).__name__}: {exc}"
        store.finish_run(conn, run_id, "FAILED", error, counts, rejected)
        log.error("%s: FAILED, %s", path.name, error)
        return ImportResult(run_id, "FAILED", counts, error)
    log.info("%s: SUCCESS %s", path.name, validated.counts)
    return ImportResult(run_id, "SUCCESS", validated.counts)


def identify(path: Path) -> Source:
    """K1.3: file type and period from the file name."""
    match = FILE_NAME.fullmatch(path.name)
    if not match:
        raise FileRejected("K1.3", f"file name {path.name!r} is not YYYY-MM-london-<type>.csv")
    month, file_type = match.groups()
    try:
        period = date.fromisoformat(f"{month}-01")
    except ValueError:
        raise FileRejected("K1.3", f"month {month} in file name {path.name!r} does not exist") from None
    return Source(FILE_TYPES[file_type], period)
