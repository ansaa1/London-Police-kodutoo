-- Data tables. Only the rows and columns needed by data marts, relations or checks are loaded.
-- Surrogate keys change when a period is reloaded: never reference them from outside (ADR-0002).
-- The composite foreign key (import_run_id, month/period) guarantees in the database that a
-- row belongs to an import of the same period. The loader already guarantees it (K3.7, K3.18).

CREATE TABLE IF NOT EXISTS crime (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    import_run_id bigint NOT NULL,
    month         date NOT NULL CHECK (extract(day FROM month) = 1),
    crime_id      text,
    police_force  text,
    lsoa_code     text,
    lsoa_name     text,
    borough       text,
    crime_type    text,
    CONSTRAINT crime_import_run_fkey
        FOREIGN KEY (import_run_id, month) REFERENCES import_run (id, period)
);

COMMENT ON TABLE crime IS
    'One crime record (non-ASB row of the street file); exact copies removed (decision 8a). '
    'crime_id repeats: several records of one crime are always in the same month and LSOA.';
COMMENT ON COLUMN crime.crime_id IS 'Source Crime ID, kept as is. NULL for a crime without an ID.';
COMMENT ON COLUMN crime.police_force IS 'Source Reported by.';
COMMENT ON COLUMN crime.borough IS
    'One of the 33 London boroughs or ''Outside London''; derived from lsoa_name at import. NULL = unknown.';

CREATE INDEX IF NOT EXISTS crime_month_idx ON crime (month);
-- crime_id joins crimes and outcomes in data marts 3-4 and K5 (crime_outcome_summary). The month
-- is included so the join reads only the index, in crime_id order (index-only scan). With a
-- plain crime_id index the table was read in random order: 24-29 s instead of ~4 s on the full
-- data (stage 7). The covering index replaces the plain one; the DROP updates older databases.
DROP INDEX IF EXISTS crime_crime_id_idx;
CREATE INDEX IF NOT EXISTS crime_crime_id_month_idx ON crime (crime_id) INCLUDE (month);

CREATE TABLE IF NOT EXISTS outcome (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    import_run_id bigint NOT NULL,
    month         date NOT NULL CHECK (extract(day FROM month) = 1),
    crime_id      text NOT NULL,
    outcome_type  text NOT NULL,
    CONSTRAINT outcome_import_run_fkey
        FOREIGN KEY (import_run_id, month) REFERENCES import_run (id, period)
);

COMMENT ON TABLE outcome IS
    'One recorded outcome event. Identical rows are kept (decision 8b). No foreign key to crime: '
    'outcomes whose crime is not (yet) loaded are kept and counted by K5.1.';

CREATE INDEX IF NOT EXISTS outcome_month_idx ON outcome (month);
-- Covering index for the same join, see crime_crime_id_month_idx.
DROP INDEX IF EXISTS outcome_crime_id_idx;
CREATE INDEX IF NOT EXISTS outcome_crime_id_cover_idx ON outcome (crime_id) INCLUDE (month, outcome_type);

CREATE TABLE IF NOT EXISTS stop_search (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    import_run_id    bigint NOT NULL,
    period           date NOT NULL CHECK (extract(day FROM period) = 1),
    object_of_search text,
    outcome          text,
    CONSTRAINT stop_search_import_run_fkey
        FOREIGN KEY (import_run_id, period) REFERENCES import_run (id, period)
);

COMMENT ON TABLE stop_search IS
    'One search (assumption: one searched person or vehicle). Identical rows are kept (decision 8c).';
COMMENT ON COLUMN stop_search.period IS 'Month of the imported file; the source Date is checked but not loaded.';
COMMENT ON COLUMN stop_search.object_of_search IS 'NULL = purpose unknown, its own group in data mart 5.';
COMMENT ON COLUMN stop_search.outcome IS 'NULL = outcome unknown, its own group in data mart 5.';

CREATE INDEX IF NOT EXISTS stop_search_period_idx ON stop_search (period);
