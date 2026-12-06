"""Command line entry point: a thin adapter over the pipeline modules.

Each command loads settings, configures logging, calls one function and turns
the outcome into an exit code, so cron, Docker and a person all run the same code.
"""

import argparse
import logging
import os
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import psycopg
from dotenv import find_dotenv, load_dotenv

from crime_pipeline import db
from crime_pipeline.lock import AlreadyRunning, exclusive
from crime_pipeline.config import ConfigError, Settings, load_settings
from crime_pipeline.importer import import_locked
from crime_pipeline.log import configure_logging
from crime_pipeline.monthly import run_and_report
from crime_pipeline.report import write_month_report, write_run_report
from crime_pipeline.schedule import serve

EXIT_OK = 0
EXIT_FAILURE = 1
# run-monthly: the run did not fail, but its report could not be written (6e)
EXIT_REPORT_FAILED = 2

log = logging.getLogger("crime_pipeline")


def cmd_db_check(settings: Settings, args: argparse.Namespace) -> int:
    with db.connect(settings) as conn:
        version = db.server_version(conn)
    log.info(
        "connected to %s:%s/%s, PostgreSQL %s",
        settings.db_host, settings.db_port, settings.db_name, version,
    )
    return EXIT_OK


def cmd_init_db(settings: Settings, args: argparse.Namespace) -> int:
    with db.connect(settings) as conn:
        files = db.apply_sql_files(conn, settings.sql_dir)
    log.info("init-db applied %d SQL file(s) from %s", len(files), settings.sql_dir)
    return EXIT_OK


def cmd_import(settings: Settings, args: argparse.Namespace) -> int:
    # Every file is imported on its own: a failed file does not stop the next one.
    with exclusive(settings) as conn:
        results = [import_locked(conn, Path(path)) for path in args.paths]
    return EXIT_FAILURE if any(r.status == "FAILED" for r in results) else EXIT_OK


def cmd_run_monthly(settings: Settings, args: argparse.Namespace) -> int:
    # SUCCESS and NO_NEW_DATA are normal results; FAILED (a file or the run) exits with 1.
    # A report that could not be written does not change the run: exit 2 tells it apart.
    run = run_and_report(settings)
    if run.report is not None:
        print(run.report, end="")
    if run.result.status == "FAILED":
        return EXIT_FAILURE
    return EXIT_REPORT_FAILED if run.report is None else EXIT_OK


def cmd_report(settings: Settings, args: argparse.Namespace) -> int:
    # The report goes to stdout (and a file); log lines go to stderr.
    if args.run is not None:
        text, path = write_run_report(settings, args.run)
    else:
        text, path = write_month_report(settings, args.month)
    print(text, end="")
    log.info("report written to %s", path)
    return EXIT_OK


def data_month(value: str) -> date:
    try:
        return date.fromisoformat(f"{value}-01")
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a month YYYY-MM: {value!r}") from None


def cmd_schedule(settings: Settings, args: argparse.Namespace) -> int:
    serve(settings)  # runs until the container is stopped
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crime-pipeline",
        description="Import London police CSV files into PostgreSQL and report on the imports.",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    sub.add_parser("db-check", help="check the database connection").set_defaults(
        handler=cmd_db_check
    )
    sub.add_parser("init-db", help="create or update the schema (idempotent)").set_defaults(
        handler=cmd_init_db
    )

    p_import = sub.add_parser("import", help="import the given CSV files")
    p_import.add_argument("paths", nargs="+", help="monthly CSV files (run-monthly finds new ones)")
    p_import.set_defaults(handler=cmd_import)

    sub.add_parser(
        "run-monthly", help="find the new monthly files in the input folder and import them"
    ).set_defaults(handler=cmd_run_monthly)

    sub.add_parser(
        "schedule", help="run run-monthly every month (SCHEDULE_DAY, SCHEDULE_TIME UTC); never ends"
    ).set_defaults(handler=cmd_schedule)

    p_report = sub.add_parser(
        "report", help="import report of one data month or one run, to stdout and DATA_DIR/reports"
    )
    which = p_report.add_mutually_exclusive_group(required=True)
    which.add_argument("--month", metavar="YYYY-MM", type=data_month, help="data month")
    which.add_argument("--run", metavar="ID", type=int, help="run-monthly run id")
    p_report.set_defaults(handler=cmd_report)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # .env from the working directory upwards; no-op in Docker (env_file). Never overrides set variables.
    load_dotenv(find_dotenv(usecwd=True))
    configure_logging(os.environ.get("LOG_LEVEL", "INFO").upper())
    try:
        settings = load_settings(os.environ)
        return args.handler(settings, args)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
    except AlreadyRunning as exc:
        log.error("%s refused: %s", args.command, exc)
    except LookupError as exc:
        log.error("%s: %s", args.command, exc)
    except psycopg.OperationalError as exc:
        log.error("database unavailable: %s", str(exc).strip())
    except Exception:
        log.exception("%s failed", args.command)
    return EXIT_FAILURE
