"""File structure, record and row accounting checks on one monthly file, without a database.

Read a monthly file as text, classify each source row once, and return the rows to load
and any findings. The checks are listed in docs/03_andmeleping.md (quality catalog).
"""

import csv
import re
from collections.abc import Callable, Mapping, Set
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from crime_pipeline.areas import LONDON_BOROUGHS, OUTSIDE_LONDON_AREAS

ASB = "Anti-social behaviour"
# LSOA names contain an area name followed by three digits and a letter.
LSOA_NAME_PATTERN = re.compile(r"(.+) \d{3}[A-Z]")
OUTSIDE_LONDON = "Outside London"
# Search timestamps must include a time.
TIME_PART_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
MONTH_PATTERN = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
CRIME_ID_PATTERN = re.compile(r"[0-9a-f]{64}")
LSOA_CODE_PATTERN = re.compile(r"[EW]01\d{6}")  # England (E01) or Wales (W01)
# In the source these four are either all filled or all empty (no location).
LOCATION_COLUMNS = ["Longitude", "Latitude", "LSOA code", "LSOA name"]
FIRST_LINE = 2  # line 1 is the header; every record is one line (checked by malformed_csv_line)
MAX_REJECTED_PERCENT = 1
MAX_EXAMPLES = 5

INFO, WARN, FIX, REJECT = "INFO", "WARN", "FIX", "REJECT"

# Expected source header per file type, names and order.
HEADERS = {
    "street": (
        "Crime ID", "Month", "Reported by", "Falls within", "Longitude", "Latitude", "Location",
        "LSOA code", "LSOA name", "Crime type", "Last outcome category", "Context",
    ),
    "outcomes": (
        "Crime ID", "Month", "Reported by", "Falls within", "Longitude", "Latitude", "Location",
        "LSOA code", "LSOA name", "Outcome type",
    ),
    "stop_search": (
        "Type", "Date", "Part of a policing operation", "Policing operation", "Latitude",
        "Longitude", "Gender", "Age range", "Self-defined ethnicity", "Officer-defined ethnicity",
        "Legislation", "Object of search", "Outcome", "Outcome linked to object of search",
        "Removal of more than just outer clothing",
    ),
}

# Column order of the rows to load; store copies them into the crime table in this order.
CRIME_COLUMNS = (
    "crime_id", "month", "police_force", "lsoa_code", "lsoa_name", "borough", "crime_type",
)
OUTCOME_COLUMNS = ("crime_id", "month", "outcome_type")
STOP_SEARCH_COLUMNS = ("period", "object_of_search", "outcome")


@dataclass(frozen=True)
class Source:
    """File type and period, taken from the file name."""

    file_type: str
    period: date


@dataclass(frozen=True)
class Counts:
    """Row accounting groups: read = asb + rejected + duplicates_removed + loaded."""

    read: int
    asb: int
    rejected: int
    duplicates_removed: int
    loaded: int


class FileRejected(Exception):
    """A FATAL check failed: nothing from the file is loaded.

    counts and findings hold what was known at the time of failure.
    """

    def __init__(
        self,
        check_id: str,
        reason: str,
        counts: Counts | None = None,
        findings: dict[str, "Finding"] | None = None,
    ):
        super().__init__(reason)
        self.check_id = check_id
        self.reason = reason
        self.counts = counts
        self.findings = findings or {}


@dataclass(frozen=True)
class Rejection:
    """A source line that is not loaded because of a REJECT check."""

    line_number: int
    check_id: str
    column: str
    value: str
    reason: str


@dataclass(frozen=True)
class Example:
    line_number: int
    column: str
    value: str
    reason: str


@dataclass(frozen=True)
class Finding:
    """Total of one check, with up to MAX_EXAMPLES examples (none for INFO)."""

    check_id: str
    severity: str
    count: int
    examples: list[Example]


@dataclass(frozen=True)
class Validated:
    rows: list[tuple]
    counts: Counts
    rejected: list[Rejection]
    findings: dict[str, Finding]


