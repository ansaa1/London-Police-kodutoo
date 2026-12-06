-- Mapping tables: source value -> category. The source value is the primary key,
-- so every value has exactly one mapping. Seed rows are only added when missing
-- (ON CONFLICT DO NOTHING): mappings changed later in the database survive a re-run.
-- Unknown values are still loaded into the data tables (logged as unknown_category), so there
-- are no foreign keys from the data tables to these tables; views use LEFT JOIN.

CREATE TABLE IF NOT EXISTS crime_type (
    crime_type text PRIMARY KEY
);

COMMENT ON TABLE crime_type IS
    'Known crime types (data marts 1-2). Anti-social behaviour is not a crime and is not loaded.';

INSERT INTO crime_type (crime_type) VALUES
    ('Bicycle theft'),
    ('Burglary'),
    ('Criminal damage and arson'),
    ('Drugs'),
    ('Other crime'),
    ('Other theft'),
    ('Possession of weapons'),
    ('Public order'),
    ('Robbery'),
    ('Shoplifting'),
    ('Theft from the person'),
    ('Vehicle crime'),
    ('Violence and sexual offences')
ON CONFLICT (crime_type) DO NOTHING;

CREATE TABLE IF NOT EXISTS outcome_type (
    outcome_type text PRIMARY KEY,
    category     text NOT NULL CHECK (category IN ('charged', 'other'))
);

COMMENT ON TABLE outcome_type IS
    'Outcome types (data marts 3-4). charged = a charge was brought: a direct charge or a court '
    'result, including acquittal. A charge is not a conviction. Every known type counts as an '
    'outcome for the first-outcome time.';

INSERT INTO outcome_type (outcome_type, category) VALUES
    ('Suspect charged', 'charged'),
    ('Suspect charged as part of another case', 'charged'),
    ('Offender sent to prison', 'charged'),
    ('Defendant found not guilty', 'charged'),
    ('Offender given community sentence', 'charged'),
    ('Offender fined', 'charged'),
    ('Offender given suspended prison sentence', 'charged'),
    ('Offender given conditional discharge', 'charged'),
    ('Court case unable to proceed', 'charged'),
    ('Offender otherwise dealt with', 'charged'),
    ('Offender ordered to pay compensation', 'charged'),
    ('Offender deprived of property', 'charged'),
    ('Offender given absolute discharge', 'charged'),
    ('Defendant sent to Crown Court', 'charged'),
    ('Investigation complete; no suspect identified', 'other'),
    ('Offender given a caution', 'other'),
    ('Offender given a drugs possession warning', 'other'),
    ('Local resolution', 'other'),
    ('Offender given penalty notice', 'other'),
    ('Unable to prosecute suspect', 'other'),
    ('Formal action is not in the public interest', 'other'),
    ('Further investigation is not in the public interest', 'other'),
    ('Action to be taken by another organisation', 'other')
ON CONFLICT (outcome_type) DO NOTHING;

CREATE TABLE IF NOT EXISTS search_outcome (
    outcome  text PRIMARY KEY,
    category text NOT NULL CHECK (category IN ('arrest', 'other', 'unknown'))
);

COMMENT ON TABLE search_outcome IS
    'Stop-and-search outcomes (data mart 5). arrest = Suspect arrested, for any reason. '
    'A court summons is not an arrest. unknown = the source says the detailed outcome is unavailable.';

INSERT INTO search_outcome (outcome, category) VALUES
    ('Suspect arrested', 'arrest'),
    ('Nothing found - no further action', 'other'),
    ('Offender given drugs possession warning', 'other'),
    ('Offender given penalty notice', 'other'),
    ('Local resolution', 'other'),
    ('Suspect summonsed to court', 'other'),
    ('Offender cautioned', 'other'),
    ('Article found - Detailed outcome unavailable', 'unknown')
ON CONFLICT (outcome) DO NOTHING;

-- The reference tables have 8-23 rows and change only here, too few changes for autovacuum to
-- ever analyze them; without statistics the planner guesses their size. The effect on the
-- query plans has not been measured.
ANALYZE crime_type, outcome_type, search_outcome;
