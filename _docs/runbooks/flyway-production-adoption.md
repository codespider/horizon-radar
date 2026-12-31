# Runbook: adopting the production DSQL database into Flyway

Status: prepared, **not run**. Every step that touches the production cluster, even a read, needs the
owner's explicit approval first; the baseline (step 6) is approved separately and last. Nothing here is
part of ordinary migration runs, and no recipe, alias, hook or test performs it.

Why a baseline: the production database already holds the V003 schema, created by hand. Flyway would
otherwise try to create tables that exist. A baseline records "this database is at V003" without
replaying V001-V003 and without touching rows.

## What the Aurora DSQL plugin supports (to confirm before step 5)

The AWS plugin documents that a standalone `flyway baseline` is **not supported** on DSQL, so this
runbook never uses it. The plugin's own one-time procedure must be taken from its AWS documentation
and confirmed in step 4; the jar installed here ships no documentation. The working hypothesis,
rehearsed on **local Postgres only** (generic Flyway behaviour, not the DSQL plugin), is one `migrate`
run with baselining enabled by settings given on that command line only:

```sh
flyway -environment=production -baselineOnMigrate=true -baselineVersion=003 \
  -baselineDescription="baseline of existing database at V003" migrate
```

Local rehearsal result: plain `migrate` on a non-empty database without history fails ("Found
non-empty schema(s) but no schema history table") and changes nothing; the run above creates the
history table with a BASELINE row at 003, shows V001-V002 "Below Baseline", applies nothing and leaves
the rows untouched; later plain `migrate` reports nothing to apply. These flags are **never** put in
`flyway.toml`, a recipe or a compatibility alias, so an ordinary `just db migrate production` cannot
baseline.

## Steps (each one needs approval, and each reports back before the next)

1. **Local, no approval needed (done):** the expected schema is what V001-V003 produce on local
   Postgres. Build the reference inventory: `psql -X -v schema=public -f _docs/runbooks/schema-inventory.sql
   postgresql://radar:radar@127.0.0.1:5433/<scratch database made from V001-V003>`.
2. **Read-only inventory of production** (approval): same file, `-v schema=radar`, connected as `radar_dev` (the owner; USAGE and CREATE on `radar`)
   with a short-lived token (`PGPASSWORD="$(aws dsql generate-db-connect-auth-token ...)"`,
   `sslmode=verify-full`). Do not paste the token anywhere. Compare the sections up to and including
   "tables in the schema" with the reference (`diff`): columns, types, nullability, defaults, primary
   keys, checks, indexes. Compare owners and grants by hand with `apps/api/sql/role.sql`
   (`radar_app`: SELECT on `ranked_stories`, SELECT/INSERT/UPDATE on `story_ratings`; `radar_ingestion`:
   SELECT/INSERT/UPDATE on `ranked_stories`). Column order is not compared: production added
   `prompt_version` after creation and so does V002.
3. **Report** the comparison to the owner and stop. If anything differs, nothing is changed: report the
   differences; do not reconcile, drop, recreate or repair.
4. **Plugin check** (approval): `just db status production`, which runs `flyway info`, confirms the
   plugin recognises the cluster and what the history table looks like (expected: not initialised).
   Confirm the plugin's one-time baseline procedure against the AWS documentation and update this
   runbook if it differs from the hypothesis above.
5. **Rehearsal** (approval, on the target the owner chooses: a disposable DSQL cluster, or an isolated
   schema in the production cluster with the DDL listed beforehand and dropped afterwards with approval):
   run the baseline procedure there and check the history table.
6. **Baseline production** (separate approval, exact command shown first): run it once as above.
   Verify: `just db status production` shows the baseline at 003, `just db migrate production` reports
   nothing to apply, and row counts of `radar.ranked_stories` and `radar.story_ratings` are unchanged.

Migrations against production run one at a time, by one person: the plugin runs without an advisory
lock. Failed or partial migrations are reviewed by hand before any retry; nothing repairs history
automatically.
