"""One automatic run (run-monthly): find the new files of the input folder and import them.

The run is one monthly_run row; every file it imports is an import_run row linked to it,
so the import report can read the result of a run from the database.
"""

import contextlib
import hashlib
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import psycopg

from crime_pipeline import db, lock, report, store
from crime_pipeline.config import Settings
from crime_pipeline.importer import ImportResult, identify, import_locked
from crime_pipeline.validate import FileRejected

log = logging.getLogger(__name__)

# Within a month: crimes before outcomes before stop and search.
TYPE_ORDER = {"street": 0, "outcomes": 1, "stop_search": 2}

# Waits before the 2nd and 3rd attempt when the database connection is lost.
RETRY_DELAYS = (60, 300)


@dataclass(frozen=True)
class MonthlyResult:
    run_id: int
    status: str
    imports: list[ImportResult]


@dataclass(frozen=True)
class ReportedRun:
    result: MonthlyResult
    report: str | None  # None: the run report could not be written


def run_and_report(
    settings: Settings, sleep: Callable[[float], None] = time.sleep
) -> ReportedRun:
    """Run run-monthly, then write its run report. The report is built after the result of
    the run is saved: if it cannot be written, the error is logged on its own and the data
    and the status of the run stay as they are.

    A run stopped by an error and saved as FAILED gets its report too; then the original
    error is raised. If the database is unavailable, `crime-pipeline report --run ID`
    builds the report later."""
    started: list[int] = []
    try:
        result = run_monthly_with_retry(settings, sleep, on_start=started.append)
    except Exception:
        if started:
            _report_stopped_run(settings, started[-1])
        raise
    try:
        text, path = report.write_run_report(settings, result.run_id)
    except Exception:
        log.exception(
            "monthly run %d: %s, but the run report could not be written",
            result.run_id, result.status,
        )
        return ReportedRun(result, None)
    log.info("monthly run %d: report written to %s", result.run_id, path)
    return ReportedRun(result, text)


def _report_stopped_run(settings: Settings, run_id: int) -> None:
    """Best effort: the caller raises the run's own error afterwards, whatever happens here."""
    later = f"later: crime-pipeline report --run {run_id}"
    try:
        with db.connect(settings) as conn:
            row = conn.execute(
                "SELECT status FROM monthly_run WHERE id = %s", (run_id,)
            ).fetchone()
        if row is None or row[0] != "FAILED":
            log.error("monthly run %d was not saved as FAILED, no run report; %s", run_id, later)
            return
        _, path = report.write_run_report(settings, run_id)
    except psycopg.OperationalError as exc:
        log.error("monthly run %d: database unavailable (%s), no run report; %s",
                  run_id, str(exc).strip(), later)
        return
    except Exception:
        log.exception("monthly run %d: FAILED, and the run report could not be written", run_id)
        return
    log.info("monthly run %d: FAILED, report written to %s", run_id, path)


def run_monthly_with_retry(
    settings: Settings,
    sleep: Callable[[float], None] = time.sleep,
    on_start: Callable[[int], None] | None = None,
) -> MonthlyResult:
    """run_monthly, started again after a lost database connection. A new attempt is safe:
    it closes the rows the broken one left STARTED and imports only what is still new."""
    return retry_transient(lambda: run_monthly(settings, on_start), RETRY_DELAYS, sleep)


def retry_transient[T](
    fn: Callable[[], T], delays: Sequence[float], sleep: Callable[[float], None] = time.sleep
) -> T:
    """Call fn; after psycopg.OperationalError wait delays[i] and call it again. Any other
    error, and the last OperationalError, is raised."""
    for delay in delays:
        try:
            return fn()
        except psycopg.OperationalError as exc:
            log.warning("database connection failed (%s), retrying in %s s", str(exc).strip(), delay)
            sleep(delay)
    return fn()


def run_monthly(
    settings: Settings, on_start: Callable[[int], None] | None = None
) -> MonthlyResult:
    """Import the new files of the input folder in one monthly_run. Files that fail are
    FAILED in import_run and the run goes on; any FAILED file makes the run FAILED.
    Raises lock.AlreadyRunning, without writing anything, if another run holds the lock.
    on_start gets the id of the monthly_run row as soon as it exists."""
    with lock.exclusive(settings) as conn:
        run_id = conn.execute(
            "INSERT INTO monthly_run (status) VALUES ('STARTED') RETURNING id"
        ).fetchone()[0]
        if on_start is not None:
            on_start(run_id)
        try:
            folder = settings.incoming_dir
            if not folder.is_dir():
                error = f"input folder {folder} does not exist"
                log.error("monthly run %d: FAILED, %s", run_id, error)
                _finish(conn, run_id, "FAILED", error)
                return MonthlyResult(run_id, "FAILED", [])
            files = sorted(_new_files(conn, folder), key=_order)
            log.info("monthly run %d: %d new file(s) in %s", run_id, len(files), folder)
            imports = [import_locked(conn, path, run_id) for path in files]
        except Exception as exc:
            # Best effort: if the database is gone, the next run marks this row FAILED as soon
            # as it holds the lock.
            with contextlib.suppress(psycopg.Error):
                _finish(conn, run_id, "FAILED", f"{type(exc).__name__}: {exc}")
            raise
        if not imports:
            status = "NO_NEW_DATA"
        elif any(r.status == "FAILED" for r in imports):
            status = "FAILED"
        else:
            status = "SUCCESS"
        _finish(conn, run_id, status)
    log.info("monthly run %d: %s", run_id, status)
    return MonthlyResult(run_id, status, imports)


def _finish(conn: psycopg.Connection, run_id: int, status: str, error: str | None = None) -> None:
    conn.execute(
        "UPDATE monthly_run SET status = %s, finished_at = clock_timestamp(), error_message = %s "
        "WHERE id = %s",
        (status, error, run_id),
    )


def _new_files(conn: psycopg.Connection, folder: Path) -> list[Path]:
    """A file is new unless its checksum is the active import of its type and month, the
    same rule the import uses to skip a file. A file whose name or content cannot be read is
    new, so that the import fails it with the reason. Only visible .csv files are files of the
    source."""
    return [
        path for path in folder.iterdir()
        if path.is_file() and path.suffix == ".csv" and not path.name.startswith(".")
        and not _is_active(conn, path)
    ]


def _is_active(conn: psycopg.Connection, path: Path) -> bool:
    try:
        source = identify(path)
        with path.open("rb") as f:
            sha256 = hashlib.file_digest(f, "sha256").hexdigest()
    except (FileRejected, OSError):
        return False
    return store.active_sha256(conn, source.file_type, source.period) == sha256


def _order(path: Path) -> tuple:
    """Months in order, street before outcomes before stop and search. A file whose name
    does not identify it goes last; it is imported only so that it fails with the reason."""
    try:
        source = identify(path)
    except FileRejected:
        return (1, None, 0, path.name)
    return (0, source.period, TYPE_ORDER[source.file_type], path.name)