class _Findings:
    """Collects the findings of one file, check by check."""

    def __init__(self) -> None:
        self.by_check: dict[str, Finding] = {}

    def add(
        self, check_id: str, severity: str, column: str, hits: pd.Series, reason: str | pd.Series
    ) -> None:
        """hits: the values of column on the rows where the check fired, indexed by row.
        reason: one text, or one per row (a Series with the index of hits)."""
        if hits.empty:
            return
        examples = [] if severity == INFO else [
            Example(index + FIRST_LINE, column, value,
                    reason if isinstance(reason, str) else reason[index])
            for index, value in hits.head(MAX_EXAMPLES).items()
        ]
        self._merge(Finding(check_id, severity, len(hits), examples))

    def add_rejections(self, rejections: list[Rejection]) -> None:
        for r in rejections:
            example = Example(r.line_number, r.column, r.value, r.reason)
            self._merge(Finding(r.check_id, REJECT, 1, [example]))

    def _merge(self, new: Finding) -> None:
        old = self.by_check.get(new.check_id)
        if old:
            examples = sorted(old.examples + new.examples, key=lambda e: e.line_number)
            new = Finding(new.check_id, new.severity, old.count + new.count,
                          examples[:MAX_EXAMPLES])
        self.by_check[new.check_id] = new


def validate(path: Path, source: Source, known: Mapping[str, Set[str]]) -> Validated:
    """Check one monthly file and return the rows to load, the row counts and the findings."""
    frame = _read(path, HEADERS[source.file_type])
    findings = _Findings()
    validated = VALIDATORS[source.file_type](frame, source, known, findings)
    counts = validated.counts
    countable = counts.read - counts.asb
    # Integer arithmetic, so exactly 1% is never rejected by a rounding error.
    if counts.rejected * 100 > MAX_REJECTED_PERCENT * countable:
        raise FileRejected(
            "too_many_rejected_rows",
            f"{counts.rejected} of {countable} rows rejected, more than the allowed "
            f"{MAX_REJECTED_PERCENT}% (ASB rows not counted)",
            counts,
            validated.findings,
        )
    return validated


def _street(
    frame: pd.DataFrame, source: Source, known: Mapping[str, Set[str]], findings: _Findings
) -> Validated:
    is_asb = frame["Crime type"] == ASB
    findings.add("asb_not_loaded", INFO, "Crime type", frame.loc[is_asb, "Crime type"],
                 "anti-social behaviour, not loaded")
    asb_id = frame.loc[is_asb, "Crime ID"]
    findings.add("asb_row_with_crime_id", WARN, "Crime ID", asb_id[asb_id != ""],
                 "ASB row has a Crime ID, not loaded")
    # Accounting order: ASB, then rejected, then removed copies, then loaded.
    crimes, rejected = _reject(
        frame[~is_asb], [("invalid_month", "Month", _month_check(source.period))], findings
    )
    # A copy of a row with a Crime ID is the same crime record twice: it is removed and counted.
    # The columns are compared as read, before any change. Last outcome category is left out:
    # the source repeats a record with an older or newer status (often "Status update
    # unavailable" or "Under investigation"), and that column is not loaded.
    is_copy = (
        crimes.drop(columns="Last outcome category").duplicated(keep="first")
        & (crimes["Crime ID"] != "")
    )
    findings.add("duplicate_record_removed", INFO, "Crime ID", crimes.loc[is_copy, "Crime ID"],
                 "copy of an earlier record, removed")
    crimes = crimes[~is_copy]

    _trimmed(crimes, "Month", findings)
    code = _trimmed(crimes, "LSOA code", findings)
    crime_id = crimes["Crime ID"]
    findings.add("missing_crime_id", WARN, "Crime ID", crime_id[crime_id == ""],
                 "no Crime ID, loaded with NULL")
    findings.add("invalid_crime_id", WARN, "Crime ID",
                 crime_id[(crime_id != "") & ~crime_id.str.fullmatch(CRIME_ID_PATTERN.pattern)],
                 "not 64 hex characters, loaded unchanged")
    reported_by = crimes["Reported by"]
    findings.add("missing_police_force", WARN, "Reported by", reported_by[reported_by == ""],
                 "missing, police force unknown (NULL)")
    bad_code = (code != "") & ~code.str.fullmatch(LSOA_CODE_PATTERN.pattern)
    findings.add("invalid_lsoa_code", FIX, "LSOA code", code[bad_code],
                 "not E01 or W01 followed by 6 digits, set to NULL")
    code = code.mask(bad_code, "")
    name = crimes["LSOA name"]
    findings.add("invalid_lsoa_name", WARN, "LSOA name",
                 name[(name != "") & ~name.str.fullmatch(LSOA_NAME_PATTERN.pattern)],
                 "not <area> <3 digits><letter>, borough unknown (NULL)")
    area = name.str.extract(f"^{LSOA_NAME_PATTERN.pattern}$", expand=False)
    unknown_area = area.notna() & ~area.isin(LONDON_BOROUGHS | OUTSIDE_LONDON_AREAS)
    findings.add("unknown_area", WARN, "LSOA name", name[unknown_area],
                 "area " + area[unknown_area] + " is not known, borough unknown (NULL)")
    # Borough: a London borough, Outside London only for an area known to be outside London,
    # else unknown (no name, a name not matching the pattern, or an unknown area).
    borough = area.where(area.isin(LONDON_BOROUGHS)).mask(
        area.isin(OUTSIDE_LONDON_AREAS), OUTSIDE_LONDON
    )
    filled = crimes[LOCATION_COLUMNS].apply(lambda column: column.str.strip() != "")
    partly = filled.any(axis=1) & ~filled.all(axis=1)
    findings.add("partial_location", WARN, ", ".join(LOCATION_COLUMNS),
                 crimes.loc[partly, LOCATION_COLUMNS].agg(" | ".join, axis=1),
                 "location columns partly filled, loaded as they are")
    nowhere = ~filled.any(axis=1)
    findings.add("no_location", INFO, ", ".join(LOCATION_COLUMNS),
                 crimes.loc[nowhere, "Crime ID"], "no location, loaded with an unknown location")
    crime_type = crimes["Crime type"]
    findings.add("missing_crime_type", WARN, "Crime type", crime_type[crime_type == ""],
                 "missing, crime type unknown (NULL)")
    findings.add("unknown_category", WARN, "Crime type",
                 crime_type[(crime_type != "") & ~crime_type.isin(known.get("crime_type", ()))],
                 "not in the mapping table, category unknown")

    rows = [
        (_or_none(crime_id), source.period, _or_none(police_force), _or_none(lsoa_code),
         _or_none(lsoa_name), None if pd.isna(borough_name) else borough_name,
         _or_none(crime_type))
        for crime_id, police_force, lsoa_code, lsoa_name, borough_name, crime_type in zip(
            crime_id, reported_by, code, name, borough, crime_type
        )
    ]
    counts = Counts(
        read=len(frame),
        asb=int(is_asb.sum()),
        rejected=len({r.line_number for r in rejected}),
        duplicates_removed=int(is_copy.sum()),
        loaded=len(rows),
    )
    return Validated(rows, counts, rejected, findings.by_check)


