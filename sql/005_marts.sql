-- Data marts (N5) and relation checks. They are plain views, so they always show the
-- current state of the data tables: an outcome stops being "unlinked" as
-- soon as its crime is loaded. Definitions and limitations: docs/07_andmeletid.md.
--
-- Views hold no data, so init-db drops and recreates them: a changed definition, also a
-- removed or renamed column, is applied on the next run. No CASCADE: a view built by
-- someone else on top of these makes init-db fail instead of being dropped silently.
-- Dependent views are dropped first.

DROP VIEW IF EXISTS mart_1_crimes;
DROP VIEW IF EXISTS mart_2_year_over_year;
DROP VIEW IF EXISTS mart_3_charge_share;
DROP VIEW IF EXISTS mart_4_time_to_first_outcome;
DROP VIEW IF EXISTS mart_5_arrest_share;
DROP VIEW IF EXISTS quality_unlinked_outcome;
DROP VIEW IF EXISTS quality_negative_time_to_first_outcome;
DROP VIEW IF EXISTS crime_outcome_summary;

-- Data mart 1 -------------------------------------------------------------------------------

CREATE VIEW mart_1_crimes AS
SELECT
    c.month,
    c.police_force,
    c.borough,
    c.lsoa_code,
    c.lsoa_name,
    ct.crime_type,
    count(*) AS crime_records
FROM crime c
LEFT JOIN crime_type ct ON ct.crime_type = c.crime_type
GROUP BY c.month, c.police_force, c.borough, c.lsoa_code, c.lsoa_name, ct.crime_type;

COMMENT ON VIEW mart_1_crimes IS
    'Data mart 1: number of crime records per month, area and crime type. Unit: crime record '
    '(a non-ASB row of the street file; a repeat that differs only in Last outcome category is not '
    'counted). A crime ID with several crime '
    'types counts once per record. Area at three levels on the same row: police force, borough '
    '(33 London boroughs, ''Outside London'' or NULL = unknown), LSOA (NULL = unknown location). '
    'All records count, also Outside London and unknown location, so the monthly total equals '
    'data mart 2. Only combinations that occur are shown (no zero rows). Sum crime_records over '
    'any columns to get a coarser level.';
COMMENT ON COLUMN mart_1_crimes.month IS 'Crime month (Month of the street file), first day of the month.';
COMMENT ON COLUMN mart_1_crimes.police_force IS 'Reported by. NULL = unknown.';
COMMENT ON COLUMN mart_1_crimes.crime_type IS
    'Crime type from the crime_type mapping table. NULL = unknown: missing or not in the table.';
COMMENT ON COLUMN mart_1_crimes.crime_records IS 'Number of crime records.';

-- Data mart 2 -------------------------------------------------------------------------------

CREATE VIEW mart_2_year_over_year AS
WITH covered AS (
    -- A month is covered when its street file has been imported successfully. The data of the
    -- latest SUCCESS is in the crime table; a later FAILED import leaves it in place.
    SELECT DISTINCT period AS month
    FROM import_run
    WHERE file_type = 'street' AND status = 'SUCCESS'
),
monthly AS (
    SELECT cv.month, count(c.id) AS crime_records
    FROM covered cv
    LEFT JOIN crime c ON c.month = cv.month
    GROUP BY cv.month
)
SELECT
    cur.month,
    cur.crime_records,
    (cur.month - interval '1 year')::date AS prev_year_month,
    prev.crime_records AS prev_year_crime_records,
    cur.crime_records - prev.crime_records AS change,
    round(100.0 * (cur.crime_records - prev.crime_records) / nullif(prev.crime_records, 0), 2)
        AS change_pct
FROM monthly cur
LEFT JOIN monthly prev ON prev.month = (cur.month - interval '1 year')::date;

COMMENT ON VIEW mart_2_year_over_year IS
    'Data mart 2: year-over-year comparison of the crimes recorded in the source files of the '
    'London police forces (Metropolitan Police Service, City of London Police), per month '
    'against the same calendar month one year earlier. "All of London" means all their records: '
    'the total also includes records located outside London and records with an unknown '
    'location, so it is not a count for geographic London. Same unit and rows as '
    'data mart 1, so its monthly sum equals crime_records here (cross-check 1-2). Coverage comes '
    'from the import metadata: a '
    'month is covered when its street file was imported successfully. One row per covered month. '
    'Rules: previous month covered with records > 0: change = current - previous, change_pct = '
    'change / previous * 100; covered with 0 records: change = current, change_pct NULL; not '
    'covered: change and change_pct NULL.';
