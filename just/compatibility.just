# Legacy command names, kept so CI, scripts and habits keep working. Each only forwards to the namespaced
# recipe (no logic of its own). Remove once everything uses `just db|api|radar|lambda ...`.

# Same as `just db up`
db-up: db::up

# Same as `just db down`
db-down: db::down

# Same as `just db migrate` (local Flyway migration; there is no schema.sql any more)
db-schema: db::migrate

# Same as `just db seed`
db-seed: db::seed

# Same as `just api dev`
api-dev: api::dev

# Same as `just radar run ...`
run-radar *ARGS: (radar::run ARGS)

# Same as `just lambda build [api|radar|all]`
lambda-build target='all': (lambda::build target)

# Same as `just lambda smoke [api|radar|all]`
lambda-smoke target='all': (lambda::smoke target)

# Same as `just lambda deploy [api|radar|all]`
lambda-deploy target='all': (lambda::deploy target)