def _outcomes(
    frame: pd.DataFrame, source: Source, known: Mapping[str, Set[str]], findings: _Findings
) -> Validated:
    outcomes, rejected = _reject(
        frame,
        [
            ("invalid_month", "Month", _month_check(source.period)),
            ("outcome_without_crime_id", "Crime ID",
             lambda value: None if value else "missing, cannot be linked"),
            ("missing_outcome_type", "Outcome type",
             lambda value: None if value else "missing outcome type"),
        ],
        findings,
    )
    # Exact copies are kept and counted: an outcome row is an event without its own ID, so two
    # identical rows can be two events.
    is_copy = outcomes.duplicated(keep="first")
    findings.add("exact_copy_kept", INFO, "Crime ID", outcomes.loc[is_copy, "Crime ID"],
                 "exact copy kept")
    _trimmed(outcomes, "Month", findings)
    crime_id = outcomes["Crime ID"]
    findings.add("invalid_crime_id", WARN, "Crime ID",
                 crime_id[~crime_id.str.fullmatch(CRIME_ID_PATTERN.pattern)],
                 "not 64 hex characters, loaded unchanged")
    outcome_type = outcomes["Outcome type"]
    findings.add("unknown_category", WARN, "Outcome type",
                 outcome_type[~outcome_type.isin(known.get("outcome_type", ()))],
                 "not in the mapping table, category unknown")
    rows = [(i, source.period, t) for i, t in zip(crime_id, outcome_type)]
    counts = Counts(
        read=len(frame),
        asb=0,
        rejected=len({r.line_number for r in rejected}),
        duplicates_removed=0,
        loaded=len(rows),
    )
    return Validated(rows, counts, rejected, findings.by_check)


def _stop_search(
    frame: pd.DataFrame, source: Source, known: Mapping[str, Set[str]], findings: _Findings
) -> Validated:
    searches, rejected = _reject(
        frame, [("invalid_search_date", "Date", _date_check(source.period))], findings
    )
    # Exact copies are kept and counted: identical rows can be searches of different people.
    is_copy = searches.duplicated(keep="first")
    findings.add("exact_copy_kept", INFO, "Date", searches.loc[is_copy, "Date"], "exact copy kept")
    _trimmed(searches, "Date", findings)
    purpose = searches["Object of search"]
    findings.add("missing_search_purpose", INFO, "Object of search", purpose[purpose == ""],
                 "missing, purpose unknown (NULL)")
    outcome = searches["Outcome"]
    findings.add("missing_search_outcome", WARN, "Outcome", outcome[outcome == ""],
                 "missing, outcome unknown (NULL)")
    findings.add("unknown_category", WARN, "Outcome",
                 outcome[(outcome != "") & ~outcome.isin(known.get("search_outcome", ()))],
                 "not in the mapping table, category unknown")
    # The month comes from the file period: Date is checked, not loaded.
    rows = [(source.period, _or_none(p), _or_none(o)) for p, o in zip(purpose, outcome)]
    counts = Counts(
        read=len(frame),
        asb=0,
        rejected=len({r.line_number for r in rejected}),
        duplicates_removed=0,
        loaded=len(rows),
    )
    return Validated(rows, counts, rejected, findings.by_check)


