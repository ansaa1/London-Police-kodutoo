"""Import report (N4) as Markdown, read only from the report views (sql/006_report.sql).

Two report types:
- the month report: every import attempt of one data month, its quality and consistency;
- the run report: a summary of one run-monthly, written after every run.

Files go to DATA_DIR/reports (outside git): run-<id>.md stays per run, month-YYYY-MM.md is
rewritten when the month report is built again.
"""

import logging
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg

from crime_pipeline import db
from crime_pipeline.config import Settings

log = logging.getLogger(__name__)

EXAMPLES_PER_CHECK = 5  # in the whole report; all of them stay in the quality log
NONE = "–"


def write_month_report(settings: Settings, month: date) -> tuple[str, Path]:
    with db.connect(settings) as conn:
        text = month_report(conn, month)
    return text, _write(settings, f"month-{month:%Y-%m}.md", text)


def write_run_report(settings: Settings, run_id: int) -> tuple[str, Path]:
    with db.connect(settings) as conn:
        text = run_report(conn, run_id)
    return text, _write(settings, f"run-{run_id}.md", text)


def _write(settings: Settings, name: str, text: str) -> Path:
    folder = settings.data_dir / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


# Month report --------------------------------------------------------------------------------


def month_report(conn: psycopg.Connection, month: date) -> str:
    imports = _rows(
        conn, "SELECT * FROM report_import WHERE data_month = %s ORDER BY import_run_id", month
    )
    lines = [f"# Import report: data month {month:%Y-%m}", "", _created(), ""]
    if not imports:
        return "\n".join([*lines, "No imports for this data month.", ""])
    lines += ["## Imports", "", *_table(
        ["Import", "Run", "File", "Status", "Active", "Replaced earlier", "Read", "ASB",
         "Rejected", "Duplicates removed", "Loaded", "In table", "Error"],
        [[i["import_run_id"], i["monthly_run_id"], i["file_name"], i["status"],
          _yes(i["is_active"]), _yes(i["replaced_previous"]), i["rows_read"], i["rows_asb"],
          i["rows_rejected"], i["rows_duplicates_removed"], i["rows_loaded"],
          i["rows_in_table"], _one_line(i["error_message"])] for i in imports],
    ), ""]
    lines += _notes(_missing_file_notes(conn, [month]) + _failed_street_notes(conn, [month]))
    quality = _rows(
        conn,
        "SELECT * FROM report_quality WHERE data_month = %s ORDER BY import_run_id, check_id",
        month,
    )
    lines += ["## Data quality", ""]
    if quality:
        lines += [*_table(
            ["Import", "File", "Check", "Severity", "Cases"],
            [[q["import_run_id"], q["file_name"], q["check_id"], q["severity"], q["count"]]
             for q in quality],
        ), ""]
        lines += _examples(conn, "data_month = %s", month, quality)
    else:
        lines += ["No data quality findings.", ""]
    lines += _consistency(imports)
    return "\n".join(lines)


# Run report ----------------------------------------------------------------------------------


