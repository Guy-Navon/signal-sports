#!/usr/bin/env bash
# Signal Sports — read-only check of the layout deploy/host/bootstrap.sh builds
# (#268). Run as root on the host (and in CI after a rehearsal bootstrap).
# Exit 0 only when every check passes. Changes nothing.
#
#   bash /opt/signal/deploy/host/verify-host.sh [--admin-user NAME] [--expect-firewall] [--expect-locked]
#
#   --expect-firewall  ufw on (deny inbound, tailscale0 allowed), web port on loopback only
#   --expect-locked    after bootstrap.sh --lock-ssh: keys only, no root login, no public port 22
set -uo pipefail

ADMIN_USER=${SUDO_USER:-ubuntu}
EXPECT_FIREWALL=0
EXPECT_LOCKED=0
while [ $# -gt 0 ]; do
  case "$1" in
    --admin-user) ADMIN_USER=${2:?}; shift 2 ;;
    --expect-firewall) EXPECT_FIREWALL=1; shift ;;
    --expect-locked) EXPECT_LOCKED=1; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 2; }

fails=0
ok()   { printf 'ok    %s\n' "$*"; }
bad()  { printf 'FAIL  %s\n' "$*"; fails=$((fails + 1)); }
check() { # check DESC CMD...: on failure, show the command's output to name the cause
  local desc=$1 out; shift
  if out=$("$@" 2>&1); then ok "$desc"; else bad "$desc"; [ -z "$out" ] || printf '%s\n' "$out" | sed 's/^/      /'; fi
}
mode_owner() { [ "$(stat -c '%a %U:%G' "$1" 2> /dev/null)" = "$2" ]; }

check "docker compose plugin" docker compose version
check "age, python3, flock, fuser, curl" bash -c 'command -v age && command -v python3 && command -v flock && command -v fuser && command -v curl'
check "unattended upgrades on" grep -q 'Unattended-Upgrade "1"' /etc/apt/apt.conf.d/20auto-upgrades
check "docker log rotation + live-restore" bash -c 'grep -q max-size /etc/docker/daemon.json && grep -q live-restore /etc/docker/daemon.json'
check "journal capped" test -f /etc/systemd/journald.conf.d/signal.conf

check "/opt/signal/deploy root-owned, not group/world writable" bash -c \
  '[ -z "$(find /opt/signal/deploy \( ! -user root -o -perm /022 \) -print -quit)" ]'
check "signal-deploy.sh present and executable" test -x /opt/signal/deploy/signal-deploy.sh
check "deploy/.env present" test -f /opt/signal/deploy/.env
check "/etc/signal is root 0700" mode_owner /etc/signal "700 root:root"
for f in /etc/signal/prod.env /etc/signal/backup.env; do
  check "$f is root 0600" mode_owner "$f" "600 root:root"
done
check "no private age key in /etc/signal" bash -c '! grep -rq AGE-SECRET-KEY /etc/signal'
check "data dir 10001:10001 0700" bash -c '[ "$(stat -c "%a %u:%g" /srv/signal/prod/data)" = "700 10001:10001" ]'

check "admin user $ADMIN_USER exists, in sudo" bash -c "id -nG '$ADMIN_USER' | grep -qw sudo"
check "deploy user exists" id deploy
check "deploy is NOT in the docker group" bash -c '! id -nG deploy | grep -qw docker'
check "deploy may sudo exactly signal-deploy.sh" bash -c \
  'sudo -l -U deploy | grep -q "NOPASSWD: /opt/signal/deploy/signal-deploy.sh" && [ "$(sudo -l -U deploy | grep -c NOPASSWD)" -eq 1 ]'
check "forced command installed root 0755" mode_owner /usr/local/sbin/signal-deploy-ssh "755 root:root"
check "forced command refuses arbitrary commands" bash -c \
  'out=$(SSH_ORIGINAL_COMMAND="rm -rf /" sh /usr/local/sbin/signal-deploy-ssh 2>&1); [ $? -eq 2 ] && echo "$out" | grep -q refused'
check "every deploy key is restricted to the forced command" bash -c \
  '[ "$(grep -c -v -e "^restrict,command=\"/usr/local/sbin/signal-deploy-ssh\" " -e "^$" /home/deploy/.ssh/authorized_keys)" -eq 0 ]'
for f in /etc/sudoers.d/signal-deploy /etc/sudoers.d/90-signal-admin; do
  check "$f valid, root 0440" bash -c "visudo -cf '$f' && [ \"\$(stat -c '%a %U' '$f')\" = '440 root' ]"
done

for u in signal-backup.service signal-backup.timer signal-devsnap.service signal-devsnap.timer; do
  check "unit $u installed" test -f "/etc/systemd/system/$u"
done
# A timer that runs without being enabled stops at the next reboot, and nobody is told.
for t in signal-backup.timer signal-devsnap.timer; do
  if systemctl is-active --quiet "$t"; then
    check "$t runs and is enabled, so it survives a reboot" bash -c "[ \"\$(systemctl is-enabled $t)\" = enabled ]"
  fi
done

if [ "$EXPECT_FIREWALL" -eq 1 ]; then
  check "ufw active, default deny incoming" bash -c 'ufw status verbose | grep -q "Status: active" && ufw status verbose | grep -q "deny (incoming)"'
  check "ufw allows tailscale0" bash -c 'ufw status | grep -q tailscale0'
  check "web port bound to loopback only (nothing on 0.0.0.0:8080)" bash -c '! ss -ltnH | awk "{print \$4}" | grep -Eq "^(0\.0\.0\.0|\[::\]|\*):8080$"'
fi

if [ "$EXPECT_LOCKED" -eq 1 ]; then
  for opt in "passwordauthentication no" "kbdinteractiveauthentication no" "permitrootlogin no"; do
    check "sshd: $opt" bash -c "sshd -T | grep -qx '$opt'"
  done
  check "admin $ADMIN_USER has an SSH key" test -s "$(getent passwd "$ADMIN_USER" | cut -d: -f6)/.ssh/authorized_keys"
  check "no public SSH rule in ufw" bash -c '! ufw status | grep -Eq "^22(/tcp)? "'
fi

echo
if [ "$fails" -eq 0 ]; then echo "verify-host: all checks passed"; else echo "verify-host: $fails check(s) failed"; fi
[ "$fails" -eq 0 ]
