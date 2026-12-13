-- Grants for the `radar_app` database role on Aurora DSQL. It is already mapped
-- to the Lambda's IAM execution role. Run as `admin`, each statement in its own
-- transaction. Safe to repeat. Adjust the schema name if yours differs.
-- The Lambda IAM role needs only dsql:DbConnect, with DSQL_USER=radar_app and
-- DB_SCHEMA=radar.
GRANT USAGE ON SCHEMA radar TO radar_app;

GRANT SELECT ON radar.ranked_stories TO radar_app;
