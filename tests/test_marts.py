"""Data mart and K5 views on a fresh test database (needs `docker compose up -d db` and a .env).

The rows are inserted directly into the data tables: the views only read the tables, and
the import rules are tested elsewhere. Every test builds the smallest data that shows one
rule of docs/07_andmeletid.md.
"""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from crime_pipeline import db
from crime_pipeline.cli import EXIT_OK, main
from crime_pipeline.config import Settings

pytestmark = pytest.mark.integration


@pytest.fixture
def conn(fresh_database: Settings) -> Iterator[psycopg.Connection]:
    assert main(["init-db"]) == EXIT_OK
    with db.connect(fresh_database, autocommit=True) as connection:
        yield connection


def import_run(conn: psycopg.Connection, file_type: str, period: date) -> int:
    """A SUCCESS import of one file; the counters do not matter to the views."""
    return conn.execute(
        "INSERT INTO import_run (file_type, period, file_name, file_sha256, status, rows_read,"
        " rows_asb, rows_rejected, rows_duplicates_removed, rows_loaded)"
        " VALUES (%s, %s, 'test.csv', repeat('0', 64), 'SUCCESS', 0, 0, 0, 0, 0) RETURNING id",
        (file_type, period),
    ).fetchone()[0]


def crimes(conn, month: date, rows: list[tuple]) -> None:
    """rows: (crime_id, crime_type) or (crime_id, crime_type, borough)."""
    run_id = import_run(conn, "street", month)
    for row in rows:
        crime_id, crime_type, borough = (*row, "Camden")[:3]
        conn.execute(
            "INSERT INTO crime (import_run_id, month, crime_id, police_force, lsoa_code,"
            " lsoa_name, borough, crime_type) VALUES (%s, %s, %s, 'Metropolitan Police Service',"
            " 'E01000001', 'Camden 001A', %s, %s)",
            (run_id, month, crime_id, borough, crime_type),
        )


def outcomes(conn, month: date, rows: list[tuple[str, str]]) -> None:
    """rows: (crime_id, outcome_type)."""
    run_id = import_run(conn, "outcomes", month)
    for crime_id, outcome_type in rows:
        conn.execute(
            "INSERT INTO outcome (import_run_id, month, crime_id, outcome_type)"
            " VALUES (%s, %s, %s, %s)",
            (run_id, month, crime_id, outcome_type),
        )


def searches(conn, period: date, rows: list[tuple]) -> None:
    """rows: (object_of_search, outcome), either may be None."""
    run_id = import_run(conn, "stop_search", period)
    for object_of_search, outcome in rows:
        conn.execute(
            "INSERT INTO stop_search (import_run_id, period, object_of_search, outcome)"
            " VALUES (%s, %s, %s, %s)",
            (run_id, period, object_of_search, outcome),
        )


JAN, FEB, MAR = date(2016, 1, 1), date(2016, 2, 1), date(2016, 3, 1)

# Cross-check 1-2: the monthly sum of data mart 1 equals data mart 2 for every covered month.
CROSS_CHECK_1_2 = """
    SELECT m2.month, m2.crime_records, coalesce(m1.total, 0)
    FROM mart_2_year_over_year m2
    LEFT JOIN (SELECT month, sum(crime_records) AS total FROM mart_1_crimes GROUP BY month) m1
        ON m1.month = m2.month
    WHERE m2.crime_records <> coalesce(m1.total, 0)
"""


def test_mart_1_counts_records_and_unknown_type_is_null(conn):
    crimes(conn, JAN, [
        ("a", "Burglary"),
        ("a", "Robbery"),          # same crime ID, second type: its own record
        (None, "Burglary"),        # crime without an ID still counts
        ("b", "Burglry"),          # not in the mapping table -> unknown
        ("c", None),               # missing type -> unknown
        ("d", "Burglary", None),   # unknown borough stays NULL
    ])

    rows = conn.execute(
        "SELECT borough, crime_type, crime_records FROM mart_1_crimes"
        " ORDER BY borough NULLS LAST, crime_type NULLS LAST"
    ).fetchall()

    assert rows == [
        ("Camden", "Burglary", 2),
        ("Camden", "Robbery", 1),
        ("Camden", None, 2),
        (None, "Burglary", 1),
    ]
    assert conn.execute(CROSS_CHECK_1_2).fetchall() == []


