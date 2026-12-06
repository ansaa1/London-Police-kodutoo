"""split_file simulates monthly deliveries: one file per month, content unchanged."""

from pathlib import Path

import pytest

from split_monthly import split_file

STREET_HEADER = (
    b"Crime ID,Month,Reported by,Falls within,Longitude,Latitude,Location,"
    b"LSOA code,LSOA name,Crime type,Last outcome category,Context\n"
)
# The second row has a quoted comma and a value with spaces around it: both must survive as is.
STREET_ROW_MARCH = (
    b"a1,2016-03,Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
    b"On or near Park Lane,E01000001,Camden 001A,Burglary,Under investigation,\n"
)
STREET_ROW_APRIL = (
    b",2016-04,Metropolitan Police Service,Metropolitan Police Service,-0.1,51.5,"
    b'"On or near Bank, Street", E01000002 ,Camden 002B,Anti-social behaviour,,\n'
)
STREET_ROW_MARCH_2 = (
    b"b2,2016-03,City of London Police,City of London Police,,,No Location,,,"
    b"Robbery,Status update unavailable,\n"
)


def test_street_file_is_split_by_month_with_rows_unchanged(tmp_path: Path):
    source = tmp_path / "london-street.csv"
    source.write_bytes(STREET_HEADER + STREET_ROW_MARCH + STREET_ROW_APRIL + STREET_ROW_MARCH_2)
    out_dir = tmp_path / "incoming"

    counts = split_file(source, "street", out_dir)

    assert counts == {"2016-03": 2, "2016-04": 1}
    assert sorted(p.name for p in out_dir.iterdir()) == [
        "2016-03-london-street.csv",
        "2016-04-london-street.csv",
    ]
    assert (out_dir / "2016-03-london-street.csv").read_bytes() == (
        STREET_HEADER + STREET_ROW_MARCH + STREET_ROW_MARCH_2
    )
    assert (out_dir / "2016-04-london-street.csv").read_bytes() == STREET_HEADER + STREET_ROW_APRIL


SEARCH_HEADER = (
    b"Type,Date,Part of a policing operation,Policing operation,Latitude,Longitude,Gender,"
    b"Age range,Self-defined ethnicity,Officer-defined ethnicity,Legislation,Object of search,"
    b"Outcome,Outcome linked to object of search,Removal of more than just outer clothing\n"
)
SEARCH_ROW_MARCH = (
    b"Person search,2015-03-31T23:30:00+00:00,False,,51.5,-0.1,Male,18-24,"
    b"White - English/Welsh/Scottish/Northern Irish/British,White,"
    b"Misuse of Drugs Act 1971 (section 23),Controlled drugs,Suspect arrested,True,False\n"
)
SEARCH_ROW_APRIL = (
    b"Vehicle search,2015-04-01T00:10:00+00:00,,,,,,,,,,,Nothing found - no further action,,\n"
)


def test_stop_and_search_month_comes_from_date(tmp_path: Path):
    source = tmp_path / "london-stop-and-search.csv"
    source.write_bytes(SEARCH_HEADER + SEARCH_ROW_MARCH + SEARCH_ROW_APRIL)
    out_dir = tmp_path / "incoming"

    counts = split_file(source, "stop-and-search", out_dir)

    assert counts == {"2015-03": 1, "2015-04": 1}
    assert (out_dir / "2015-03-london-stop-and-search.csv").read_bytes() == (
        SEARCH_HEADER + SEARCH_ROW_MARCH
    )
    assert (out_dir / "2015-04-london-stop-and-search.csv").read_bytes() == (
        SEARCH_HEADER + SEARCH_ROW_APRIL
    )


def test_multi_line_record_stops_the_split_and_leaves_incoming_unchanged(tmp_path: Path):
    """In the source one physical line is one record. A line break inside a quoted field stops
    the split, and no file from the broken split reaches incoming/."""
    source = tmp_path / "london-street.csv"
    # The break is in the last field, so line 3 still has 12 fields: only the open quote shows it.
    source.write_bytes(
        STREET_HEADER
        + STREET_ROW_MARCH
        + b'c3,2016-03,Metropolitan Police Service,Metropolitan Police Service,,,'
        + b'No Location,,,Robbery,,"Note\n'
        + b'continued"\n'
    )
    out_dir = tmp_path / "incoming"
    out_dir.mkdir()
    earlier = out_dir / "2016-02-london-street.csv"
    earlier.write_bytes(STREET_HEADER + b"earlier delivery\n")

    with pytest.raises(ValueError, match="line 3"):
        split_file(source, "street", out_dir)

    assert list(out_dir.iterdir()) == [earlier]
    assert earlier.read_bytes() == STREET_HEADER + b"earlier delivery\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["incoming", "london-street.csv"]