def run_report(conn: psycopg.Connection, run_id: int) -> str:
    runs = _rows(conn, "SELECT * FROM report_run WHERE run_id = %s", run_id)
    if not runs:
        raise LookupError(f"run {run_id} does not exist")
    run = runs[0]
    months = (
        f"{run['first_data_month']:%Y-%m} … {run['last_data_month']:%Y-%m}"
        if run["first_data_month"] else NONE
    )
    lines = [
        f"# Import report: run {run_id}", "", _created(), "",
        f"- Status: **{run['status']}**",
        f"- Started: {_time(run['started_at'])}, finished: {_time(run['finished_at'])}",
        f"- Data months: {months}",
        f"- Run error: {_one_line(run['error_message']) or NONE}",
        "",
        "## Files", "", *_table(
            ["Status", "Files"],
            [["SUCCESS", run["files_success"]], ["SKIPPED", run["files_skipped"]],
             ["FAILED", run["files_failed"]], ["Total", run["files_total"]]],
        ), "",
    ]
    imports = _rows(
        conn, "SELECT * FROM report_import WHERE monthly_run_id = %s ORDER BY import_run_id",
        run_id,
    )
    lines += ["## Volume (successful imports)", ""]
    volume = _rows(
        conn,
        "SELECT file_type, count(*) AS files, sum(rows_read) AS read, sum(rows_asb) AS asb, "
        "sum(rows_rejected) AS rejected, sum(rows_duplicates_removed) AS removed, "
        "sum(rows_loaded) AS loaded FROM report_import "
        "WHERE monthly_run_id = %s AND status = 'SUCCESS' GROUP BY file_type ORDER BY file_type",
        run_id,
    )
    if volume:
        lines += [*_table(
            ["File type", "Files", "Rows read by successful imports", "ASB", "Rejected",
             "Duplicates removed", "Loaded"],
            [[v["file_type"], v["files"], v["read"], v["asb"], v["rejected"], v["removed"],
              v["loaded"]] for v in volume]
            + [["Total", run["files_success"], run["rows_read"], run["rows_asb"],
                run["rows_rejected"], run["rows_duplicates_removed"], run["rows_loaded"]]],
        ), ""]
    else:
        lines += ["Nothing was loaded.", ""]
    failed = [i for i in imports if i["status"] == "FAILED"]
    lines += ["## Errors", ""]
    if failed:
        lines += [*_table(
            ["Import", "File", "Data month", "Error"],
            [[i["import_run_id"], i["file_name"], _month(i["data_month"]),
              _one_line(i["error_message"])] for i in failed],
        ), ""]
    else:
        lines += ["No file failed.", ""]
    failed_street_months = sorted(
        {i["data_month"] for i in failed if i["file_type"] == "street"}
    )
    run_months = sorted({i["data_month"] for i in imports if i["data_month"]})
    lines += _notes(
        _missing_file_notes(conn, run_months) + _failed_street_notes(conn, failed_street_months)
    )
    quality = _rows(
        conn,
        "SELECT check_id, severity, sum(count) AS count FROM report_quality "
        "WHERE monthly_run_id = %s GROUP BY check_id, severity ORDER BY check_id, severity",
        run_id,
    )
    lines += ["## Data quality (all files of the run)", ""]
    if quality:
        lines += [*_table(
            ["Check", "Severity", "Cases"],
            [[q["check_id"], q["severity"], q["count"]] for q in quality],
        ), ""]
        lines += _examples(conn, "monthly_run_id = %s", run_id, quality)
    else:
        lines += ["No data quality findings.", ""]
    lines += _consistency(imports)
    lines += ["Details of one data month: `crime-pipeline report --month YYYY-MM`.", ""]
    return "\n".join(lines)


# Shared parts --------------------------------------------------------------------------------


def _missing_file_notes(conn: psycopg.Connection, months: list[date]) -> list[str]:
    """A warning for every file type that the previous month had and these months lack."""
    missing = _rows(
        conn,
        "SELECT * FROM report_missing_file WHERE data_month = ANY(%s) "
        "ORDER BY data_month, file_type",
        months,
    )
    return [
        f"- {m['data_month']:%Y-%m}: no successful {m['file_type']} import, although "
        f"{m['previous_month']:%Y-%m} had one. The delivery may be incomplete."
        for m in missing
    ]


