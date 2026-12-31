-- Database roles on Aurora DSQL. Run as `admin`, each statement in its own
-- transaction. Adjust the schema name if yours differs.
--
-- One-time role creation and IAM mapping (NOT re-runnable: CREATE ROLE fails if
-- the role exists). Replace the ARNs with each Lambda's own execution role:
--   CREATE ROLE radar_app WITH LOGIN;
--   AWS IAM GRANT radar_app TO 'arn:aws:iam::<account>:role/<api-lambda-role>';
--   CREATE ROLE radar_ingestion WITH LOGIN;
--   AWS IAM GRANT radar_ingestion TO 'arn:aws:iam::<account>:role/<radar-lambda-role>';
-- Each Lambda's IAM role needs dsql:DbConnect on the cluster.

-- API Lambda (DATABASE_URL role radar_app): reads stories, reads and
-- writes ratings. Safe to repeat.
GRANT USAGE ON SCHEMA radar TO radar_app;

GRANT SELECT ON radar.ranked_stories TO radar_app;

GRANT SELECT, INSERT, UPDATE ON radar.story_ratings TO radar_app;

-- Scanner Lambda (DATABASE_URL role radar_ingestion): `radar scan`
-- writes ranked_stories. Safe to repeat.
GRANT USAGE ON SCHEMA radar TO radar_ingestion;

GRANT SELECT, INSERT, UPDATE ON radar.ranked_stories TO radar_ingestion;
