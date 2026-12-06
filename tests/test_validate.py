"""validate: file structure, record and row accounting checks on one monthly file, without a database."""

from datetime import date
from pathlib import Path

import pytest

from crime_pipeline.validate import (
    CRIME_COLUMNS,
    Counts,
    Example,
    FileRejected,
    Finding,
    Rejection,
    Source,
    validate,
)

MARCH = Source(file_type="street", period=date(2016, 3, 1))
KNOWN = {"crime_type": {"Burglary", "Robbery", "Anti-social behaviour"}}

STREET_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Crime type,Last outcome category,Context"
)


def street_row(
    crime_id: str = "a1",
    month: str = "2016-03",
    crime_type: str = "Burglary",
    lsoa_code: str = "E01000001",
    lsoa_name: str = "Camden 001A",
    location: str = "On or near Park Lane",
    reported_by: str = "Metropolitan Police Service",
    last_outcome: str = "Under investigation",
    longitude: str = "-0.1",
    latitude: str = "51.5",
) -> str:
    return (
        f"{crime_id},{month},{reported_by},Metropolitan Police Service,"
        f"{longitude},{latitude},{location},{lsoa_code},{lsoa_name},{crime_type},{last_outcome},"
    )


def hex_id(n: int) -> str:
    """A well-formed Crime ID: 64 hex characters."""
    return f"{n:064x}"


