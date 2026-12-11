#!/usr/bin/env bash
# Signal Sports — set one value in /etc/signal/prod.env or backup.env without it
# appearing on screen, in shell history, in a process list or in chat (#268).
# Run as root ON the host, in a terminal:
#
#   sudo bash /opt/signal/deploy/host/set-secret.sh prod.env CLASSIFICATION_API_KEY
#
# The key must already be listed once in the file (the templates list every key).
# The value is typed twice, hidden. Allowed characters: letters, digits and
# . _ ~ + / = @ % ^ * , : ! ? - (no spaces, quotes, $, \, # or backticks, which
# env-file readers treat differently). The file stays root 0600.
set -euo pipefail

die() { printf 'set-secret: %s\n' "$*" >&2; exit 1; }

[ $# -eq 2 ] || die "usage: set-secret.sh prod.env|backup.env KEY"
file=$1
key=$2
case "$file" in prod.env|backup.env) ;; *) die "the file must be prod.env or backup.env" ;; esac
[[ $key =~ ^[A-Z][A-Z0-9_]*$ ]] || die "not a setting name: $key"
[ "$(id -u)" -eq 0 ] || die "run as root (sudo bash $0 ...)"
path=/etc/signal/$file
[ -f "$path" ] || die "$path is missing: run deploy/host/bootstrap.sh first"
count=$(grep -c "^$key=" "$path" || true)
[ "$count" -eq 1 ] || die "$key appears $count times in $path (expected once); nothing changed"
[ -t 0 ] || die "type the value in a terminal: never pipe it or pass it as an argument"

read -rsp "$key (hidden): " value; echo
read -rsp "again: " again; echo
[ "$value" = "$again" ] || die "the two entries differ; nothing changed"
[ -n "$value" ] || die "empty value; nothing changed"
allowed='^[A-Za-z0-9._~+/=@%^*,:!?-]+$'
[[ $value =~ $allowed ]] || die "the value holds a character outside the allowed set; nothing changed"

tmp=$(mktemp /etc/signal/.set-secret.XXXXXX)
trap 'rm -f "$tmp"' EXIT
# The value reaches awk through its environment (readable by root only), not argv.
K=$key V=$value awk 'index($0, ENVIRON["K"] "=") == 1 { print ENVIRON["K"] "=" ENVIRON["V"]; next } { print }' \
  "$path" > "$tmp"
chown root:root "$tmp"
chmod 0600 "$tmp"
mv -f "$tmp" "$path"
trap - EXIT
echo "set-secret: $key set in $path (value not shown)"
