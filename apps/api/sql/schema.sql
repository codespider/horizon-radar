-- Ranked stories read model. Runs unchanged on local Postgres and Aurora DSQL:
-- no foreign keys, sequences, triggers or indexes. Safe to re-run.
-- On Aurora DSQL, run this as a single statement (one DDL per transaction).
CREATE TABLE IF NOT EXISTS ranked_stories (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source      text NOT NULL,
    external_id text NOT NULL,
    title       text NOT NULL,
    url         text,
    points      integer,
    comments    integer,
    score       integer NOT NULL CHECK (score >= 0 AND score <= 100),
    reasoning   text NOT NULL,
    provider    text NOT NULL,
    model       text NOT NULL,
    scored_at   timestamptz NOT NULL
);
