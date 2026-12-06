-- Run metadata: one row per automatic run and one row per imported file.
-- Contract: docs/03_andmeleping.md; main design choices: README (Tehnilised valikud), docs/adr.
-- Transactions: SUCCESS is written in the same transaction as the data replacement, so a
-- successful import and its data commit together. FAILED and the error log are written
-- after the ROLLBACK, in a separate transaction, so they survive the failed import.

CREATE TABLE IF NOT EXISTS monthly_run (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status      text NOT NULL
        CHECK (status IN ('STARTED', 'SUCCESS', 'NO_NEW_DATA', 'FAILED')),
    -- Why the run as a whole failed (infrastructure, interruption); file errors are in import_run.
    error_message text
);

-- Databases created before stage 5 get the column on the next init-db.
ALTER TABLE monthly_run ADD COLUMN IF NOT EXISTS error_message text;

COMMENT ON TABLE monthly_run IS
    'One automatic run (run-monthly). NO_NEW_DATA proves that the monthly check happened (N3).';

CREATE TABLE IF NOT EXISTS import_run (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    monthly_run_id          bigint REFERENCES monthly_run (id),
    -- File type, period and checksum are unknown when K1 fails before they are determined.
    file_type               text CHECK (file_type IN ('street', 'outcomes', 'stop_search')),
    period                  date CHECK (extract(day FROM period) = 1),
    file_name               text NOT NULL,
    file_sha256             text CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
    file_size_bytes         bigint CHECK (file_size_bytes >= 0),
    started_at              timestamptz NOT NULL DEFAULT now(),
    finished_at             timestamptz,
    status                  text NOT NULL
        CHECK (status IN ('STARTED', 'SUCCESS', 'FAILED', 'SKIPPED')),
    -- K4.1 accounting groups: every source row is in exactly one group.
    rows_read               bigint CHECK (rows_read >= 0),
    rows_asb                bigint CHECK (rows_asb >= 0),
    rows_rejected           bigint CHECK (rows_rejected >= 0),
    rows_duplicates_removed bigint CHECK (rows_duplicates_removed >= 0),
    rows_loaded             bigint CHECK (rows_loaded >= 0),
    error_message           text,
    -- Target of the composite foreign keys (import_run_id, month/period) in the data tables:
    -- a data row can only belong to an import of the same period.
    CONSTRAINT import_run_id_period_key UNIQUE (id, period),
    -- A successful or skipped import always knows what it imported.
    CONSTRAINT import_run_identified_check CHECK (
        status NOT IN ('SUCCESS', 'SKIPPED')
        OR (file_type IS NOT NULL AND period IS NOT NULL AND file_sha256 IS NOT NULL)
    ),
    -- K4.1: rows read = ASB + rejected + duplicates removed + loaded. On SUCCESS all five
    -- counters must be filled (a group that does not occur is written as 0): a comparison
    -- with NULL is UNKNOWN, and CHECK would let UNKNOWN pass.
    CONSTRAINT import_run_balance_check CHECK (
        status <> 'SUCCESS'
        OR (
            rows_read IS NOT NULL
            AND rows_asb IS NOT NULL
            AND rows_rejected IS NOT NULL
            AND rows_duplicates_removed IS NOT NULL
            AND rows_loaded IS NOT NULL
            AND rows_read = rows_asb + rows_rejected + rows_duplicates_removed + rows_loaded
        )
    )
);

COMMENT ON TABLE import_run IS
    'One file import. The active import of a file type and period is its latest SUCCESS (K1.2).';

CREATE INDEX IF NOT EXISTS import_run_type_period_idx ON import_run (file_type, period);
