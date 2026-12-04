# Sherlock

An internal tool started from the coding template. `.copier-answers.yml`
records the template version it came from; `uvx copier@9.18.2 update` brings in
a newer one as a diff to review. [deploy/README.md](deploy/README.md) explains
deploying it.

**Who can sign in:** accounts an administrator creates, with an email at `linchousing.org`, after passing MFA.

## Running the database locally

You need Docker, Node 24 (`.nvmrc` names it, for `nvm use`; it runs the pinned
Supabase CLI and the front end) and [uv](https://docs.astral.sh/uv/), which
brings Python 3.13 with it.

| Command | Does |
|---|---|
| `make db-start` | starts Supabase on ports 54410-54419 (the first run downloads its images) |
| `make db-reset` | rebuilds the database from `supabase/migrations` and `supabase/seed.sql` |
| `make db-test` | runs the pgTAP tests in `supabase/tests` |
| `make db-advisors` | runs Supabase's security advisors |
| `make check-migrations` | the migration guard; `BASE=origin/main` compares with main |
| `make ci-db` | everything CI's database checks run |
| `make db-stop` | stops the stack, keeping its data |
| `make db-wipe` | stops the stack and discards its data, so the next start applies every migration afresh |

`supabase/seed.sql` runs only locally. It gives `app_server` a local password
(`app-server-local-only`) and adds the `test_helpers` schema the tests use.

## Running the app

    make dev

starts the local Supabase stack, the API on http://127.0.0.1:8000 and Vite's
dev server, after copying `.env.example` to `.env` if there is no `.env` yet
and installing the front end's packages if they are missing. Open
http://127.0.0.1:5173. Vite passes `/api` and `/health` on to the API, so the
page and the API share one origin, as they do in production. Ctrl-C stops the
API and Vite; `make db-stop` stops Supabase.

To sign in, make yourself an account in the local Supabase Studio at http://127.0.0.1:54413
(Authentication -> Users -> Add user, with Auto Confirm User ticked), with an
email at an allowed domain. The first sign-in asks you to set up an authenticator
app; any app that shows six-digit codes works.

| Command | Does |
|---|---|
| `make dev` | Supabase, the API and Vite together |
| `make types` | regenerates `web/src/lib/database.types.ts` from the local database and `web/src/lib/api.types.ts` from the API's routes; run it after a migration or a route change and commit the result |
| `make web-check` | the front end's lint, type check, tests, production build and size budget |
| `make test` | the database's tests, the back end's, then the front end's |
| `make check` | everything CI runs except building the image: run it before pushing |

## Running the API

    make api

runs the API alone, reloading on every change, on http://127.0.0.1:8000:
`/health`, and everything under `/api`. `.env.example` turns the login on
(`APP_REQUIRE_LOGIN=1`), so on a laptop the API asks for a signed-in member
just as production does; production always does, and will not start with
`APP_REQUIRE_LOGIN=0`. The API's OpenAPI schema is at `/api/openapi.json`,
behind the login; `uv run python -m server.api.openapi` prints it without a
server.

| Command | Does |
|---|---|
| `make api` | runs the API, reloading on every change |
| `make py-test` | runs the back end's tests (they need the local stack) |
| `make lint` | ruff and the layer rules |
| `make ci-backend` | everything CI's backend job runs, including the check that `database.types.ts` is current |

### Settings

Environment variables, or lines in `.env`. The `VITE_` ones are built into the
page when it is built (`make dev`, `npm run build`), and the API reads some of
them too:

| Variable | Default | What it does |
|---|---|---|
| `DATABASE_URL` | none | `app_server`'s connection string |
| `APP_ENV` | `dev` | `production` turns the login on and makes Cloudflare Access required |
| `VITE_SUPABASE_URL` | none | the Supabase project people sign in with; the API accepts its sign-in tokens |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | none | that project's publishable key, built into the page; public by design, it opens nothing on its own |
| `APP_REQUIRE_LOGIN` | on in production | ask for a signed-in member on every `/api` request; production refuses to start with it off |
| `APP_CF_ACCESS_TEAM_DOMAIN`, `APP_CF_ACCESS_AUD` | none | Cloudflare Access, checked again at the origin; the app will not start in production without them |
| `SENTRY_DSN` | none | reports unexpected errors to Sentry |
| `VITE_SENTRY_DSN`, `VITE_POSTHOG_KEY` | none | the browser's error reports and analytics; the Content-Security-Policy allows their hosts only when they are set |
| `VITE_SENTRY_RELEASE` | none | the release the browser's errors are filed under |
| `SENTRY_AUTH_TOKEN`, `SENTRY_ORG`, `SENTRY_PROJECT` | none | read by the build only: it uploads the source maps to Sentry, then deletes them, so none are served |
| `APP_OUTBOUND_HOSTS` | none | the hosts the server may call, comma-separated |
| `APP_MAX_BODY_BYTES` | `1048576` | larger request bodies answer 413 |
| `APP_JOB_MAX_WORKERS` | `2` | threads for background jobs |

## The image, the audit and the probe

| Command | Does |
|---|---|
| `make image-check` | builds the production image (`deploy/Dockerfile`) as Railway does, then checks it from inside: it runs as uid 10001, can write nothing under `/app`, holds no test tools, source maps or `.env`, refuses to start in production without Cloudflare Access, and serves the app behind it |
| `make audit` | known vulnerabilities in the runtime packages (pip-audit for Python, npm audit for the browser), and secrets anywhere in the git history (gitleaks; `.gitleaks.toml` has the one exception) |
| `make probe` | the daily probe (`.github/workflows/probe.yml`) against the local stack: the anonymous role reads nothing, GraphQL is off, sign-ups are refused |

CI runs four jobs: backend (`make ci-backend`, whose database checks end with
`make probe`), frontend (`make ci-frontend`), docker (`make image-check`) and
audit (`make audit`). `make check` runs all but the docker job's; the audit
needs Docker too, for gitleaks. Dependabot proposes updates every week (`.github/dependabot.yml`);
the audit tools the Makefile pins are updated by hand.

## How the database is protected

- The REST API exposes only the `api` schema. `public` is not exposed and
  GraphQL is not installed.
- Every table in `api` has row-level security enabled and forced, and every
  rule calls `app.is_member()`: signed in, not anonymous, an email at an
  allowed domain, and MFA passed. The rules live in
  `app.allowed_email_domains` and `app.membership`.
- `anon`, meaning anyone holding the publishable key, has no rights in `api`
  or `app`.
- `app.stamp()` sets `created_by` and `updated_by` from the token, and
  `app.audit_row()` writes `app.audit_log`, which nobody can change.
- `supabase/tests/database/00_catalog_guard.test.sql` reads the catalogs and
  fails if any table, view or function in `api` breaks these rules. Supabase's
  advisors (`make db-advisors`) do not look at `api`; the guard does.

## How the back end is built

`server/` has three layers, and `make lint` holds them apart:

- `server/domain`: pure rules, no I/O. It imports nothing from the others.
- `server/data`: the only code that talks to Postgres. It imports nothing from
  the others.
- `server/api`: FastAPI, the only layer that combines them.

Every request passes through, outermost first: the request log, the security
headers, Cloudflare Access (when configured), CORS (the Vite dev server only,
never in production), the login, and the body-size limit.

When you add to it:

- **Give a feature its own folder,** `server/api/<feature>/`, with its routes
  in `router.py` and what they do in `service.py`. Only the service reaches
  `server.data`: `make lint` refuses a router that imports it
  (`tests/test_layers.py`).
- **Put every route under `/api`.** That is what puts it behind the login;
  `tests/api/test_app.py` fails for a route anywhere else.
- **Do a user's work as that user:**
  `with db.as_user(claims_of(request)) as conn:` runs as `authenticated` with
  their verified claims, so their rules and stamping apply. `db.as_system()`
  is `app_server` itself, which can read nothing in `api`.
- **Name the user with `who(request)`,** never with anything the browser sends.
- **Let unexpected errors become error IDs:** catch broadly only to
  `raise unexpected(exc)`; never put an exception's text in a response.
  `tests/api/test_error_text.py` reads the source for it.
- **Run long work as a job:** `get_queue().start(kind, fn, args, ...)`, polled
  at `GET /api/jobs/{id}`. A job that writes a user's rows takes their claims
  and writes through `db.as_user`.
- **Call another site only through `outbound.client()`,** after adding its
  host to `APP_OUTBOUND_HOSTS`.
- **Run CPU-heavy work in `workers.get_pool().run(fn, argsets)`,** with `fn`
  a module-level function.

## How the front end is built

`web/` is Vite, React and TypeScript, with no UI kit.

- **The API decides who gets in.** After every sign-in the page asks
  `GET /api/me`, and shows what the login answers: the app, the MFA screen,
  or the sign-in screen with the reason (`src/auth/useSession.ts`). A later
  call the login refuses moves the page the same way. There is no sign-up.
- **Read and write tables with `supabase`** (`src/lib/supabase.ts`), typed by
  `database.types.ts`; the database's rules decide what each member may do.
  Call the API's own routes with `apiFetch` (`src/lib/api.ts`), typed by
  `api.types.ts`; it sends the member's token.
- **Load a screen's data with `useData(key, fetcher)`** (`src/lib/useData.ts`).
  After a save call `invalidate(key)`, or use `optimistic(key, update, save)`
  to show the save at once. Signing out forgets every cached result.
- **Show a failure with `friendlyError(error)`** (`src/lib/errors.ts`), never
  its raw message. Anything unexpected goes to Sentry and the person sees its
  error ID. A screen that throws shows its error ID in its place, and the rest
  of the app keeps working.
- **Add a screen** as a file in `src/screens/` and a route in `src/Routes.tsx`,
  loaded with `lazy()` like the others, so it is downloaded only when opened.
- **The first load stays under 150 KB gzipped:** React and the Supabase
  client. The router, Sentry, PostHog and every screen load after sign-in or
  on demand. `npm run budget` fails a build over it.
- **Never `dangerouslySetInnerHTML`, `eval` or `new Function`.** The linter
  refuses them, and the Content-Security-Policy blocks inline scripts anyway.
- **Analytics** (PostHog) records page paths and the events the code names
  with `track()`, under the member's email: no autocapture, no recordings.
- **Keep the types current.** After a migration or an API change, run
  `make types` and commit the result; CI fails when they are stale.

## The example feature: notes

Notes go through every layer, as a pattern to copy and then remove:

- `supabase/migrations/20261014000000_notes.sql`: the table, its checks and
  indexes, its rules (every member reads every note; only its author changes
  or deletes it), stamping and the audit trail.
  `supabase/tests/database/05_notes.test.sql` tries it as each kind of user.
- `GET /api/notes/export`: `server/api/notes/router.py` calls its
  `service.py`, which reads through `db.as_user` (`server/data/notes.py`),
  writes the CSV in `server/domain/notes.py` (a cell a spreadsheet would run as
  a formula is written as text) and records `notes_exported` in the same
  transaction.
- `web/src/screens/notes/`: the list (newest first, 50 at a time), the editor
  (anyone else's note opens to read; the rules enforce it), and the export
  button. `notes.ts` is the only code that talks to the table.

To remove it, delete those files, `tests/api/test_notes_export.py`,
`tests/domain/test_notes.py`, and the notes routes in `server/api/main.py` and
`web/src/Routes.tsx`; write a migration that drops `api.notes` and deletes
`notes_exported` from `app.audit_event_kinds` (never edit the one that made
it); run `make types`; commit.

## Adding a table

Write it in a new migration, with all of this in the same file:

```sql
create table api.things (
    id          bigint generated always as identity primary key,
    title       text not null check (btrim(title) <> '' and char_length(title) <= 200),
    -- app.stamp() sets these whatever is sent; the defaults only make them
    -- optional in the generated types.
    created_by  uuid not null default auth.uid(),
    created_at  timestamptz not null default now(),
    updated_by  uuid not null default auth.uid(),
    updated_at  timestamptz not null default now()
);
create index things_created_by_idx on api.things (created_by);
comment on table api.things is 'What a thing is, in a sentence.';

alter table api.things enable row level security;
alter table api.things force row level security;
create policy things_select on api.things for select to authenticated
  using ((select app.is_member()));
create policy things_insert on api.things for insert to authenticated
  with check ((select app.is_member()));
create policy things_update on api.things for update to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()))
  with check ((select app.is_member()) and created_by = (select auth.uid()));
create policy things_delete on api.things for delete to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()));
grant select, insert, update, delete on api.things to authenticated;

create trigger things_stamp before insert or update on api.things
  for each row execute function app.stamp();
create trigger things_audit after insert or update or delete on api.things
  for each row execute function app.audit_row();
```

Then add a pgTAP file in `supabase/tests/database/` that tries the table as
`anon`, as a non-member and as members, the way `05_notes.test.sql` does,
and run `make types` so the front end sees the table.

## Adding a migration

    npx --yes supabase@2.120.0 migration new add_things

writes `supabase/migrations/<timestamp>_add_things.sql`. Then run
`make db-reset` and `make db-test`.

- **Never edit, rename or delete a migration once it is on main.** Production
  has run it, so a fix is a new migration. CI refuses the change otherwise.
- **Keep the running app working.** Add first, switch the code over, and
  remove in a later release, so it does not matter whether Supabase or the app
  deploys first.
- **If main gets a newer migration while your branch is open,** CI says yours
  would run out of order. Make a new one with `migration new` and move your SQL
  into it.
- **To change who may sign in,** write a migration that changes
  `app.allowed_email_domains` or `app.membership`. Do not change the answer in
  `.copier-answers.yml`: `copier update` would then edit the first migration,
  which CI refuses.

## Accounts

There is no sign-up. An administrator creates each account in the Supabase
dashboard (Authentication -> Users -> Add user, with Auto Confirm User ticked).

The sign-up hook (`app.before_user_created`) refuses any email outside the
allowed domains when an account is created through sign-up, but accounts an administrator creates in the dashboard or through the admin API skip it.
Such an account can sign in yet reads nothing: `app.is_member()` refuses its
domain on every query.
