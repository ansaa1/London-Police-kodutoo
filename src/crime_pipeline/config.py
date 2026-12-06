"""Settings from environment variables (.env locally, env_file in Docker Compose)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time
from pathlib import Path

from psycopg.conninfo import make_conninfo

REQUIRED = ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")


class ConfigError(Exception):
    """A required setting is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    data_dir: Path
    sql_dir: Path
    log_level: str
    # run-monthly by the scheduler: day of month (1-28) and time, UTC
    schedule_day: int = 1
    schedule_time: time = time(3, 0)

    @property
    def conninfo(self) -> str:
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            dbname=self.db_name,
            user=self.db_user,
            password=self.db_password,
            connect_timeout=10,
            application_name="crime-pipeline",
        )

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def incoming_dir(self) -> Path:
        """Monthly files waiting for run-monthly (decision D1-A)."""
        return self.data_dir / "incoming"


def load_settings(env: Mapping[str, str]) -> Settings:
    """Build Settings from a mapping (os.environ in production, a dict in tests)."""
    missing = [name for name in REQUIRED if not env.get(name)]
    if missing:
        raise ConfigError(
            f"missing environment variables: {', '.join(missing)} (see .env.example)"
        )
    port = env.get("DB_PORT", "5432")
    if not port.isdigit():
        raise ConfigError(f"DB_PORT must be a number, got {port!r}")
    return Settings(
        db_host=env.get("DB_HOST", "localhost"),
        db_port=int(port),
        db_name=env["POSTGRES_DB"],
        db_user=env["POSTGRES_USER"],
        db_password=env["POSTGRES_PASSWORD"],
        data_dir=Path(env.get("DATA_DIR", "data")),
        sql_dir=Path(env.get("SQL_DIR", "sql")),
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
        schedule_day=_schedule_day(env.get("SCHEDULE_DAY", "1")),
        schedule_time=_schedule_time(env.get("SCHEDULE_TIME", "03:00")),
    )


def _schedule_day(value: str) -> int:
    # 29-31 do not exist in every month: the run of such a month would be skipped.
    if not value.isdigit() or not 1 <= int(value) <= 28:
        raise ConfigError(f"SCHEDULE_DAY must be a day 1-28, got {value!r}")
    return int(value)


def _schedule_time(value: str) -> time:
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise ConfigError(f"SCHEDULE_TIME must be HH:MM (UTC), got {value!r}") from None
