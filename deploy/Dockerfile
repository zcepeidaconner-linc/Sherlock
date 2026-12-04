# check=skip=SecretsUsedInArgOrEnv
# (Railway passes a service's variables to a build only as ARGs. Two trip that
# check: VITE_POSTHOG_KEY, public by design, and SENTRY_AUTH_TOKEN, used only
# by the Node stage, which the image does not keep.)
# The production image: the API and the built front end in one container,
# which Railway builds and runs (deploy/README.md). The build context is the
# repository's root:
#
#   make image-check
#   docker build -f deploy/Dockerfile \
#     --build-arg VITE_SUPABASE_URL=... --build-arg VITE_SUPABASE_PUBLISHABLE_KEY=... .
#
# Three stages: uv, from its own image; Node, which builds web/ into dist/; and
# Python, which installs exactly the runtime packages uv.lock pins (no test
# tools) and copies in only server/ and the built front end. The app runs as
# user app (uid 10001) and can write nothing under /app: jobs live in the
# database and logs go to stdout. Every base image is pinned by digest;
# Dependabot keeps the digests current.

FROM ghcr.io/astral-sh/uv:0.12.23@sha256:61d393e44e249f2e4b526b6c7ddcecce245946826e608e11c93ad4f5bba55b21 AS uv

FROM node:24.21.0-slim@sha256:d6aa754f16b3197301076f047b5def2f02ea1dbbc2ca920407d46d7ec7f87b20 AS web
WORKDIR /build
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# Vite bakes the Supabase project into the page at build time, and a Docker
# build sees only the variables it declares: Railway hands a service's
# variables to the build as these arguments. Without them the page would have
# no project to sign in with, in front of an API that refuses everyone who has
# not signed in, so the build stops here and says why.
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_PUBLISHABLE_KEY
RUN test -n "$VITE_SUPABASE_URL" && test -n "$VITE_SUPABASE_PUBLISHABLE_KEY" || { \
      echo "VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY must be set: on Railway as service variables, locally as --build-arg (deploy/README.md)." >&2; \
      exit 1; }
# Sentry's DSN and PostHog's key are public by design: they ship in the page.
# SENTRY_AUTH_TOKEN only uploads the source maps, in this stage, which the
# image does not keep; vite.config.ts deletes the maps after the upload, and
# the build fails if one is left.
ARG VITE_SENTRY_DSN
ARG VITE_POSTHOG_KEY
ARG RAILWAY_GIT_COMMIT_SHA
ARG SENTRY_AUTH_TOKEN
ARG SENTRY_ORG
ARG SENTRY_PROJECT
RUN VITE_SENTRY_RELEASE="${RAILWAY_GIT_COMMIT_SHA:-}" npm run build \
 && ! find dist -name '*.map' | grep -q .

FROM python:3.13.16-slim@sha256:70729b46c69b4f1e97c4822c1af3df53a1476cf5ddc6c087c0c10bc3a5678c2f
COPY --from=uv /uv /uvx /bin/
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" \
    APP_ENV=production
WORKDIR /app
# The app runs as this user, never as root.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --no-create-home --shell /usr/sbin/nologin app
# Exactly the runtime packages uv.lock pins, hashes checked; no test tools.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY server ./server
COPY --from=web /build/dist ./web/dist
# Nothing under /app is the app's to change: uv leaves its lock file writable
# by anyone, and a checkout's files keep whatever mode they had.
RUN chmod -R go-w /app
USER app
EXPOSE 8000
# Railway sets $PORT. Behind Railway's proxy, which sets the forwarded headers.
CMD ["sh", "-c", "exec python -m uvicorn server.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