def write_street(tmp_path: Path, rows: list[str]) -> Path:
    path = tmp_path / "2016-03-london-street.csv"
    path.write_text("\n".join([STREET_HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def test_crimes_are_loaded_and_asb_is_counted_apart(tmp_path: Path):
    path = write_street(
        tmp_path,
        [
            street_row(crime_id="a1"),
            street_row(crime_id="", crime_type="Anti-social behaviour"),
            street_row(crime_id="", crime_type="Robbery", lsoa_code="", lsoa_name=""),
        ],
    )

    result = validate(path, MARCH, KNOWN)

    assert result.rows == [
        ("a1", date(2016, 3, 1), "Metropolitan Police Service", "E01000001", "Camden 001A",
         "Camden", "Burglary"),
        (None, date(2016, 3, 1), "Metropolitan Police Service", None, None, None, "Robbery"),
    ]
    counts = result.counts
    assert (counts.read, counts.asb, counts.rejected, counts.duplicates_removed, counts.loaded) == (
        3, 1, 0, 0, 2,
    )


def test_identical_crime_row_is_removed_and_identical_asb_row_stays_asb(tmp_path: Path):
    """A copy of a row with a Crime ID is removed; ASB comes first in the row accounting,
    and rows without an ID are never treated as copies."""
    crime = street_row(crime_id="a1")
    asb = street_row(crime_id="", crime_type="Anti-social behaviour")
    no_id = street_row(crime_id="", crime_type="Robbery")
    path = write_street(tmp_path, [crime, crime, asb, asb, no_id, no_id])

    result = validate(path, MARCH, KNOWN)

    assert [row[0] for row in result.rows] == ["a1", None, None]
    counts = result.counts
    assert (counts.read, counts.asb, counts.rejected, counts.duplicates_removed, counts.loaded) == (
        6, 2, 0, 1, 3,
    )


def test_rows_that_differ_only_in_the_last_outcome_are_one_crime_record(tmp_path: Path):
    """The source repeats a crime record with an older or newer Last outcome category. That
    column is not loaded, so one row stays. A row with the same ID and another crime type, or
    with any other column different, stays."""
    path = write_street(tmp_path, [
        street_row(crime_id="a1", last_outcome="Status update unavailable"),
        street_row(crime_id="a1", last_outcome="Investigation complete; no suspect identified"),
        street_row(crime_id="a1", crime_type="Robbery"),
        street_row(crime_id="a1", location="On or near Baker Street"),
    ])

    result = validate(path, MARCH, KNOWN)

    assert [(row[0], row[-1]) for row in result.rows] == [
        ("a1", "Burglary"), ("a1", "Robbery"), ("a1", "Burglary"),
    ]
    assert result.counts.duplicates_removed == 1
    assert result.findings["duplicate_record_removed"] == Finding(
        "duplicate_record_removed", "INFO", 1, []
    )


def test_crime_without_any_location_is_loaded_and_counted(tmp_path: Path):
    """No coordinates, LSOA code or LSOA name: an expected case (INFO), loaded with an
    unknown location. A partly filled location stays a warning."""
    path = write_street(tmp_path, [
        street_row(crime_id="a1", longitude="", latitude="", lsoa_code="", lsoa_name=""),
        street_row(crime_id="b2", lsoa_code="", lsoa_name=""),
    ])

    result = validate(path, MARCH, KNOWN)

    assert len(result.rows) == 2
    assert result.rows[0][CRIME_COLUMNS.index("lsoa_code")] is None
    assert result.findings["no_location"] == Finding("no_location", "INFO", 1, [])
    assert result.findings["partial_location"].count == 1


def test_row_from_another_month_is_rejected_and_exactly_one_percent_is_allowed(tmp_path: Path):
    """invalid_month and too_many_rejected_rows: 1 rejected row out of 100 countable rows (read - ASB) is exactly 1%."""
    rows = [street_row(crime_id=f"c{i}") for i in range(100)]
    rows[49] = street_row(crime_id="c49", month="2016-04")  # source line 51 (line 1 is the header)
    rows.append(street_row(crime_id="", crime_type="Anti-social behaviour"))
    path = write_street(tmp_path, rows)

    result = validate(path, MARCH, KNOWN)

    assert result.rejected == [
        Rejection(line_number=51, check_id="invalid_month", column="Month", value="2016-04",
                  reason="month differs from the file period 2016-03"),
    ]
    assert "c49" not in [row[0] for row in result.rows]
    assert (result.findings["invalid_month"].severity, result.findings["invalid_month"].count) == ("REJECT", 1)
    counts = result.counts
    assert (counts.read, counts.asb, counts.rejected, counts.duplicates_removed, counts.loaded) == (
        101, 1, 1, 0, 99,
    )


def test_more_than_one_percent_rejected_stops_the_file(tmp_path: Path):
    """too_many_rejected_rows: 2 of 100 countable rows. The 100 ASB rows are not in the denominator,
    otherwise 2/200 would be exactly 1% and the file would pass."""
    rows = [street_row(crime_id=f"c{i}") for i in range(100)]
    rows[0] = street_row(crime_id="c0", month="2016-04")
    rows[1] = street_row(crime_id="c1", month="")
    rows += [street_row(crime_id="", crime_type="Anti-social behaviour")] * 100
    path = write_street(tmp_path, rows)

    with pytest.raises(FileRejected) as exc:
        validate(path, MARCH, KNOWN)

    assert exc.value.check_id == "too_many_rejected_rows"
    assert exc.value.counts == Counts(
        read=200, asb=100, rejected=2, duplicates_removed=0, loaded=98
    )


def test_header_with_columns_in_another_order_stops_the_file(tmp_path: Path):
    """unexpected_header: names and order must match; here Crime ID and Month are swapped."""
    path = tmp_path / "2016-03-london-street.csv"
    swapped = STREET_HEADER.replace("Crime ID,Month", "Month,Crime ID", 1)
    path.write_text(f"{swapped}\n{street_row()}\n", encoding="utf-8")

    with pytest.raises(FileRejected) as exc:
        validate(path, MARCH, KNOWN)

    assert exc.value.check_id == "unexpected_header"
    assert exc.value.counts is None


def test_file_that_is_not_utf8_stops_the_file(tmp_path: Path):
    """file_not_utf8: a Latin-1 byte (é = 0xE9) is not valid UTF-8."""
    path = tmp_path / "2016-03-london-street.csv"
    path.write_bytes(f"{STREET_HEADER}\n{street_row(location='Café Street')}\n".encode("latin-1"))

    with pytest.raises(FileRejected) as exc:
        validate(path, MARCH, KNOWN)

    assert exc.value.check_id == "file_not_utf8"


@pytest.mark.parametrize(
    "bad_line",
    [
        pytest.param("a2,2016-03,Metropolitan Police Service", id="too few fields"),
        pytest.param(street_row(crime_id="a2") + ",extra", id="too many fields"),
        pytest.param("", id="blank line"),
        pytest.param(street_row(crime_id="a2") + '"open', id="open quote"),
    ],
)
def test_record_that_is_not_one_line_of_header_width_stops_the_file(tmp_path: Path, bad_line: str):
    """malformed_csv_line: every record is one physical line with as many fields as the header, so the
    line number of a row is always its source line (header = line 1)."""
    path = write_street(tmp_path, [street_row(crime_id="a1"), bad_line, street_row(crime_id="a3")])

    with pytest.raises(FileRejected) as exc:
        validate(path, MARCH, KNOWN)

    assert exc.value.check_id == "malformed_csv_line"
    assert "line 3" in exc.value.reason


def test_plain_and_quoted_fields_are_read_alike(tmp_path: Path):
    """A line without quotes is split on commas; a quoted value may hold a comma."""
    path = write_street(tmp_path, [
        street_row(crime_id="a1"),
        street_row(crime_id="a2", reported_by='"Metropolitan Police Service, London"'),
    ])

    result = validate(path, MARCH, KNOWN)

    assert [(row[0], row[2]) for row in result.rows] == [
        ("a1", "Metropolitan Police Service"),
        ("a2", "Metropolitan Police Service, London"),
    ]


def test_blank_line_is_reported_as_a_line_without_fields(tmp_path: Path):
    path = write_street(tmp_path, [street_row(crime_id="a1"), "", street_row(crime_id="a3")])

    with pytest.raises(FileRejected) as exc:
        validate(path, MARCH, KNOWN)

    assert exc.value.reason == "line 3: 0 fields, header has 12"


def test_header_only_file_stops_the_file(tmp_path: Path):
    """no_records: a file without records may be an incomplete extract and must not empty a period."""
    path = write_street(tmp_path, [])

    with pytest.raises(FileRejected) as exc:
        validate(path, MARCH, KNOWN)

    assert exc.value.check_id == "no_records"


@pytest.mark.parametrize(
    ("lsoa_name", "borough"),
    [
        pytest.param("Camden 001A", "Camden", id="London borough"),
        pytest.param("City of London 001F", "City of London", id="name with spaces"),
        pytest.param("Crawley 012B", "Outside London", id="outside London"),
        pytest.param("Camdne 001A", None, id="unknown area"),
        pytest.param("Camden 01A", None, id="name not matching the pattern"),
        pytest.param("", None, id="no LSOA name"),
    ],
)
def test_borough_is_derived_from_the_lsoa_name(tmp_path: Path, lsoa_name: str, borough):
    """An LSOA name is "<area> <3 digits><letter>"; the area is one of the 33 London
    boroughs or another area, which is grouped as Outside London."""
    path = write_street(tmp_path, [street_row(lsoa_name=lsoa_name)])

    (row,) = validate(path, MARCH, KNOWN).rows

    assert row[CRIME_COLUMNS.index("borough")] == borough


def test_each_street_record_check_is_counted_with_its_severity(tmp_path: Path):
    """One problem per line; the line number in the comment is the source line."""
    rows = [
        street_row(crime_id=hex_id(1)),                                         # 2 fine
        street_row(crime_id=""),                                                # 3 missing_crime_id
        street_row(crime_id="short"),                                           # 4 invalid_crime_id
        street_row(crime_id=hex_id(5), month=" 2016-03 "),                      # 5 whitespace_trimmed
        street_row(crime_id=hex_id(6), lsoa_code=" E01000002 "),                # 6 whitespace_trimmed
        street_row(crime_id=hex_id(7), lsoa_code="X123"),                       # 7 invalid_lsoa_code
        street_row(crime_id=hex_id(8), lsoa_name="Camden 01A"),                 # 8 invalid_lsoa_name
        street_row(crime_id=hex_id(9), reported_by=""),                         # 9 missing_police_force
        street_row(crime_id=hex_id(10), crime_type=""),                         # 10 missing_crime_type
        street_row(crime_id=hex_id(11), crime_type="Arson"),                    # 11 unknown_category
        street_row(crime_id=hex_id(12), lsoa_code="", lsoa_name=""),            # 12 partial_location
        street_row(crime_id="", crime_type="Anti-social behaviour"),            # 13 asb_not_loaded
        street_row(crime_id=hex_id(1)),                                         # 14 duplicate_record_removed
    ]
    path = write_street(tmp_path, rows)

    result = validate(path, MARCH, KNOWN)

    assert {f.check_id: (f.severity, f.count) for f in result.findings.values()} == {
        "whitespace_trimmed": ("FIX", 2),
        "asb_not_loaded": ("INFO", 1),
        "missing_crime_id": ("WARN", 1),
        "invalid_crime_id": ("WARN", 1),
        "missing_police_force": ("WARN", 1),
        "invalid_lsoa_code": ("FIX", 1),
        "invalid_lsoa_name": ("WARN", 1),
        "partial_location": ("WARN", 1),
        "missing_crime_type": ("WARN", 1),
        "unknown_category": ("WARN", 1),
        "duplicate_record_removed": ("INFO", 1),
    }
    assert [e.line_number for e in result.findings["whitespace_trimmed"].examples] == [5, 6]
    assert result.findings["invalid_lsoa_code"].examples == [
        Example(line_number=7, column="LSOA code", value="X123", reason="not E01 or W01 followed by 6 digits, set to NULL"),
    ]
    assert result.findings["asb_not_loaded"].examples == []  # INFO: count only
    by_id = {row[0]: row for row in result.rows}
    assert by_id[hex_id(6)][CRIME_COLUMNS.index("lsoa_code")] == "E01000002"
    assert by_id[hex_id(7)][CRIME_COLUMNS.index("lsoa_code")] is None
    assert by_id["short"][0] == "short"  # an odd Crime ID is loaded unchanged


def test_a_check_keeps_at_most_five_examples(tmp_path: Path):
    path = write_street(tmp_path, [street_row(crime_id="") for _ in range(7)])

    finding = validate(path, MARCH, KNOWN).findings["missing_crime_id"]

    assert finding.count == 7
    assert [e.line_number for e in finding.examples] == [2, 3, 4, 5, 6]


def test_asb_row_with_a_crime_id_stays_asb_and_is_warned(tmp_path: Path):
    """row_balance and asb_row_with_crime_id: Crime type decides the group; the unexpected ID is a separate warning."""
    path = write_street(
        tmp_path,
        [
            street_row(crime_id=hex_id(1), crime_type="Anti-social behaviour"),
            street_row(crime_id="", crime_type="Anti-social behaviour"),
            street_row(crime_id=hex_id(3)),
        ],
    )

    result = validate(path, MARCH, KNOWN)

    assert [row[0] for row in result.rows] == [hex_id(3)]
    assert (result.counts.asb, result.counts.loaded) == (2, 1)
    assert result.findings["asb_not_loaded"].count == 2
    assert result.findings["asb_row_with_crime_id"] == Finding(
        "asb_row_with_crime_id", "WARN", 1,
        [Example(2, "Crime ID", hex_id(1), "ASB row has a Crime ID, not loaded")],
    )


OUTCOMES_HEADER = (
    "Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    "LSOA code,LSOA name,Outcome type"
)
OUTCOMES_MARCH = Source(file_type="outcomes", period=date(2016, 3, 1))
KNOWN_OUTCOMES = {"outcome_type": {"Suspect charged", "Under investigation"}}


def outcome_row(
    crime_id: str, outcome_type: str = "Suspect charged", month: str = "2016-03"
) -> str:
    return (
        f"{crime_id},{month},Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
        f"On or near Park Lane,E01000001,Camden 001A,{outcome_type}"
    )


def test_outcomes_keep_copies_and_reject_rows_without_id_or_type(tmp_path: Path):
    """outcome_without_crime_id and missing_outcome_type reject; a row with both problems is one rejected row (row_balance) but
    counts in both checks. Identical rows are kept and counted (exact_copy_kept)."""
    rows = [
        outcome_row(""),                                 # 2 outcome_without_crime_id
        outcome_row(hex_id(3), outcome_type=""),         # 3 missing_outcome_type
        outcome_row("", outcome_type=""),                # 4 outcome_without_crime_id and missing_outcome_type
        outcome_row(hex_id(5)),                          # 5
        outcome_row(hex_id(5)),                          # 6 exact_copy_kept, kept
        outcome_row(hex_id(7), outcome_type="Mystery"),  # 7 unknown_category, kept unchanged
        outcome_row("short"),                            # 8 invalid_crime_id
        outcome_row(hex_id(9), month=" 2016-03 "),       # 9 whitespace_trimmed
        *[outcome_row(hex_id(100 + i)) for i in range(400)],
    ]
    path = tmp_path / "2016-03-london-outcomes.csv"
    path.write_text("\n".join([OUTCOMES_HEADER, *rows]) + "\n", encoding="utf-8")

    result = validate(path, OUTCOMES_MARCH, KNOWN_OUTCOMES)

    assert result.counts == Counts(read=408, asb=0, rejected=3, duplicates_removed=0, loaded=405)
    assert [(r.line_number, r.check_id) for r in result.rejected] == [
        (2, "outcome_without_crime_id"), (3, "missing_outcome_type"), (4, "outcome_without_crime_id"), (4, "missing_outcome_type"),
    ]
    assert {f.check_id: (f.severity, f.count) for f in result.findings.values()} == {
        "whitespace_trimmed": ("FIX", 1),
        "invalid_crime_id": ("WARN", 1),
        "unknown_category": ("WARN", 1),
        "outcome_without_crime_id": ("REJECT", 2),
        "missing_outcome_type": ("REJECT", 2),
        "exact_copy_kept": ("INFO", 1),
    }
    assert result.rows[:5] == [
        (hex_id(5), date(2016, 3, 1), "Suspect charged"),
        (hex_id(5), date(2016, 3, 1), "Suspect charged"),
        (hex_id(7), date(2016, 3, 1), "Mystery"),
        ("short", date(2016, 3, 1), "Suspect charged"),
        (hex_id(9), date(2016, 3, 1), "Suspect charged"),
    ]


SEARCH_HEADER = (
    "Type,Date,Part of a policing operation,Policing operation,Latitude,Longitude,Gender,"
    "Age range,Self-defined ethnicity,Officer-defined ethnicity,Legislation,Object of search,"
    "Outcome,Outcome linked to object of search,Removal of more than just outer clothing"
)
SEARCH_MARCH = Source(file_type="stop_search", period=date(2016, 3, 1))
KNOWN_SEARCH = {"search_outcome": {"Suspect arrested", "Nothing found - no further action"}}


def search_row(
    when: str = "2016-03-02T10:00:00+00:00",
    object_of_search: str = "Controlled drugs",
    outcome: str = "Suspect arrested",
    gender: str = "Male",
) -> str:
    return (
        f"Person search,{when},False,,51.5,-0.1,{gender},18-24,,White,"
        f"Misuse of Drugs Act 1971 (section 23),{object_of_search},{outcome},True,False"
    )


def test_outcome_row_with_a_missing_wrong_or_other_month_is_rejected(tmp_path: Path):
    """invalid_month also guards the outcomes file: a row of another month would break the composite
    foreign key to the import of this period."""
    rows = [
        outcome_row(hex_id(2), month=""),          # 2 missing
        outcome_row(hex_id(3), month="2016/03"),   # 3 not YYYY-MM
        outcome_row(hex_id(4), month="2016-04"),   # 4 another month
        *[outcome_row(hex_id(100 + i)) for i in range(300)],
    ]
    path = tmp_path / "2016-03-london-outcomes.csv"
    path.write_text("\n".join([OUTCOMES_HEADER, *rows]) + "\n", encoding="utf-8")

    result = validate(path, OUTCOMES_MARCH, KNOWN_OUTCOMES)

    assert result.counts == Counts(read=303, asb=0, rejected=3, duplicates_removed=0, loaded=300)
    assert [(r.line_number, r.check_id) for r in result.rejected] == [
        (2, "invalid_month"), (3, "invalid_month"), (4, "invalid_month"),
    ]
    assert result.findings["invalid_month"].severity == "REJECT"


def test_stop_and_search_rows_get_the_period_and_unknown_groups(tmp_path: Path):
    """invalid_search_date rejects by Date; the month comes from the file period, Date is not loaded.
    Copies are kept; a missing purpose is expected (INFO), a missing outcome is WARN."""
    rows = [
        search_row(when=""),                                      # 2 invalid_search_date missing
        search_row(when="31/03/2016"),                            # 3 invalid_search_date not ISO
        search_row(when="2016-04-01T00:10:00+00:00"),             # 4 invalid_search_date other month
        search_row(when=" 2016-03-02T10:00:00+00:00 "),           # 5 whitespace_trimmed
        search_row(gender="Female"),                              # 6
        search_row(gender="Female"),                              # 7 exact_copy_kept, kept
        search_row(object_of_search=""),                          # 8 missing_search_purpose
        search_row(outcome=""),                                   # 9 missing_search_outcome
        search_row(outcome="Mystery"),                            # 10 unknown_category
        *[search_row(when=f"2016-03-15T{i // 60:02d}:{i % 60:02d}:30+00:00") for i in range(400)],
    ]
    path = tmp_path / "2016-03-london-stop-and-search.csv"
    path.write_text("\n".join([SEARCH_HEADER, *rows]) + "\n", encoding="utf-8")

    result = validate(path, SEARCH_MARCH, KNOWN_SEARCH)

    assert result.counts == Counts(read=409, asb=0, rejected=3, duplicates_removed=0, loaded=406)
    assert [(r.line_number, r.reason) for r in result.rejected] == [
        (2, "date is missing"),
        (3, "date is not an ISO timestamp"),
        (4, "month of the date differs from the file period 2016-03"),
    ]
    assert {f.check_id: (f.severity, f.count) for f in result.findings.values()} == {
        "whitespace_trimmed": ("FIX", 1),
        "unknown_category": ("WARN", 1),
        "exact_copy_kept": ("INFO", 1),
        "invalid_search_date": ("REJECT", 3),
        "missing_search_purpose": ("INFO", 1),
        "missing_search_outcome": ("WARN", 1),
    }
    period = date(2016, 3, 1)
    assert result.rows[:6] == [
        (period, "Controlled drugs", "Suspect arrested"),
        (period, "Controlled drugs", "Suspect arrested"),
        (period, "Controlled drugs", "Suspect arrested"),
        (period, None, "Suspect arrested"),
        (period, "Controlled drugs", None),
        (period, "Controlled drugs", "Mystery"),
    ]


def test_unknown_area_gives_no_borough_and_a_warning(tmp_path: Path):
    """unknown_area: an area that is neither a London borough nor a known area outside London (here a
    typo) gives no borough. The LSOA name is loaded as it is, so the typo can be looked into."""
    path = write_street(tmp_path, [street_row(crime_id=hex_id(1), lsoa_name="Camdne 001A")])

    result = validate(path, MARCH, KNOWN)

    (row,) = result.rows
    assert row[CRIME_COLUMNS.index("lsoa_name")] == "Camdne 001A"
    assert row[CRIME_COLUMNS.index("borough")] is None
    assert result.findings["unknown_area"] == Finding(
        "unknown_area", "WARN", 1,
        [Example(2, "LSOA name", "Camdne 001A",
                 "area Camdne is not known, borough unknown (NULL)")],
    )


def test_date_without_a_time_is_rejected(tmp_path: Path):
    """invalid_search_date needs a timestamp: a date alone gives the month but not the time."""
    rows = [search_row(when="2016-03-15")] + [
        search_row(when=f"2016-03-15T{i // 60:02d}:{i % 60:02d}:30+00:00") for i in range(100)
    ]
    path = tmp_path / "2016-03-london-stop-and-search.csv"
    path.write_text("\n".join([SEARCH_HEADER, *rows]) + "\n", encoding="utf-8")

    result = validate(path, SEARCH_MARCH, KNOWN_SEARCH)

    assert [(r.line_number, r.check_id, r.reason) for r in result.rejected] == [
        (2, "invalid_search_date", "date has no time, not a timestamp"),
    ]
