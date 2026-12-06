-- Cross-checks of the data marts. Not applied by init-db (it only runs sql/*.sql).
-- Run: docker compose exec -T db psql -U <user> -d <database> -f - < sql/checks/marts_crosscheck.sql
-- Every row is one check: expected and actual must be equal (ok = true).
--
-- Part 1 holds for any data: each figure is computed a second, independent way.
-- Part 2 compares with the profiling figures (docs/02_profileerimine.md) and only holds for the
-- 2014-06..2017-05 files that were profiled.

-- This one query has many parallel hash joins; with parallel workers it outgrows the 64 MB
-- /dev/shm of the Docker container ("could not resize shared memory segment"). With 256 MB
-- it ran, but slower than serial on the full data (201-237 s vs 129 s), so it runs serial.
-- Session only.
SET max_parallel_workers_per_gather = 0;

WITH active_street AS (
    -- Active import = latest SUCCESS per file type and period.
    SELECT DISTINCT ON (period) period, rows_loaded
    FROM import_run
    WHERE file_type = 'street' AND status = 'SUCCESS'
    ORDER BY period, finished_at DESC, id DESC
),
m1_month AS (SELECT month, sum(crime_records) AS total FROM mart_1_crimes GROUP BY month),
m3 AS (SELECT * FROM mart_3_charge_share),
m4 AS (SELECT * FROM mart_4_time_to_first_outcome),
-- Independent first outcome per crime: DISTINCT ON instead of min() + group by.
first_outcome AS (
    SELECT DISTINCT ON (o.crime_id) o.crime_id, o.month
    FROM outcome o
    JOIN outcome_type ot USING (outcome_type)
    ORDER BY o.crime_id, o.month
),
gaps AS (
    SELECT
        (extract(year FROM age(f.month, c.month)) * 12 + extract(month FROM age(f.month, c.month)))::int
            AS months
    FROM (SELECT DISTINCT crime_id, month FROM crime WHERE crime_id IS NOT NULL) c
    JOIN first_outcome f USING (crime_id)
),
checks (part, check_name, expected, actual) AS (
    -- Part 1: invariants --------------------------------------------------------------------
    SELECT 1, '1-2: months where mart 1 sum <> mart 2', 0::numeric,
        (SELECT count(*) FROM mart_2_year_over_year m2 LEFT JOIN m1_month m1 USING (month)
         WHERE m2.crime_records <> coalesce(m1.total, 0))::numeric
    UNION ALL
    SELECT 1, '1: total = rows in crime', (SELECT count(*) FROM crime),
        (SELECT sum(crime_records) FROM mart_1_crimes)
    UNION ALL
    SELECT 1, '2: total = rows_loaded of active street imports',
        (SELECT sum(rows_loaded) FROM active_street),
        (SELECT sum(crime_records) FROM mart_2_year_over_year)
    UNION ALL
    SELECT 1, '2: change = crime count difference (months differing)', 0,
        (SELECT count(*) FROM mart_2_year_over_year m
         WHERE m.change IS DISTINCT FROM
               (SELECT count(*) FROM crime c WHERE c.month = m.month)
             - (SELECT CASE WHEN EXISTS (SELECT 1 FROM active_street a WHERE a.period = m.prev_year_month)
                       THEN (SELECT count(*) FROM crime c WHERE c.month = m.prev_year_month) END))
    UNION ALL
    SELECT 1, '3: crimes_with_id = distinct Crime IDs',
        (SELECT count(DISTINCT crime_id) FROM crime), (SELECT sum(crimes_with_id) FROM m3)
    UNION ALL
    SELECT 1, '3: cohorts where states do not add up', 0,
        (SELECT count(*) FROM m3 WHERE charged + other_outcome + not_recorded <> crimes_with_id)
    UNION ALL
    SELECT 1, '3: charged = crimes with a charged outcome (EXISTS)',
        (SELECT count(DISTINCT c.crime_id) FROM crime c WHERE EXISTS (
            SELECT 1 FROM outcome o JOIN outcome_type ot USING (outcome_type)
            WHERE o.crime_id = c.crime_id AND ot.category = 'charged')),
        (SELECT sum(charged) FROM m3)
    UNION ALL
    SELECT 1, '4: cohorts where groups do not add up', 0,
        (SELECT count(*) FROM m4
         WHERE crimes_with_outcome + contradictory + no_outcome_recorded <> crimes_with_id)
    UNION ALL
    SELECT 1, '3-4: cohorts where denominators or unknowns differ', 0,
        (SELECT count(*) FROM m3 FULL JOIN m4 USING (cohort_month)
         WHERE m3.crimes_with_id IS DISTINCT FROM m4.crimes_with_id
            OR m3.not_recorded IS DISTINCT FROM m4.no_outcome_recorded)
    UNION ALL
    SELECT 1, '4: crimes with outcome (independent, DISTINCT ON)',
        (SELECT count(*) FROM gaps WHERE months >= 0), (SELECT sum(crimes_with_outcome) FROM m4)
    UNION ALL
    SELECT 1, '4: months sum (independent, age())',
        (SELECT sum(months) FROM gaps WHERE months >= 0), (SELECT sum(months_sum) FROM m4)
    UNION ALL
    SELECT 1, '4: contradictory = rows in the negative time view',
        (SELECT count(*) FROM quality_negative_time_to_first_outcome),
        (SELECT sum(contradictory) FROM m4)
    UNION ALL
    SELECT 1, '4: contradictory (independent, age())',
        (SELECT count(*) FROM gaps WHERE months < 0), (SELECT sum(contradictory) FROM m4)
    UNION ALL
    SELECT 1, '5: searches = rows in stop_search', (SELECT count(*) FROM stop_search),
        (SELECT sum(searches) FROM mart_5_arrest_share)
    UNION ALL
    SELECT 1, '5: groups where outcomes do not add up', 0,
        (SELECT count(*) FROM mart_5_arrest_share WHERE arrests + other_outcome + outcome_unknown <> searches)
    UNION ALL
    SELECT 1, 'unlinked_outcome: unlinked IDs (independent, LEFT JOIN)',
        (SELECT count(DISTINCT o.crime_id) FROM outcome o
         LEFT JOIN (SELECT DISTINCT crime_id FROM crime) c USING (crime_id) WHERE c.crime_id IS NULL),
        (SELECT count(DISTINCT crime_id) FROM quality_unlinked_outcome)
    UNION ALL
    SELECT 1, 'crime IDs in more than one month (cohort ambiguous)', 0,
        (SELECT count(*) FROM (SELECT crime_id FROM crime WHERE crime_id IS NOT NULL
                               GROUP BY crime_id HAVING count(DISTINCT month) > 1) x)
    -- Part 2: profiling figures (2014-06..2017-05 files) ------------------------------------
    -- 2 238 215 rows with an ID (P1) minus 77 457 repeated records: rows equal in every column
    -- but Last outcome category, counted in the source file (exact copies alone: 27 951, P2).
    UNION ALL SELECT 2, 'P1: crime records (ID rows minus repeated records)', 2160758,
        (SELECT sum(crime_records) FROM mart_1_crimes)
    UNION ALL SELECT 2, 'P2: crimes (distinct IDs)', 2141607, (SELECT sum(crimes_with_id) FROM m3)
    UNION ALL SELECT 2, 'P9: charged crimes', 222593, (SELECT sum(charged) FROM m3)
    UNION ALL SELECT 2, 'P4: crimes with an outcome', 1446195,
        (SELECT sum(crimes_with_outcome + contradictory) FROM m4)
    UNION ALL SELECT 2, 'P11: negative times', 832, (SELECT sum(contradictory) FROM m4)
    UNION ALL SELECT 2, 'P11: 0 months', 606523, (SELECT count(*) FROM gaps WHERE months = 0)
    UNION ALL SELECT 2, 'P11: 1 month', 451862, (SELECT count(*) FROM gaps WHERE months = 1)
    UNION ALL SELECT 2, 'P11: 2-3 months', 280767, (SELECT count(*) FROM gaps WHERE months BETWEEN 2 AND 3)
    UNION ALL SELECT 2, 'P11: 4-6 months', 79795, (SELECT count(*) FROM gaps WHERE months BETWEEN 4 AND 6)
    UNION ALL SELECT 2, 'P11: 7-12 months', 21382, (SELECT count(*) FROM gaps WHERE months BETWEEN 7 AND 12)
    UNION ALL SELECT 2, 'P11: > 12 months', 5034, (SELECT count(*) FROM gaps WHERE months > 12)
    UNION ALL SELECT 2, 'P11: mean months (1 decimal)', 1.2,
        (SELECT round(sum(months_sum) / sum(crimes_with_outcome), 1) FROM m4)
    UNION ALL SELECT 2, 'P11: median months (all cohorts)', 1,
        (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY months)::numeric FROM gaps WHERE months >= 0)
    UNION ALL SELECT 2, 'P4: unlinked outcome IDs', 24032,
        (SELECT count(DISTINCT crime_id) FROM quality_unlinked_outcome)
    UNION ALL SELECT 2, 'P4: unlinked outcome rows', 33556,
        (SELECT sum(outcome_rows) FROM quality_unlinked_outcome)
    UNION ALL SELECT 2, 'P6/V4: months with a year-over-year change (from 2015-06)', 24,
        (SELECT count(change) FROM mart_2_year_over_year)
    UNION ALL SELECT 2, 'P5: searches', 302623, (SELECT sum(searches) FROM mart_5_arrest_share)
    UNION ALL SELECT 2, 'V11: purpose unknown', 86467,
        (SELECT searches FROM mart_5_arrest_share WHERE object_of_search IS NULL)
    UNION ALL SELECT 2, 'P13: outcome unavailable (Article found)', 57,
        (SELECT sum(outcome_unknown) FROM mart_5_arrest_share)
)
SELECT part, check_name, expected, actual, expected = actual AS ok
FROM checks
ORDER BY part, check_name;