def test_mart_2_change_rules_and_coverage_from_import_metadata(conn):
    crimes(conn, date(2015, 1, 1), [("x", "Burglary")] * 4)
    crimes(conn, date(2015, 2, 1), [])                     # covered, 0 crimes
    crimes(conn, JAN, [("x", "Burglary")] * 2)
    crimes(conn, FEB, [("x", "Burglary")] * 3)
    crimes(conn, MAR, [("x", "Burglary")])                 # 2015-03 not covered

    rows = conn.execute(
        "SELECT month, crime_records, prev_year_month, prev_year_crime_records, change, change_pct"
        " FROM mart_2_year_over_year ORDER BY month"
    ).fetchall()

    assert rows == [
        (date(2015, 1, 1), 4, date(2014, 1, 1), None, None, None),
        (date(2015, 2, 1), 0, date(2014, 2, 1), None, None, None),
        (JAN, 2, date(2015, 1, 1), 4, -2, Decimal("-50.00")),   # previous > 0
        (FEB, 3, date(2015, 2, 1), 0, 3, None),                 # previous covered, 0
        (MAR, 1, date(2015, 3, 1), None, None, None),           # previous not covered
    ]
    assert conn.execute(CROSS_CHECK_1_2).fetchall() == []


def test_mart_2_failed_import_is_not_coverage(conn):
    conn.execute(
        "INSERT INTO import_run (file_type, period, file_name, status)"
        " VALUES ('street', '2015-01-01', 'bad.csv', 'FAILED')"
    )
    crimes(conn, JAN, [("x", "Burglary")])

    row = conn.execute(
        "SELECT prev_year_crime_records, change FROM mart_2_year_over_year WHERE month = %s", (JAN,)
    ).fetchone()

    assert row == (None, None)


def test_mart_3_three_states_per_crime(conn):
    crimes(conn, JAN, [
        ("a", "Burglary"), ("b", "Burglary"), ("c", "Burglary"), ("d", "Burglary"),
        ("e", "Burglary"),
        ("f", "Burglary"), ("f", "Robbery"),   # two records, one crime
        (None, "Burglary"),                    # no ID: not in data mart 3
    ])
    crimes(conn, FEB, [("g", "Burglary")])
    outcomes(conn, JAN, [
        ("a", "Suspect charged"),
        ("b", "Offender fined"),             # court result implies a charge
        ("c", "Local resolution"),           # other outcome
        ("d", "Brand new outcome"),          # unknown type: not an outcome -> not recorded
        ("f", "Suspect charged"),
        ("f", "Suspect charged"),            # identical outcome rows: still one crime
        ("g", "Suspect charged"),            # before its crime month: still a charge
    ])

    rows = conn.execute(
        "SELECT cohort_month, crimes_with_id, charged, other_outcome, not_recorded, charged_pct"
        " FROM mart_3_charge_share ORDER BY cohort_month"
    ).fetchall()

    assert rows == [
        (JAN, 6, 3, 1, 2, Decimal("50.00")),   # a, b, f charged; c other; d, e not recorded
        (FEB, 1, 1, 0, 0, Decimal("100.00")),
    ]


