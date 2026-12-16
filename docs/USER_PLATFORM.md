# User Platform — Architecture Contract

**Status: MILESTONE COMPLETE (2026-07-10).** All seven PRs are merged to main:
Auth Core (#49, PR #56), the session-derived `/api/me/*` consumer surface
(#50, PR #71), the frontend auth shell (#51, PR #72), fail-closed admin
gating with the AppContext consumer/QA split and ops view-as (#53, PR #73),
the onboarding flow (#52, PR #74 — Product Review approved), enforcement
verification with fresh per-test explicit identities and the route-derived
authorization inventory (#54, PR #75 — two independent-review rounds'
findings corrected in full), and account lifecycle + hardening (#55, PR #76).
The milestone acceptance journey (signup → session → onboarding → calibration
→ personalized feed → feedback → logout → login → identical persisted state,
plus password change, account deletion, admin view-as, and horizontal-
isolation denials) is verified end-to-end. Recorded follow-up: the owner's
physical phone/Tailscale pass (checklist in `docs/MOBILE_REMOTE_ACCESS.md`).

**Execution home:**
[GitHub Milestone 2 "User Platform"](https://github.com/Guy-Navon/signal-sports/milestone/2)
· Epic [#48](https://github.com/Guy-Navon/signal-sports/issues/48) · issues #49–#55.

## What this milestone did

Before milestone 2, Signal Sports had two seeded demo profiles (`guy`, `casual_deni_fan`)
addressed by a free-string `user_id` in URL paths and request bodies, with no authentication.
The milestone turned it into a real multi-user product:
identity, accounts, sessions, first-run onboarding, and strict user-data isolation.

The auth layer **wraps around** the intelligence stack. Nothing in
FACTS → VISIBILITY → PREFERENCE → LEARNING changes:

- articles, ArticleFacts, classification, and taxonomy stay **global article truth**, never
  user-owned;
- ProfileV2 stays the personalization state;
- explicit > learned > calibration precedence is unchanged;
- learning stays derived from feedback events, never silently mutating explicit preferences;
- push discipline (explicit `always_push` overrides only) is unchanged;
- LLM optionality is unchanged;
- the JS relevance engine stays frozen (local demo only);
- the real article corpus remains a protected QA asset.

The per-user vs global boundary was already drawn in the data model
(`profiles.profile_v2`, `feedback_events`, `calibration_responses` are `user_id`-keyed;
everything upstream of the persisted article is global). The milestone added **identity**
(who is this `user_id`), **account lifecycle** and **enforcement**, so a caller can no longer
read another user's data by editing a path parameter.

## Executive decisions

- **Identity model**: a new `users` table **separate from `profiles`**, with `users.id` an
  opaque string (`usr_<ulid>`) that **equals `profiles.user_id`** (1 account = 1 profile).
  Demo profiles get credential-less `users` rows with their existing ids (`guy`,
  `casual_deni_fan`, `role='demo'`) — zero data migration; all existing feedback,
  calibration, and profile rows stay valid as-is.
- **Auth**: **application-owned email + password** (argon2id via `argon2-cffi`),
  **server-side opaque session tokens** (SHA-256-hashed at rest in a new `auth_sessions`
  table), delivered as an **HttpOnly SameSite=Lax cookie**. No JWT, no OAuth, no magic links
  (rejections below).
- **Authorization**: a `get_current_user` FastAPI dependency; new **`/api/me/*` consumer
  routes** derive identity from the session; existing `{user_id}` routes become the
  **permanent admin/QA surface** (`role='admin'`); ops routes (`/api/ingest`, `/classify`,
  `/translations`, `/dev`) become admin-gated. Enforcement is **fail-closed by default**;
  the only escape hatch is the explicitly dangerous **`ALLOW_INSECURE_AUTH_BYPASS`** flag
  (default false, legacy/ops surface only, refused at startup in deployed configurations).
- **Onboarding**: signup → welcome → **existing Calibration V2** (skippable, resumable via
  existing `calibration_responses`) → personalized feed. Profile row (empty-but-valid
  ProfileV2) created at signup. Onboarding state = one nullable timestamp + derivation.
  **Explicit product decision**: skipping calibration yields an intentionally empty feed
  with a strong persistent calibrate CTA — no generic fallback feed.
  > **SUPERSEDED (2026-07-11, Explicit Interests & Onboarding v2, Milestone 4,
  > issue #82):** onboarding now begins with **explicit interest selection**
  > (signup → welcome → `/interests` → interest-aware calibration → feed), and
  > **explicit follows alone produce a real feed** — the intentionally-empty
  > feed now shows only when the user has neither follows NOR calibration
  > answers. A new `users.interests_completed_at` timestamp tracks the interest
  > stage separately from `onboarding_completed_at` (legacy users read as
  > complete and are never re-funneled). See `docs/INTERESTS.md`.
- **Frontend**: new `AuthContext` bootstrapped from `GET /api/auth/session`; login/signup/
  onboarding as product-side routes outside AppShell; the ProfileSwitcher leaves the
  consumer Masthead and becomes an admin "QA view-as" picker in the ops console;
  `VITE_DATA_MODE=local` stays fully authless.

## Constraints that shaped the design

- **SQLite + soft migrations only** (`_apply_migrations()` = idempotent
  `ALTER TABLE ADD COLUMN`; no Alembic). SQLite cannot ALTER-add FKs/UNIQUE to existing
  tables → new tables get real constraints via `create_all`; ownership on existing tables
  stays app-enforced. This milestone needs **zero soft-migration entries** — only new
  tables.
- **Same-origin everywhere**: Vite proxies `/api` → uvicorn in dev AND via Tailscale Serve
  for phone access → cookie auth works with no CORS-credentials work. Consequence:
  cross-origin `VITE_API_BASE_URL` mode becomes unsupported once auth is enforced
  (accepted; the relative-`/api` contract is the product contract).
- **The Secure cookie flag cannot be auto-detected** (Tailscale Serve terminates HTTPS
  before Vite/uvicorn; the scheme at FastAPI is always `http`) → explicit
  `AUTH_COOKIE_SECURE` env.
- **The real corpus DB is sacred**; every startup step in this milestone is
  create-only/idempotent.

## Identity and account model

A **User** is an account identity: stable opaque id, credentials, role, lifecycle
timestamps. A **Profile** remains pure personalization state (ProfileV2 + legacy topics).
They are separate tables; identity concerns never enter `profiles`.

- **1 account : 1 profile**, joined by id-equality (`profiles.user_id == users.id`).
  Accepted constraint: a future multi-profile account would need a real `profile_id`
  separation (table rebuild) — deliberately out of scope.
- **Account identity data**: email, password hash, role, created_at,
  onboarding_completed_at, last_login_at. **Personalization data**: everything already in
  `profiles` / `feedback_events` / `calibration_responses`.
- **Demo profiles remain normal database rows**, now with matching `users` rows:
  `role='demo'`, `email=NULL`, `password_hash=NULL` ⇒ can never log in, can never be
  deleted. They stay the permanent QA fixtures; the seed + drift guards
  (`seed_profiles.py`, `userProfiles.js`, `docs/fixtures/profile_parity.json`) are
  untouched.
- Lifecycle: a password signup first creates only a **pending registration** (see
  [Email verification](#email-verification-password-signups)); confirming the emailed
  link with the password creates `users` + `profiles` rows in one transaction (profile gets
  `topics=[]`, empty mute lists, `profile_type="self_serve"`, and an **empty-but-valid
  ProfileV2 payload constructed through the pydantic model** — same discipline as the seed
  backfill). Deletion is a hard delete (below).

## Auth and session model

- **Email + password**: argon2id (library defaults), emails normalized (lowercase/trim),
  uniqueness enforced by a real UNIQUE constraint (new table, so real constraints are
  available).
- **Sessions**: `secrets.token_urlsafe(32)` opaque token; only its SHA-256 is stored
  (`auth_sessions.token_hash` PK). Cookie: HttpOnly, SameSite=Lax, Path=/, `Secure` per
  `AUTH_COOKIE_SECURE`.
- **Expiry contract (single, precise): fixed 30-day absolute expiry — activity never
  extends `expires_at`.** `last_seen_at` is updated for observability only (throttled to at
  most ~once/hour). Expired session ⇒ 401 ⇒ re-login. Logout deletes the session row (true
  server-side revocation). A fresh token is minted on every login.
- **Admin bootstrap**: a startup ensure-step reads `AUTH_ADMIN_EMAIL` /
  `AUTH_ADMIN_PASSWORD` from `.env`; creates the admin (plus an empty profile row, stamped
  onboarded) only if no admin exists; never resets an existing password. Idempotent,
  corpus-safe.

**Rejected alternatives**:

- *External IdP (Auth0/Clerk/etc.)* — external dependency + cost for a solo, cost-sensitive
  project; awkward on a private tailnet; overkill for the threat model.
- *OAuth/social login* — requires registered public redirect URIs, hostile to
  localhost/tailnet deployment; adds provider coupling before there are users.
- *Passwordless email-link* — no email-sending infrastructure exists; email delivery would
  become the hardest and most expensive part of the milestone.
- *JWT / token-in-JS* — same-origin cookies are strictly simpler and safer here: no
  XSS-readable storage, trivial revocation via row delete, and **zero signing secrets** in
  the architecture.

## Authorization boundary

`app/core/security_deps.py`: `get_current_user` (cookie → session row → user),
`require_user`, `require_admin`. **Enforcement is the default and fails closed**:

- `/api/auth/*` and `/api/me/*`: **always** enforce real sessions, in every configuration,
  from day one. No flag ever opens them.
- Legacy `{user_id}` + ops routes: `require_admin` by default from the moment gating
  exists. The only escape hatch is **`ALLOW_INSECURE_AUTH_BYPASS=true`** (deliberately
  alarming name, same convention as `ALLOW_DEV_RESET`; default false; read at request time
  for testability; affects only the legacy/ops surface).
- **Startup guard**: the app **refuses to start** when `ALLOW_INSECURE_AUTH_BYPASS=true`
  and `AUTH_COOKIE_SECURE=true` (Secure cookies are the "deployed behind HTTPS" signal —
  the bypass is a localhost/tailnet-dev affordance only). When the bypass is active on
  plain HTTP, a loud warning banner is logged at startup. An ordinary config mistake (unset
  flag) therefore yields *more* security, never less.
- **Signup switch (#265)**: `AUTH_SIGNUP_ENABLED` (default `true`). When `false`,
  `POST /api/auth/signup` returns 403 `"Signup is closed"` before anything is created (no
  pending row, user, profile or session); login, admin bootstrap and demo users are
  unaffected. **Exception:** addresses in `AUTH_SIGNUP_ALLOWED_EMAILS` (comma-separated,
  normalized) may still start a registration, which stays *pending* until the emailed link
  proves ownership. `GET /api/auth/session` carries `signup_enabled` and
  `signup_by_invitation` (closed + a non-empty allowlist), so the login page hides its signup
  link and `/signup` shows "ההרשמה סגורה", or the form marked invitation-only.
- **Owner approval (#653)**: `AUTH_SIGNUP_APPROVAL_REQUIRED` (default `true`). An account
  that **open** signup created (password after the emailed link, or Google, including the
  third-party link) starts with `users.approval_status = "pending"`; allowlisted addresses,
  closed signup, admin-created accounts (`create_user.py`, the env bootstrap) and every row
  older than the gate stay `NULL` (= approved). A pending or `"rejected"` account signs in
  normally, but `require_user` and `require_session` answer **403** `approval_pending` /
  `approval_rejected`; only `DELETE /api/me/account` and its Google confirmation
  (`require_account`) still work, so it can delete itself. The session bootstrap carries
  `user.approval_status`; the UI routes a waiting account to `/pending` and stops product
  fetches. The admin decides on the console screen **בקשות הצטרפות** (`/signups`;
  `GET /api/admin/signups?status=pending|rejected|all`,
  `POST /api/admin/signups/{id}/approve|reject`) or with `backend/scripts/approve_user.py`
  (lists the queue; dry run by default). Only queued `role=user` accounts can be decided
  (409 otherwise), so an admin, a demo fixture or a pre-gate account cannot be locked out
  there. Rejecting ends the account's sessions; a rejected account can be approved later.
  **Request-received email (#670)**: when a new account is committed as `pending` (password
  signup on confirming its link, Google signup, Google with a third-party address on
  activation), the user is thanked and told a decision will come by email. Same rules as
  below: after the commit, never blocks the signup.
  **Decision email (#667)**: after the decision commits, and only when the state changed,
  the user gets an email (`app/services/signup_decision_email.py`): approval says the
  account is open and links to `APP_PUBLIC_URL`; rejection says politely that there is no
  room right now. Both are system messages from Signal Sports, signed by no person. Mail
  never blocks or undoes a decision: the decision response carries
  `notification: sent | not_sent | no_mailer | unchanged`, the console shows it, and
  `approve_user.py --apply` prints it. Logs carry the recipient's domain only.
  `tests/test_signup_decision_email.py` covers it.
  The suite pins the flag off (`tests/conftest.py`); `tests/test_signup_approval.py` and
  the pending row of `tests/test_authz_inventory.py` cover it.
- **Users screen (owner, read-only)**: console screen **משתמשים** (`/users`;
  `GET /api/admin/users`, admin only, public name allowed like `/signups`). One row per
  account from data already recorded — nothing new is collected: signup date, approval
  status, sign-in method, onboarding completion, explicit positive follows from
  `profile_v2` (Hebrew names from the taxonomy; learned/calibration affinities and
  exclusions are not follows), last login (password or Google), last session ping
  (`auth_sessions.last_seen_at`, refreshed at most hourly), live sessions, and feed use
  from `usage_days` (days active in 7/30 Israel days, views in 30). Sorted by latest
  activity. Filters: active this week, did not finish onboarding, idle 7+ days.
  `app/services/admin_users.py`; `tests/test_admin_users.py`.
- **Owner analytics (#673)**: per-reader usage measurement (visits, screens, card
  impressions and opens, active time, device) for the owner's dashboard; readers are told by
  a line at sign-in/sign-up and `/privacy`. Contract: [ANALYTICS.md](ANALYTICS.md).
- **Deployment mode (#265)**: `DEPLOY_ENV` (`app/core/deploy_mode.py`), checked by the API
  lifespan and the worker before the DB is opened. Unset/`local` checks nothing on a scratch
  or copy DB; on the real corpus it refuses `CLASSIFICATION_PROVIDER=fake`,
  `RETENTION_CLEANUP_ENABLED=true` and `ALLOW_INSECURE_AUTH_BYPASS=true`, and warns on
  `ALLOW_DEV_RESET`/`ALLOW_CORPUS_DB_RESET`. `ALLOW_UNSAFE_LOCAL_CORPUS=true` turns those local
  refusals into warnings for a deliberate one-off. `hosted` refuses `ALLOW_DEV_RESET`,
  `ALLOW_CORPUS_DB_RESET`, `ALLOW_INSECURE_AUTH_BYPASS`, `ALLOW_UNSAFE_LOCAL_CORPUS` and
  `CLASSIFICATION_PROVIDER=fake`, refuses open signup with `AUTH_SIGNUP_APPROVAL_REQUIRED=false`
  (#653), refuses `AUTH_COOKIE_SECURE` not true unless every
  `CSRF_ALLOWED_ORIGINS` entry is loopback (rehearsals; then a warning), and warns on signup
  open, `CSRF_ALLOWED_ORIGINS` unset and retention on. `dev` refuses Telegram (the flag or
  either secret) and any production DB (the canonical corpus filename, or a path under
  `/srv/signal/prod` or `SIGNAL_PROD_DATA_DIRS`; this check also runs at engine creation,
  so it covers every script), the Telegram sender is never "configured" in dev, and the
  default cookie name becomes `signal_dev_session`. An unknown value refuses startup.
- **Email delivery on a host**: `hosted` also refuses `MAIL_BACKEND=console|memory`,
  `SMTP_STARTTLS=false` and a non-https `APP_PUBLIC_URL`, and warns when signup can start
  (open, or an allowlist) but no mailer is configured.
- `/me` routes never accept a user id from the caller (`POST /api/me/feedback` rejects a
  body `user_id`); identity comes only from the session. Horizontal access by editing a
  path parameter becomes structurally impossible on the consumer surface.
- Explicit target `user_id` stays legitimate **only** on the admin/QA/debug surface —
  that is where "inspect Guy's feed" lives.
- **CSRF middleware** on mutating methods: reject when `Sec-Fetch-Site` is present and not
  `same-origin`/`none`; when `Origin` is present it must match the allowlist. Combined with
  SameSite=Lax and the audited absence of state-changing GETs (keep it that way), this is
  proportionate for a same-origin-only product. (TestClient sends neither header → tests
  unaffected.)

## Email verification (password signups)

Added 2026-10-21. This reverses the original "no email infrastructure" non-goal on purpose;
every other kind of email stays deferred (password reset was added later, see below).

**Lifecycle.** An unverified signup never becomes a `users` row:

1. `POST /api/auth/signup` answers 202 `{status, email}` with **no cookie**. It stores a
   `pending_registrations` row: the normalized email (indexed, **not unique**), the argon2
   hash, the display name, the SHA-256 of a 32-byte token, `token_expires_at` (+24 h),
   `last_sent_at` and `send_count`. It emails `<APP_PUBLIC_URL>/verify-email#t=<token>`.
   `status` is `verification_sent` or `verification_send_failed` (the row stays; resend
   works). Refusals: 409 when an account already owns the address (the accepted leak,
   unchanged); 403 closed signup; 429 per-address (3/h) or the global send budget
   (30/10 min, checked **before** any row is stored); 503 when no mailer is configured
   (fail closed: verification is never skipped).
2. The link opens the SPA page `/verify-email`. The token is in the **fragment**, so it is
   never sent to the server on the GET and never appears in a `Referer`. The page removes it
   from the address bar and calls `POST /api/auth/verification/peek` (read-only: the masked
   address, or 404). **Opening the link changes nothing**, so mail scanners, including ones
   that run JavaScript, cannot activate an account.
3. `POST /api/auth/verification/confirm {token, password}` checks the password against the
   pending row (wrong → 403 and the token survives; 10 attempts / 5 min per registration →
   429). It then **atomically consumes** the row (`DELETE … WHERE id AND token_hash AND not
   expired`, rowcount must be 1), creates `users` (`email_verified_at`,
   `email_verified_method='link'`) and `profiles`, deletes every other pending row for the
   address, and creates a session on whatever device opened the link. A concurrent
   activation of another pending row for the same address loses on the `users.email`
   UNIQUE constraint → 409.
4. `POST /api/auth/login` for an address with no account but a pending row whose password
   matches → 403 `"Email not verified"` with no session; otherwise the usual 401. Ordinary
   logins never send or mention verification.
5. `POST /api/auth/verification/resend {email, password}` rotates the token, so older links
   stop working. The 60 s cooldown and the cap of 5 sends live **on the row** and survive
   restarts. Resend shares login's per-address and global guessing limiters.
6. Abandoned pending rows (created more than 7 days ago) are pruned on every signup.

**Why the password at confirmation.** It binds mailbox control (the token) to knowledge of
the credential. A scanner cannot activate anything. The device that registered is never
signed in by someone else's click. A squatter who registered a victim's address gets no
account unless the victim types the squatter's password. Because pending rows don't reserve
the address, a squat never blocks the real owner: their own signup creates another row, and
activating it deletes the squatter's.

**Before verification nothing else exists.** There is no user id, so no session, no `/me`
and no product route. No route needed a "pending" check, and code that predates the table
(a rollback) cannot sign a pending registration in.

**Existing accounts.** `users.email_verified_at` and `email_verified_method` are nullable
soft migrations with **no backfill**. Legacy users, the env-bootstrapped admin and demo rows
keep `NULL`: their access is unchanged and they are never labeled verified.
`AuthUser.email_verified_at` exposes the value.

**Delivery** (`app/services/mailer.py`): stdlib SMTP with STARTTLS, port 587 by default
(`MAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` (secret),
`MAIL_FROM`; `SMTP_STARTTLS=false` only for a local plain sink). An unset `MAIL_BACKEND`
means **no mailer in every mode**: signup answers 503, nothing is logged and verification is
never skipped. `MAIL_BACKEND=console` is the explicit development opt-in that writes the link
to the API log; it is refused at hosted startup and inert at request time when hosted. Tests
use `memory`. On failure the log carries the recipient's domain only, and it never carries
the token. Tokens travel in the URL fragment and POST bodies, so they never reach request
logs; a filter on the uvicorn access log (`app/core/log_redaction.py`) also redacts any
`t=`/`token=` query value as a backstop. The message is Hebrew RTL plain text plus minimal HTML, with no images or tracking.
Setup and the delivery check: `docs/DEPLOYMENT.md`.

**Without a mailer** (no SMTP provider yet, #333), the owner can give one person an account
on the machine with `backend/scripts/create_user.py --email <address> --name <name>`. It is a
dry run without `--apply`; with `--apply` it creates a regular `user` with a **generated**
password printed once, the email left unverified (a password reset or a Google sign-in
verifies it the normal way), and onboarding left to the person. An address that already has
an account is refused. Admins are never created this way.

What it does and does not change: no authentication rule changes. Password login checks the
password hash; it has never gated an existing account on `email_verified_at` (the email
proof happens before a signup's account exists, in the pending-registration table). So this
account can sign in with its password, unverified. Because Google sign-in links to an existing
`user` account by its address (#332), and a password reset goes to that address, a mistyped
address would hand the account to whoever owns it: `--apply` therefore requires
`--confirm-email` with the same address. First login runs the normal funnel
(`onboardingFlow.js`): `/welcome` → `/interests` → `/calibration` → the feed.

## Google sign-in (Gmail and Workspace)

Added 2026-10-21 (Slice B1). This reverses the original OAuth non-goal on purpose. Password
login and signup are unchanged next to it.

**Flow** (`app/services/google_oauth.py`): a server-side OAuth 2.0 authorization-code flow
with PKCE (S256), `state` and `nonce`, as a full-page redirect. No Google script runs on our
origin.

1. `POST /api/auth/google/start` (public, CSRF-checked) stores an `oauth_pending` row (the
   SHA-256 of `state`, the nonce and the PKCE verifier, 10 minutes, single use), sets the
   HttpOnly `<session-cookie-name>_oauth` cookie (SameSite=Lax, Path `/api/auth/google`,
   Max-Age 600, Secure per `AUTH_COOKIE_SECURE`) to the raw state, and returns Google's
   authorization URL (`openid email profile`, `prompt=select_account`, `hl=he`). The browser
   navigates there. Starts are limited to 60 per minute process-wide; expired attempts are
   pruned on every start. 404 when Google isn't configured.
2. `GET /api/auth/google/callback` is a deliberate state-changing GET. It requires the state
   cookie to equal `state`, then **atomically consumes** the pending row (a rowcount-checked
   delete, so a replayed or concurrent callback fails), exchanges the code with the client
   secret and the verifier (10 s timeout), and verifies the ID token with google-auth's
   `verify_oauth2_token` (signature against Google's certificates, `aud`, both `iss` forms,
   `exp`, 10 s clock skew) plus our checks of `nonce` and `sub`. It redirects only to fixed
   paths: `/` on success, `/login?google=<code>` otherwise (`cancelled`, `expired`,
   `unavailable`, `failed`, `invalid`, `unverified_email`, `account_exists`,
   `signup_closed`, and for third-party addresses `check_email`, `check_email_recent`,
   `check_email_send_failed`, `too_many`, `mail_unavailable`, `verify_expired`,
   `verify_wrong_account`, `verify_email_changed`). There is no `return_to` parameter.

**Accounts.** The key is Google's `sub` (`user_identities(provider, subject)` → `user_id`,
at most one Google identity per user), never the email.

- A known `sub` signs into its account, whatever the signup state, even if the Google email
  has changed (the identity's stored email is updated for display).
- A new `sub` registers only when Google is **authoritative** for the address:
  `email_verified` exactly `true` and either `@gmail.com` without `hd`, or a Workspace
  address whose domain equals `hd`.
- **Third-party addresses register through an emailed link** (#329): a Google account on
  `@yahoo.com`, `@googlemail.com`, or with an `hd` that differs from the address's domain.
  Google verified such an address once, but that is not current proof of the mailbox, so:
  1. The sign-in creates a `pending_google_registrations` row bound to the `sub` and the
     **exact** address (unique per `sub`; only token hashes stored; 24 h link; pruned after
     7 days) and emails `<APP_PUBLIC_URL>/verify-email#g=<token>`. No account, no session;
     the browser lands on `/login?google=check_email`. It is refused when an account
     already holds the address (`account_exists`; never linked), when signup doesn't admit
     it (`signup_closed`), or without a mailer (`mail_unavailable`, nothing stored).
  2. **Resend is signing in with Google again**: the same cooldown (60 s,
     `check_email_recent`) and cap (5 sends, `too_many`) as password signups; each resend
     rotates the token. A changed Google address replaces the pending one.
  3. The link page peeks (`POST /api/auth/verification/google/peek`, read-only) and offers
     "המשך עם Google": `POST /api/auth/verification/google/start {token}` starts a Google
     round trip (`intent='verify_registration'`) bound to the registration's **current**
     token hash, so a link rotated meanwhile cannot finish (`verify_expired`).
  4. The callback activates only for the **same `sub`** (`verify_wrong_account`) with the
     **same address** (`verify_email_changed`), re-checks signup and that no account holds
     the address, consumes the pending row atomically (rowcount-checked), creates the user
     (`email_verified_method='link'`, no password), the profile and the identity, deletes
     other pending sign-ups for the address, and opens a session **only in the browser
     completing it**. A wrong account or address leaves the registration for its owner.
  Both proofs are required: the link (mailbox) and the Google account. A scanner, a click,
  or someone holding only one of them activates nothing.
- **Automatic linking** (owner decisions: regular users on 2026-10-21, reversing the
  2026-10-19 "explicit only"; admin added on 2026-10-22, #332). When an authoritative
  address belongs to a `role=user` or `role=admin` account (`AUTO_LINK_ROLES`), the Google
  `sub` is linked to it and the person is signed in. The password keeps
  working, the signup state doesn't apply (nothing is created), and an address never proven
  before gets `email_verified_method='google_authoritative'`; an earlier verification is
  kept. Reasoning: Google vouches for the mailbox, so the mailbox owner gets the account,
  and a squatter who registered someone else's address loses it. Accepted cost: a
  compromised Google account is a second key to the linked account, including the admin
  console when the admin's address is a Gmail or Workspace address.
- **Never linked automatically:** an account already linked to a *different* Google
  account, and any third-party address. These get
  `account_exists`, and nothing is created or changed. Two
  concurrent sign-ins that link the same `sub` end in one identity.
- **Connect / disconnect explicitly** from the Account page's "שיטות התחברות" (#330), the
  only path for admin accounts:
  - `POST /api/me/google/link {current_password}` (session, CSRF) re-checks the password
    (sharing login's per-account limiter), refuses an account that already has Google
    (409) or has no password (409), and starts a Google round trip bound to this user
    **and** this session (`oauth_pending.intent='link'`).
  - The callback links and never signs in or registers. It requires the starting session
    (same user, still valid). **Any** Google account may be connected, including a
    third-party address, because the password proved the Signal account and Google proves
    the Google account; the email-authority rule governs only registration and automatic
    linking. A `sub` linked to another account is refused (`link_taken`), and an account
    holds at most one Google identity (`link_already`, enforced by the unique constraint
    even under a race). It returns to `/account?google=linked` or
    `/account?google=link_<reason>`.
  - `DELETE /api/me/google {current_password}` disconnects. An account without a password
    gets 409: Google is its only way in. `AuthUser.google_email` (from
    `GET /api/auth/session`) shows the connected address, null otherwise.
- Closed signup applies: an unknown address registers only if open signup or
  `AUTH_SIGNUP_ALLOWED_EMAILS` admits it (`signup_closed` otherwise).
- Registration creates `users(password_hash=NULL, email_verified_method='google_authoritative')`,
  the empty profile (display name from the `name` claim) and the identity in one transaction,
  and deletes any `pending_registrations` for the address: Google has just proven the
  mailbox, so a squatter's or abandoned password signup never carries over. Two concurrent
  first sign-ins for one `sub` produce one account (the loser of the unique constraint signs
  into the winner's account).
- A Google-only account can't log in with a password (`password_hash` NULL is "invalid
  credentials", as for demo rows). `AuthUser.has_password` tells the Account page to hide the
  password change. A Google-only account deletes itself through Google (see Deletion
  semantics).

**Configuration**, read at request time: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`
(secret) and `GOOGLE_OAUTH_REDIRECT_URI` (exact, never derived from `Host`). Google is enabled
only when all three are set; `GET /api/auth/session` reports `google_enabled`. Hosted mode
refuses a non-https redirect URI and warns on a partial configuration or a redirect origin
missing from `CSRF_ALLOWED_ORIGINS`. Neither the secret nor the code, state or ID token is
logged; the access-log filter redacts `code=` and `state=` on the callback URL.

**Rollback hazard.** The schema is additive, so old code runs on the new database. But
reverting this code (or unsetting `GOOGLE_*`) leaves Google-only accounts with **no way to
sign in**. Prefer a forward fix, or close new Google registrations (closed signup with an
empty allowlist keeps existing Google logins working). If a revert is unavoidable, recover
each account **before** reverting with the guarded tool `backend/scripts/set_user_password.py`
(#334; runbook in `DEPLOYMENT.md` §10.1): `--list` shows the accounts without a password,
and `--user <id> --apply` gives one a generated temporary password, printed once, and
revokes its sessions (a dry run by default; demo rows refused; no password on the command
line). It also recovers any locked-out account by hand; accounts with a password can
reset it themselves by email (see "Password reset by email").

## Password reset by email

Added 2026-10-22 (#200). For accounts that have a password; an account opened with Google
signs in with Google (and, if it ever cannot, `scripts/set_user_password.py` recovers it).

1. `/login` links "שכחתם את הסיסמה?" to `/forgot-password`. `POST /api/auth/password/forgot
   {email}` answers **202 with the same body for every address**: no account, a Google-only
   account, a demo row, a throttled request and a real one all look alike. For a password
   account it stores a single-use token **as a hash** (`password_reset_tokens`, 1 hour) and
   emails `<APP_PUBLIC_URL>/reset-password#t=<token>`. The email is sent **after** the
   response (FastAPI BackgroundTasks), so delivery time does not reveal the case. Throttling
   is silent: one request per account per minute (the newest token's age, kept in the
   database), 3 per address per hour, and the global send budget. Without a mailer the
   answer is 503 for every address.
2. `/reset-password` reads the token from the fragment, removes it from the address bar and
   peeks (`POST /api/auth/password/reset/peek`, read-only: the masked address or 404).
   Opening the link changes nothing.
3. `POST /api/auth/password/reset {token, new_password}` (8+ characters) consumes the token
   atomically (a rowcount-checked update), sets the password, deletes the account's other
   reset tokens, **ends every session**, and marks a never-proven address verified (method
   `link`; an earlier verification is kept). There is no automatic sign-in: the page returns
   to `/login` with "הסיסמה עודכנה".

## Onboarding state machine

Storage: **`users.onboarding_completed_at` (nullable) + existing `calibration_responses`;
all states derived** — no state enum to drift.

| State | Derived from | User sees | Exit |
|---|---|---|---|
| UNAUTHENTICATED | no valid session | login/signup (product-styled, outside AppShell); product routes redirect here | login → session; signup → pending → emailed link + password → session |
| NEEDS_ONBOARDING | session + timestamp NULL + 0 calibration responses | welcome screen → CTA into Calibration V2; skip available | rate an item → CALIBRATING; skip → ACTIVE |
| CALIBRATING | session + timestamp NULL + ≥1 response | Calibration V2 resumed at first unanswered item (per-item upsert = free persistence; a cleared rating is sent as `null` and deletes the saved response, #446) | `POST /api/me/calibration/apply` applies inference **and stamps the timestamp** → ACTIVE; or skip via `POST /api/me/onboarding/complete` |
| ACTIVE | timestamp set | normal feed; if skipped/empty ProfileV2 → empty-feed state + persistent "calibrate your feed" banner; calibration re-enterable forever | — |

- ProfileV2 row created **at signup** with an empty-but-valid payload. Empty affinities ⇒
  everything hidden ⇒ the uncalibrated feed is the onboarding prompt, not noise.
- Calibration is **skippable and resumable**; abandonment loses nothing; cross-device
  resume works because state is server-side. The empty-feed copy communicates that feedback
  will keep improving personalization.
- **Skipped-calibration UX — explicit product decision**: a user who skips calibration gets
  an **intentionally empty feed** with a strong, persistent "calibrate your feed" state
  (full-canvas explanation + CTA). We deliberately do **not** ship a generic fallback feed
  or a second lightweight onboarding: the product's north star says "a beautiful generic
  feed is a failure" — unpersonalized noise would contradict the core thesis, and any
  minimal fallback would grow into a duplicate of Calibration V2. Skip exists as an escape
  (never trap the user), not as an equal path; the empty state doubles as the clearest
  possible explanation of what the product is. Calibration remains one tap away forever.
  > **REFINED (Milestone 4, #82):** the "empty feed is the product thesis"
  > principle stands, but the trigger changed. Explicit interest selection is
  > the new first stage, and a user with explicit follows gets a **real
  > personalized feed even without any calibration** (their follows score
  > through the engine directly). The empty-feed CTA now appears only when the
  > user skipped BOTH interest selection AND calibration — i.e. `answered == 0
  > AND interests.selected == 0`. The state machine gains a `SELECTING_INTERESTS`
  > stage; see `docs/INTERESTS.md`.
- `GET /api/auth/session` returns
  `{auth_enforced, user|null, onboarding: {completed, calibration: {answered, total},
  interests: {completed, selected}}}` — the single frontend bootstrap. (The
  `interests` block was added in Milestone 4, #77.)
- **Demo users** never enter this machine (they cannot log in).

## Demo / development / QA separation

- **Real users**: email+password, `/me` surface.
- **Demo profiles**: credential-less `role='demo'` rows; reachable only through admin-gated
  `{user_id}` routes. Guy-vs-Deni QA comparison, shadow reports, real-data decision diffs,
  and learning tests against demo fixtures all keep working through the same endpoints as
  today, now behind an admin session.
- **Local frontend mode** (`VITE_DATA_MODE=local`): untouched and authless — pure frontend
  + frozen JS engine + `userProfiles.js`.
- **Dev workflow**: `ALLOW_INSECURE_AUTH_BYPASS=true` in `backend/.env` reproduces today's
  open legacy/ops surface for local/tailnet development and is the operational rollback
  lever — one explicit env line, impossible to reach in a Secure-cookie deployment.
- **Ops console** gets the "QA view-as" picker (the moved ProfileSwitcher) driving the
  admin `{user_id}` routes; the consumer product shows an account menu instead.

## Schema

### New table `users` (via `create_all` — real constraints allowed)

| column | type | constraints | notes |
|---|---|---|---|
| id | TEXT | PK | `usr_<ulid>`; literal `guy`/`casual_deni_fan` for demo rows; equals `profiles.user_id` |
| email | TEXT | UNIQUE, nullable | normalized; NULL for demo (SQLite UNIQUE permits multiple NULLs) |
| password_hash | TEXT | nullable | argon2id; NULL ⇒ login impossible |
| role | TEXT | NOT NULL DEFAULT 'user' | `user` \| `admin` \| `demo` (single column by design) |
| created_at | TEXT | NOT NULL | ISO-8601 (project convention) |
| onboarding_completed_at | TEXT | nullable | the only onboarding state column |
| last_login_at | TEXT | nullable | ops visibility |

### New table `auth_sessions` (via `create_all`)

| column | type | constraints | notes |
|---|---|---|---|
| token_hash | TEXT | PK | SHA-256 of the opaque token; raw token exists only in the cookie |
| user_id | TEXT | NOT NULL, indexed, **FK → users.id ON DELETE CASCADE** | real DB constraint — both tables are new. Requires enabling `PRAGMA foreign_keys=ON` per connection via an engine event listener — safe because no other FKs exist anywhere in the schema |
| created_at / expires_at | TEXT | NOT NULL | ISO-8601; fixed 30-day absolute expiry — never extended by activity |
| last_seen_at | TEXT | nullable | observability only (throttled updates); does not affect expiry |
| user_agent | TEXT | nullable | phone-vs-desktop QA nicety |

### Migration path

- **Zero soft-migration entries** in `database.py` — both tables are new; `init_db()`'s
  `create_all` picks them up. No ALTERs on existing tables → no SQLite constraint
  landmines, full rollback safety.
- **Startup ensure-step** (in the lifespan, after `seed_all_if_empty`), idempotent:
  1. For every `profiles.user_id` lacking a `users` row → insert
     `users(id=user_id, role='demo', email=NULL, password_hash=NULL)`. Covers both demo
     profiles and any stray QA profile deterministically.
  2. Admin bootstrap from env (create-only; never resets).
- **Existing data**: `profiles`, `feedback_events`, `calibration_responses` untouched —
  demo profiles, the real QA corpus, feedback history, and calibration history all survive
  unchanged. Rollback = revert code; two unused tables remain (harmless).

### Deletion semantics

`DELETE /api/me/account`, one transaction: `feedback_events` → `calibration_responses` →
`profiles` → sign-in state (`reauth_grants`, `oauth_pending`, `user_identities`,
`auth_sessions`) → `users`. FK cascades exist as well; the explicit deletes are
belt-and-braces (the legacy tables have no FKs). Guards: `role='demo'` undeletable; the last
remaining admin cannot self-delete. Hard delete (soft-delete/retention deferred).

The body carries exactly one confirmation:

- `{"current_password": ...}`, for accounts that have a password. Check order is unchanged:
  demo, password, last admin.
- `{"method": "reauth_grant"}`, only for accounts **without** a password (a password
  account gets 400). It consumes a deletion grant earned through Google (#331, owner policy
  2026-10-21):
  1. `POST /api/me/account/delete/google/start {confirm_email}` (session, CSRF) requires the
     account's own address typed, a linked Google identity and no password, and starts a
     **newly initiated, explicit** Google round trip (`prompt=select_account`,
     `login_hint`) whose `oauth_pending` row is bound to this user **and** this session.
  2. The callback **never deletes, signs in or registers.** It requires the session that
     started the attempt (same user, same session, still valid) and a sign-in as the **same
     linked `sub`**. It then records a `reauth_grants` row (purpose `delete_account`, bound
     to user + session, 5 minutes, single use) and redirects to `/account?delete=confirm`.
     Failures return to `/account?google=<code>` (`delete_wrong_account`, `delete_failed`,
     `cancelled`, `expired`, …).
  3. The Account page shows an explicit final confirmation; the DELETE consumes the grant
     atomically (a rowcount-checked update bound to user + session + purpose). The guards
     run before the grant is consumed, so a refusal leaves it usable.

  **Limitation, accepted:** this is not guaranteed fresh re-authentication. Google offers
  no re-auth request, and `auth_time` would need a verified app with session-age claims
  (not a prerequisite). Someone at an unattended, unlocked device where the person is
  signed in to both Signal and Google can complete it. It does stop a stolen Signal
  session cookie on its own: that needs the same Google account in the attacker's browser.

## API transition map

Authz legend — **Consumer**: session-derived identity; **Admin**: `role='admin'` (enforced
by default once gating lands; bypassable only via `ALLOW_INSECURE_AUTH_BYPASS`); **System**:
public by design. `/me` routes are thin wrappers resolving `current_user.id` and delegating
to the same repositories/services as the `{user_id}` routes — one seam, no service changes.

| Current | Target | Authz | Compat |
|---|---|---|---|
| `GET /health` | unchanged | System | permanent |
| — | `POST /api/auth/signup` / `login` / `logout`, `GET /api/auth/session` | Public (signup and login rate-limited); logout=Session | permanent |
| — | `POST /api/auth/verification/peek` / `confirm` / `resend` | Public (the token and/or password is the proof; rate-limited) | permanent |
| — | `POST /api/auth/google/start`, `GET /api/auth/google/callback` | Public (start CSRF-checked and rate-limited; callback bound to the state cookie, single-use pending row, PKCE, nonce) | permanent |
| — | `POST /api/me/password`, `DELETE /api/me/account` | Consumer (password re-entry, or a Google deletion grant for password-less accounts) | permanent |
| — | `POST /api/me/account/delete/google/start` | Consumer (CSRF; bound to user + session) | permanent |
| — | `POST /api/me/google/link`, `DELETE /api/me/google` | Consumer (password re-entry, rate-limited; link bound to user + session) | permanent |
| — | `POST /api/me/onboarding/complete` | Consumer | permanent (skip path) |
| `GET /api/profiles` (lists all) | stays | **Admin** | permanent (QA list); frontend product stops calling it |
| `GET/PUT /api/profiles/{user_id}` | + `GET/PUT /api/me/profile` | Admin / Consumer | both permanent — `{user_id}` = QA view-as surface |
| `POST /api/profiles/{user_id}/never_show` | + `POST /api/me/never_show` | Admin / Consumer | both permanent |
| `GET /api/feed/{user_id}` | + `GET /api/me/feed` | Admin / Consumer | both permanent |
| `GET /api/scheduler/health` | + `GET /api/me/feed/freshness` (only `last_successful_cycle_at`, `worker_running`; #249) | Admin / Consumer | both permanent |
| `GET /api/debug/feed/{user_id}`, `GET /api/debug/shadow/{user_id}` | stay | Admin | permanent (QA) |
| `POST /api/feedback` (body user_id) | + `POST /api/me/feedback` (server sets user_id; body user_id rejected) | Admin / Consumer | both permanent — admin variant writes learning events against demo fixtures |
| `GET /api/feedback/{user_id}` | + `GET /api/me/feedback` | Admin / Consumer | both permanent |
| `GET /api/learning/{user_id}`, `POST .../reset` | + `GET /api/me/learning`, `POST /api/me/learning/reset` | Admin / Consumer | both permanent |
| `GET /api/calibration/items`, `POST /api/calibration/preview` | unchanged | Session (any role) | permanent |
| `POST /api/calibration/apply` (body user_id) | + `POST /api/me/calibration/apply` (stamps onboarding) | Admin / Consumer | both permanent |
| `GET /api/calibration/responses/{user_id}` | + `GET /api/me/calibration/responses` | Admin / Consumer | both permanent |
| `GET /api/calibration/headlines` | stays | Admin | deprecation candidate (out of scope) |
| `GET /api/articles`, `/{id}` | unchanged | Session (any role) | permanent |
| `/api/ingest/*`, `/api/translations/*`, `/api/classify/*` | unchanged paths | Admin | permanent |
| `/api/dev/*` | unchanged | Admin **AND** `ALLOW_DEV_RESET=true` (double gate) | permanent |
| `GET /api/feed-engine` | unchanged | Session | permanent |

Deliberately **not** mechanically `/me`-converted: debug/shadow/profile-list (admin-only,
need explicit targets), calibration items/preview (global/stateless), ops/system routes.

## Frontend product flow

- **Signed out**: `/login` and `/signup` as product-styled routes rendered **outside both
  AppShell groups** in `main.jsx` (PageNotFound precedent); compose `shared/` primitives +
  shadcn `input`/`label`; Hebrew RTL with logical utilities; product (editorial)
  styling — never console styling.
- **Bootstrap**: new `src/context/AuthContext.jsx` calls `GET /api/auth/session` on load;
  exposes `{authEnforced, user, onboarding}`. When the backend reports
  `auth_enforced: false` (bypass active) or `VITE_DATA_MODE=local` → render exactly today's
  UI (ProfileSwitcher intact) — the frontend is runtime-adaptive, no new env flags.
- **First run**: welcome screen (confirm display name, product explanation) → Calibration
  V2 (existing page, resume-aware) → apply → first personalized feed. Skip available at
  every step; skipping lands on the empty-feed onboarding state with a persistent calibrate
  banner.
- **Returning user**: session cookie → straight to feed with persisted state;
  mid-calibration users resume at the first unanswered item (cross-device).
- **Account/preferences**: account menu in the product Masthead (replaces ProfileSwitcher)
  → account page (email display, password change, logout, delete account); `/preferences`
  continues to show explicit + learned preference state via `/me` routes.
- **Session expiry / logout**: `apiFetch` translates 401 into an auth-expired event →
  AuthContext clears user → redirect to `/login` (with a gentle "session expired" note).
  Logout = `POST /api/auth/logout` + local state clear.
- **Ops console**: gains the QA view-as picker feeding the admin `{user_id}` debug routes;
  ops pages require an admin session in backend mode.
- **AppContext split** (highest-risk refactor of the milestone): product data flows move to
  `/me/*`; ops/debug flows keep `{user_id}` calls driven by the view-as picker; the
  local-mode branch is untouched.

## Security model

Threats tied to this architecture, with mitigations:

| Threat | Mitigation |
|---|---|
| SQLite file leak (disk/backup) | sessions stored as SHA-256; passwords argon2id — a leaked DB yields no usable credentials or session tokens |
| XSS steals session | HttpOnly cookie (no JS-readable token). Residual same-origin acting risk: audit that RSS-sourced titles are never rendered via `dangerouslySetInnerHTML` (React default escaping otherwise covers) |
| CSRF | SameSite=Lax + `Sec-Fetch-Site`/`Origin` middleware on mutating methods + audited absence of state-changing GETs; same-origin-only contract ⇒ no CORS-credentials surface |
| Brute force / stuffing | argon2id cost + in-process fixed-window limiters (`auth_service.check_password_attempt_budget`, AUDIT_REPORT H1): a per-account-key limit on the normalized submitted email (~10 attempts / 5 min → 429, applies whether or not the account exists), a **per-client-IP** limit (~100 attempts / 5 min) so one noisy client throttles only itself, and a **global** circuit breaker (~1000 attempts / 5 min process-wide). The client IP is uvicorn's `request.client.host`; app code never parses `X-Forwarded-For`. On the live chain (Tailscale Serve → Vite proxy → uvicorn) the Vite `/api` proxy sends `xfwd`, and uvicorn trusts the header only from `127.0.0.1` and reads it right to left, so the real client is seen and cannot be forged. On the hosted Compose stack uvicorn does not yet trust nginx (`--forwarded-allow-ips`), so all hosted clients share nginx's bucket. A missing address uses one `unknown` bucket. In-memory is correct for single-worker uvicorn. State is bounded (#200): expired windows are swept at most once per window, and a hard cap (10,000 keys per limiter) drops the oldest half when every key is fresh, so attacker-supplied keys cannot grow memory without bound; a dropped key's count restarts, and the global limiter (single key) still caps the total. Key size is bounded too: `email` is at most 320 characters on signup, login and resend, so a key cannot be as large as the request body. Every argon2 run on a submitted password has a budget: signup hashes only within the send budget; login and resend spend the per-account, per-client and global limits; confirmation spends its own per-registration limit; a password reset needs a live single-use token; and the password re-entry on `/api/me/password`, `DELETE /api/me/account` and the Google link/unlink routes spends the per-account limit, so 10 wrong tries there also make login answer 429 for that address until the window ends. **These limits are per process and reset on restart; durable multi-process limiting and per-source limiting are #200's open part** and wait for the hosting topology (#267) |
| Throttled requests (audit F08) | a blocked login answers 429 **without** running argon2, and argon2 is deliberately not restored on rejected requests. A caller can therefore tell it was throttled, from the status as well as the timing. That reveals nothing about the account, because the per-address limit counts every submitted address whether or not an account exists. This is only partly the audit's recommendation: it asked for limiting at the service boundary, which waits for #267, so the request still reaches the application |
| Insecure-bypass misconfiguration | fail-closed design: enforcement is the code default; only `ALLOW_INSECURE_AUTH_BYPASS=true` opens the legacy/ops surface, and startup **refuses to run** with bypass + `AUTH_COOKIE_SECURE=true` (the deployed-HTTPS signal) |
| Account enumeration | login: uniform "invalid email or password" + dummy-hash verify for unknown emails (timing-uniform). Signup deliberately reveals "email in use" (409), accepted for a private product; #200's acceptance criterion rules this out before access widens, so it is still open. The answer is limited: closed signup refuses a non-allowlisted address first (403), and open signup allows 3 attempts per address per hour and 100 attempts in total per 5 minutes, counted before the account lookup. A pending registration is revealed only to someone who holds its password (login 403). Residual: login spends 1–3 extra argon2 checks when pending rows exist for an address, a timing hint that *some* signup is pending |
| Verification-link abuse | the token is 32 random bytes, stored as SHA-256, valid 24 h, single use (atomic delete) and rotated on resend. Activation also needs the password, so scanners, forwarded mails and squatters cannot activate. The link base comes from `APP_PUBLIC_URL` only (never `Host`). Addresses with whitespace or control characters are rejected (header injection) |
| OAuth login CSRF / replay | the callback needs the state cookie set by *this* browser's start (an attacker's callback URL opened in a victim's browser fails), the pending row is consumed atomically, the code is useless without the server-held PKCE verifier, and the ID token's nonce must match the attempt |
| Account takeover through Google | the account key is `sub`; linking by email happens only for a Google-authoritative address (Google vouches for the mailbox), only to `role=user` and `role=admin` accounts (owner decision, #332), never to an account linked to another Google account. Residual, accepted: whoever controls that Gmail/Workspace mailbox's Google account controls the linked Signal account (the admin console included), and a Workspace admin can reassign an address |
| Password-reset abuse | the same 202 for every address (and the email sent after the response), silent throttling, a 32-byte single-use token stored as a hash for one hour, every session ended on reset, no automatic sign-in |
| Email flooding | per address: 3 signups/h, 5 sends per registration, 60 s cooldown; globally 30 sends/10 min, checked before anything is stored. Closed signup limits targets to the allowlist. A flood on an open signup can exhaust the shared global budgets (sends, and the 100 attempts per 5 minutes), which refuses other signups until the window ends; accepted at this scale |
| Session fixation / staleness | fresh token every login; logout deletes the row; fixed 30-day expiry; password change revokes all other sessions |
| Debug/ops exposure | entire ops surface `require_admin`; `/api/dev/*` keeps the extra `ALLOW_DEV_RESET` env gate; the tailnet still bounds network exposure; `/docs` stays unproxied to phone |
| Secrets | zero signing keys by design (opaque tokens). Only secrets: `AUTH_ADMIN_PASSWORD` in gitignored `.env` (create-only) and the DB file |
| Admin view-as abuse | admin `{user_id}` routes can mutate any user — acceptable solo-dev; log a warning breadcrumb on admin mutations of non-demo users |
| Cookie over Tailscale | `AUTH_COOKIE_SECURE=true` when fronted by Tailscale Serve HTTPS (explicit env — the scheme is not auto-detectable behind the Vite proxy) |

**Deliberately deferred** (with un-defer triggers): an optional "verify my email" for
legacy accounts (→ first need beyond what a password reset already proves); trusted forwarded-IP contract + IP-keyed rate limiting (→ first real
reverse-proxy deployment, where `X-Forwarded-For` handling is defined and tested as part of
that milestone); shared-store rate limiting (→ multi-worker); 2FA/device management/audit
log (→ multiple admins); OAuth (→ real signup friction post-launch); soft-delete/retention
(→ compliance need); CSP/full security headers (→ first real hosting, belongs to
reverse-proxy config).

## Milestone history

Milestone 2 shipped as seven PRs, one per issue #49–#55 (Epic #48). The per-PR plan, the
review gates, the risks and the milestone-scoped non-goals were removed from this document
on 2026-10-24 because the milestone is closed. They are in git history and in the issue
bodies. Later auth work (email verification, Google sign-in, password reset) is recorded in
the changelog below.

## Changelog

- 2026-12-16 — #670: a signup that enters the approval queue gets a "request received" email.

- 2026-12-16 — #667: the user is emailed when the owner approves or rejects their signup;
  a mail failure never blocks the decision, and the console says whether it went out.

- 2026-12-15 — #653: owner approval of self-service signups. Open signup creates a
  *pending* account that can use nothing until an admin approves it (console `/signups`,
  `approve_user.py`); hosted refuses open signup without the gate. Allowlist unchanged.

- 2026-11-06 — #200 (partial): signup attempts are limited before the account lookup (3 per
  address per hour now covers existing accounts; a new total of 100 per 5 minutes); `email` is
  capped at 320 characters on signup, login and resend; password re-entry on
  `/api/me/password` and `DELETE /api/me/account` spends the per-account login budget (429).

- 2026-10-22 — #332: the admin joins automatic Google linking (`AUTO_LINK_ROLES` =
  user + admin); an admin linked to a different Google account is still refused.

- 2026-10-22 — #200 (partial): password reset by email (`password_reset_tokens`,
  `/api/auth/password/{forgot,reset/peek,reset}`, `/forgot-password`, `/reset-password`).

- 2026-10-22 — #200 (partial): rate-limiter state is bounded (TTL sweep + a per-limiter key cap).

- 2026-10-21 — #329: Google accounts on third-party addresses register through an emailed
  link plus a second Google sign-in as the same `sub` with the same address
  (`pending_google_registrations`, `oauth_pending.registration_token_hash`, the
  `/api/auth/verification/google/{peek,start}` routes, `/verify-email#g=`).
  `unsupported_email` is no longer sent.

- 2026-10-21 — #334: `scripts/set_user_password.py`, the guarded recovery tool for accounts
  without a password (and the interim admin reset), plus the rollback runbook step.

- 2026-10-21 — #330: connect and disconnect Google from the Account page (password
  re-entry; link bound to user + session; any Google account; one per account; disconnect
  refused without a password). The admin's path to Google sign-in. `AuthUser.google_email`.

- 2026-10-21 — #331: Google-only accounts delete themselves through a Google round trip
  for the same linked `sub`, a single-use session-bound grant (`reauth_grants`), and a
  separate DELETE; `oauth_pending` gains `user_id`/`session_hash`; the deletion cascade
  also removes sign-in state explicitly.

- 2026-10-21 — Google sign-in, Slice B1: login and registration for Gmail and Workspace
  addresses (`user_identities`, `oauth_pending`, start/callback routes, `google_enabled`,
  `has_password`, hosted guards, code/state redaction), with automatic linking to existing
  `role=user` accounts (admin manual). No third-party addresses and no Google-only
  self-deletion yet.

- 2026-10-21 — Email verification for password signups: pending registrations, activation
  by the emailed link plus the password, resend, `AUTH_SIGNUP_ALLOWED_EMAILS`,
  `signup_by_invitation`, the hosted mail guards, and the nullable verification columns
  (no backfill). Signup now answers 202 with no session.

- 2026-10-13 — #265: `AUTH_SIGNUP_ENABLED` (closed signup → 403, UI hides it) and the
  `DEPLOY_ENV` startup checks (hosted refuses dev flags; dev refuses Telegram and production
  DB paths). Defaults unchanged for the local installation.

- 2026-07-10 (milestone completion) — #54 merged (PR #75) after two independent-review
  rounds (consumer learning identity boundary, route-derived authz inventory with
  coverage + dependency-truth guards, fresh unique per-test identities with 10 direct
  isolation proofs, frontend ops-role boundary, README/doc truth). #55 merged (PR #76):
  password change with other-session revocation, transactional account deletion
  (demo-undeletable, last-admin guard), expired-session pruning on login,
  admin-mutation breadcrumbs, product account page. Milestone acceptance journey
  verified on a corpus copy (19 steps). Milestone 2 closed.

- 2026-07-10 (User Platform execution) — PR #71 (#50): session-derived `/api/me/*`
  consumer surface with delegation parity; the product-surface gating bullet moved to
  PR 5 (documented issue-internal contradiction). PR #72 (#51): frontend auth shell
  (AuthContext, login/signup, session guard, account menu). PR #73 (#53): fail-closed
  admin gating of the legacy/ops surface, `require_session` product surface, AppContext
  consumer/QA split, ProfileSwitcher → ops QA view-as. PR #74 (#52): onboarding state
  machine + welcome + resumable calibration + intentionally-empty-feed CTA —
  **merged; Product Review APPROVED by the product owner (2026-07-10)**.
  PR #75 (#54): transitional test bypass removed; explicit anonymous/user/admin
  identity fixtures; docs truth sweep — **open, awaiting independent
  security/regression review + the owner's phone/Tailscale pass**. Note: #52 was executed after #53 (order allowed
  by the graph) so onboarding lands on the session user's own /me feed.

- 2026-07-08 — Architecture approved (design revision pass: fail-closed
  `ALLOW_INSECURE_AUTH_BYPASS`; fixed 30-day session expiry; real FK on
  `auth_sessions.user_id`; IP-independent login rate limiting; explicit test identities;
  skipped-calibration empty-feed decision). At approval time, implementation had not
  yet landed on main.
- 2026-07-09 — PR #56 merged for Issue #49 backend Auth Core. Later User Platform
  issues remain unimplemented; #50 is the next unblocked issue.
- 2026-07-10 — Cross-track gate CLEARED: Reliability Sign-off #63 closed (Epic #58
  complete for the core track, PRs #66–#70; golden-17 suite green; zero demo-profile
  drift). #52 unblocked, depends on #51 only.
- 2026-07-09 (later) — Cross-track gate added: #52 (onboarding) is hard-blocked by the
  Classification & Feed Reliability sign-off (#63, Epic #58, Milestone 3) because
  onboarding feeds Calibration V2 inference and first impressions off classification
  facts (evidence: the 2026-07-09 reliability investigation on Epic #58, retired from
  `docs/` on 2026-10-12 and in git history). #52 may now land
  before or after #54; both orders are handled in the issue bodies. All review
  checkpoints converted to model-independent contracts (Product Review for #52,
  Security/Authorization + Regression for #54) defined in the issue bodies; Epic #48
  is the single canonical home of the dependency graph.
