#!/usr/bin/env bash
# Signal Sports — publish the public read-only demo from the host (#636).
# Replaces the PC's scripts\demo-publish.ps1 task. Run as root, hourly, by
# deploy/systemd/signal-demo.timer, or by hand.
#
#   deploy/demo-publish.sh              export + upload
#   deploy/demo-publish.sh --validate   export + check the site and key; upload nothing
#
# Steps; each must succeed before the next:
#   1. EXPORT  scripts/export_demo_snapshot.py in a one-off backend container
#              (the pinned release, service uid, DB opened read-only) into
#              $SIGNAL_DATA_DIR/demo-export. Exit 3 = the feed is empty (worker
#              stopped, nothing fresh): nothing is uploaded and the site keeps
#              its last snapshot, whose banner shows its age.
#   2. BUNDLE  the demo bundle built into the pinned web image
#              (/usr/share/signal-demo, not served by nginx), so the page always
#              matches the deployed release.
#   3. UPLOAD  deploy/firebase_publish.py (Firebase Hosting REST API; only
#              changed files go up; the release happens after every upload).
#
# Settings (environment, else defaults):
#   FIREBASE_SITE               default signal-sports-demo
#   FIREBASE_CREDENTIALS_FILE   default /etc/signal/firebase-demo.json (root 0600,
#                               a service-account key with Firebase Hosting Admin only)
# Exit codes: 0 published (or validated); 1 failed; 3 empty feed, skipped.
# A run that finds another ops script (deploy, backup, restore) holding the lock
# skips quietly with 0; the next hour publishes.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=deploy/lib.sh
. "$HERE/lib.sh"

VALIDATE=0
[ "${1:-}" = "--validate" ] && VALIDATE=1
[ $# -le 1 ] || die "usage: demo-publish.sh [--validate]"

load_deploy_env
FIREBASE_SITE=${FIREBASE_SITE:-signal-sports-demo}
FIREBASE_CREDENTIALS_FILE=${FIREBASE_CREDENTIALS_FILE:-/etc/signal/firebase-demo.json}
require_tools docker python3 openssl flock
: "${SIGNAL_WEB_IMAGE:?SIGNAL_WEB_IMAGE is not set in deploy/.env (deploy a release first)}"
[ -r "$FIREBASE_CREDENTIALS_FILE" ] || die "missing $FIREBASE_CREDENTIALS_FILE (docs/DEPLOYMENT.md §17)"

# The hosting config: installed next to this script on the host; the repo root
# in a checkout.
config="$HERE/firebase.json"
[ -f "$config" ] || config="$HERE/../firebase.json"
[ -f "$config" ] || die "firebase.json not found next to $HERE"

mkdir -p "$(dirname "$SIGNAL_LOCK")"
exec 9> "$SIGNAL_LOCK"
if ! flock -n 9; then
  log "skipped: another Signal ops script holds $SIGNAL_LOCK"
  exit 0
fi

work=$(mktemp -d)
cid=""
cleanup() {
  [ -z "$cid" ] || docker rm -f "$cid" > /dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

log "1/3 export guy's feed (read-only)"
export_dir="$SIGNAL_DATA_DIR/demo-export"
rm -rf "$export_dir"
install -d -m 0755 -o "$SIGNAL_SERVICE_UID" -g "$SIGNAL_SERVICE_UID" "$export_dir"
rc=0
compose run --rm -T --no-deps api \
  python scripts/export_demo_snapshot.py --out /app/data/demo-export || rc=$?
if [ "$rc" = 3 ]; then
  log "SKIPPED: the feed is empty; the published demo keeps its last snapshot"
  exit 3
fi
[ "$rc" = 0 ] || die "export exited $rc; nothing published"

log "2/3 demo bundle from the deployed web image"
cid=$(docker create "$SIGNAL_WEB_IMAGE")
docker cp "$cid:/usr/share/signal-demo/." "$work/site" > /dev/null \
  || die "the web image has no demo bundle (/usr/share/signal-demo); deploy a release built after #636"
docker rm -f "$cid" > /dev/null
cid=""
[ -f "$work/site/demo.html" ] || die "the demo bundle has no demo.html"
rm -rf "$work/site/demo-data"
cp -r "$export_dir" "$work/site/demo-data"

if [ "$VALIDATE" = 1 ]; then
  result=$(python3 "$HERE/firebase_publish.py" --dir "$work/site" --config "$config" \
    --site "$FIREBASE_SITE" --credentials "$FIREBASE_CREDENTIALS_FILE" --dry-run)
  log "validate: $result; nothing was uploaded"
  exit 0
fi

log "3/3 upload to Firebase Hosting ($FIREBASE_SITE)"
result=$(python3 "$HERE/firebase_publish.py" --dir "$work/site" --config "$config" \
  --site "$FIREBASE_SITE" --credentials "$FIREBASE_CREDENTIALS_FILE")
log "published: $result"
