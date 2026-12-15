#!/usr/bin/env bash
# Signal Sports — publish the public status file (status.json) from the host.
# Run as root every 5 minutes by deploy/systemd/signal-status.timer, or by hand.
#
#   deploy/status-publish.sh              fetch + upload
#   deploy/status-publish.sh --validate   fetch + check the site and key; upload nothing
#
# The host has no public ingress (never Funnel), so the public status lives on a
# separate static Firebase Hosting site, NOT the demo site (the demo serves the
# staged release; re-releasing it every 5 minutes would be wrong):
#   1. FETCH   deploy/status_snapshot.py reads production's own cached snapshot,
#              GET http://127.0.0.1:${SIGNAL_WEB_PORT}/api/status (aggregates only,
#              app/ops/public_status.py). No answer or a malformed body = an
#              explicit "down" document (api: unhealthy, api_unreachable).
#   2. UPLOAD  deploy/firebase_publish.py with deploy/firebase-status.json
#              (CORS *, short cache). Only status.json changes between runs.
# A dead host publishes nothing: readers treat generatedAt older than ~20 min as down.
#
# Settings (environment, else defaults):
#   FIREBASE_STATUS_SITE        default signal-sports-status
#   FIREBASE_CREDENTIALS_FILE   default /etc/signal/firebase-demo.json (same project key)
# Exit codes: 0 published (or validated, or skipped while another ops script runs);
# 1 failed.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=deploy/lib.sh
. "$HERE/lib.sh"

VALIDATE=0
for arg in "$@"; do
  case "$arg" in
    --validate) VALIDATE=1 ;;
    *) die "usage: status-publish.sh [--validate]" ;;
  esac
done

load_deploy_env
FIREBASE_STATUS_SITE=${FIREBASE_STATUS_SITE:-signal-sports-status}
FIREBASE_CREDENTIALS_FILE=${FIREBASE_CREDENTIALS_FILE:-/etc/signal/firebase-demo.json}
require_tools python3 openssl flock
[ -r "$FIREBASE_CREDENTIALS_FILE" ] || die "missing $FIREBASE_CREDENTIALS_FILE (docs/DEPLOYMENT.md §17)"
config="$HERE/firebase-status.json"
[ -f "$config" ] || die "missing $config"

# A deploy, backup or restore restarts or pauses the API: skip rather than
# publish a false "down". The previous file stays up; the next run publishes.
mkdir -p "$(dirname "$SIGNAL_LOCK")"
exec 9> "$SIGNAL_LOCK"
if ! flock -n 9; then
  log "skipped: another Signal ops script holds $SIGNAL_LOCK"
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

port=${SIGNAL_WEB_PORT:-8080}
fetched=$(python3 "$HERE/status_snapshot.py" \
  --url "http://127.0.0.1:${port}/api/status" --out "$work/site/status.json") \
  || die "could not write status.json; nothing published"
log "snapshot: $fetched"

publish=(python3 "$HERE/firebase_publish.py" --dir "$work/site" --config "$config"
         --site "$FIREBASE_STATUS_SITE" --credentials "$FIREBASE_CREDENTIALS_FILE"
         --require /status.json)
if [ "$VALIDATE" = 1 ]; then
  log "validate: $("${publish[@]}" --dry-run); nothing was uploaded"
  exit 0
fi
log "published: $("${publish[@]}")"
