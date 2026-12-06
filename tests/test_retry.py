"""Retry of transient failures (N3.5): only a lost or refused database connection is
retried; data errors are not, they are FAILED imports that the next monthly run tries again."""

import psycopg
import pytest

from crime_pipeline.monthly import retry_transient


class Flaky:
    """Fails with the given errors in turn, then returns "done"."""

    def __init__(self, *errors: Exception):
        self.errors = list(errors)
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "done"


def test_lost_connection_is_retried_after_each_delay():
    run, slept = Flaky(psycopg.OperationalError("gone"), psycopg.OperationalError("gone")), []

    assert retry_transient(run, delays=(60, 300), sleep=slept.append) == "done"

    assert (run.calls, slept) == (3, [60, 300])


def test_other_errors_are_not_retried():
    run, slept = Flaky(ValueError("bug")), []

    with pytest.raises(ValueError):
        retry_transient(run, delays=(60, 300), sleep=slept.append)

    assert (run.calls, slept) == (1, [])


def test_the_last_failure_is_raised_when_the_retries_are_used_up():
    errors = [psycopg.OperationalError(f"gone {i}") for i in range(3)]
    run, slept = Flaky(*errors), []

    with pytest.raises(psycopg.OperationalError, match="gone 2"):
        retry_transient(run, delays=(60, 300), sleep=slept.append)

    assert (run.calls, slept) == (3, [60, 300])