COMMENT ON COLUMN mart_2_year_over_year.crime_records IS 'Crime records in the month (0 if covered and empty).';
COMMENT ON COLUMN mart_2_year_over_year.prev_year_crime_records IS
    'Crime records in the same month one year earlier. NULL = that month is not covered (no data), not 0.';
COMMENT ON COLUMN mart_2_year_over_year.change IS 'Absolute change. NULL when the previous year is not covered.';
COMMENT ON COLUMN mart_2_year_over_year.change_pct IS
    'Change in percent of the previous year, 2 decimals. NULL when the previous year is not covered or has 0 records.';

-- Shared logic for data marts 3 and 4 and the negative time check -------------------------

CREATE VIEW crime_outcome_summary AS
WITH crimes AS (
    -- A crime is one distinct Crime ID. Its records are always in one month in the data (profiling);
    -- if that ever changes, the earliest month is the crime month.
    SELECT crime_id, min(month) AS crime_month
    FROM crime
    WHERE crime_id IS NOT NULL
    GROUP BY crime_id
),
known_outcomes AS (
    -- Only outcomes with a known type (inner join with the mapping table): an unknown value
    -- may not be an outcome at all.
    SELECT
        o.crime_id,
        min(o.month) AS first_outcome_month,
        bool_or(ot.category = 'charged') AS charged
    FROM outcome o
    JOIN outcome_type ot ON ot.outcome_type = o.outcome_type
    GROUP BY o.crime_id
)
SELECT
    c.crime_id,
    c.crime_month,
    CASE
        WHEN k.charged THEN 'charged'
        WHEN k.crime_id IS NOT NULL THEN 'other_outcome'
        ELSE 'not_recorded'
    END AS outcome_state,
    k.first_outcome_month,
    (extract(year FROM k.first_outcome_month)::int - extract(year FROM c.crime_month)::int) * 12
        + (extract(month FROM k.first_outcome_month)::int - extract(month FROM c.crime_month)::int)
        AS months_to_first_outcome
FROM crimes c
LEFT JOIN known_outcomes k ON k.crime_id = c.crime_id;

COMMENT ON VIEW crime_outcome_summary IS
    'One row per crime (distinct Crime ID) with its recorded outcomes: the shared logic of data '
    'marts 3 and 4 and the view quality_negative_time_to_first_outcome. Only outcomes with a '
    'known outcome type count. '
    'outcome_state: charged = at least one outcome in the charged category (a direct charge or a '
    'court result; a charge is not a conviction); other_outcome = known outcomes, none charged; '
    'not_recorded = no known outcome, which means unknown, not "no charge". '
    'months_to_first_outcome = month of the earliest known outcome - crime month, in whole '
    'months (0 = same month); negative = contradictory; NULL = no outcome recorded.';

-- Data mart 3 -------------------------------------------------------------------------------

CREATE VIEW mart_3_charge_share AS
SELECT
    crime_month AS cohort_month,
    count(*) AS crimes_with_id,
    count(*) FILTER (WHERE outcome_state = 'charged') AS charged,
    count(*) FILTER (WHERE outcome_state = 'other_outcome') AS other_outcome,
    count(*) FILTER (WHERE outcome_state = 'not_recorded') AS not_recorded,
    round(100.0 * count(*) FILTER (WHERE outcome_state = 'charged') / nullif(count(*), 0), 2)
        AS charged_pct
FROM crime_outcome_summary
GROUP BY crime_month;

COMMENT ON VIEW mart_3_charge_share IS
    'Data mart 3: share of crimes with an identifier that have led to a charge, per cohort '
    '(crime month). Unit: crime (distinct Crime ID); crimes without an ID are not included. '
    'Three states add up to crimes_with_id: charged, other_outcome, not_recorded (unknown, not '
    '"no charge"). A charge is not a conviction and not a solved crime. Outcomes of any month '
    'count, also one recorded before the crime month. Recent cohorts have had less time to get '
    'an outcome, so their share is lower.';
COMMENT ON COLUMN mart_3_charge_share.charged_pct IS 'charged / crimes_with_id * 100, 2 decimals.';

-- Data mart 4 -------------------------------------------------------------------------------

