#!/usr/bin/env bash
# Start the whole app in one container: FastAPI (API only, 127.0.0.1:8001) and the Next server
# (pages, and a rewrite of /api/* to FastAPI) on $PORT. If either process exits, stop the other
# and exit non-zero so the host restarts the container.
#
# Environment:
#   PORT       port the Next server listens on (default 8000)
#   API_PORT   port FastAPI listens on (default 8001; the Next rewrite is built for 8001)
#   WEB_DIR    folder holding the Next standalone server.js
#              (default: /app/web-server in the image, else web/.next/standalone)
#   DA_CMD     command that runs the CLI (default: delivery-analysis)
#   INTERNAL_API_TOKEN  secret shared by the two processes (default: random per start)
#   BACKFILL_DAYS       optional, 1-3650: once the app is up, fetch that many days of history in the
#              background (for hosts without a console). Stored history is skipped and the backfill
#              holds the sync lock, so a restart running it again is safe. Its end, good or bad,
#              never stops the container.
#   BACKFILL_MAX_HOURS  time limit for that backfill (default 8)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-8000}"
API_PORT="${API_PORT:-8001}"
DA_CMD="${DA_CMD:-delivery-analysis}"

if [ -z "${WEB_DIR:-}" ]; then
  if [ -f "$ROOT/web-server/server.js" ]; then WEB_DIR="$ROOT/web-server"; else WEB_DIR="$ROOT/web/.next/standalone"; fi
fi
if [ ! -f "$WEB_DIR/server.js" ]; then
  echo "start.sh: $WEB_DIR/server.js not found; run 'cd web && npm run build' first" >&2
  exit 2
fi
# Standalone output leaves out the browser assets and public files; put them beside server.js.
if [ ! -d "$WEB_DIR/.next/static" ] && [ -d "$ROOT/web/.next/static" ]; then
  mkdir -p "$WEB_DIR/.next" && cp -r "$ROOT/web/.next/static" "$WEB_DIR/.next/static"
fi
if [ ! -d "$WEB_DIR/public" ] && [ -d "$ROOT/web/public" ]; then
  cp -r "$ROOT/web/public" "$WEB_DIR/public"
fi

# Shared secret that lets the Next server's own renders read from FastAPI when login is required
# (see README, Hosting). New for every start; the Next /api proxy drops any copy a browser sends.
export INTERNAL_API_TOKEN="${INTERNAL_API_TOKEN:-$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')}"

BIND_HOST=127.0.0.1 $DA_CMD serve --no-browser --port "$API_PORT" --origin-port "$PORT" &
API_PID=$!
WEB_PID=""
BACKFILL_PID=""

stop_all() {
  for pid in "$API_PID" "$WEB_PID" "$BACKFILL_PID"; do
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null; fi
  done
}
trap 'stop_all; exit 143' TERM INT

# Wait up to 30 s for FastAPI to answer /api/version before starting Next.
ready=""
for _ in $(seq 1 30); do
  if ! kill -0 "$API_PID" 2>/dev/null; then break; fi
  if node -e "fetch('http://127.0.0.1:${API_PORT}/api/version').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))" 2>/dev/null; then
    ready=1; break
  fi
  sleep 1
done
if [ -z "$ready" ]; then
  echo "start.sh: FastAPI did not answer /api/version within 30 s" >&2
  stop_all; wait 2>/dev/null
  exit 1
fi

(cd "$WEB_DIR" && HOSTNAME=0.0.0.0 PORT="$PORT" exec node server.js) &
WEB_PID=$!

# Not listed in `wait -n` below. Process substitution (not a pipe) keeps $! the backfill's own PID.
if [ -n "${BACKFILL_DAYS:-}" ]; then
  if [[ "$BACKFILL_DAYS" =~ ^[1-9][0-9]{0,3}$ ]] && [ "$BACKFILL_DAYS" -le 3650 ]; then
    $DA_CMD backfill --days "$BACKFILL_DAYS" --until-done --max-hours "${BACKFILL_MAX_HOURS:-8}" \
      > >(sed -u 's/^/backfill: /') 2>&1 &
    BACKFILL_PID=$!
  else
    echo "start.sh: BACKFILL_DAYS must be a whole number from 1 to 3650; backfill skipped" >&2
  fi
fi

wait -n "$API_PID" "$WEB_PID"
status=$?
stop_all
wait 2>/dev/null
[ "$status" -eq 0 ] && status=1
exit "$status"
