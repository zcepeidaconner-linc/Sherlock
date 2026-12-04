# Deploying Sherlock

Sherlock runs as one container on Railway, at https://sherlock.linchousing.app,
behind Cloudflare. Supabase holds the database and the sign-in, and the files. Nobody
reaches the app without passing three gates, in this order: the office
networks (Cloudflare's WAF), an email at `linchousing.org` (Cloudflare Access), and an
account in the app (Supabase, with MFA).

## The pieces

| Piece | Where | What |
|---|---|---|
| Container | Railway service | builds `deploy/Dockerfile` from the repository's root. These live on the service itself (Settings), not in a file: Builder **Dockerfile**, Dockerfile path `deploy/Dockerfile`, healthcheck path `/health`, restart policy **Always**, the custom domain as the only domain (no Railway-generated one), and **Static Outbound IPs** on. |
| Database and sign-in | Supabase project | migrations applied from `main` by Supabase's GitHub integration; the auth settings from `supabase/config.toml`, by `supabase config push`. The app connects as `app_server` through the session pooler. **Network restrictions** allow only Railway's static outbound IPs, the office networks and developers' addresses. |
| Hostname | Cloudflare zone | a proxied CNAME for `sherlock.linchousing.app` pointing at the Railway service, and the TXT record Railway asks for; SSL/TLS **Full (strict)**; HSTS. |
| Network gate | Cloudflare WAF custom rule | blocks every request for `sherlock.linchousing.app` from an address not in the office IP list. |
| Identity gate | Cloudflare Access application | self-hosted, on `sherlock.linchousing.app`; its policy allows `@linchousing.org`. The app checks the Access token again at the origin, so nothing reaches it around Cloudflare. |
| Data API | `https://<ref>.supabase.co` | not behind Cloudflare: the browser calls it directly. Sign-ups are off, the sign-up hook refuses other domains, and row-level security on every table lets in only members who passed MFA. |

## Service variables (Railway -> the service -> Variables)

| Variable | Value | Notes |
|---|---|---|
| `DATABASE_URL` | Supabase -> Connect -> **Session pooler** URI, as user `app_server.<ref>` | **Paste it in the dashboard; never commit it.** The session pooler, because the direct host is IPv6-only and Railway connects over IPv4. The app adds `sslmode=require` itself. |
| `APP_ENV` | `production` | already the image's default; set so it shows |
| `APP_CF_ACCESS_TEAM_DOMAIN` | `<team>.cloudflareaccess.com` | the Zero Trust organization's team domain (Zero Trust -> Settings) |
| `APP_CF_ACCESS_AUD` | the Access application's audience tag | Zero Trust -> Access -> Applications -> the app -> Overview. The app will not start without both. |
| `VITE_SUPABASE_URL` | `https://<ref>.supabase.co` | read twice: built into the page (Railway passes variables to the build) and by the API, to check sign-in tokens against the project's keys |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | `sb_publishable_...` | public by design: it ships in the page. The build stops if either `VITE_SUPABASE_` value is missing. |
| `SENTRY_DSN` | the `sherlock-api` project's DSN | turns the API's error reports on |
| `VITE_SENTRY_DSN` | the `sherlock-web` project's DSN | built into the page; turns the browser's error reports on |
| `SENTRY_AUTH_TOKEN`, `SENTRY_ORG`, `SENTRY_PROJECT` | an organization token (sealed), the organization's slug, `sherlock-web` | read by the build only: it uploads the source maps, then deletes them |
| `VITE_POSTHOG_KEY` | the PostHog project's key (`phc_...`) | public by design; turns analytics on |
| `APP_OUTBOUND_HOSTS` | the hosts the server may call, comma-separated | empty: it calls nothing |

Railway sets `RAILWAY_GIT_COMMIT_SHA` itself; it names the release in Sentry
and in `/health`. The service never holds a Supabase secret key or a
migration password: Supabase applies the migrations itself.

## First-time setup

1. **Supabase:** create the project, in a region near Railway's.
2. **Migrations:** Supabase -> Integrations -> GitHub: connect this repository,
   production branch `main`, "Deploy to production" on. From then on every
   migration that reaches `main` is applied to production.
3. **Settings:** from a checkout,
   `npx --yes supabase@2.120.0 link --project-ref <ref>`, then
   `npx --yes supabase@2.120.0 config push`. That turns sign-ups off and MFA
   on, installs the sign-up hook, sets the password rules, and sets the site
   URL to https://sherlock.linchousing.app.
4. **The app's database role:** in the SQL editor,
   `alter role app_server with password '<a new strong password>';`. Never
   paste that password anywhere but Railway's `DATABASE_URL`, with the session
   pooler's host and the user `app_server.<ref>`.
5. **Network restrictions** (Supabase -> Database -> Network restrictions):
   Railway's static outbound IPs (Railway -> the service -> Settings ->
   Networking), the office networks, and each developer's address.
