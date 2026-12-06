-- Import report (N4): plain views over the run log and the quality log. The report command
-- (crime-pipeline report) reads only these views. An import is active if it is the latest SUCCESS
-- of its file type and month; consistency is checked for active imports only.
--
-- Views hold no data, so init-db drops and recreates them (same rule as 005_marts.sql).
-- Dependent views are dropped first. No CASCADE.

DROP VIEW IF EXISTS report_run;
DROP VIEW IF EXISTS report_quality_example;
DROP VIEW IF EXISTS report_quality;
DROP VIEW IF EXISTS report_import;

-- One row per file import ---------------------------------------------------------------------

CREATE VIEW report_import AS
WITH runs AS (
    SELECT
        r.*,
        max(r.id) FILTER (WHERE r.status = 'SUCCESS')
            OVER (PARTITION BY r.file_type, r.period) AS active_id,
        min(r.id) FILTER (WHERE r.status = 'SUCCESS')
            OVER (PARTITION BY r.file_type, r.period) AS first_success_id
    FROM import_run r
), flagged AS (
    SELECT
        runs.*,
        coalesce(runs.id = runs.active_id, false) AS is_active,
        coalesce(runs.status = 'SUCCESS' AND runs.id > runs.first_success_id, false)
            AS replaced_previous
    FROM runs
)
SELECT
    f.id AS import_run_id,
    f.monthly_run_id,
    f.period AS data_month,
    f.file_type,
    f.file_name,
    f.status,
    f.started_at,
    f.finished_at,
    f.is_active,
    f.replaced_previous,
    f.rows_read,
    f.rows_asb,
    f.rows_rejected,
    f.rows_duplicates_removed,
    f.rows_loaded,
    c.rows_in_table,
    c.rows_in_table = f.rows_loaded AS rows_consistent,
    f.error_message
FROM flagged f
-- Only the active import is compared: the rows of a replaced import are deleted, so its
-- rows_loaded is history, not today's row count (user decision on 6c). CASE runs only the
-- subquery of the file type.
CROSS JOIN LATERAL (
    SELECT CASE WHEN f.is_active THEN
        CASE f.file_type
            WHEN 'street' THEN (
                SELECT count(*) FROM crime t WHERE t.month = f.period AND t.import_run_id = f.id)
            WHEN 'outcomes' THEN (
                SELECT count(*) FROM outcome t WHERE t.month = f.period AND t.import_run_id = f.id)
            WHEN 'stop_search' THEN (
                SELECT count(*) FROM stop_search t
                WHERE t.period = f.period AND t.import_run_id = f.id)
        END
    END AS rows_in_table
) c;

COMMENT ON VIEW report_import IS
    'Import report: one row per file import (every attempt: SUCCESS, SKIPPED, FAILED, STARTED). '
    'data_month is NULL when the file was rejected before its month was known (K1.1, K1.3).';
COMMENT ON COLUMN report_import.is_active IS
    'The latest SUCCESS of this file type and month: its rows are the data in the tables. '
    'A later FAILED or SKIPPED attempt does not change it.';
COMMENT ON COLUMN report_import.replaced_previous IS
    'A SUCCESS that replaced an earlier SUCCESS of the same file type and month (N3.3).';
COMMENT ON COLUMN report_import.rows_in_table IS
    'Rows of this import in its data table today. Only for the active import, else NULL.';
COMMENT ON COLUMN report_import.rows_consistent IS
    'Active import: rows_loaded equals rows_in_table (consistency check). Else NULL.';

-- Quality log with the run, month and file of each finding -----------------------------------

CREATE VIEW report_quality AS
SELECT
    r.monthly_run_id,
    r.id AS import_run_id,
    r.period AS data_month,
    r.file_type,
    r.file_name,
    r.status AS import_status,
    q.check_id,
    q.severity,
    q.count
FROM quality_count q
JOIN import_run r ON r.id = q.import_run_id;

COMMENT ON VIEW report_quality IS
    'Import report: number of cases per check and import (checks with no case are not stored). '
    'FATAL is the check that stopped a FAILED import.';

CREATE VIEW report_quality_example AS
SELECT
    r.monthly_run_id,
    r.id AS import_run_id,
    r.period AS data_month,
    r.file_type,
    r.file_name,
    e.check_id,
    e.severity,
    e.line_number,
    e.column_name,
    e.value,
    e.reason
FROM quality_example e
JOIN import_run r ON r.id = e.import_run_id;

COMMENT ON VIEW report_quality_example IS
    'Import report: stored examples (every rejected row of a SUCCESS; up to 5 per WARN/FIX check; '
    'up to 5 per check of a FAILED import). line_number is the line of the source file.';

-- One row per automatic run (run log) --------------------------------------------------------

CREATE VIEW report_run AS
SELECT
    m.id AS run_id,
    m.status,
    m.started_at,
    m.finished_at,
    count(r.id) AS files_total,
    count(r.id) FILTER (WHERE r.status = 'SUCCESS') AS files_success,
    count(r.id) FILTER (WHERE r.status = 'SKIPPED') AS files_skipped,
    count(r.id) FILTER (WHERE r.status = 'FAILED') AS files_failed,
    min(r.period) AS first_data_month,
    max(r.period) AS last_data_month,
    coalesce(sum(r.rows_read) FILTER (WHERE r.status = 'SUCCESS'), 0) AS rows_read,
    coalesce(sum(r.rows_asb) FILTER (WHERE r.status = 'SUCCESS'), 0) AS rows_asb,
    coalesce(sum(r.rows_rejected) FILTER (WHERE r.status = 'SUCCESS'), 0) AS rows_rejected,
    coalesce(sum(r.rows_duplicates_removed) FILTER (WHERE r.status = 'SUCCESS'), 0)
        AS rows_duplicates_removed,
    coalesce(sum(r.rows_loaded) FILTER (WHERE r.status = 'SUCCESS'), 0) AS rows_loaded,
    m.error_message
FROM monthly_run m
LEFT JOIN import_run r ON r.monthly_run_id = m.id
GROUP BY m.id;

COMMENT ON VIEW report_run IS
    'Import report, run log (N4.1): one row per run-monthly with its result, the number of '
    'files per status and the volume of the successful imports. error_message: why the run '
    'as a whole failed (infrastructure, interruption); file errors are in report_import.';
COMMENT ON COLUMN report_run.rows_read IS
    'Rows read by the successful imports of the run; a FAILED file loaded nothing.';