def _failed_street_notes(conn: psycopg.Connection, months: list[date]) -> list[str]:
    """Outcomes are imported even if the street file for the month failed. A note for
    every month whose latest street attempt is FAILED."""
    notes = []
    for month in months:
        rows = _rows(
            conn,
            "SELECT file_type, status, is_active FROM report_import "
            "WHERE data_month = %s ORDER BY import_run_id",
            month,
        )
        street = [r for r in rows if r["file_type"] == "street"]
        if not street or street[-1]["status"] != "FAILED":
            continue
        crimes = (
            "an earlier street import is still the active one"
            if any(r["is_active"] for r in street)
            else "the crimes of this month are not loaded"
        )
        outcomes = (
            "Its outcomes are loaded; outcomes without a loaded crime are "
            "counted in the view quality_unlinked_outcome."
            if any(r["file_type"] == "outcomes" and r["is_active"] for r in rows)
            else "Its outcomes are not loaded either."
        )
        notes.append(f"- {month:%Y-%m}: the latest street import FAILED, {crimes}. {outcomes}")
    return notes


def _notes(notes: list[str]) -> list[str]:
    return ["## Notes", "", *notes, ""] if notes else []


def _examples(conn: psycopg.Connection, where: str, param, quality: list[dict]) -> list[str]:
    """Up to EXAMPLES_PER_CHECK examples per check in the whole report, first by import and
    line, with the total number of cases of the check."""
    examples = _rows(
        conn,
        "SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY check_id, severity "
        "ORDER BY import_run_id, line_number NULLS FIRST) AS n "
        f"FROM report_quality_example WHERE {where}) e WHERE n <= %s "
        "ORDER BY check_id, severity, n",
        param, EXAMPLES_PER_CHECK,
    )
    if not examples:
        return []
    totals: dict[tuple, int] = {}
    for q in quality:
        key = (q["check_id"], q["severity"])
        totals[key] = totals.get(key, 0) + q["count"]
    shown: dict[tuple, int] = {}
    for e in examples:
        key = (e["check_id"], e["severity"])
        shown[key] = shown.get(key, 0) + 1
    summary = [
        f"- {check} ({severity}): {totals.get((check, severity), 0)} cases, "
        f"{n} examples shown" for (check, severity), n in shown.items()
    ]
    return [
        f"### Examples (up to {EXAMPLES_PER_CHECK} per check; all are in the view "
        "report_quality_example)", "", *summary, "",
        *_table(
            ["Check", "Severity", "Import", "File", "Line", "Column", "Value", "Reason"],
            [[e["check_id"], e["severity"], e["import_run_id"], e["file_name"],
              e["line_number"], e["column_name"], e["value"], e["reason"]] for e in examples],
        ), "",
    ]


def _consistency(imports: list[dict]) -> list[str]:
    """Compare recorded and current row counts for active imports."""
    active = [i for i in imports if i["is_active"]]
    lines = ["## Consistency", ""]
    if not active:
        return [*lines, "No active import to check.", ""]
    wrong = [i for i in active if not i["rows_consistent"]]
    lines.append(
        f"Active imports: rows loaded = rows in the table "
        f"({len(active) - len(wrong)} of {len(active)} consistent)."
    )
    for i in wrong:
        lines.append(
            f"- **Import {i['import_run_id']} ({i['file_name']}): loaded {i['rows_loaded']}, "
            f"in the table {i['rows_in_table']}.**"
        )
    return [*lines, ""]


def _rows(conn: psycopg.Connection, sql: str, *params) -> list[dict]:
    cur = conn.execute(sql, params)
    names = [c.name for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _table(header: list[str], rows: list[list]) -> list[str]:
    return [
        _row(header),
        "|" + "---|" * len(header),
        *(_row([NONE if value is None else value for value in row]) for row in rows),
    ]


def _row(values: list) -> str:
    cells = [str(v).replace("|", "\\|") for v in values]
    return "|" + "|".join(f" {c} " if c else " " for c in cells) + "|"


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def _one_line(text: str | None) -> str:
    """Error messages carry PostgreSQL CONTEXT lines; a table cell takes the first line."""
    return text.splitlines()[0] if text else ""


def _month(month: date | None) -> str:
    return f"{month:%Y-%m}" if month else NONE


def _time(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC") if value else NONE


def _created() -> str:
    return f"Created: {_time(datetime.now(UTC))}"