def test_mart_4_first_known_outcome_contradictory_and_unknown(conn):
    crimes(conn, JAN, [("a", "Burglary"), ("b", "Burglary"), ("c", "Burglary"),
                       ("d", "Burglary"), ("e", "Burglary")])
    crimes(conn, FEB, [("n", "Burglary")])                     # no outcome at all
    crimes(conn, MAR, [("p", "Burglary"), ("q", "Burglary")])  # even count for the median
    outcomes(conn, date(2015, 12, 1), [("d", "Local resolution")])   # before the crime: -1
    outcomes(conn, JAN, [("a", "Local resolution"), ("c", "Brand new outcome")])
    outcomes(conn, FEB, [("c", "Suspect charged")])
    outcomes(conn, MAR, [("a", "Suspect charged"), ("b", "Suspect charged"),
                         ("p", "Suspect charged")])
    outcomes(conn, date(2016, 4, 1), [("q", "Suspect charged")])

    rows = conn.execute(
        "SELECT cohort_month, crimes_with_id, crimes_with_outcome, months_sum, avg_months,"
        " median_months, contradictory, no_outcome_recorded"
        " FROM mart_4_time_to_first_outcome ORDER BY cohort_month"
    ).fetchall()

    assert rows == [
        # a = 0 (earliest outcome), b = 2, c = 1 (unknown type ignored), d contradictory, e none
        (JAN, 5, 3, 3, Decimal("1.00"), Decimal("1"), 1, 1),
        (FEB, 1, 0, 0, None, None, 0, 1),
        (MAR, 2, 2, 1, Decimal("0.50"), Decimal("0.5"), 0, 0),
    ]


def test_k5_2_lists_the_contradictory_crimes_of_mart_4(conn):
    crimes(conn, JAN, [("a", "Burglary"), ("d", "Burglary")])
    outcomes(conn, date(2015, 12, 1), [("d", "Local resolution")])
    outcomes(conn, JAN, [("a", "Local resolution")])

    rows = conn.execute(
        "SELECT crime_id, crime_month, first_outcome_month, months_to_first_outcome"
        " FROM quality_k5_2_negative_time_to_first_outcome"
    ).fetchall()
    contradictory = conn.execute(
        "SELECT sum(contradictory) FROM mart_4_time_to_first_outcome"
    ).fetchone()[0]

    assert rows == [("d", JAN, date(2015, 12, 1), -1)]
    assert contradictory == len(rows)


def test_mart_5_arrest_share_per_object_of_search(conn):
    searches(conn, JAN, [
        ("Stolen goods", "Suspect arrested"),
        ("Stolen goods", "Suspect arrested"),          # identical row: a second search
        ("Stolen goods", "Suspect summonsed to court"),  # summons is not an arrest
        ("Stolen goods", None),                                            # unknown
        ("Stolen goods", "Article found - Detailed outcome unavailable"),  # unknown
        ("Stolen goods", "Brand new outcome"),                             # unknown (N5.9)
        (None, "Suspect arrested"),                    # purpose unknown: own group
        (None, "Nothing found - no further action"),
    ])

    rows = conn.execute(
        "SELECT object_of_search, searches, arrests, other_outcome, outcome_unknown, arrest_pct"
        " FROM mart_5_arrest_share ORDER BY object_of_search NULLS LAST"
    ).fetchall()

    assert rows == [
        ("Stolen goods", 6, 2, 1, 3, Decimal("33.33")),
        (None, 2, 1, 1, 0, Decimal("50.00")),
    ]


def test_k5_1_unlinked_outcome_disappears_when_its_crime_is_loaded(conn):
    crimes(conn, JAN, [("y", "Burglary")])
    outcomes(conn, JAN, [("x", "Suspect charged"), ("x", "Suspect charged"),
                         ("y", "Suspect charged")])

    unlinked = "SELECT month, crime_id, outcome_rows FROM quality_k5_1_unlinked_outcome"
    assert conn.execute(unlinked).fetchall() == [(JAN, "x", 2)]

    crimes(conn, FEB, [("x", "Burglary")])   # the crime arrives later
    assert conn.execute(unlinked).fetchall() == []


def test_empty_database_gives_empty_marts(conn):
    for view in ("mart_1_crimes", "mart_2_year_over_year", "mart_3_charge_share",
                 "mart_4_time_to_first_outcome", "mart_5_arrest_share",
                 "quality_k5_1_unlinked_outcome",
                 "quality_k5_2_negative_time_to_first_outcome"):
        assert conn.execute(f"SELECT count(*) FROM {view}").fetchone()[0] == 0, view
