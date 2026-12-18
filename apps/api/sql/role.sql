-- Grants for the `radar_app` database role on Aurora DSQL. It is already mapped
-- to the Lambda's IAM execution role. Run as `admin`, each statement in its own
-- transaction. Safe to repeat. Adjust the schema name if yours differs.
-- The Lambda IAM role needs only dsql:DbConnect, with DSQL_USER=radar_app and
-- DB_SCHEMA=radar.
GRANT USAGE ON SCHEMA radar TO radar_app;

GRANT SELECT ON radar.ranked_stories TO radar_app;

-- The scanner (`radar scan`) writes ranked_stories, so whatever runs it needs a
-- writer role (or `admin`). Map `radar_scanner` to that IAM role the same way
-- `radar_app` is mapped, then run as `admin`, each statement in its own
-- transaction. Run with DSQL_USER=radar_scanner and DB_SCHEMA=radar.
GRANT USAGE ON SCHEMA radar TO radar_scanner;

GRANT SELECT, INSERT, UPDATE ON radar.ranked_stories TO radar_scanner;
