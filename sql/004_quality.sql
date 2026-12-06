-- Quality log (catalog in docs/03_andmeleping.md, section 3).
-- Transactions as in import_run: for a successful import the log is written in the same
-- transaction as the data; for a failed import it is written after the ROLLBACK, separately.

CREATE TABLE IF NOT EXISTS quality_count (
    import_run_id bigint NOT NULL REFERENCES import_run (id),
    -- Check name from the quality catalog, e.g. invalid_month.
    check_id      text NOT NULL CHECK (check_id ~ '^[a-z][a-z0-9_]*$'),
    severity      text NOT NULL CHECK (severity IN ('INFO', 'WARN', 'FIX', 'REJECT', 'FATAL')),
    count         bigint NOT NULL CHECK (count >= 0),
    PRIMARY KEY (import_run_id, check_id)
);

COMMENT ON TABLE quality_count IS 'Total per check per import: input for the monthly import report (N4).';

CREATE TABLE IF NOT EXISTS quality_example (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    import_run_id bigint NOT NULL REFERENCES import_run (id),
    check_id      text NOT NULL CHECK (check_id ~ '^[a-z][a-z0-9_]*$'),
    severity      text NOT NULL CHECK (severity IN ('INFO', 'WARN', 'FIX', 'REJECT', 'FATAL')),
    line_number   bigint CHECK (line_number >= 1),
    column_name   text,
    value         text,
    reason        text NOT NULL
);

COMMENT ON TABLE quality_example IS
    'Every rejected row of a successful import (file via import_run, line number, reason); '
    'up to 5 examples per WARN/FIX check; up to 5 examples per check when the file fails.';

CREATE INDEX IF NOT EXISTS quality_example_import_run_idx ON quality_example (import_run_id);