6. **Leaked-password protection** on (Authentication -> Attack Protection).
7. **The first users** (below). Each sets up MFA at their first sign-in.
8. **Sentry and PostHog:** two Sentry projects, `sherlock-api` and
   `sherlock-web`, and one PostHog project. Set their variables.
9. **Cloudflare:** the CNAME, SSL/TLS Full (strict) and HSTS, the WAF rule,
   and the Access application. Put its team domain and audience tag in
   Railway.
10. **GitHub:**
    - branch protection on `main`, requiring the `backend`, `frontend`,
      `docker` and `audit` checks;
    - the repository variables `VITE_SUPABASE_URL` and
      `VITE_SUPABASE_PUBLISHABLE_KEY`, which turn the daily probe on;
    - in Railway, the service's **Wait for CI**, so a deploy waits for the four
      checks.

Then check: https://sherlock.linchousing.app/health from the office says
`"env": "production"`, `"access": {"enforced": true}`, `"login":
{"required": true, ...}` and `"frontend": {"served": true}`; the Probe
workflow, run by hand (Actions -> Probe -> Run workflow), passes.

## Deploying

Every push to `main` ships. Supabase applies the new migrations, and Railway
builds the image and deploys it once CI passes. The two can finish in either
order, so every migration keeps the running app working (README.md, "Adding a
migration"). To build and run the image elsewhere:

    docker build -f deploy/Dockerfile -t sherlock \
      --build-arg VITE_SUPABASE_URL=... --build-arg VITE_SUPABASE_PUBLISHABLE_KEY=... .
    docker run -p 8000:8000 -e DATABASE_URL=... -e VITE_SUPABASE_URL=... \
      -e APP_CF_ACCESS_TEAM_DOMAIN=... -e APP_CF_ACCESS_AUD=... sherlock

## Running it day to day

- **Adding a user:** Supabase -> Authentication -> Users -> Add user -> Create
  new user: their address at `linchousing.org`, a password, and **Auto
  Confirm User** ticked (no mail server sends confirmations). They sign in at
  https://sherlock.linchousing.app and set up an authenticator app.
- **Removing a user:** delete them there. Their session stops working within
  the hour, when its token next needs renewing.
- **Resetting a password:** the user id is on their row in Authentication ->
  Users, and the project's secret key under Settings -> API Keys. Paste the
  key, then the new password (no quotes or backslashes in it), when `read`
  waits: neither is shown, kept in the shell's history, or visible to other
  processes. Use the key for this command only, and keep it nowhere.

      read -rs SECRET
      read -rs PASSWORD
      curl -X PUT "https://<ref>.supabase.co/auth/v1/admin/users/<user id>" \
        -H @<(printf 'apikey: %s\nAuthorization: Bearer %s\n' "$SECRET" "$SECRET") \
        -H "Content-Type: application/json" \
        -d @<(printf '{"password": "%s"}' "$PASSWORD")
      unset SECRET PASSWORD

- **A lost authenticator:** Authentication -> Users -> the user -> their MFA
  factor -> delete. Their next sign-in sets up a new one.
- **Changing who may sign in:** a new migration that changes
  `app.allowed_email_domains`, or `app.membership` for MFA (README.md, "Adding
  a migration"). Update the Access policy to match.
- **Changing an auth setting:** edit `supabase/config.toml`, merge, then
  `npx --yes supabase@2.120.0 config push`. Supabase's integration applies
  migrations only, never these settings.

## When the probe fails

The Probe workflow checks the live project every morning, with only its URL
and publishable key (`tools/probe.py`):

| It says | It means | Do |
|---|---|---|
| the REST API lists tables to the anonymous role, or the anonymous role can read a table | the publishable key alone reads data | find the migration that granted `anon` anything in `api`, and revoke it in a new one; `00_catalog_guard.test.sql` should have refused it, so add the case |
| GraphQL answers at /graphql/v1 | the `pg_graphql` extension is back | drop it again in a new migration |
| sign-ups are switched on, or a sign-up was accepted | sign-ups were switched on in the dashboard | run `supabase config push`; delete any user it names, and any account made since they were switched on |
