"""The monthly schedule: the latest due time and the next one (unit tests, no database)."""

from datetime import UTC, datetime, time

from crime_pipeline.schedule import latest_slot, next_slot

AT = time(3, 0)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_latest_slot_is_this_month_once_its_time_has_come():
    assert latest_slot(utc(2026, 12, 6, 12), 1, AT) == utc(2026, 12, 1, 3)
    assert latest_slot(utc(2026, 12, 1, 3), 1, AT) == utc(2026, 12, 1, 3)


def test_latest_slot_is_last_month_before_this_months_time():
    assert latest_slot(utc(2026, 12, 1, 2, 59), 1, AT) == utc(2026, 11, 1, 3)
    assert latest_slot(utc(2027, 1, 10), 15, AT) == utc(2026, 12, 15, 3)


def test_next_slot_is_after_now_and_crosses_the_year():
    assert next_slot(utc(2026, 12, 1, 2), 1, AT) == utc(2026, 12, 1, 3)
    assert next_slot(utc(2026, 12, 1, 3), 1, AT) == utc(2027, 1, 1, 3)
