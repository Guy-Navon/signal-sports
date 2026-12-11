#!/usr/bin/env bash
# Signal Sports — host bootstrap (#268, docs/DEPLOYMENT.md §11 steps 2–3).
#
# Turns a fresh Ubuntu 24.04 LTS VM (any provider) into the host layout the
# deploy scripts expect. Run as root from a checkout of this repository ON the
# host; the repository is public, so no credential is needed to clone it:
#
#   git clone --depth 1 https://github.com/Guy-Navon/signal-sports.git /root/signal-src
#   bash /root/signal-src/deploy/host/bootstrap.sh --admin-user <name>
#
# Idempotent: run it again after `git pull` to refresh /opt/signal/deploy.
# It installs NO secret and never overwrites an existing file in /etc/signal.
# It never starts the app, never enables a timer and never runs `tailscale up`.
#
# Options:
#   --admin-user NAME        the owner's sudo login (created if missing, with
#                            /root/.ssh/authorized_keys copied). Default: $SUDO_USER,
#                            else "ubuntu" if it exists, else required.
#   --deploy-pubkey-file F   a PUBLIC key (one line) that may run only the deploy
#                            forced command. Its private half lives only on the PC.
#   --image-owner OWNER      GHCR namespace written into deploy/.env (default guy-navon)
#   --swap-mb N              create /swapfile of N MB when the host has no swap (default 1024; 0 = none)
#   --skip-tailscale         do not install Tailscale
#   --skip-firewall          do not touch ufw
#   --skip-ssh-hardening     do not write the sshd drop-in
#   --lock-ssh               remove the public SSH rule: SSH only over Tailscale.
#                            Refused unless Tailscale is up on this host.
set -euo pipefail

SRC_DEPLOY=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SERVICE_UID=10001
ADMIN_USER=${SUDO_USER:-}
DEPLOY_PUBKEY_FILE=
IMAGE_OWNER=guy-navon
SWAP_MB=1024
SKIP_TAILSCALE=0
SKIP_FIREWALL=0
SKIP_SSH=0
LOCK_SSH=0
DOCKER_GPG_FINGERPRINT=9DC858229FC7DD38854AE2D88D81803C0EBFCD88

log() { printf '[bootstrap] %s\n' "$*"; }
die() { printf '[bootstrap] ERROR: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --admin-user) ADMIN_USER=${2:?}; shift 2 ;;
    --deploy-pubkey-file) DEPLOY_PUBKEY_FILE=${2:?}; shift 2 ;;
    --image-owner) IMAGE_OWNER=${2:?}; shift 2 ;;
    --swap-mb) SWAP_MB=${2:?}; shift 2 ;;
    --skip-tailscale) SKIP_TAILSCALE=1; shift ;;
    --skip-firewall) SKIP_FIREWALL=1; shift ;;
    --skip-ssh-hardening) SKIP_SSH=1; shift ;;
    --lock-ssh) LOCK_SSH=1; shift ;;
    -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || die "run as root (sudo bash $0 ...)"
[ -f "$SRC_DEPLOY/compose.yaml" ] && [ -f "$SRC_DEPLOY/signal-deploy.sh" ] \
  || die "run from a checkout: $SRC_DEPLOY has no compose.yaml / signal-deploy.sh"
# shellcheck disable=SC1091
. /etc/os-release
[ "${ID:-}" = ubuntu ] || die "Ubuntu 24.04 LTS expected (found ${ID:-unknown} ${VERSION_ID:-})"
[ "${VERSION_ID:-}" = 24.04 ] || log "WARNING: tested on Ubuntu 24.04, this is ${VERSION_ID:-?}"
[[ "$IMAGE_OWNER" =~ ^[a-z0-9][a-z0-9-]*$ ]] || die "--image-owner must be lowercase (GHCR): $IMAGE_OWNER"
[[ "$SWAP_MB" =~ ^[0-9]+$ ]] || die "--swap-mb must be a number"

