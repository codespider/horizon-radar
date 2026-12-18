-- Ranked stories: every scored story (any score), one row per (source, external_id).
-- Consumers apply the score threshold when reading.
-- Runs unchanged on local Postgres and Aurora DSQL: no foreign keys, sequences, triggers or secondary indexes. Safe to re-run.
-- On Aurora DSQL, run this as a single statement (one DDL per transaction).
CREATE TABLE IF NOT EXISTS ranked_stories (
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
    prompt_version text,  -- sha256[:12] of the scoring prompt; NULL = scored before versioning
    scored_at   timestamptz NOT NULL,
    PRIMARY KEY (source, external_id)
);