RowCheck = tuple[str, str, Callable[[str], str | None]]  # check ID, column, value -> reason


def _reject(
    frame: pd.DataFrame, checks: list[RowCheck], findings: _Findings
) -> tuple[pd.DataFrame, list[Rejection]]:
    """REJECT checks: every problem is logged, but a row with several is one rejected row."""
    rejected = sorted(
        (
            Rejection(index + FIRST_LINE, check_id, column, value, reason)
            for check_id, column, check in checks
            for index, value in frame[column].items()
            if (reason := check(value))
        ),
        key=lambda r: r.line_number,
    )
    findings.add_rejections(rejected)
    return frame.drop(index={r.line_number - FIRST_LINE for r in rejected}), rejected


def _trimmed(frame: pd.DataFrame, column: str, findings: _Findings) -> pd.Series:
    """Remove leading and trailing spaces from a formatted column; logged as whitespace_trimmed."""
    values = frame[column]
    stripped = values.str.strip()
    findings.add("whitespace_trimmed", FIX, column, values[values != stripped],
                 "leading or trailing spaces removed")
    return stripped


def _read(path: Path, expected: tuple[str, ...]) -> pd.DataFrame:
    """Encoding, header and CSV structure checks. The frame is built line by line, so row
    index + FIRST_LINE is always the source line number: no parser may join, split or skip
    lines."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FileRejected(
            "file_not_utf8", f"file is not UTF-8: invalid byte at position {exc.start}"
        ) from exc
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()  # the newline that ends the last line
    header = tuple(_fields(lines[0])) if lines else ()
    if header != expected:
        raise FileRejected(
            "unexpected_header",
            f"header {list(header)} does not match the expected {list(expected)}",
        )
    records = []
    for line_number, line in enumerate(lines[1:], start=FIRST_LINE):
        # An odd number of quotes means a quoted line break (a quote inside a value is doubled).
        if line.count('"') % 2:
            raise FileRejected(
                "malformed_csv_line",
                f"line {line_number}: unclosed quote, a record may span several lines",
            )
        fields = _fields(line)
        if len(fields) != len(header):
            raise FileRejected(
                "malformed_csv_line",
                f"line {line_number}: {len(fields)} fields, header has {len(header)}",
            )
        records.append(fields)
    if not records:
        raise FileRejected("no_records", "the file has a header but no records")
    return pd.DataFrame(records, columns=list(header), dtype=str)


def _fields(line: str) -> list[str]:
    # The csv module is only needed for quoted fields; a plain split gives the same fields and
    # is several times faster. "\r" ends a record for csv and an empty line has no fields, so
    # both still go through csv.
    if line and '"' not in line and "\r" not in line:
        return line.split(",")
    return next(csv.reader([line]), [])


def _month_check(period: date) -> Callable[[str], str | None]:
    """Month check (invalid_month), after trimming: missing, not YYYY-MM or not the file period."""
    expected = period.strftime("%Y-%m")

    def problem(value: str) -> str | None:
        month = value.strip()
        if not month:
            return "month is missing"
        if not MONTH_PATTERN.fullmatch(month):
            return "month is not YYYY-MM"
        if month != expected:
            return f"month differs from the file period {expected}"
        return None

    return problem


def _date_check(period: date) -> Callable[[str], str | None]:
    """Date check (invalid_search_date), after trimming: missing, not an ISO timestamp or of
    another month."""
    expected = period.strftime("%Y-%m")

    def problem(value: str) -> str | None:
        when = value.strip()
        if not when:
            return "date is missing"
        try:
            datetime.fromisoformat(when)
        except ValueError:
            return "date is not an ISO timestamp"
        if not TIME_PART_PATTERN.match(when):
            return "date has no time, not a timestamp"
        if when[:7] != expected:
            return f"month of the date differs from the file period {expected}"
        return None

    return problem


def _or_none(value: str) -> str | None:
    """Represent a missing value as SQL NULL."""
    return value or None


VALIDATORS = {"street": _street, "outcomes": _outcomes, "stop_search": _stop_search}
