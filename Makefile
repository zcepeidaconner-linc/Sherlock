# Everyday commands. CI runs `make ci-backend` and `make ci-frontend`, so what
# passes here passes there; `make check` runs both.

# The Supabase CLI, pinned, run through npx so nothing is installed globally.
SUPABASE ?= npx --yes supabase@2.120.0
# Containers the database checks do not need. `make db-start` starts them all.
CI_EXCLUDE := studio,realtime,edge-runtime,logflare,vector,imgproxy,mailpit,supavisor
# The branch or commit a change goes onto, for the migration guard. CI sets it.
BASE ?=
# The Python tools, run through uv from uv.lock.
UV ?= uv
# The front end's tools (web/), on Node 24: `nvm use` reads .nvmrc.
NPM ?= npm
# The production image's local tag: the project's slug, from Copier's answers.
IMAGE ?= $(shell sed -n 's/^project_slug: //p' .copier-answers.yml):local
# The audit's tools, pinned. gitleaks runs from its image, by digest; git in it
# is told to trust the mounted repository, which another user owns.
PIP_AUDIT ?= uvx --from pip-audit==2.10.1 pip-audit
GITLEAKS ?= docker run --rm -v "$(CURDIR):/repo" \
  -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/repo \
  ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f

.PHONY: db-start db-stop db-wipe db-reset db-test db-advisors check-migrations ci-db probe \
        api py-test lint test ci-python ci-backend \
        dev web-check types types-db types-api types-check-db types-check-api \
        ci-frontend check image image-check audit

## The local Supabase stack, on the ports in supabase/config.toml.
db-start:
	$(SUPABASE) start

## Stop the stack; its data is kept for the next start.
db-stop:
	$(SUPABASE) stop

## Stop the stack and discard its data, so the next start applies every
## migration afresh. (A start on kept data does not re-run migrations.)
db-wipe:
	$(SUPABASE) stop --no-backup

## Rebuild the local database from the migrations and supabase/seed.sql.
db-reset:
	$(SUPABASE) db reset

## The pgTAP tests in supabase/tests.
db-test:
	$(SUPABASE) test db

## Supabase's security advisors. They do not examine the api schema; the
## catalog guard (supabase/tests/database/00_catalog_guard.test.sql) does.
db-advisors:
	$(SUPABASE) db advisors --local --type security --fail-on info

## The migration guard and its tests. BASE=origin/main compares with main.
check-migrations:
	python3 -m unittest discover -s tools -p 'test_*.py'
	python3 tools/check_migrations.py $(if $(BASE),--base $(BASE),)

## Everything CI's database checks run, ending with the daily probe against
## the local stack: the settings production must match.
ci-db: check-migrations
	$(SUPABASE) start -x $(CI_EXCLUDE)
	$(SUPABASE) test db
	$(SUPABASE) db advisors --local --type security --fail-on info
	$(MAKE) --no-print-directory probe

## The daily probe (.github/workflows/probe.yml), against the local stack, as
## .env.example names it: the anonymous role reads nothing, GraphQL is off,
## sign-ups are refused.
probe:
	PROBE_SUPABASE_URL=$$(sed -n 's/^VITE_SUPABASE_URL=//p' .env.example) \
	PROBE_PUBLISHABLE_KEY=$$(sed -n 's/^VITE_SUPABASE_PUBLISHABLE_KEY=//p' .env.example) \
	  python3 tools/probe.py

## The API on http://127.0.0.1:8000, reloading on every change. Reads .env.
api:
	$(UV) run uvicorn server.api.main:app --reload --port 8000

## The back end's tests. They need the local stack: make db-start.
py-test:
	$(UV) run pytest -q

## The linter and the layer rules.
lint:
	$(UV) run ruff check .
	$(UV) run lint-imports

## Every test: the database's, the back end's, then the front end's.
test: db-test py-test web/node_modules
	cd web && $(NPM) test

## Everything CI's Python checks run. Needs the local stack.
ci-python:
	$(UV) sync --locked
	$(UV) run ruff check .
	$(UV) run lint-imports
	$(UV) run pytest -q

## Everything CI's backend job runs: the database's checks, Python's, and the
## check that web/src/lib/database.types.ts matches the database.
ci-backend: ci-db ci-python types-check-db

## The front end's packages, exactly as web/package-lock.json pins them.
## Installed again whenever the lock file changes.
web/node_modules: web/package-lock.json
	cd web && $(NPM) ci
	@touch web/node_modules

## Supabase, the API and the Vite dev server together: open
## http://127.0.0.1:5173. Ctrl-C stops the API and Vite; make db-stop stops
## Supabase.
dev: db-start web/node_modules
	@test -f .env || cp .env.example .env
	@trap 'kill 0' EXIT; $(UV) run uvicorn server.api.main:app --reload --port 8000 & \
	  cd web && $(NPM) run dev

## Regenerate the TypeScript types from what they describe: the database's api
## schema (needs the local stack) and the API's routes.
types: types-db types-api

types-db:
	@tmp=$$(mktemp); $(SUPABASE) gen types typescript --local --schema api > $$tmp \
	  && cat $$tmp > web/src/lib/database.types.ts; status=$$?; rm -f $$tmp; exit $$status

types-api: web/node_modules
	@tmp=$$(mktemp); $(UV) run python -m server.api.openapi > $$tmp \
	  && (cd web && npx openapi-typescript $$tmp -o src/lib/api.types.ts); \
	  status=$$?; rm -f $$tmp; exit $$status

## Fail when a committed types file no longer matches what it is generated
## from: run make types and commit the result.
types-check-db: types-db
	git diff --exit-code -- web/src/lib/database.types.ts

types-check-api: types-api
	git diff --exit-code -- web/src/lib/api.types.ts

## The front end's lint, types, tests, production build and size budget.
web-check: web/node_modules
	cd web && $(NPM) run lint && $(NPM) run typecheck && $(NPM) test \
	  && $(NPM) run build && $(NPM) run budget

## Everything CI's frontend job runs.
ci-frontend: web-check types-check-api

## Everything CI runs except building the image (make image-check): run it
## before pushing.
check: ci-backend ci-frontend audit

## The production image, built as Railway builds it but with placeholder
## public values: for checking the image, not for deploying it.
image:
	docker build -f deploy/Dockerfile -t $(IMAGE) \
	  --build-arg VITE_SUPABASE_URL=https://example.supabase.co \
	  --build-arg VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_placeholder .

## Everything CI's docker job runs: build the image, then check it from inside.
image-check: image
	docker run --rm -i --entrypoint sh $(IMAGE) -s < deploy/check-image.sh

## Everything CI's audit job runs: known vulnerabilities in the runtime
## packages (Python's, exactly as uv.lock pins them, and the browser's), then
## secrets anywhere in the git history (.gitleaks.toml has the one exception).
audit:
	@tmp=$$(mktemp); $(UV) export --frozen --no-dev --no-emit-project --format requirements-txt -o $$tmp > /dev/null \
	  && $(PIP_AUDIT) --requirement $$tmp --disable-pip --strict; status=$$?; rm -f $$tmp; exit $$status
	cd web && $(NPM) audit --omit=dev --audit-level=high
	$(GITLEAKS) git /repo --redact --no-banner
