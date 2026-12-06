from datetime import time
from pathlib import Path

import pytest

from crime_pipeline.config import ConfigError, load_settings

BASE = {"POSTGRES_USER": "u", "POSTGRES_PASSWORD": "p", "POSTGRES_DB": "d"}


def test_defaults_when_only_required_given():
    s = load_settings(BASE)
    assert (s.db_host, s.db_port) == ("localhost", 5432)
    assert s.data_dir == Path("data")
    assert s.raw_dir == Path("data/raw")
    assert s.log_level == "INFO"


def test_missing_required_names_every_missing_variable():
    with pytest.raises(ConfigError, match="POSTGRES_PASSWORD, POSTGRES_DB"):
        load_settings({"POSTGRES_USER": "u"})


def test_non_numeric_port_is_rejected():
    with pytest.raises(ConfigError, match="DB_PORT"):
        load_settings({**BASE, "DB_PORT": "abc"})


def test_conninfo_carries_settings():
    s = load_settings({**BASE, "DB_HOST": "db", "DB_PORT": "5433"})
    assert "host=db" in s.conninfo and "port=5433" in s.conninfo and "dbname=d" in s.conninfo


def test_schedule_defaults_to_the_first_day_of_the_month_at_three_utc():
    s = load_settings(BASE)
    assert (s.schedule_day, s.schedule_time) == (1, time(3, 0))


@pytest.mark.parametrize(
    "name, value", [("SCHEDULE_DAY", "29"), ("SCHEDULE_DAY", "x"), ("SCHEDULE_TIME", "25:00")]
)
def test_invalid_schedule_is_rejected(name, value):
    """Days 29-31 do not exist in every month, so the schedule could skip a month."""
    with pytest.raises(ConfigError, match=name):
        load_settings({**BASE, name: value})
