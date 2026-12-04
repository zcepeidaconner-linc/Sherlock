# What CI's docker job proves about the production image (spec section 6). It
# runs inside the image, as the image's own user: make image-check.
set -eu
fail() { echo "image check failed: $*" >&2; exit 1; }

[ "$(id -u)" = 10001 ] || fail "it runs as uid $(id -u), not 10001"
writable=$(find /app -writable -print -quit 2>/dev/null || true)
[ -z "$writable" ] || fail "the app can write $writable"
if python -c "import pytest" 2>/dev/null; then fail "pytest is installed"; fi
[ -z "$(find /app -name '*.map' -print -quit)" ] || fail "a source map is in the image"
[ -z "$(find /app -name '.env*' -print -quit)" ] || fail "a .env file is in the image"

# Production refuses to start outside Cloudflare Access...
if python -c "import server.api.main" 2>/dev/null; then fail "it starts in production without Cloudflare Access"; fi

# ...and with it configured, serves the built app, behind Access, with only
# /health open.
export APP_CF_ACCESS_TEAM_DOMAIN=image-check.cloudflareaccess.com APP_CF_ACCESS_AUD=image-check \
       VITE_SUPABASE_URL=https://example.supabase.co
python -m uvicorn server.api.main:app --port 8000 > /tmp/server.log 2>&1 &
python - <<'PY' || { cat /tmp/server.log >&2; fail "the server did not run as it should"; }
import json, time, urllib.error, urllib.request

for _ in range(100):
    try:
        health = json.load(urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2))
        break
    except OSError:
        time.sleep(0.2)
else:
    raise SystemExit("/health never answered")
assert health["env"] == "production", health
assert health["frontend"]["served"], "the built front end is not where the API serves it from"
assert health["access"]["enforced"] and health["login"]["required"], health
try:
    urllib.request.urlopen("http://127.0.0.1:8000/", timeout=2)
    raise SystemExit("/ answered without a Cloudflare Access token")
except urllib.error.HTTPError as refused:
    assert refused.code in (401, 403), refused.code
PY
echo "image ok: uid 10001, nothing writable under /app, no test tools, maps or .env; serves the app behind Access"
