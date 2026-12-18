-- Records which scoring prompt produced each row (first 12 hex chars of the prompt's sha256).
-- Existing rows stay NULL = scored before prompts were versioned.
-- For databases created before this column existed; new databases get it from schema.sql.
-- Nullable and without a default, so it is a metadata-only change that DSQL accepts.
-- On DSQL run it as a single statement as `admin`, with the schema qualified (radar.ranked_stories).
-- radar_ingestion / radar_app need no new grant: table-level SELECT/INSERT/UPDATE covers new columns.
ALTER TABLE ranked_stories ADD COLUMN IF NOT EXISTS prompt_version text;
