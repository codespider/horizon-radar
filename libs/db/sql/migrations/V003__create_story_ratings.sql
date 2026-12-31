-- The reader's verdict on a story, kept apart so that a scan never overwrites it.
-- Same Aurora DSQL restrictions as ranked_stories: no foreign keys, sequences, triggers or secondary indexes.
CREATE TABLE story_ratings (
    user_id         text NOT NULL,  -- 'default' while there is one user
    source          text NOT NULL,
    external_id     text NOT NULL,
    rating          text NOT NULL CHECK (rating IN ('bullseye', 'okay', 'skip')),
    reason          text,
    score_at_rating integer NOT NULL,
    model           text NOT NULL,
    prompt_version  text,
    rated_at        timestamptz NOT NULL,
    PRIMARY KEY (user_id, source, external_id)
);
