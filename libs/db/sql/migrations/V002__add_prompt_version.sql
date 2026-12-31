-- Records which scoring prompt produced each row (first 12 hex chars of the prompt's sha256).
-- Existing rows stay NULL = scored before prompts were versioned.
-- Nullable and without a default, so it is a metadata-only change that Aurora DSQL accepts.
-- radar_ingestion / radar_app need no new grant: table-level SELECT/INSERT/UPDATE covers new columns.
ALTER TABLE ranked_stories ADD COLUMN prompt_version text;