if [ -z "$ADMIN_USER" ] && id ubuntu > /dev/null 2>&1; then ADMIN_USER=ubuntu; fi
[ -n "$ADMIN_USER" ] || die "pass --admin-user <name> (the owner's sudo login)"
[ "$ADMIN_USER" != root ] && [ "$ADMIN_USER" != deploy ] || die "--admin-user must not be root or deploy"
[[ "$ADMIN_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || die "invalid user name: $ADMIN_USER"
if [ -n "$DEPLOY_PUBKEY_FILE" ]; then
  [ -f "$DEPLOY_PUBKEY_FILE" ] || die "no such file: $DEPLOY_PUBKEY_FILE"
  grep -q 'PRIVATE KEY' "$DEPLOY_PUBKEY_FILE" && die "$DEPLOY_PUBKEY_FILE is a PRIVATE key; pass the .pub file"
  [ "$(grep -c . "$DEPLOY_PUBKEY_FILE")" -eq 1 ] || die "$DEPLOY_PUBKEY_FILE must hold exactly one public key line"
  grep -Eq '^(ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) [A-Za-z0-9+/=]+( .*)?$' "$DEPLOY_PUBKEY_FILE" \
    || die "$DEPLOY_PUBKEY_FILE does not look like an OpenSSH public key"
fi

# install_if_changed SRC DEST MODE -> returns 0 when DEST changed
install_if_changed() {
  if [ -f "$2" ] && cmp -s "$1" "$2"; then return 1; fi
  install -D -m "$3" -o root -g root "$1" "$2"
  return 0
}

export DEBIAN_FRONTEND=noninteractive

# ── 1. Packages and unattended security updates ─────────────────────────────
log "1/9 packages"
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  ca-certificates curl gnupg git age python3 util-linux psmisc ufw \
  unattended-upgrades sqlite3 > /dev/null
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

# ── 2. Docker Engine + Compose plugin (Docker's signed repo) ────────────────
log "2/9 docker"
if docker compose version > /dev/null 2>&1; then
  log "docker compose already present: $(docker compose version --short 2>/dev/null || echo '?')"
else
  install -d -m 0755 /etc/apt/keyrings
  tmpkey=$(mktemp)
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$tmpkey"
  # No early exit in awk: with pipefail a SIGPIPE to gpg would abort the script.
  fpr=$(gpg --show-keys --with-colons "$tmpkey" | awk -F: '/^fpr:/ && !seen {print $10; seen=1}')
  [ "$fpr" = "$DOCKER_GPG_FINGERPRINT" ] || { rm -f "$tmpkey"; die "Docker repo key fingerprint mismatch: $fpr"; }
  gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg "$tmpkey"
  rm -f "$tmpkey"
  chmod 0644 /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin > /dev/null
fi
docker_changed=0
install_if_changed "$SRC_DEPLOY/host/docker-daemon.json" /etc/docker/daemon.json 0644 && docker_changed=1
systemctl enable --now docker > /dev/null 2>&1 || true
if [ "$docker_changed" -eq 1 ]; then systemctl restart docker; log "docker daemon.json installed"; fi

# ── 3. Journal cap and swap ──────────────────────────────────────────────────
log "3/9 journald cap, swap"
if install_if_changed "$SRC_DEPLOY/host/journald-signal.conf" /etc/systemd/journald.conf.d/signal.conf 0644; then
  systemctl restart systemd-journald
fi
if [ "$SWAP_MB" -gt 0 ] && [ -z "$(swapon --show --noheadings)" ]; then
  if [ ! -f /swapfile ]; then
    fallocate -l "${SWAP_MB}M" /swapfile 2> /dev/null || dd if=/dev/zero of=/swapfile bs=1M count="$SWAP_MB" status=none
    chmod 0600 /swapfile
    mkswap /swapfile > /dev/null
  fi
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  log "swap: /swapfile ${SWAP_MB} MB"
fi

# ── 4. Layout: /opt/signal/deploy (root-owned), /etc/signal, /srv/signal ────
log "4/9 layout"
install -d -m 0755 -o root -g root /opt/signal /opt/signal/deploy
# Root-owned so the deploy identity, which may sudo signal-deploy.sh, can never edit it.
tar -C "$SRC_DEPLOY" --exclude='__pycache__' --exclude='.env' --exclude='*.pyc' \
  --owner=0 --group=0 -cf - . | tar -C /opt/signal/deploy --no-same-owner -xf -
chown -R root:root /opt/signal/deploy
chmod -R go-w /opt/signal/deploy
chmod 0755 /opt/signal/deploy/*.sh /opt/signal/deploy/host/*.sh
if [ ! -f /opt/signal/deploy/.env ]; then
  sed "s#ghcr.io/OWNER#ghcr.io/${IMAGE_OWNER}#g" "$SRC_DEPLOY/.env.example" > /opt/signal/deploy/.env
  chmod 0644 /opt/signal/deploy/.env
  log "created /opt/signal/deploy/.env (images still REPLACE: first deploy pins them)"
fi
install -d -m 0700 -o root -g root /etc/signal
seed() { # seed SRC DEST: copy a template once, 0600, never overwrite
  if [ ! -e "$2" ]; then install -m 0600 -o root -g root "$1" "$2"; log "created $2 from template (fill it in)"; fi
}
seed "$SRC_DEPLOY/signal.env.example" /etc/signal/prod.env
seed "$SRC_DEPLOY/backup.env.example" /etc/signal/backup.env
for f in /etc/signal/prod.env /etc/signal/backup.env; do
  [ "$(stat -c '%a %U' "$f")" = "600 root" ] || { chmod 0600 "$f"; chown root:root "$f"; }
done
grep -q 'AGE-SECRET-KEY' /etc/signal/* 2> /dev/null && die "a PRIVATE age key is in /etc/signal: remove it (only public recipients belong on the host)"
install -d -m 0755 -o root -g root /srv/signal /srv/signal/prod
install -d -m 0700 -o "$SERVICE_UID" -g "$SERVICE_UID" /srv/signal/prod/data

# ── 5. Identities: admin (sudo, keys) and deploy (forced command only) ──────
log "5/9 users"
if ! id "$ADMIN_USER" > /dev/null 2>&1; then
  useradd --create-home --shell /bin/bash --groups sudo "$ADMIN_USER"
  passwd -l "$ADMIN_USER" > /dev/null
  log "created admin user $ADMIN_USER"
fi
[[ " $(id -nG "$ADMIN_USER") " == *" sudo "* ]] || usermod -aG sudo "$ADMIN_USER"
admin_home=$(getent passwd "$ADMIN_USER" | cut -d: -f6)
install -d -m 0700 -o "$ADMIN_USER" -g "$ADMIN_USER" "$admin_home/.ssh"
if [ ! -s "$admin_home/.ssh/authorized_keys" ] && [ -s /root/.ssh/authorized_keys ]; then
  install -m 0600 -o "$ADMIN_USER" -g "$ADMIN_USER" /root/.ssh/authorized_keys "$admin_home/.ssh/authorized_keys"
  log "copied root's authorized_keys to $ADMIN_USER"
fi
# Key-only login means no password to type at sudo: allow it without one.
admin_sudoers=$(mktemp)
echo "$ADMIN_USER ALL=(ALL) NOPASSWD: ALL" > "$admin_sudoers"
visudo -cqf "$admin_sudoers" || die "admin sudoers drop-in failed visudo"
install_if_changed "$admin_sudoers" /etc/sudoers.d/90-signal-admin 0440 || true
rm -f "$admin_sudoers"

if ! id deploy > /dev/null 2>&1; then
  useradd --create-home --shell /bin/sh deploy
  passwd -l deploy > /dev/null
  log "created user deploy"
fi
if [[ " $(id -nG deploy) " == *" docker "* ]]; then
  gpasswd -d deploy docker > /dev/null
  log "removed deploy from the docker group"
fi
install_if_changed "$SRC_DEPLOY/host/signal-deploy-ssh" /usr/local/sbin/signal-deploy-ssh 0755 || true
deploy_sudoers=$(mktemp)
grep -v '^#' "$SRC_DEPLOY/host/sudoers.signal-deploy" > "$deploy_sudoers"
visudo -cqf "$deploy_sudoers" || die "deploy sudoers drop-in failed visudo"
install_if_changed "$deploy_sudoers" /etc/sudoers.d/signal-deploy 0440 || true
rm -f "$deploy_sudoers"
install -d -m 0700 -o deploy -g deploy /home/deploy/.ssh
touch /home/deploy/.ssh/authorized_keys
if [ -n "$DEPLOY_PUBKEY_FILE" ]; then
  line="restrict,command=\"/usr/local/sbin/signal-deploy-ssh\" $(tr -d '\r' < "$DEPLOY_PUBKEY_FILE")"
  grep -qxF "$line" /home/deploy/.ssh/authorized_keys || echo "$line" >> /home/deploy/.ssh/authorized_keys
  log "deploy key installed (forced command only)"
fi
unrestricted=$(grep -c -v -e '^restrict,command="/usr/local/sbin/signal-deploy-ssh" ' -e '^$' \
  /home/deploy/.ssh/authorized_keys || true)
[ "$unrestricted" -eq 0 ] || die "/home/deploy/.ssh/authorized_keys has a line without the forced command: remove it"
chown deploy:deploy /home/deploy/.ssh/authorized_keys
chmod 0600 /home/deploy/.ssh/authorized_keys

# ── 6. systemd units for backups (installed, NOT enabled) ───────────────────
log "6/9 systemd units (not enabled)"
units_changed=0
for u in signal-backup.service signal-backup.timer signal-devsnap.service signal-devsnap.timer; do
  install_if_changed "$SRC_DEPLOY/systemd/$u" "/etc/systemd/system/$u" 0644 && units_changed=1
done
[ "$units_changed" -eq 0 ] || systemctl daemon-reload

# ── 7. Tailscale (installed; the owner logs in) ─────────────────────────────
ts_up=0
if [ "$SKIP_TAILSCALE" -eq 0 ]; then
  log "7/9 tailscale"
  if ! command -v tailscale > /dev/null 2>&1; then
    install -d -m 0755 /usr/share/keyrings
    curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.noarmor.gpg" \
      -o /usr/share/keyrings/tailscale-archive-keyring.gpg
    curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.tailscale-keyring.list" \
      -o /etc/apt/sources.list.d/tailscale.list
    apt-get update -qq
    apt-get install -y -qq tailscale > /dev/null
  fi
  systemctl enable --now tailscaled > /dev/null 2>&1 || true
  ts_state=$(tailscale status --json 2> /dev/null \
    | python3 -c 'import json,sys; print(json.load(sys.stdin).get("BackendState", ""))' 2> /dev/null || true)
  [ "$ts_state" != Running ] || ts_up=1
else
  log "7/9 tailscale skipped"
fi

# ── 8. SSH: keys only; root login off once the admin has a key ──────────────
if [ "$SKIP_SSH" -eq 0 ]; then
  log "8/9 sshd"
  sshd_tmp=$(mktemp)
  {
    echo "# Signal Sports (deploy/host/bootstrap.sh)"
    echo "PasswordAuthentication no"
    echo "KbdInteractiveAuthentication no"
    echo "PubkeyAuthentication yes"
    if [ -s "$admin_home/.ssh/authorized_keys" ]; then echo "PermitRootLogin no"; fi
  } > "$sshd_tmp"
  if [ ! -s "$admin_home/.ssh/authorized_keys" ] && [ ! -s /root/.ssh/authorized_keys ]; then
    rm -f "$sshd_tmp"
    die "no SSH key for $ADMIN_USER or root: add one before turning password login off (or --skip-ssh-hardening)"
  fi
  if install_if_changed "$sshd_tmp" /etc/ssh/sshd_config.d/10-signal.conf 0644; then
    sshd -t || { rm -f /etc/ssh/sshd_config.d/10-signal.conf; die "sshd -t failed; drop-in removed"; }
    # Ubuntu 24.04 socket-activates ssh: new connections read the drop-in anyway.
    systemctl try-reload-or-restart ssh.service 2> /dev/null || true
    log "sshd: key-only login"
  fi
  rm -f "$sshd_tmp"
else
  log "8/9 sshd skipped"
fi

# ── 9. Firewall: nothing inbound except Tailscale (and SSH until --lock-ssh) ─
if [ "$SKIP_FIREWALL" -eq 0 ]; then
  log "9/9 ufw"
  ufw default deny incoming > /dev/null
  ufw default allow outgoing > /dev/null
  ufw allow in on tailscale0 comment 'tailnet only' > /dev/null
  ufw allow 41641/udp comment 'tailscale direct (WireGuard)' > /dev/null
  if [ "$LOCK_SSH" -eq 1 ]; then
    [ "$ts_up" -eq 1 ] || die "--lock-ssh refused: Tailscale is not up on this host (run 'tailscale up' first)"
    ufw delete allow 22/tcp > /dev/null 2>&1 || true
    log "public SSH closed: reach the host as $ADMIN_USER over Tailscale (provider console is the fallback)"
  else
    ufw allow 22/tcp comment 'public ssh until --lock-ssh' > /dev/null
  fi
  ufw --force enable > /dev/null
  # The web port is published on 127.0.0.1 only (compose.yaml), so Docker's own
  # iptables rules expose nothing publicly; Tailscale Serve fronts it.
else
  log "9/9 ufw skipped"
fi

cat <<EOF

[bootstrap] done. Nothing is running yet. Next (docs/DEPLOYMENT.md §11):
  - tailscale: $( [ "$ts_up" -eq 1 ] && echo "up" || echo "run 'sudo tailscale up', open the printed URL, then disable key expiry for this machine in the admin console" )
  - secrets: edit /etc/signal/prod.env and /etc/signal/backup.env (root 0600) on this host only
  - recipients: put the PUBLIC age recipient in /etc/signal/backup-recipients.txt
  - first deploy (empty DB, no worker): signal-deploy.sh validate <sha>, then deploy <sha>
  - then: tailscale serve --bg 8080, and re-run with --lock-ssh to close public SSH
EOF
