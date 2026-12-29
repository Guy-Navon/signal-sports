# Deployment — the hosted stack

**Status: LIVE since 2026-12-15** (cutover, #269). The product runs on one hosted VM (OVHcloud
VPS-1, Ubuntu 24.04) with this Compose stack, private over Tailscale; the owner's PC no longer runs
it and keeps only the frozen pre-cutover corpus as the rollback point. The live host, its layout
and how it is operated: **§18**. Everything else in this file is the provider-agnostic contract,
also rehearsed in CI (images + smoke test, `bootstrap.sh` on a fresh runner, deploy/rollback,
backup/restore). **Not live yet:** the nightly off-host backup (§7; blocked on #639) and alerting
(§8; #634). Decisions (#267, 2026-12-11): topology B (one small x86 VM on Compose; dev stays
local, Codespaces optional), backups on Backblaze B2, GitHub Free with no payment method,
private access over Tailscale.

This is the living contract for running Signal outside the PC (milestone 13, #263). The plan
stays the reasoning; this file is the "how".

## 1. Architecture

```
phone / PC ──tailnet──▶ Tailscale Serve (HTTPS, ts.net) ──▶ 127.0.0.1:8080
                                                                  │
                                         ┌────────────────────────┴───────┐
                                         │ web   nginx, uid 101, :8080     │
                                         │   /            SPA (index.html) │
                                         │   /api/, /health ──▶ api:8000   │
                                         └────────────────────────────────┘
                     ┌─────────────────────────┐   ┌─────────────────────────┐
                     │ api  uvicorn, uid 10001  │   │ worker  app.worker,     │
                     │      no scheduler        │   │   uid 10001, profile    │
                     └────────────┬────────────┘   │   "worker", ONE only    │
                                  │                └────────────┬────────────┘
                                  └──── /app/data (bind mount) ─┘
                                        signal_sports.db (+ -wal, -shm)
```

- **One origin.** nginx serves the SPA and proxies `/api/` and `/health`, so the browser
  never makes a cross-origin call. No CORS change is needed (#196 stays irrelevant here).
  `Host`, `Origin` and `Sec-Fetch-*` reach the API unchanged; `CSRF_ALLOWED_ORIGINS` must be
  the exact https origin the browser uses.
- **One published port**, `web`, bound to `127.0.0.1` by default. `api` and `worker` publish
  nothing. Tailscale Serve fronts the loopback port. **Never use Tailscale Funnel.**
- **One database file, one worker.** `api` and `worker` share SQLite on a **local** bind
  mount; WAL must never sit on NFS/SMB or other network storage. The worker is never scaled.
  The durable lease serializes cycles, but only within one DB file (HOSTING_PLAN F9).

## 2. Images

| Image | Built from | Runs as | Contents |
|---|---|---|---|
| backend | `backend/Dockerfile`, context `backend/` | `10001:10001` | `python:3.13-slim-bookworm` (digest-pinned), `requirements.lock` installed with `--require-hashes`, `app/`, `scripts/`, `/app/PIP_FREEZE.txt` |
| web | `frontend/Dockerfile`, context `frontend/` | nginx-unprivileged (uid 101) | `npm ci` + `vite build` with `VITE_DATA_MODE=backend`, served by `nginx-unprivileged:1.28-alpine` (digest-pinned) |

- **What can't enter an image.** Both contexts use an **allowlist** `.dockerignore`: the
  backend context admits only `app/`, `scripts/` and `requirements.lock`; the frontend only
  its build inputs. `.env*`, `data/`, backups, logs, keys, venvs, `node_modules` and `dist`
  never reach the build. The smoke test checks the built images too.
- **One backend image, two commands**: `uvicorn app.main:app --host 0.0.0.0 --port 8000`
  (one process, no `--reload`) and `python -m app.worker`.
- **amd64 only**, matching CI, Codespaces and the planned host (HOSTING_PLAN §8).
- **Health probes**: `python -m app.healthcheck api|worker` (stdlib only; the worker probe
  opens the DB read-only and never runs startup code). The worker is healthy while its
  `worker_status` row is `starting`/`idle` and younger than interval + max run + 120 s, or
  while a cycle's lease heartbeat is younger than 120 s. nginx answers `/healthz` itself.

## 3. Configuration

Two files, both untracked on the host:

| File | Template | Holds | Mode |
|---|---|---|---|
| `deploy/.env` | `deploy/.env.example` | Compose interpolation: image digests, `SIGNAL_ENV_FILE`, `SIGNAL_DATA_DIR`, bind address/port, `COMPOSE_PROFILES` | no secrets |
| e.g. `/etc/signal/prod.env` | `deploy/signal.env.example` | every app setting and secret | `root:root 0600` |

`deploy/signal.env.example` lists every key with **safe empty-DB defaults**: `DEPLOY_ENV=hosted`,
signup closed, Secure cookies, and **no worker, no LLM, no Telegram, no results sync**. Each
external side effect is switched on deliberately; the worker comes last.

`DEPLOY_ENV=hosted` (#265) refuses to start with `ALLOW_DEV_RESET`, `ALLOW_CORPUS_DB_RESET`,
`ALLOW_INSECURE_AUTH_BYPASS`, `ALLOW_UNSAFE_LOCAL_CORPUS` or `CLASSIFICATION_PROVIDER=fake`, refuses a
named LLM provider whose settings are incomplete (it would silently run rules-only;
`CLASSIFICATION_PROVIDER=disabled` is the intentional rules-only start), and refuses
`AUTH_COOKIE_SECURE` not true unless every `CSRF_ALLOWED_ORIGINS` entry is loopback (the plain-HTTP
`deploy/*.sh` rehearsals, which only get a warning). It warns when signup is open,
`CSRF_ALLOWED_ORIGINS` is unset or retention is on ([USER_PLATFORM.md](USER_PLATFORM.md)).

`compose.yaml` restates `DATABASE_URL=sqlite:////app/data/signal_sports.db`, so an env file
can't move the corpus off the bind mount. Inside the image that path is also the one the
corpus guard protects (`app/db/corpus_protection.py`).

### 3.1 Verification email (password signups)

A password signup activates only through an emailed link
([USER_PLATFORM.md](USER_PLATFORM.md#email-verification-password-signups)), so a host that
lets anyone sign up (open signup, or `AUTH_SIGNUP_ALLOWED_EMAILS`) needs a mailer. Without
one, signup answers 503; it never skips verification. Nothing has been configured or bought.

- **Settings** (in `/etc/signal/prod.env`): `MAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_PORT=587`,
  `SMTP_USERNAME`, `SMTP_PASSWORD` (secret), `MAIL_FROM`, `APP_PUBLIC_URL` (the https
  origin; the links are built from it, never from `Host`). `DEPLOY_ENV=hosted` refuses
  `MAIL_BACKEND=console|memory`, `SMTP_STARTTLS=false` and a non-https `APP_PUBLIC_URL`.
- **Port.** STARTTLS on 587. Hetzner Cloud blocks outbound 25 and 465 on new servers
  (taken from a forum quote of Hetzner's FAQ; confirm against Hetzner's own docs).
- **Provider and sender domain** (owner's choice). Any transactional SMTP provider works.
  With an own domain, add the provider's SPF and DKIM records and a DMARC record
  (`p=none` to start); Gmail requires SPF or DKIM from every sender. The zero-DNS fallback
  is Gmail SMTP with an app password, which ties delivery to a personal mailbox.
- **Chosen setup (owner, 2026-12-16, #333): Resend, sender on `guynavon.net`.** Resend's
  SMTP relay: `SMTP_HOST=smtp.resend.com`, `SMTP_PORT=587`, `SMTP_USERNAME=resend`,
  `SMTP_PASSWORD` = a Resend API key with *Sending access* for that domain only,
  `MAIL_FROM="Signal Sports <no-reply@guynavon.net>"`,
  `APP_PUBLIC_URL=https://signal.guynavon.net`. The DNS records Resend lists for the domain
  (an MX and a TXT for SPF on the `send` subdomain, a DKIM TXT on `resend._domainkey`) go in
  GoDaddy next to the existing ones, plus `_dmarc` TXT `v=DMARC1; p=none;`. None of them
  touches the apex A/TXT records that serve guynavon.net or `signal.guynavon.net`.
  Not in place yet: until it is, verification, password reset and the signup decision
  emails (#667) are not sent.
- **What uses it.** The verification link for password signups, and the approval or
  rejection email for a queued signup (#667, never blocks the decision).
- **Local testing.** Unset `MAIL_BACKEND` means no mailer (signup answers 503).
  `MAIL_BACKEND=console` is the explicit development opt-in that writes the link to the API
  log. For a real inbox,
  run Mailpit (`docker run -p 1025:1025 -p 8025:8025 axllent/mailpit`) and set
  `MAIL_BACKEND=smtp SMTP_HOST=127.0.0.1 SMTP_PORT=1025 SMTP_STARTTLS=false
  MAIL_FROM=dev@localhost`; the messages appear at http://localhost:8025.
- **Delivery check before calling it done** (owner, real inboxes): sign up with a Gmail and
  a non-Gmail address; in "Show original" SPF, DKIM and DMARC pass and the message is not in
  spam; open the link on a phone and on a desktop; `curl` the link (a scanner's GET) and
  confirm the registration is still pending.

### 3.2 Google sign-in

Off until all three of `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` (secret) and
`GOOGLE_OAUTH_REDIRECT_URI` are set ([USER_PLATFORM.md](USER_PLATFORM.md#google-sign-in-gmail-and-workspace)).
Nothing has been created in Google Cloud.

- **Google Cloud project** (owner): an OAuth consent screen with only `openid`, `email` and
  `profile`, and a *Web application* client. Its **Authorized redirect URIs** are exactly
  `<origin>/api/auth/google/callback` for each origin the browser uses (local:
  `http://localhost:5173/...`; the tailnet: `https://<machine>.<tailnet>.ts.net/...`; the host
  later). No JavaScript origins are needed. The browser must use the same host name as the
  redirect URI (`localhost`, not `127.0.0.1`), because the state cookie is per host.
- **Testing vs production.** In *Testing* only the listed test users can sign in, which is
  enough for a first check. Friends beyond that list need the app *In production*; with only
  the basic scopes no Google verification is required. Session-age claims and app
  verification are not prerequisites.
- **Settings.** The secret goes in the untracked `backend/.env` locally and
  `/etc/signal/prod.env` on a host. `DEPLOY_ENV=hosted` refuses a non-https redirect URI
  and warns on a partial configuration or a redirect origin missing from
  `CSRF_ALLOWED_ORIGINS`. A host-name change means adding its redirect URI in the console
  and updating the env.
- **Before reverting Google sign-in**, see the rollback hazard in USER_PLATFORM.md:
  Google-only accounts have no password.

## 4. Data directory and permissions

| Path (host) | Owner | Mode | Notes |
|---|---|---|---|
| `SIGNAL_DATA_DIR` (e.g. `/srv/signal/prod/data`) | `10001:10001` | `0700` | the corpus and its `-wal`/`-shm`. Root-only is not enough: the non-root service must write its own DB |
| the app env file | `root:root` | `0600` | read by `docker compose` running as root |

- uid/gid `10001` is shared with no login user. A `dev` user (topology A) gets no access to
  the data dir, the env file or the `docker` group (which is root-equivalent).
- Containers run with a **read-only root filesystem** (`/tmp` is a tmpfs), `cap_drop: ALL`
  and `no-new-privileges`. The backend's only writable place is `/app/data`.
- Docker logs rotate: `json-file`, 10 MB × 5 per container.
- `mem_limit` (api 1.5 GB, worker 1 GB, web 128 MB) and `oom_score_adj: -500` on api and
  worker are estimates [E] from the PC's measured 147 MB worker; re-measure on the host (T3).

## 5. Lifecycle

| Service | Restart | Stop grace | On SIGTERM |
|---|---|---|---|
| web | `unless-stopped` | 10 s | nginx stops |
| api | `unless-stopped` | 30 s | uvicorn drains in-flight requests |
| worker | `unless-stopped` | **300 s** | finishes the **current cycle**, writes `worker_status=stopped`, exits 0 |

**Why 300 s.** Measured cycles on the PC: median 3 s, p95 37 s, max 71 s, with Ollama
(HOSTING_PLAN F4). 300 s is four times the observed maximum and leaves room for the bounded
network stages (LLM, Telegram and results-sync timeouts). An idle worker exits at once.

**If the worker is killed anyway** (a cycle still running at 300 s, an OOM kill, a host
crash): every committed transaction stays committed; the cycle row stays `running`; the lease
stays held until its heartbeat is `SCHEDULER_STALE_AFTER_SECONDS` (1800 s) old. The next
worker then takes the lease over and marks that cycle `abandoned`. Cost: up to ~30 minutes
of skipped cycles. A Telegram message killed between "claimed" and delivery is never resent,
by design (docs/NOTIFICATIONS.md). `init: true` runs tini as PID 1, so signals reach Python.

**The worker is opt-in twice**: the `worker` Compose profile (`COMPOSE_PROFILES=worker`) and
`SCHEDULER_ENABLED=true`. Without the profile it never starts; with the profile but without
the flag it refuses and exits 1 (and `restart` would loop), so set both together.

## 6. CI

| Workflow | Trigger | Does |
|---|---|---|
| `checks.yml` | every PR, push to main | backend suite (installed from the lock), frontend lint/typecheck/tests/build |
| `images.yml` | PRs and pushes touching `backend/`, `frontend/`, `deploy/` | builds both images and runs `deploy/smoke-test.sh`, then the rehearsals (§7, §10, §15). **Pushes nothing**; `contents: read` only |
| `publish-images.yml` | **manual only** (`workflow_dispatch`, main, type `publish`) | build, smoke test, push to GHCR as `sha-<commit>`, print the digests. Never triggered by a merge |

`deploy/smoke-test.sh <backend-image> <web-image>` runs the stack under its own project name on
an **empty temp DB** on `127.0.0.1:18080` with every side effect off, and checks: non-root
users; no `.env`/DB/key/log/venv in the images; `/health`, the SPA and the `/login` fallback
through nginx; auth enforced and signup closed (403); a cross-origin login refused by CSRF
and a same-origin admin login accepted **through the proxy**; the DB owned by uid 10001; the
worker healthy, stopping on SIGTERM, exiting 0 and recording `stopped` **without running a
cycle** (no source is fetched); and `DEPLOY_ENV=hosted` refusing `ALLOW_DEV_RESET`.

**Publishing.** Manual (`publish-images.yml`, `confirm=publish`, `main` only) for every release;
first run 2026-12-11 (`b39b827`), the live release since 2026-12-15 is `a100f57`: the packages pushed by this workflow
**inherited the public repository's visibility** and pull anonymously, so the host needs no
token. The images contain code only, no secrets, and the source is public anyway. To make them
private instead, switch each package's visibility in its GitHub settings and give the host a
token limited to `read:packages`. Deploy by **digest**, never by a moving tag. Container storage and bandwidth on
GHCR are free today either way (GitHub promises a month's notice before any change), and public
packages are free under every plan.

## 7. Backups, dev snapshots and restore

**Implemented and rehearsed end to end in CI on a throwaway stack** (`deploy/rehearse-backup-restore.sh`
in `images.yml`: real Docker, real `age`, a local "off-host" directory and a fake monitor).
**Not yet run against B2.** On the live host (2026-12-15) `OFFSITE_TARGET=b2:<bucket>` is set and
the bucket exists (private, Object Lock governance 14 days), but `signal-backup.timer` stays
**disabled** until #639: the B2 web UI's "Write Only" key carries `deleteFiles`,
`bypassGovernance` and more, which `offsite_upload.py` rightly refuses, so a `writeFiles`-only key
must be created with the master key (script on #639); and the owner's age 1.4 defaults to
post-quantum `age1pq1…` recipients, which the host's age 1.1.1 cannot use, so the recipient must
be classic (`age-keygen -pq=false`). Decided (#267): B2, the owner keeps the offline key. Local
copies: every deploy writes a verified `backups/pre-deploy_<sha12>_<UTC>.db` on the host.

### 7.1 What runs where

| Step | Tool | Runs as | Notes |
|---|---|---|---|
| 1. Copy | `scripts/backup_db.py` in the backend image (`compose run --no-deps api`) | uid 10001 | sqlite3 **backup API** (consistent while API and worker write), made one self-contained file (`journal_mode=DELETE`), then **verified**: `integrity_check`, `foreign_key_check`, per-table counts. `--manifest` writes sha256, size and counts. Lands in `$SIGNAL_DATA_DIR/backups/` |
| 2. Encrypt | `gzip -9 \| age -R <recipients>` on the host | root | **public** recipients only; the script refuses a file containing `AGE-SECRET-KEY`. The private key stays offline with the owner |
| 3. Upload | `deploy/offsite_upload.py` (stdlib, host `python3`) | root | only `*.age` files leave. `b2:<bucket>` or `local:<dir>` (a second disk, or rehearsals). SHA-1 sent and checked against B2's answer; at most 3 attempts on transient errors |
| 4. Report | `MONITOR_BACKUP_URL` | root | pinged **only after a successful upload**; any failure (a failed command or a refusal) pings `/fail` and exits non-zero |
| 5. Prune | `find -mtime +LOCAL_KEEP_DAYS` | root | **local** copies only (our file-name patterns). Remote cleanup is the bucket's lifecycle rules, so the host never holds a delete permission |

`deploy/backup.sh` runs steps 1–5 under one ops lock (backup, dev snapshot, restore and deploy
never overlap). `deploy/backup.sh --validate` checks the config, recipients, tools, Compose and
the uploader's config **without backing up or uploading anything**. Config: `/etc/signal/backup.env`
(root 0600; the scripts refuse another mode), template `deploy/backup.env.example`. Timers:
`deploy/systemd/signal-backup.{service,timer}` (nightly 01:30 UTC ± 15 min, `Persistent=true`,
idle I/O priority). Object names: `<prefix>/<daily|weekly|monthly>/signal_<UTC>.db.gz.age`, one
tier per night (the 1st of the month: monthly; Sunday: weekly; otherwise daily).

### 7.2 Backblaze B2 setup (owner; nothing was created)

1. A **private** bucket for backups, and a separate one for dev snapshots.
2. **Object Lock** with a default retention (governance or compliance, e.g. 14 days) on the
   backup bucket, set when the bucket is created [A: confirm the B2 options at creation].
3. **Lifecycle rules per prefix**, set once with the owner's own (admin) credentials:
   `prod/daily/` hide after 15 days, `prod/weekly/` after 57, `prod/monthly/` after 190; delete
   hidden versions after 1 day. That keeps 14 daily + 8 weekly + 6 monthly (HOSTING_PLAN §12.2).
   Locked versions are only deleted once their retention expires [A].
4. An **application key restricted to that one bucket**, with `writeFiles` and nothing that can
   destroy or rewrite history. `offsite_upload.py` reads the key's capabilities at authorization
   and **refuses** to upload with `deleteFiles`, `bypassGovernance`, `writeFileRetentions`,
   `writeFileLegalHolds`, `writeBuckets`, `deleteBuckets`, `writeBucketRetentions`, `writeKeys`,
   `deleteKeys`, `writeBucketEncryption` or `writeBucketReplications`, or when the key allows a
   different bucket or more than one.
5. **"Write-only" does not make deletion impossible.** `writeFiles` can still *hide* a file and
   upload a newer version under the same name [A: B2 docs]. What protects history is: unique
   names (a timestamp per object), Object Lock, and lifecycle rules owned by the owner, not by
   the host.

6. **A hard $0 cap**: under Caps & Alerts, set the daily storage, download and transaction caps to
   $0 so B2 refuses work rather than bill [A: confirm the cap behaviour in the console]. Our
   data stays inside the 10 GB free tier for well over a year (#268 cost re-check: ≈ 21 MB per
   compressed backup today × 28 kept objects ≈ 0.6 GB).

Credentials go only into `/etc/signal/backup.env` on the host (root 0600), never into chat,
issues, git or an image. R2 is not implemented: its tokens can't be write-only (HOSTING_PLAN §12.2);
choosing R2 would need an S3 uploader and a different deletion argument.

### 7.3 Dev snapshots (a separate path)

`deploy/devsnap.sh` (weekly timer `signal-devsnap`) runs `scripts/make_dev_snapshot.py` on a
copy and keeps every id and relation while removing what dev must not have:

| Table / column | In the snapshot |
|---|---|
| `auth_sessions`, `scheduler_lease`, `worker_status` | emptied |
| `users.email` | `user-<id>@example.invalid` (demo users keep `NULL`) |
| `users.password_hash`, `users.last_login_at` | `NULL` |
| `profiles.display_name` of real accounts | `user-<id>` (signup stored the email's local part there); demo profiles unchanged |
| `scheduler_cycles.process_identity` | `NULL` (it held the machine name) |
| everything else (articles, clusters, profiles, feedback, calibration, notifications, runs, results) | unchanged, ids included |

The file is rebuilt with `VACUUM INTO` (deleted values don't survive in free pages) and
**verified before it is kept**: integrity, foreign keys, unchanged counts outside the cleared
tables, no email outside `@example.invalid`, no hash, and **no original email or machine name
anywhere in the file's bytes**. A failure leaves no file. It is encrypted to the **dev** key
(`DEVSNAP_RECIPIENTS_FILE`; the script refuses a file that contains a backup recipient) and
uploaded with **its own** write-only credential to its own target. The plaintext snapshot is
not kept on the host. Dev never holds a key that decrypts a full backup; the CI rehearsal checks
both directions (the dev key can't open a backup, the backup key can't open a dev snapshot).

The timer is for hosts that feed a dev machine or a codespace. Without a dev key leave it off
(`systemctl disable --now signal-devsnap.timer`): it is not a backup, and nothing depends on it.
If it runs without `DEVSNAP_RECIPIENTS_FILE` it fails, on purpose.

`restore.sh apply` refuses a file that looks sanitized (all emails rewritten, no hashes): a dev
snapshot must never become production.

### 7.4 Restore (HOSTING_PLAN §12.4)

Decrypt **on the PC** (the backup private key never goes to the host or to dev):
`age -d -i <offline key> signal_<UTC>.db.gz.age | gunzip > restored.db`, then copy
`restored.db` to the host over the admin path.

```bash
deploy/restore.sh verify   restored.db              # integrity, FKs, counts; read-only
deploy/restore.sh rehearse restored.db              # second API on 127.0.0.1:18081 over a scratch copy
deploy/restore.sh rehearse --stop
deploy/restore.sh apply    restored.db --confirm    # the real swap
deploy/restore.sh outbox                            # notification outbox by status
deploy/restore.sh resume                            # normal settings, and the timers that are enabled
deploy/restore.sh undo     <data>/pre-restore-<UTC> --confirm
```

`apply`: verifies the candidate and refuses a dev snapshot → takes the ops lock → **stops every
writer** (worker, then API; pauses the backup and snapshot timers; refuses if any container still
mounts the data dir or `fuser` sees the files open) → moves `signal_sports.db`, `-wal` and `-shm`
**together** into `pre-restore-<UTC>/` (never deletes them) → installs the candidate (uid 10001,
0600) with no stale `-wal`/`-shm`, re-verifies it in place → starts the API, then the worker,
**with Telegram forced off**, because the restored outbox and watermarks date from the backup.
Watch one cycle, check `outbox`, then `resume`. It starts only the timers that are **enabled**, and
warns when the nightly backup is not one of them. (It used to start both, so a host could run a dev
snapshot that nobody configured, and a backup timer that the next reboot would have dropped.) Record the loss window (everything written after
the backup) and re-apply what can be re-applied. `undo` moves the failed set to
`failed-restore-<UTC>/` and puts the previous set back, again with Telegram off.

The CI rehearsal proves on a throwaway stack: validate uploads nothing; the backup is ciphertext
and the monitor is pinged once, after the upload; a post-backup change disappears after `apply`
and comes back after `undo`; the previous set is kept; a dev snapshot is refused as production;
the dev snapshot has no real email, hash or session.

## 8. Monitoring

**Implemented and tested with fake HTTP only; no monitor account or check exists yet.**
`app/monitoring.py` sends healthchecks.io-style pings (POST `<url>`, or `<url>/fail`) from the
worker after each **finished** cycle. Each signal is its own check, and an unset URL turns it
off; nothing is configured by default.

| Env (app settings file) | Pinged when | `/fail` when | Suggested period / grace | Catches |
|---|---|---|---|---|
| `MONITOR_CYCLE_URL` | a cycle completed (`succeeded` or `succeeded_with_warnings`) | the cycle ended `failed` | 5 min / 15 min | a dead worker, a down host, a stuck cycle (cycles are capped at 900 s, so silence covers "alive but stuck"), failing cycles |
| `MONITOR_SOURCES_URL` | at least one source returned items, **new or not** | no source returned anything | 5 min / 55 min | blocked or unreachable sources, DNS or egress failures. A quiet night still pings, because feeds always list their latest items |
| `MONITOR_FRESH_URL` | at least one **new** article was stored | never | 1 h / 7 h | ingestion that runs but stores nothing; the long grace absorbs natural quiet |
| `MONITOR_BACKUP_URL` | `deploy/backup.sh` **after the off-host upload succeeded** | any backup step failed | 24 h / 6 h | failing or missing backups |

- **A ping never fails or delays a cycle**: one POST with `MONITOR_TIMEOUT_SECONDS` (default 5,
  capped at 10); every error is swallowed and logged by check **name**.
- **The URLs are credentials** (anyone holding one can fake a success): they live in the host's
  env file, are never logged, and the ping body carries only counts and source ids.
- A coalesced tick (another run held the lease) sends nothing; the next tick reports.
- `DEPLOY_ENV=dev` never pings, and its startup check refuses any `MONITOR_*` URL.
- Not monitored by these pings: phone reachability over Tailscale (a manual daily check in T4).

## 9. Source probe

**Implemented and tested with fake adapters; never run from a host.**
`scripts/source_probe.py` answers "can **this** machine read the sources?" before the cutover
(HOSTING_PLAN §14: HTTP 200 alone doesn't count). Inside the image:

```bash
docker compose run --rm -T --no-deps api python scripts/source_probe.py          # the five Hebrew sources
docker compose run --rm -T --no-deps api python scripts/source_probe.py --json   # for the record
```

For each source it runs the **same adapter ingestion uses**, plus one plain GET per endpoint to
name a failure (DNS, connect, TLS, HTTP status), and judges the **content**: items parsed, most
dated, the newest younger than `--max-age-hours` (24), titles in Hebrew, links on the source's
own site. It captures the adapters' error lines instead of returning a bare "0 items". Verdicts:
`ok`, `degraded` (items, but a content check failed), `empty`, `error`; exit 0 only when every
probed source is `ok`. **It never opens the database** (a test proves the module does not even
import it), never changes source enablement and never calls an LLM. It reports the static
config's enablement only; the PC's DB overrides (Sport5 on; ONE on since 2026-11-01) are not read. Compare one
run with the PC worker's fetches for the same hour.

## 10. Deploy and rollback

**Implemented, rehearsed in CI against a local registry** (`deploy/rehearse-deploy.sh` in
`images.yml`: validate, the staging gate, stage/unstage, a first deploy on an empty host, a second
release, rollback, the automatic rollback of a broken release, and the SSH forced command's
allowlist) **and used on the live host since 2026-12-15.**

**Release flow: demo first, then production** (owner rule, 2026-12-15). The public demo is the
staging view (GET-only, §17). Every new release goes to the demo first; the owner looks at it;
only then is it deployed. Most of the time demo and production run the same release.

```bash
# 1. merge to main → CI green → publish-images.yml on main (confirm=publish)
ssh deploy@<host> stage    <40-hex sha>          # demo only: export + bundle from <sha>; prod unchanged
#    … the owner checks signal-sports-demo.web.app …
ssh deploy@<host> deploy   <40-hex sha>          # refused unless <sha> is the staged release
#    success drops the staging pin: demo and prod are the same again
ssh deploy@<host> unstage                        # abandon a staged release; demo back to prod
```

- `stage` resolves both digests, runs the same preflight as a deploy, writes
  `/opt/signal/deploy/staging.env` and publishes the demo at once (`demo-publish.sh --wait`); a
  failed publish leaves nothing staged. The hourly timer keeps publishing the staged release
  until it is deployed or unstaged. The export runs the staged backend image against the live
  DB opened read-only (`mode=ro` + `query_only`), so a staged release cannot write; if it needs a
  column the live DB does not have yet, its export fails and the demo keeps its last snapshot.
- `deploy` refuses a sha that is not the staged release. `--skip-staging` bypasses the gate for a
  first deploy or an emergency; the SSH forced command never allows it (admin identity only).
- `rollback` is not gated: it returns to a release production already ran.
- `status` shows the staged release, if any.

One workflow for A and B (HOSTING_PLAN §9.1): CI builds; the owner publishes a commit's images
(`publish-images.yml`, manual); the owner deploys **from the PC** with a separate SSH identity
whose only power is a forced command. No dev environment holds a production credential.

```bash
ssh deploy@<host> validate <40-hex sha>          # resolve digests + preflight; changes nothing
ssh deploy@<host> stage    <40-hex sha>          # the demo only (above)
ssh deploy@<host> deploy   <40-hex sha>          # class 1 (default) or --class 2; must be staged
ssh deploy@<host> unstage
ssh deploy@<host> rollback
ssh deploy@<host> status
```

`deploy/signal-deploy.sh` (run as root by the forced command `deploy/host/signal-deploy-ssh`,
through one sudoers line, `deploy/host/sudoers.signal-deploy`):

1. **Resolve** `<SIGNAL_IMAGE_REPO>/signal-{backend,web}:sha-<sha>` to immutable **digests**.
2. **Preflight**: Compose config with the new digests; free disk; data-dir ownership; env-file
   mode; and the **new image's own `DEPLOY_ENV` checks against the real settings**, so a refused
   configuration stops here, before anything changes. `validate` stops after this step; it only
   pulls images into the local cache.
3. **Backup**: a verified local copy (`backups/pre-deploy_<sha12>_<UTC>.db`), or the full
   off-host `backup.sh` for class 3. A first deploy on an empty host has nothing to back up.
4. **Pin** the digests in `deploy/.env` (the previous file is kept as `.env.previous`).
5. **Recreate** api + web, then the worker (it finishes its cycle: 300 s stop grace).
6. **Verify**: health through nginx; the worker's health; and, when the worker runs, **one
   completed cycle after the deploy** (`--no-wait-cycle` skips it). That cycle must not end `failed`,
   and since #365 a cycle in which no source fetched or inserted anything and an RSS fetch failed
   does end `failed`. So a total source outage or blocked egress during a deploy fails verification,
   whatever the release's quality. One cycle decides, with no retry. Use `--no-wait-cycle` to deploy
   past a known source outage.
7. **On failure**: classes 1 and 2 roll back automatically to the previous digests and say so.
   **Class 3** (data semantics, HOSTING_PLAN §12.5) is never rolled back automatically, because
   old code may misread new data: restore the pre-deploy backup or roll forward. Class 3 is not
   allowed through the forced command at all; it needs the admin identity, a written plan and
   `--class 3 --plan-acknowledged`.

Every release, failure and rollback is appended to `deploy/releases.log`. `rollback` returns to
the previous release's digests; a second `rollback` returns to the same release, not back and
forth.

### 10.1 Before reverting Google sign-in

Accounts created through Google have no password; reverting the Google code or unsetting
`GOOGLE_OAUTH_*` locks them out (USER_PLATFORM.md, "Rollback hazard"). Prefer a forward
fix. If the revert must happen, recover them first, on the host, against the production
database (the tool loads the same env as the API):

```bash
python scripts/set_user_password.py --list                    # who has no password
python scripts/set_user_password.py --user <usr_id>           # dry run: what would change
python scripts/set_user_password.py --user <usr_id> --apply   # temporary password, printed once
```

Give each person their temporary password over a private channel and ask them to change it
on the Account page. Only then deploy the revert. On the host the tool runs inside the api
container (`docker compose exec api python scripts/set_user_password.py ...`).

## 11. Host setup checklist (#268)

**Done on the live host 2026-12-11 → 12-15** (steps 1–6; the ingestion trial of step 7 was replaced
by the cutover itself, §12). Kept as the procedure for a new or rebuilt host.

Provider-agnostic: any x86 VM with Ubuntu 24.04 LTS, ≥ 2 GB RAM, ≥ 20 GB disk and a public IPv4.
**IPv4 is required**: on 2026-12-11 Sport5, ONE's API, Walla, Israel Hayom, ESPN, Bamboo, ghcr.io,
github.com and B2's API (`api.backblazeb2.com`) published no AAAA record, so an IPv6-only VM
cannot ingest, pull images or upload backups. Templates live in `deploy/host/` and
`deploy/systemd/`; personal values (hostnames, tailnet names, IPs, keys) never enter the
repository.

1. **The VM** (owner): Ubuntu 24.04, no paid add-ons (backups are ours, §7). Note the
   provider's web console (KVM): it is the way back in if SSH is ever closed by mistake, and
   the initial password keeps working there after the lock. Two ways to get the first login:
   - **SSH key at order time** (preferred when the order screen offers it): skip to step 2.
   - **Provider-generated password** (e.g. OVHcloud's default): from the PC, log in once
     interactively (`ssh ubuntu@<ip>`), change the password if asked (keep it in the password
     manager: it is the console fallback), `exit`, then install the admin key and prove it
     works without a password:
     ```powershell
     type $env:USERPROFILE\.ssh\signal_admin.pub | ssh ubuntu@<ip> "umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys"
     ssh -i $env:USERPROFILE\.ssh\signal_admin -o PasswordAuthentication=no ubuntu@<ip> true
     ```
   Only the IP and the user name leave the owner's hands; the password never goes into chat.
2. **Bootstrap, phase 1** (one command, idempotent; steps 2–4 of the old manual list). Password
   login and public port 22 **stay as the provider left them**, so a mistake here cannot lock
   anyone out:
   ```bash
   sudo git clone --depth 1 https://github.com/Guy-Navon/signal-sports.git /root/signal-src
   sudo bash /root/signal-src/deploy/host/bootstrap.sh --admin-user ubuntu --deploy-pubkey-file /tmp/signal_deploy.pub
   sudo bash /opt/signal/deploy/host/verify-host.sh --admin-user ubuntu --expect-firewall
   ```
   It installs Docker Engine + Compose from Docker's signed repo (key fingerprint checked),
   `age`, `python3`, `flock`, `fuser`, unattended security updates, the daemon and journald
   caps and a 1 GB swap file; copies `deploy/` to `/opt/signal/deploy` **root-owned** (the
   `deploy` identity may sudo `signal-deploy.sh` but can never edit it); seeds `/etc/signal/`
   (root 0700) with `prod.env` and `backup.env` from the templates **once** (never
   overwritten); creates `/srv/signal/prod/data` (10001:10001, 0700); gives the admin
   passwordless sudo and the `deploy` user a forced command only (not in `docker`); installs
   the backup units **without enabling them**; installs Tailscale; and enables ufw with nothing
   inbound except `tailscale0`, UDP 41641 (Tailscale direct) and SSH. It installs no secret,
   starts nothing and never runs `tailscale up`. Re-run it from the checkout, never from
   `/opt/signal/deploy` (refused). CI runs it twice on a fresh runner, then `verify-host.sh`,
   and checks that it leaves sshd alone and refuses `--lock-ssh` without Tailscale.
3. **Private access, then the lock** (owner approves one login link): `sudo tailscale up`
   prints a URL; the owner opens it, then in the admin console disables key expiry for the host
   (MagicDNS and HTTPS certificates on). Then **prove the way in before closing the old one**:
   from the PC open a **new** session over the tailnet,
   `ssh -o PasswordAuthentication=no ubuntu@<machine>` (MagicDNS name or 100.x address), and
   from inside it run phase 2:
   ```bash
   sudo bash /root/signal-src/deploy/host/bootstrap.sh --admin-user ubuntu --lock-ssh
   ```
   It refuses unless Tailscale is up **and** the sshd log shows an `Accepted publickey` for the
   admin from a Tailscale address (100.64.0.0/10 or fd7a:115c:a1e0::/48). It then writes
   `/etc/ssh/sshd_config.d/10-signal.conf` (no password, no keyboard-interactive, no root login;
   it wins over cloud-init's `50-` drop-in) and deletes the public `22/tcp` rule. Keep that
   session open, open **another** new one over the tailnet, and run
   `verify-host.sh --expect-firewall --expect-locked`; finally confirm from the PC that
   `ssh ubuntu@<public ip>` no longer answers. If anything fails, the provider console still
   logs in with the password. Later: `tailscale serve --bg 8080` (HTTPS → `127.0.0.1:8080`),
   **never Funnel**. `CSRF_ALLOWED_ORIGINS` = the exact `https://<machine>.<tailnet>.ts.net`
   origin.
4. **Settings and secrets** (owner, on the host only): one value at a time, typed hidden,
   never in chat, history or a process list:
   ```bash
   sudo bash /opt/signal/deploy/host/set-secret.sh prod.env AUTH_ADMIN_PASSWORD
   sudo bash /opt/signal/deploy/host/set-secret.sh prod.env CLASSIFICATION_API_KEY
   sudo bash /opt/signal/deploy/host/set-secret.sh backup.env B2_APPLICATION_KEY_ID
   sudo bash /opt/signal/deploy/host/set-secret.sh backup.env B2_APPLICATION_KEY
   ```
   (letters, digits and `. _ ~ + / = @ % ^ * , : ! ? -` only; the file stays root 0600).
   Non-secret values (the origin, the admin email, the LLM base URL and model, the bucket name)
   can be set the same way or with an editor. `/etc/signal/backup-recipients.txt` holds the
   **public** `age` recipient only.
5. **First deploy on an empty DB**: publish the images (§6), then
   `signal-deploy.sh validate <sha>` and `deploy <sha>`. `COMPOSE_PROFILES` empty and
   `SCHEDULER_ENABLED=false`: **no worker**.
6. **Checks before data arrives**: `/health` and the login page through Serve **from the phone
   with the PC off**; `scripts/source_probe.py` from the host (§9); the healthchecks checks
   (owner) with their URLs in `prod.env` / `backup.env`; `backup.sh --validate`; then enable
   `signal-backup.timer` (`signal-devsnap.timer` only if a codespace is used).
7. **Ingestion trial on the staging DB** (time-boxed, before the cutover): set
   `SCHEDULER_ENABLED=true`, the hosted LLM settings and `COMPOSE_PROFILES=worker`, deploy, and
   watch a few cycles: articles fetched and inserted, the LLM gate classifying
   (`GET /api/scheduler/health`, the worker log), results sync. Telegram stays off. The PC
   worker must be **stopped** meanwhile: both would share the LLM's free-tier limits. This DB
   is **throwaway**: the cutover's `restore.sh apply` moves it aside unread, and nothing from it
   is ever merged into the corpus. Then turn the worker off again (`COMPOSE_PROFILES=` and
   `SCHEDULER_ENABLED=false`, redeploy).
8. **Restore drill into a separate environment**: after the first nightly backup, download
   that object from B2 to the PC, decrypt it with the offline key (§7.4), run
   `restore.sh verify` on the result, and open it in an environment that is not prod: a local
   API on a copy (`DATABASE_URL=sqlite:///./data/restore_drill.db`) or
   `restore.sh rehearse` (second API on `127.0.0.1:18081`). Record the object name, the
   integrity result and the row counts on #266.

## 12. Cutover runbook (#269; owner-run)

**Done 2026-12-15 01:32–01:42Z** with the owner's approval: PC worker stopped between cycles and the
PC demo task disabled; `final_20261215T013242Z.db` taken `--expect-quiescent` (14,315 articles,
integrity and FKs ok); copied over Tailscale; `restore.sh verify` with the manifest on the host
(same sha256, same per-table counts); `restore.sh apply --confirm`; worker enabled and `resume`;
first host cycle succeeded. Telegram stayed off. Evidence: #269. Kept as the procedure for a
rollback or a move to another host.

**One corpus, one writer**: at no moment may the PC and the host both run a worker or accept
writes against their own copy.

1. **Freeze every local write on the PC.** `powershell -File scripts\worker.ps1 -Stop`; stop the
   local API (uvicorn) and Vite; run no `apply_*`, backfill or QA script that writes. Confirm
   nothing is left: `scripts\worker.ps1 -Status` says not running, and no process command line
   contains `app.worker` or `uvicorn`.
2. **Confirm the host's worker is disabled.** On the host, `COMPOSE_PROFILES` is empty,
   `SCHEDULER_ENABLED=false`, and `signal-deploy.sh status` shows no worker container.
3. **Final consistent backup on the PC**, with every writer stopped:
   `.venv\Scripts\python.exe scripts\backup_db.py data\cutover\final_<UTC>.db --expect-quiescent --manifest`.
   `--expect-quiescent` fails if anything still writes. Keep the PC's corpus and this file
   **read-only** as the archive; encrypt one copy to the backup key and upload it once as the
   pre-cutover archive (HOSTING_PLAN §12.2).
4. **Copy and verify.** Copy `final_<UTC>.db` and its `.manifest.json` to the host over the admin
   path (Tailscale). On the host: `deploy/restore.sh verify final_<UTC>.db final_<UTC>.db.manifest.json`
   must report integrity ok, no foreign-key violations, **the same sha256 and the same row
   count for every table**.
5. **Install and start in order**: `deploy/restore.sh apply final_<UTC>.db --confirm` moves the
   empty staging DB aside, installs the corpus, starts the **API and web first, with Telegram
   off**. Check `/health`, log in from the phone through Serve, open the feed and results.
6. **Start the worker last.** Set `SCHEDULER_ENABLED=true` in `prod.env` and
   `COMPOSE_PROFILES=worker` in `deploy/.env`, then `deploy/restore.sh resume`. The LLM provider
   must already be a hosted one or `disabled` (#262): the host cannot reach the PC's Ollama.
7. **Verify**: the first cycles complete (`signal-deploy.sh status`, `GET /api/scheduler/health`),
   new articles appear, results sync runs, the healthchecks `cycle`, `sources` and `fresh`
   checks go green, the phone reaches the feed. Telegram stays off until #251's preflight.
8. **The PC never runs a worker again.** Remove any local autostart.

**Rollback to the PC** (only if the host must be abandoned), preserving a single writer:

1. On the host: stop the worker **and** the API (`docker compose --profile worker stop worker api`),
   then set `COMPOSE_PROFILES=` and `SCHEDULER_ENABLED=false` so nothing restarts them.
2. Take the host's DB with `backup_db.py --expect-quiescent --manifest` (it is newer than the
   PC's frozen copy if any cycle ran on the host), copy it to the PC, verify it with
   `scripts\verify_db.py <file> --expect <manifest>`.
3. Move the PC's frozen corpus aside (never delete it), put the host's copy in its place.
4. Only then start the PC's API and worker. The host stays stopped.

## 13. Hard rules

1. One worker, one corpus. The PC never runs a worker after the cutover.
2. SQLite on a local filesystem only.
3. No secrets in images, git, issues, PRs or logs. The env file lives on the host only.
4. Only `web` is published, on loopback. No Funnel, no public port.
5. Images are built in CI, never on the host, and deployed by digest.
6. Dev environments hold no production credential (HOSTING_PLAN §9).

## 14. MVP: one reader on a phone (provider-agnostic)

**Path B is the live reality since 2026-12-15** (§18); path A below is history. The invited
reader is still to be set up (an account with `create_user.py` or the signup allowlist).

Goal: one invited reader (the owner's father) opens the feed on his phone every day. This is
the configuration and the order of steps for **either** path. Nothing here was run, bought
or changed. `[D]` marks a decision that belongs to the owner; `[O]` an owner-run action.

**Two paths, the same app.**

| | A. The owner's PC (interim) | B. A host (HOSTING_PLAN; provider not chosen) |
|---|---|---|
| Runs | uvicorn + Vite dev server + `python -m app.worker`, by hand | §1: Compose, `restart: unless-stopped`, Docker enabled at boot |
| After a reboot | **nothing restarts** (no autostart exists today) | Docker restarts api, web and worker |
| Phone access | Tailscale Serve → Vite `127.0.0.1:5173`. The PC must be on | Tailscale Serve → `127.0.0.1:8080` (§11 step 3) |
| Cost | none | the host `[D]` (HOSTING_PLAN §18) |

**Phone access, precisely.** Vite and uvicorn bind `127.0.0.1` on the PC, and nginx binds
`127.0.0.1:8080` on a host:
- `localhost` on the phone means the phone itself and never reaches either.
- The LAN cannot reach them either.
- The only supported path is Tailscale Serve (HTTPS `https://<machine>.<tailnet>.ts.net`), with the reader's phone in the tailnet. Never Funnel.

On the PC (2026-10-26) Tailscale is installed but logged out (`NoState`) and has no serve config.

**Configuration.** Start from `deploy/signal.env.example` (host) or `backend/.env` (PC) and set
exactly these:

| Key | MVP value | Why |
|---|---|---|
| `CSRF_ALLOWED_ORIGINS` | `https://<machine>.<tailnet>.ts.net` | the exact origin the phone uses |
| `APP_PUBLIC_URL` | the same origin | links in emails, if mail is ever enabled |
| `AUTH_SIGNUP_ENABLED` | `false` | accounts are created by the owner, see below. Opening it is safe only with `AUTH_SIGNUP_APPROVAL_REQUIRED=true` (hosted refuses otherwise): every new account then waits for the owner on the console screen `/signups` (#653); public access itself is #652 |
| `MAIL_BACKEND` | `smtp` with empty settings | no mailer until #333. Signup stays closed; password reset is unavailable, and the owner resets with `set_user_password.py` |
| `CLASSIFICATION_PROVIDER` … | the `openai_compat` block from the PC (comments in the template) | the approved interim LLM; the key is `[O]` |
| `RESULTS_SYNC_ENABLED` | `true` (worker only) | as on the PC; `RESULTS_RECENT_DAYS` stays unset/0 (#351) |
| `TELEGRAM_NOTIFICATIONS_ENABLED` | `false` | push to the reader is a separate decision (#251) `[D]` |
| `FEED_FRESHNESS_ENABLED` / `FEED_MAX_AGE_HOURS` | `true` / `36` | as on the PC |
| `RETENTION_CLEANUP_ENABLED` | `false` | it would delete rated rows (#255) |
| PC only: `__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS` | `<machine>.<tailnet>.ts.net` | Vite refuses an unknown Host header without it |

**The reader's account.** `backend/scripts/create_user.py` (#361) creates one regular,
**unverified** account with a generated password, printed once.
- `--confirm-email` is **typo protection, not verification**. The operator types the same
  address twice, and `--apply` refuses a mismatch with nothing written.
- It is evidence only that the operator meant this address. It is not evidence that the reader
  owns it. The account therefore stays unverified (`email_verified_at` empty), exactly as the
  script prints. It becomes verified only by a real proof: a password-reset link, or Google
  sign-in with `email_verified=true`.
- Who may run it: whoever holds a shell on the machine and its DB, which means the owner. It is
  not an API route, it needs no role, and nothing runs it automatically.
- Normal signup and login rules are unchanged:
  - password login never checked verification;
  - signup still requires an emailed proof;
  - Google auto-link still requires Google's `email_verified=true` (#332).

**Checklist (in order).**

1. `[D]` Path A or B, and for B the host (HOSTING_PLAN §18, #267).
2. `[O]` B only: create the host and run §11, then §12 (cutover; the PC stops writing for good).
   A only: nothing to install.
3. `[O]` Tailscale:
   - log the machine in (`tailscale up`);
   - `tailscale serve --bg 5173` (A) or `--bg 8080` (B);
   - write down the ts.net origin.
   `[D]` how the reader joins: invite him to the tailnet, or share only this machine.
4. `[O]` Set the configuration above. On A, restart the API and Vite with the env, and
   **keep the worker as it is unless you decide otherwise**.
5. `[O]` Create the account (dry run first):
   `create_user.py --email <addr> --name "<name>"`, then
   `--apply --confirm-email <addr>`. Hand the password over privately.
6. `[O]` The reader logs in on the phone, completes `/welcome` → `/interests` → `/calibration`,
   and adds the site to the home screen (#354 adds the manifest).
7. Check from the phone:
   - login;
   - the feed shows the freshness line;
   - a source link opens;
   - 👎 saves.
   On A: reboot the PC once and confirm what has to be restarted by hand.
8. `[D]` Push notifications for the reader (#251), and SMTP for password reset (#333).

## 15. Postgres groundwork (not used)

**The app runs on SQLite only and cannot run on Postgres.** This section describes an unused
`db` service and a CI check, added 2026-10 as groundwork for a possible later split into
web / api / worker / db services. Nothing switched over, no driver was added, and nothing on the
PC or a host runs it.

**What exists.**
- `db` in `deploy/compose.yaml`: `postgres:18-alpine` pinned by digest, behind the **`postgres`
  profile**, so the default start (`up -d --wait api web`, and `COMPOSE_PROFILES=worker`) never
  creates it. **Hard rule: nothing connects to it.** No service depends on it, it publishes no
  port, and `x-backend` still forces `DATABASE_URL=sqlite:////app/data/signal_sports.db`. It has
  **no network** (`network_mode: none`, loopback only), so no container can reach it either;
  admin access is `docker compose exec`. A real switch would replace that with a dedicated
  internal network.
  Hardening as for the other services: uid `70:70` (the image's `postgres` user), read-only
  root with tmpfs for `/var/run/postgresql` and `/tmp`, `cap_drop: ALL`, `no-new-privileges`,
  `mem_limit: 256m`, rotated logs, `restart: unless-stopped`, 60 s stop grace. The healthcheck
  is `pg_isready` over loopback TCP, which the image's init-time (socket-only) server does
  not answer. `initdb` runs with `--encoding=UTF8 --locale=C`, because the app compares ISO
  timestamp strings as text.
- **Start it only with `--profile postgres` on the command line. Never add `postgres` to
  `COMPOSE_PROFILES`** (in `deploy/.env` or the environment): `restore.sh` would then start it
  too, because it resumes the stack with a bare `compose up -d --wait`
  (`deploy/restore.sh:194`), in the middle of a restore.
- `deploy/postgres.env.example`: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` (secret,
  empty). The env file is optional (`required: false`); without a password the image refuses
  to initialize, so a missing file fails safe. Variables: `SIGNAL_POSTGRES_IMAGE`,
  `SIGNAL_POSTGRES_ENV_FILE` (default `./postgres.env`), `SIGNAL_POSTGRES_DATA_DIR` (default
  `./pgdata`). Both defaults are git-ignored.
- `backend/scripts/postgres_schema_ddl.py`: prints the ORM's `CREATE TABLE` / `CREATE INDEX`
  statements compiled for PostgreSQL. It needs no driver and opens no database.

**Starting it by hand** (only to look at it; nothing uses it). Compose interpolates the whole
file, so the backend and web image variables must be set (`deploy/.env`, §3) even though only
db starts, and the app env file (`SIGNAL_ENV_FILE`, required by `x-backend`) must exist.
Without it `up … db` alone would still start db, but `config`, `ps` and `logs` were seen
refusing to run in CI; assume `exec`, `stop` and `down` need it too:

```bash
cd deploy
mkdir -p pgdata                 # a LOCAL filesystem, as for SQLite; never NFS/SMB
sudo chown 70:70 pgdata         # the image's postgres uid/gid
sudo chmod 0700 pgdata
install -m 0600 postgres.env.example postgres.env   # then set POSTGRES_PASSWORD (openssl rand -hex 24)
docker compose --profile postgres up -d --wait db
docker compose --profile postgres ps db                       # healthy
docker compose --profile postgres exec db psql -U signal -d signal -c 'SELECT version()'
docker compose --profile postgres stop db                     # stop; the data stays in pgdata/
```

The data dir is mounted at `/var/lib/postgresql`. Postgres 18+ images keep `PGDATA` one level
down, in `18/docker/`, which is why the mount is the parent. To throw it away: stop the
service, `docker compose --profile postgres rm -f db`, then `sudo rm -rf pgdata`. There is no
backup tooling for it (below).

**What CI proves, and what it doesn't.** `deploy/rehearse-postgres.sh` in `images.yml` runs two
separate throwaway Compose projects:
- `signal-pgrh-default`, the normal start path: `compose config` passes with no `postgres.env`;
  `up -d --wait api web` with no profile creates only api and web, and no db container exists
  for the project; `x-backend` still forces the SQLite `DATABASE_URL`; db declares no port and
  `network_mode: none`, and no service depends on it.
- `signal-pgrh-pg`, db alone: an empty data dir prepared as above and a random password. The
  service initializes **from scratch** under uid 70 with a read-only root, and the database is
  UTF8 with C collation. Postgres accepts the ORM's DDL (`postgres_schema_ddl.py` from the
  backend image, in one transaction) and then holds exactly the ORM's tables. After
  `down`/`up` on the same dir it skips initialization and keeps them. db is the project's only
  container, publishes no port and is attached to no network.

So CI proves that **the service comes up hardened from scratch and that the models' DDL is
accepted by Postgres**. It does **not** prove that the app, its queries or its data are
compatible with Postgres: no app process ever connects to it, no query runs against it, and no
data is copied.

**Blockers before any real switch** (checked against the code on 2026-10-29; none is
addressed here):
- **Engine setup is SQLite-only.** `app/db/database.py:16-42`: `connect_args`
  (`check_same_thread`, `timeout`) are sqlite3 arguments, and the connect listener sets SQLite
  PRAGMAs (foreign keys, WAL, busy timeout). There is no Postgres driver in
  `requirements.lock`.
- **SQLite-only SQL.** The lease uses `INSERT OR IGNORE` (`app/ingestion/orchestration.py:110`);
  usage counting uses `sqlalchemy.dialects.sqlite.insert` (`app/repositories/usage_repository.py:8`).
- **Health probe.** `app/healthcheck.py` opens the DB with stdlib `sqlite3` and reports the
  worker unhealthy for any non-SQLite `DATABASE_URL`.
- **Safety guards can't see Postgres.** `app/db/corpus_protection.py` and
  `app/core/deploy_mode.py` recognise only SQLite paths, so with a Postgres URL the corpus
  guard on the destructive dev routes and the `DEPLOY_ENV=dev` production-database refusal are
  both blind. Their messages also print the URL in full
  (`active_database_url()` renders it with `hide_password=False`, and `routes_dev.py` puts it
  into a 409 detail and a log line). That is harmless for a SQLite path, but would leak a
  Postgres password once the guard recognises Postgres.
- **Backups, restore and verification are SQLite-only**: `app/ops/sqlite_tools.py`,
  `scripts/backup_db.py`, `scripts/verify_db.py` and the `deploy/*.sh` backup, restore, deploy
  and rehearsal scripts.
- **NULL ordering.** SQLite sorts NULL first ascending and last descending; Postgres the
  opposite. `ORDER BY finished_at DESC LIMIT 1` (`app/ingestion/orchestration.py:175`,
  `app/worker.py:123`) would return a NULL `finished_at` first.
- **Timestamps are ISO strings compared as text.** Correct only under a byte-wise collation
  (hence C); any other collation, or a mix of offsets and formats, changes comparisons.
- **Foreign keys.** SQLite enforces them only per connection (the PRAGMA); a copied corpus
  would need a clean `PRAGMA foreign_key_check` and a table order that Postgres accepts.
- **Soft migrations, no Alembic.** `_apply_migrations` adds columns with SQLite type names:
  `classification_confidence REAL` is single precision on Postgres, while the ORM's `Float`
  (and so a fresh `create_all`) is double precision. A switch needs real migrations (#198's
  migrations half).

## 16. Not done yet

As of 2026-12-15: the nightly off-host backup and a restore drill from B2 (§7; #639 → #266);
alerting (§8; #634); the 48-hour no-gap acceptance of the cutover (#269); SMTP for password reset
and verification mail (#333); the hosted-model evaluation (#262); dev snapshots (#270). The
Google OAuth redirect URI for the tailnet origin is registered (owner, 2026-12-15).

## 17. Public read-only demo (#458)

**Role (owner decision, 2026-12-15): the demo is the staging view, GET-only.** It shows guy's
feed and results from the live data for anything that reads. It never sends a POST and has no
write path (the bundle guard enforces it). A new release reaches it first (`stage <sha>`, §10)
and production only after the owner has looked; otherwise it shows the production release. For
fresh data on request, publish now on the host: `sudo systemctl start signal-demo.service`
(prod ingests every 5 minutes, so no extra cycle is needed). Testing writes will need either an extension of the demo or a separate environment,
decided when that need comes. There is no separate staging host.

A static copy of the live feed of profile `guy` on Firebase Hosting (project
`signal-sports-demo`, `https://signal-sports-demo.web.app`). It is separate from the hosted stack
above: nothing on the PC is exposed, there is no API, signup or login, and the private beta (#200)
is unaffected. **Status: live. Public statistics, static box scores and upcoming games were
deployed and verified on desktop and mobile on 2026-11-16 at the owner's request.
Since the cutover (#269, 2026-12-15) the corpus lives on the host, so the demo is published from
the host (#636, `signal-demo.timer`, hourly). The PC task `SignalSportsDemoPublish` is disabled and
must stay so: the PC's frozen copy would publish an old feed.**

The general results stream is limited to the last 72 hours, matching the product.
The separate `team_games` cards show up to four latest finals per followed team,
eight total, regardless of age; their available box scores are also exported.
Upcoming games retain their separate future window.

**What it shows.** The Signal feed and its reader explanations (`reason_he`), with clusters and
links to the original articles, plus a results strip and a **read-only results page** (`#results`, a second header tab next to the feed) from `results.json`. At the owner's request (2026-11-16), the page shares the product's `ResultsBoard`: summary, followed/chosen-player tiles, date bar, stream rows, leaders, ranks, upcoming games and available box scores. The snapshot's `details` map supplies the popup locally; no API is called. Public game/player/stat fields are explicitly allowlisted; account data and raw provider payloads are excluded. Account/preferences links and empty player boxes are hidden. Nothing else: no preferences, interests, calibration,
onboarding, feedback, account or ops screens, and no engine trace. The bundle has no router,
`AuthProvider`, `AppProvider` or API client, so it cannot write account/profile data or call server mutations.
Its header dark/light button saves only the device's visual preference in `localStorage`
(`signal.ground`), restores it on first render and applies it to both tabs and box scores.
White is the default; switching still works for the current visit if storage is blocked.
CI locks
this: the frontend job runs `npm run build:demo` and then `npm run check:demo-bundle`
(`frontend/scripts/check-demo-bundle.mjs`), which fails when `dist-demo` contains the API client's
`/api/` paths, react-router, the route table, the auth or app provider, or a string unique to the
preferences, calibration, login or ops pages. Results components are explicitly allowed. Each forbidden marker is also confirmed present in the
main bundle, so a renamed string fails the check instead of silently weakening it.

| Piece | What it does |
|---|---|
| `backend/scripts/export_demo_snapshot.py` (feed logic in `app/ops/demo_snapshot.py`) | Loads `backend/.env` like the API (`override=False`), opens SQLite read-only (`mode=ro`, `query_only`, consistent read transactions), builds guy's feed and personalized final/scheduled games plus available details through the same product handlers, without recording usage or calling providers. Keeps explicit public-field allowlists and stages all three files before replacement, meta last. Exit 0 written; 1 failed; 3 empty feed (previous snapshot retained) |
| `frontend/demo.html`, `frontend/src/demo/`, `frontend/vite.demo.config.js` | The demo entry. `npm run build:demo` → `frontend/dist-demo/`; `npm run preview:demo` serves it on 127.0.0.1:4174 (open `/demo.html`) |
| `firebase.json`, `.firebaserc` | Hosting from `frontend/dist-demo`, every path rewritten to `/demo.html`, `no-cache` on `demo-data/**`, HTML, `/` and every extensionless path (they are served the rewritten page), immutable `assets/**`, a CSP limited to the site's own origin |
| `frontend/Dockerfile` | The web image also runs `npm run build:demo` and `npm run check:demo-bundle` and ships `dist-demo` at `/usr/share/signal-demo`, **outside nginx's root** (the app never serves it). `deploy/smoke-test.sh` checks both. So the published page always matches the deployed release |
| `deploy/demo-publish.sh` (`--validate` uploads nothing) | Root on the host, hourly via `deploy/systemd/signal-demo.{service,timer}` (installed by `bootstrap.sh`, not enabled). 1) export in a one-off backend container of the pinned release into `$SIGNAL_DATA_DIR/demo-export`; exit 3 (empty feed) and any failure skip the upload; 2) copy the bundle out of the pinned web image; 3) upload. Skips quietly (exit 0) while another ops script holds the ops lock. Logs to the journal (`journalctl -u signal-demo`) |
| `deploy/firebase_publish.py` | The upload: Firebase Hosting REST API (v1beta1), the steps `firebase deploy --only hosting` takes: a version whose headers/rewrites are translated from `firebase.json` (anything it cannot translate is refused, not dropped), `populateFiles` by the sha256 of each gzipped file, upload of only the missing hashes, finalize, then release. A failure abandons the version; the site keeps its previous release. Standard library + `openssl` for the service-account JWT; the key (`/etc/signal/firebase-demo.json`, root 0600) never enters a container |
| `scripts/demo-publish.ps1` | **Retired on the PC (rollback only).** From the primary checkout: build when `dist-demo` is missing or `-Build` is given, export into `dist-demo/demo-data/`, then `firebase deploy --only hosting --project signal-sports-demo --non-interactive`. It uses the files and existing build in that checkout; it does not fetch, merge or automatically switch to main. An export failure or an empty feed skips the deploy. Logs to `backend/data/demo-publish.log`. `-NoDeploy` and `-Db <path>` exist for checks |
| `scripts/demo-schedule.ps1` | Registers (or `-Unregister`, `-Status`) the hourly task `SignalSportsDemoPublish` for the current user: hidden window, runs only while that user is logged on, no stored password, no overlapping runs |

**Owner steps on the host (#636).** Once, in the Google Cloud console of the `signal-sports-demo`
project: IAM & Admin → Service Accounts → create `demo-publisher`, grant **Firebase Hosting
Admin** only, then Keys → Add key → JSON. Copy the file to the host over the admin path and
delete the local copy:

```bash
scp -i ~/.ssh/signal_admin signal-sports-demo-*.json ubuntu@<tailscale name>:/tmp/firebase-demo.json
# on the host
sudo install -m 0600 -o root -g root /tmp/firebase-demo.json /etc/signal/firebase-demo.json && rm /tmp/firebase-demo.json
sudo bash /root/signal-src/deploy/host/bootstrap.sh --admin-user ubuntu   # after git pull: installs the script, units, firebase.json
sudo /opt/signal/deploy/demo-publish.sh --validate                         # export + checks, uploads nothing
sudo systemctl start signal-demo.service && journalctl -u signal-demo -n 20  # first real publish
sudo systemctl enable --now signal-demo.timer
```

The web image must be a release built after #636 (`/usr/share/signal-demo`); an older one fails
step 2 with that message. To stop publishing: `sudo systemctl disable --now signal-demo.timer`;
the site keeps its last snapshot.

**PC (retired).** `scripts/demo-publish.ps1` and `scripts/demo-schedule.ps1` stay for a rollback
to the PC (§12) only. They used the PC's Firebase CLI login (`npm install -g firebase-tools`,
`firebase login`).

**Freshness.** The banner shows when the pipeline last completed a cycle
(`last_successful_cycle_at`, else the export time) and turns into a warning after 3 hours. The demo
is only as fresh as the worker: when the worker stops, the 36h window empties guy's feed, the
export exits 3, and the site keeps the last real snapshot with a stale banner.

**Release retention.** Each hourly deploy creates a Hosting release (about 8,700 a year). Consider
setting a release-retention limit in the Firebase console (Hosting, release storage settings) so
old releases are pruned.

**Headers.** Firebase's local hosting emulator does not apply the `firebase.json` headers, so
check the CSP and cache headers on the deployed site (`curl -sD - -o NUL <url>`) after the first
deploy.

### 17.1 Public status file

The status snapshot (README "Public status API", `app/ops/public_status.py`) is public
the same way: a static file on a **separate** Firebase Hosting site, `signal-sports-status`, in the
same project. It is separate because the demo site serves the staged release, and a status upload
every 5 minutes must not re-release it. The host stays private: `deploy/status-publish.sh` (root,
`signal-status.{service,timer}`, every 5 minutes, installed by `bootstrap.sh` and **not enabled**)
reads production's own `GET /api/status` over loopback (`127.0.0.1:${SIGNAL_WEB_PORT}`). It checks
the body with `deploy/status_snapshot.py` (schema version, exact key set) and uploads `status.json`
with `deploy/firebase-status.json` (CORS `*`, `max-age=60`). If the API does not answer, it
publishes an explicit `down` document instead. It skips quietly while a deploy, backup or restore
holds the ops lock, so a restart is not reported as an outage. A dead host publishes nothing; readers
treat a `generatedAt` older than 20 minutes as down. The same key file is used
(`/etc/signal/firebase-demo.json`, Firebase Hosting Admin on the project).

**Owner steps (once).** Firebase console → Hosting → *Add another site* → `signal-sports-status`
(if the id is taken, pick another and set `FIREBASE_STATUS_SITE` in the service's environment).
Then on the host, after `git pull` and `bootstrap.sh`:

```bash
sudo /opt/signal/deploy/status-publish.sh --validate                          # fetch + checks, uploads nothing
sudo systemctl start signal-status.service && journalctl -u signal-status -n 5
curl -s https://signal-sports-status.web.app/status.json                     # check the file
sudo systemctl enable --now signal-status.timer
```

About 288 releases a day: set the site's release-retention limit (Hosting → the site → release
storage) to a small number. To stop: `sudo systemctl disable --now signal-status.timer`.
To update `quality`, edit `backend/app/ops/quality_snapshot.json` after a census gate run, in a PR.

## 18. The live host (cut over 2026-12-15)

Since #269 the product runs only here. The PC keeps a frozen copy of the corpus as the rollback
point and must never run its worker again. Names below are placeholders: no IP, host or tailnet
name belongs in git.

```
 Phone / PC (Tailscale client, owner's account)
        │  HTTPS, tailnet only (Tailscale Serve; never Funnel)
        ▼
┌──────────────── OVHcloud VPS-1, Ubuntu 24.04, 2 vCPU / 4 GB / 40 GB ───────────────────┐
│ ufw: inbound only on tailscale0 (+ 41641/udp); no public 22/80/443                     │
│ sshd: keys only, no root, reached over Tailscale (admin user; deploy user = forced cmd)│
│                                                                                        │
│ tailscale serve :443 ──► 127.0.0.1:8080                                                │
│   Docker Compose project "signal" (/opt/signal/deploy/compose.yaml, images by digest)  │
│   ┌ web ─────────┐   ┌ api ──────────────┐   ┌ worker ─────────────────────┐            │
│   │ nginx, uid101│──►│ uvicorn :8000     │   │ scheduler, every 300 s      │            │
│   │ SPA + /api   │   │ no scheduler      │   │ lease, LLM gate, clustering,│            │
│   │ proxy, gzip  │   │ 1.5 GB, uid 10001 │   │ results sync; 1 GB, uid10001│            │
│   │ 128 MB       │   └────────┬──────────┘   └──────────┬──────────────────┘            │
│   │ demo bundle at /usr/share/signal-demo (not served)  │                               │
│   └──────────────┘            └──── SQLite (WAL) ───────┘                               │
│                         /srv/signal/prod/data/signal_sports.db (bind mount, 10001, 0700)│
│                                                                                        │
│ systemd timers: signal-demo (hourly, ENABLED) · signal-backup (nightly, disabled until  │
│   #639) · signal-devsnap (weekly, disabled)                                            │
│ /etc/signal (root 0600): prod.env, backup.env, firebase-demo.json                      │
└────────────────────────────────────────────────────────────────────────────────────────┘
        │ outbound only
        ├─► news sources (Walla, Israel Hayom, Ynet, ONE API, Sport5)  ├─► Groq LLM
        ├─► results providers (ESPN via site.web.api #635, EuroLeague, Winner, Bamboo, TheSportsDB)
        ├─► Firebase Hosting (public demo, hourly)   ├─► GHCR (images)   └─► B2 (pending #639)
```

| What | Where / how |
|---|---|
| Containers ("pods") | 3, one Compose project: `web`, `api`, `worker` (`db` = Postgres groundwork, never started). All read-only root FS, `no-new-privileges`, all capabilities dropped, non-root, `restart: unless-stopped` |
| Release | Demo first: `ssh deploy@<host> stage <sha>` → the owner checks the demo → `deploy <sha>` (refused unless staged); also `validate`, `unstage`, `rollback`, `status` (§10). The staged release is pinned in `/opt/signal/deploy/staging.env` (absent = the demo follows production); digests pinned in `/opt/signal/deploy/.env`; history in `deploy/releases.log`; each deploy takes a verified local DB copy to `data/backups/` first |
| Host scripts | `/opt/signal/deploy` = the repo's `deploy/` + `firebase.json`, refreshed by re-running `bootstrap.sh` from `/root/signal-src` after `git pull` (a locked host stays locked) |
| Settings | `/etc/signal/prod.env` (app; secrets set on the host only), `backup.env`, `firebase-demo.json` |
| Data | `/srv/signal/prod/data`: the corpus, `backups/` (pre-deploy copies), `demo-export/`, `pre-restore-*` (the empty staging DB moved aside at cutover) |
| Logs | `docker compose logs <service>` (json-file, rotated 5 × 10 MB); `journalctl -u signal-demo` |
| Off-host backups | **Not yet** (#639 → #266). Until then the PC's cutover snapshot is the only copy outside the host |
| Email | `MAIL_BACKEND=smtp` with no SMTP server: nothing is sent (#333) |
| Sign-in | Password; Google configured for the tailnet origin (redirect URI registered in the Google console, 2026-12-15). Signup open with owner approval since 2026-12-15 (#653; approve in the app's "הצטרפות" screen) |
| Public name | Off until §19 is turned on (#652): then caddy serves the reader app on a public name and the ops API stays tailnet-only |

## 19. The public name (#652)

Readers reach the app with a plain link, no Tailscale. Only the web app is public; SSH, deploys,
backups and the ops screens stay on the tailnet. New accounts can do nothing until the owner
approves them (#653, `AUTH_SIGNUP_APPROVAL_REQUIRED=true`, enforced by `deploy_mode` in hosted mode).

```
 any browser ── HTTPS ──► caddy :80/:443 (profile "public", Let's Encrypt, uid 10002)
                              │  network "edge" (caddy + web only)
                              ▼
 tailnet ── Tailscale Serve ──► web (nginx :8080) ──► api :8000   (network "default")
```

| Piece | What it does |
|---|---|
| `deploy/caddy/Caddyfile` | TLS for `SIGNAL_PUBLIC_DOMAIN`; `X-Robots-Tag: noindex` + `robots.txt` (the name is discoverable through certificate transparency); **404 for every `/api` route the reader app does not call** (ops, dev, debug, ingest, scheduler, notifications, classify, translations, results sync, `/docs`, `/openapi.json`). Matching is case-insensitive and on the decoded path. `backend/tests/test_public_proxy_policy.py` compares it with every route the app serves, so a new route stays hidden until someone opens it on purpose |
| nginx (`frontend/nginx/default.conf`) | Resolves the real client from `X-Forwarded-For` (trusted only from private ranges; Caddy replaces any client-sent value) and forwards it as ONE value; `limit_req` 20/min, burst 20, per client on `/api/auth/*` except the session probe |
| api | `uvicorn --proxy-headers`: `request.client.host` is the real client, so the app's per-client limiters (login, Google start, `/api/status`) see clients, not nginx |
| Google sign-in | `GOOGLE_OAUTH_REDIRECT_URI` lists one URI per origin (comma-separated); the request's Host picks one, so sign-in works on both names. Each URI must be registered in the Google console |
| Firewall | `bootstrap.sh --public-web` opens 80/443 in ufw. Docker-published ports bypass ufw anyway: **the real switch is `COMPOSE_PROFILES`** (`public` on = reachable) |

**Turning it on (owner + host, once):**

1. DNS: an `A` record for the public name → the host's public IPv4 (no `AAAA`).
2. Google console: add `https://<public name>/api/auth/google/callback` to the OAuth client.
3. `/etc/signal/prod.env`: `CSRF_ALLOWED_ORIGINS=<tailnet origin>,https://<public name>` and
   `GOOGLE_OAUTH_REDIRECT_URI=<tailnet callback>,https://<public name>/api/auth/google/callback`.
4. `/opt/signal/deploy/.env`: `SIGNAL_PUBLIC_DOMAIN=<public name>`,
   `SIGNAL_PUBLIC_BIND=<host public IPv4>` (never `0.0.0.0`: Tailscale Serve already listens on
   `:443` of the tailnet address and the wildcard bind fails), `SIGNAL_CADDY_DATA_DIR=/srv/signal/caddy`,
   `COMPOSE_PROFILES=worker,public`.
5. After `git pull` in `/root/signal-src`: `sudo bash deploy/host/bootstrap.sh --admin-user ubuntu --public-web`
   (creates `/srv/signal/caddy`, opens 80/443 in ufw).
6. Release as usual (`stage <sha>` → owner checks → `deploy <sha>`); the deploy starts caddy,
   which fetches the certificate on first start.

**Turning it off:** remove `public` from `COMPOSE_PROFILES`, `docker compose ... stop caddy`, re-run
`bootstrap.sh` without `--public-web`. The tailnet name keeps working throughout.
