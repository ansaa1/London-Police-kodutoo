"""The scheduler (N3.2, T4.1): a long-running container process that starts run-monthly
once a month, at SCHEDULE_DAY and SCHEDULE_TIME (UTC).

The rule is "the latest due time has no finished run since it": the database, not the
process, remembers what was done, so a scheduler that was down on the due day catches up
when it starts, and a restart does not run the month twice. A run is finished when it got
to the end: SUCCESS, NO_NEW_DATA, or FAILED because of its files (error_message empty). A
run that died or failed as a whole (interrupted, no input folder, database) leaves the
month due, so it is tried again at the next tick (user decision on C40). It wakes at least once an hour, so a
changed clock or a sleeping host delays the run by an hour at most.
"""

import logging
import time as clock
from datetime import UTC, datetime, time

from crime_pipeline import db
from crime_pipeline.config import Settings
from crime_pipeline.lock import AlreadyRunning
from crime_pipeline.monthly import run_and_report

log = logging.getLogger(__name__)

MAX_WAIT = 3600.0  # seconds


def serve(settings: Settings) -> None:
    """Create or update the schema (init-db is idempotent), then run forever."""
    with db.connect(settings) as conn:
        db.apply_sql_files(conn, settings.sql_dir)
    log.info(
        "scheduler started: run-monthly on day %d at %s UTC",
        settings.schedule_day, settings.schedule_time.strftime("%H:%M"),
    )
    while True:
        try:
            wait = tick(settings, datetime.now(UTC))
        except Exception:
            # The run is logged in monthly_run; the scheduler itself keeps going.
            log.exception("scheduled run failed")
            wait = MAX_WAIT
        clock.sleep(wait)


def tick(settings: Settings, now: datetime) -> float:
    """Run run-monthly if the latest due time has no finished run since it. Returns the
    seconds to wait before the next tick."""
    day, at = settings.schedule_day, settings.schedule_time
    due = latest_slot(now, day, at)
    with db.connect(settings) as conn:
        last = conn.execute(
            "SELECT max(started_at) FROM monthly_run WHERE status IN ('SUCCESS', 'NO_NEW_DATA') "
            "OR (status = 'FAILED' AND error_message IS NULL)"
        ).fetchone()[0]
    if last is None or last < due:
        log.info("run-monthly due since %s", due.isoformat())
        try:
            run_and_report(settings)
        except AlreadyRunning as exc:
            log.warning("scheduled run skipped: %s", exc)
    return min(MAX_WAIT, (next_slot(now, day, at) - now).total_seconds())


def latest_slot(now: datetime, day: int, at: time) -> datetime:
    """The latest due time at or before now."""
    slot = _slot(now.year, now.month, day, at)
    if slot <= now:
        return slot
    year, month = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)
    return _slot(year, month, day, at)


def next_slot(now: datetime, day: int, at: time) -> datetime:
    """The first due time after now."""
    slot = _slot(now.year, now.month, day, at)
    if slot > now:
        return slot
    year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    return _slot(year, month, day, at)


def _slot(year: int, month: int, day: int, at: time) -> datetime:
    return datetime(year, month, day, at.hour, at.minute, tzinfo=UTC)