CREATE VIEW mart_4_time_to_first_outcome AS
SELECT
    crime_month AS cohort_month,
    count(*) AS crimes_with_id,
    count(*) FILTER (WHERE months_to_first_outcome >= 0) AS crimes_with_outcome,
    coalesce(sum(months_to_first_outcome) FILTER (WHERE months_to_first_outcome >= 0), 0)
        AS months_sum,
    round(avg(months_to_first_outcome) FILTER (WHERE months_to_first_outcome >= 0), 2)
        AS avg_months,
    (percentile_cont(0.5) WITHIN GROUP (ORDER BY months_to_first_outcome)
        FILTER (WHERE months_to_first_outcome >= 0))::numeric AS median_months,
    count(*) FILTER (WHERE months_to_first_outcome < 0) AS contradictory,
    count(*) FILTER (WHERE first_outcome_month IS NULL) AS no_outcome_recorded
FROM crime_outcome_summary
GROUP BY crime_month;

COMMENT ON VIEW mart_4_time_to_first_outcome IS
    'Data mart 4: time from crime registration to the first outcome, per cohort (crime month). '
    'Unit: crime (distinct Crime ID). First outcome = earliest outcome with a known type. '
    'Precision is one month: 0 = same month. Only crimes with a non-negative time are in the '
    'average and median; contradictory (outcome before the crime, listed in '
    'quality_negative_time_to_first_outcome) and no_outcome_recorded '
    '(unknown) are counted separately. crimes_with_outcome + contradictory + no_outcome_recorded '
    '= crimes_with_id. To combine cohorts, use months_sum / crimes_with_outcome, not the average '
    'of averages; medians cannot be combined.';
COMMENT ON COLUMN mart_4_time_to_first_outcome.months_sum IS 'Sum of months over crimes_with_outcome (0 if none).';
COMMENT ON COLUMN mart_4_time_to_first_outcome.avg_months IS 'months_sum / crimes_with_outcome, 2 decimals. NULL if no crime has an outcome.';
COMMENT ON COLUMN mart_4_time_to_first_outcome.median_months IS
    'Median of the months (continuous: the mean of the two middle values for an even count). NULL if no crime has an outcome.';

-- Data mart 5 -------------------------------------------------------------------------------

CREATE VIEW mart_5_arrest_share AS
SELECT
    s.object_of_search,
    count(*) AS searches,
    count(*) FILTER (WHERE so.category = 'arrest') AS arrests,
    count(*) FILTER (WHERE so.category = 'other') AS other_outcome,
    count(*) FILTER (WHERE so.category = 'unknown' OR so.category IS NULL) AS outcome_unknown,
    round(100.0 * count(*) FILTER (WHERE so.category = 'arrest') / nullif(count(*), 0), 2)
        AS arrest_pct
FROM stop_search s
LEFT JOIN search_outcome so ON so.outcome = s.outcome
GROUP BY s.object_of_search;

COMMENT ON VIEW mart_5_arrest_share IS
    'Data mart 5: share of searches that ended in an arrest, per object of search, over all '
    'imported months. Unit: search (one row of the stop-and-search file; identical rows are '
    'kept). Arrest = Suspect arrested for any reason; a court summons is not an arrest. '
    'object_of_search NULL = purpose unknown, its own group. outcome_unknown = outcome missing, '
    'not in the mapping table, or recorded as unavailable; these searches are in the denominator.';
COMMENT ON COLUMN mart_5_arrest_share.arrest_pct IS 'arrests / searches * 100, 2 decimals.';

-- Relation checks after loading (WARN, separate counters) ---------------------------------

CREATE VIEW quality_unlinked_outcome AS
SELECT o.month, o.crime_id, count(*) AS outcome_rows
FROM outcome o
WHERE NOT EXISTS (SELECT 1 FROM crime c WHERE c.crime_id = o.crime_id)
GROUP BY o.month, o.crime_id;

COMMENT ON VIEW quality_unlinked_outcome IS
    'Check unlinked_outcome (WARN): outcomes whose crime is not in the crime table, one row per '
    'outcome month and '
    'Crime ID. Main counter: count(DISTINCT crime_id); also sum(outcome_rows). Current state: '
    'the row disappears when the crime is loaded later. Outcome rows of any type count.';

CREATE VIEW quality_negative_time_to_first_outcome AS
SELECT crime_id, crime_month, first_outcome_month, months_to_first_outcome
FROM crime_outcome_summary
WHERE months_to_first_outcome < 0;

COMMENT ON VIEW quality_negative_time_to_first_outcome IS
    'Check negative_time_to_first_outcome (WARN): crimes whose first known outcome is recorded '
    'before the crime month, one row '
    'per Crime ID. Same logic as data mart 4 (crime_outcome_summary); count(*) equals the sum of '
    'mart_4_time_to_first_outcome.contradictory.';
