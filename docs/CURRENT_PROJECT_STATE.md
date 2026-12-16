# Signal Sports — Current Project State

**Verified 2026-12-15** against `main` (`6ce2496`; the live release is `a100f57`), the live host (read only) and GitHub issues.
**Since 2026-12-15 everything runs on the hosted VPS, not on the owner's PC** (cutover #269).
This is the cold-start orientation for an agent or human with no conversation history. It states what is true now and points to the contract docs for detail; it
does not repeat them. Product intent and working rules are in [../CLAUDE.md](../CLAUDE.md); the
doc index is [README.md](README.md). The previous, longer version of this file (with the
milestone-13 planning narrative) is archived as
[archive/CURRENT_PROJECT_STATE_2026-11-16.md](archive/CURRENT_PROJECT_STATE_2026-11-16.md).

Runtime facts below carry their verification date. Re-check before relying on them:
on the host `ssh deploy@<host> status`, a read-only DB query through a one-off backend
container, `gh issue list` ([DEPLOYMENT.md](DEPLOYMENT.md) §18).

---

## 0. Status at a glance

| Area | State (verified 2026-12-15) |
|---|---|
| Where it runs | **The hosted VPS** (OVHcloud VPS-1, Gravelines: 2 vCPU, 4 GB, 40 GB, Ubuntu 24.04), `DEPLOY_ENV=hosted`, Docker Compose. **Cut over 2026-12-15** (#269): the PC's corpus was frozen, copied with a matching sha256 and per-table counts, and installed on the host. Private: reachable only over Tailscale (SSH and the app); no public port. Map and operations: [DEPLOYMENT.md](DEPLOYMENT.md) §18 |
| Release | `main` images from GHCR, pinned by digest. **Demo first, then production** (owner rule 2026-12-15): `ssh deploy@<host> stage <sha>` puts a release on the public demo only; after the owner checks it, `deploy <sha>` (refused unless staged; validate → backup → recreate → verify one cycle → automatic rollback on failure) and the demo follows production again. Live release `a100f57` (2026-12-15 05:07Z), recorded in the host's `deploy/releases.log`. Six releases on cutover day, each verified by a completed cycle |
| Worker | **Running on the host** (container `worker`, profile on), every 300 s behind the DB lease; restarts with Docker (`unless-stopped`) and at boot. First host cycle 2026-12-15 01:42Z succeeded; 38 cycles succeeded and none failed by 05:22Z, max gap 9 min (deploys). **The PC must never run its worker again** (one corpus, one writer) |
| API + web | **Running on the host** (containers `api`, `web`); nginx serves the SPA and proxies `/api` on 127.0.0.1:8080, fronted by Tailscale Serve (HTTPS, tailnet only). Phone check passed 2026-12-15 (after #640 stream+gzip, #641 api memory 1.5 GB, #642/#436 debug feed on demand) |
| Public demo | **Live**, published **from the host** hourly (`signal-demo.timer`, #636/#637; first publish 2026-12-15 03:24Z). The PC task `SignalSportsDemoPublish` is disabled and must stay so ([DEPLOYMENT.md](DEPLOYMENT.md) §17) |
| Backups | Pre-deploy verified copies on the host only. **No off-host backup yet**: B2 bucket exists, a writeFiles-only key and a classic age recipient are pending (#639, #266). Rollback point: the PC's frozen cutover snapshot (`backend/data/cutover/final_20261215T013242Z.db`) |
| Email | `MAIL_BACKEND=smtp` on the host but **no SMTP server configured**: password-reset, verification and signup-decision mail (#667) is not sent (#333; provider chosen: Resend on `guynavon.net`, owner setup pending). Signup is closed (`AUTH_SIGNUP_ENABLED=false`); Google sign-in is configured for the tailnet origin, and its redirect URI is registered in the Google console (owner, 2026-12-15); real-browser QA is #335 |
| Consumer UI | Milestone 15 "Signal UI" on `main` (PR #551); team mark on story rows (colours + jersey, #592, #600) |
| LLM | `CLASSIFICATION_PROVIDER=openai_compat`, Groq `openai/gpt-oss-20b` since 2026-10-25, an interim choice ([qa/LLM_BAKEOFF_2026-10-25.md](qa/LLM_BAKEOFF_2026-10-25.md)); #262 open. The first cycle after a long stop hits Groq 429s (Sport5 rows fall back to rules) |
| Sources | Walla, Israel Hayom, Ynet, Sport5 (override on; Google News sitemaps since 2026-11-30, #603), ONE (override on since 2026-11-01). English sources off |
| Corpus | 14,334 articles on the host (2026-12-15 05:22Z), 2026-07 → today (a few from 2026-05/06). `protected_articles` holds 1,549 ids. Retention **off**. Two id-listed corrections applied 2026-12-13 after backups (`backup_20261213T041050Z.db`, `backup_20261213T052237Z.db`): the Cyprus venue row (signing → news, #618) and ynet's Deni/Lillard ranking row (match_result → news, #623) |
| Telegram push | **Off** since 2026-09-13; last real push 2026-07-24. Push precision was fixed before any re-enable (#618: trade pushes need a completed trade of the followed subject) |
| Owner analytics | Milestone "Owner analytics" (#673–#676, 2026-12-16): per-reader measurement of visits, screens, card impressions, opens, active time and device (readers told at sign-in + `/privacy`; no screen recording), the admin dashboard **נתונים** (`/analytics`: people, per-person timeline, overview) and a daily summary email (off until `OWNER_DIGEST_TO` is set). Contract: [ANALYTICS.md](ANALYTICS.md) |
| Real usage | 6 accounts, 10 feedback events ever (one on 2026-12-15, the first since 2026-10-26). The owner logged in from the phone on the host 2026-12-15. The learning loop has no real data |
| Feed quality | Census gate on stored facts **fails** since 2026-11-18 on feed+ recall (72.5% vs 73.9%) and one extra ≥2-notch gap (#583); shown precision 95.8%; push precision 1/1 since #618. N05 passes (push 7/7) |
| Open milestones | 10 Live Pilot (6 open), 11 Census #3 (3), 13 Off the owner's machine (12), 15 New UI (0, not closed), 16 Feed with life (7), 17 One story, one card (8). Open PRs: #602 and six Dependabot bumps (#609–#614) |

---

## 1. Product in one paragraph

Signal Sports is a personalized, Hebrew-first sports news intelligence feed. It ingests Israeli
sports news, works out what each article is about (sport, competition, teams, players, event
type, importance), and shows each user only what is worth *their* attention: `hidden`,
`low_feed`, `feed`, `high_feed` or `push`. The same article can be `push` for one user and
`hidden` for another. Vision: [PRODUCT_UNDERSTANDING.md](PRODUCT_UNDERSTANDING.md). Binding
principles (facts vs decisions, rare explicit push, abstention, corpus safety, Hebrew UI /
English code): [../CLAUDE.md](../CLAUDE.md).

---

## 2. Architecture

```
Phone / desktop (Tailscale client) ──HTTPS, tailnet only (Tailscale Serve on the host)──┐
                                                                                         ▼
 Hosted VPS, Docker Compose project "signal" (images from GHCR, pinned by digest)
   web     nginx: the built SPA + same-origin proxy of /api and /health (streams, gzips JSON)
             │  127.0.0.1:8080 is the only published port
   api     uvicorn app.main:app :8000         (requests only — NO scheduler)
             │  shared SQLite (WAL)  /srv/signal/prod/data/signal_sports.db (bind mount)
   worker  python -m app.worker              (5-min cycles behind a durable DB lease)
             │  outbound only
     ┌───────────────┬───────────┴────────┬─────────────────────────┐
     LLM (Groq,      Results providers     Telegram Bot API          News sources
     openai_compat)  (ESPN, EuroLeague,    (delivery off)            (RSS, Sport5 sitemap,
                     Winner, Bamboo,                                  ONE JSON)
                     TheSportsDB)

Public demo: host timer signal-demo (hourly) → export_demo_snapshot.py in a one-off backend
container (read-only DB) + the demo bundle built into the web image → Firebase Hosting (REST)

Development (PC or Codespaces): Vite :5173 + uvicorn :8000 on a COPY of the corpus; never live.
```

**One ingestion cycle** (`app/ingestion/orchestration.py::orchestrate_cycle`): acquire the
single-flight lease → for each enabled source: fetch → filter → URL dedup → classify (rules →
LLM gate → merge guardrails → ArticleFacts → event re-validation) → insert → story anchors →
clustering; then notification planning and dispatch, results sync (throttled to ≥30 min),
retention (disabled), release the lease. Manual runs from the API (`/api/ingest/*`) use the same
function. Details: [RSS_INGESTION.md](RSS_INGESTION.md), [SCHEDULER.md](SCHEDULER.md).

**One feed request** (`app/services/feed_service.py`): 36h freshness window (consumer feeds) →
per-article Preference V2 scoring (visibility tiers → affinity layers → learned adjustments →
overrides) → per-user cluster collapse (card decision = max over visible members). Details:
[RELEVANCE_CONTRACT.md](RELEVANCE_CONTRACT.md).

| Layer | Where | Contract |
|---|---|---|
| Frontend | React 18 + Vite 6, `frontend/src/` | [FRONTEND_DESIGN_SYSTEM.md](FRONTEND_DESIGN_SYSTEM.md) |
| API + worker | FastAPI, Python 3.13, `backend/app/main.py`, `worker.py` | [SCHEDULER.md](SCHEDULER.md) |
| Persistence | SQLite via SQLAlchemy 2, the only database the app can use; additive soft migrations at startup. An unused Postgres Compose service is groundwork only | [DEPLOYMENT.md](DEPLOYMENT.md) §15 |
| Sources & adapters | `app/ingestion/` | [RSS_INGESTION.md](RSS_INGESTION.md) |
| Classification | `app/ingestion/classifier.py` (`classify()`) + `app/ingestion/classifier_rules/` (rule families), `app/classification/` | [ARTICLE_FACTS.md](ARTICLE_FACTS.md), [LLM_CLASSIFICATION.md](LLM_CLASSIFICATION.md), [RSS_QUALITY_GUARDRAILS.md](RSS_QUALITY_GUARDRAILS.md) |
| Taxonomy | `app/taxonomy/` — 117 entities (79 teams, 31 players, 2 coaches, 5 executives), 23 competitions | [TAXONOMY.md](TAXONOMY.md) |
| Relevance | `app/services/preference_engine.py` (V2, default), `relevance_engine.py` (visibility; legacy engine = rollback) | [RELEVANCE_CONTRACT.md](RELEVANCE_CONTRACT.md), [RELEVANCE_VISIBILITY_CONTRACT.md](RELEVANCE_VISIBILITY_CONTRACT.md), [PREFERENCE_MODEL_V2.md](PREFERENCE_MODEL_V2.md) |
| Profile acquisition | interests, calibration, feedback learning | [INTERESTS.md](INTERESTS.md), [CALIBRATION_V2.md](CALIBRATION_V2.md), [FEEDBACK_LEARNING.md](FEEDBACK_LEARNING.md) |
| Clustering | `app/clustering/` (deterministic; no LLM or embeddings) | [CLUSTERING.md](CLUSTERING.md) |
| Freshness | one shared predicate for feed, clusters, push | [FEED_FRESHNESS.md](FEED_FRESHNESS.md) |
| Notifications | `app/notifications/` (planner, outbox, dispatcher, Telegram) | [NOTIFICATIONS.md](NOTIFICATIONS.md) |
| Results | `app/results/` (sync, providers, health, detail, player mapping) | [RESULTS.md](RESULTS.md) |
| Accounts & auth | cookie sessions, Argon2, CSRF, Google sign-in, email verification | [USER_PLATFORM.md](USER_PLATFORM.md) |
| QA tooling | `app/qa/`, `backend/scripts/` | §9 |
| Hosting | `deploy/` (Compose, deploy/backup/restore scripts, host bootstrap, systemd timers), images built by CI | [DEPLOYMENT.md](DEPLOYMENT.md) (§18 = the live host) |

---

## 3. Production configuration (host `/etc/signal/prod.env`, verified 2026-12-15)

Only flags that differ from, or matter beyond, the defaults in `backend/.env.example`. Ported
from the PC's `backend/.env` at the cutover; secrets set on the host only (root 0600). Host-only
values: `DEPLOY_ENV=hosted`, `AUTH_COOKIE_SECURE=true`, `AUTH_SIGNUP_ENABLED=false`,
`CSRF_ALLOWED_ORIGINS`/`APP_PUBLIC_URL` = the tailnet HTTPS origin, Google sign-in redirect on that
origin.

| Flag | Value | Note |
|---|---|---|
| `CLASSIFICATION_PROVIDER` / `_MODEL` / `_BASE_URL` | `openai_compat` / `openai/gpt-oss-20b` / Groq | Interim (#262 open) |
| `TRANSLATION_PROVIDER` | `disabled` | Hebrew-only product; translation is post-MVP ([TITLE_TRANSLATION.md](TITLE_TRANSLATION.md)) |
| `SCHEDULER_ENABLED` / `_INTERVAL_SECONDS` | `true` / `300` | `SCHEDULER_STARTUP_CATCHUP=true`, `SCHEDULER_RUN_ON_STARTUP=false` |
| `CLUSTERING_ENABLED` | `true` | |
| `FEED_FRESHNESS_ENABLED` | `true` (36h) | |
| `RESULTS_SYNC_ENABLED` | `true` | |
| `RESULTS_PROVIDER_ROUTES` | `comp:nba=espn_nba`, `comp:euroleague`/`comp:eurocup=euroleague`, `comp:ibl`/`comp:winner_cup`/`comp:il_super_cup=winner`, `comp:ligat_haal=bamboo` | Unrouted competitions use TheSportsDB ([RESULTS.md](RESULTS.md) §3, §12–§15). ESPN is read from `site.web.api.espn.com`: `site.api.espn.com` answers 403 to the host (#635) |
| `RESULTS_DETAIL_ENABLED` | `true` | Box scores, top scorers, chosen-player lines ([RESULTS.md](RESULTS.md) §11) |
| `TELEGRAM_NOTIFICATIONS_ENABLED` | `false` | Off since 2026-09-13; re-enabling is #251 |
| `RETENTION_CLEANUP_ENABLED` | `false` | **Never enable on the real corpus** (deletes old rows; rated ones are protected, unrated history is not) |
| `ALLOW_DEV_RESET` / `ALLOW_CORPUS_DB_RESET` | `false` | |
| `MAIL_BACKEND` | `smtp`, but `SMTP_HOST` empty | No mail is sent; a real SMTP provider is #333 |
| `DEPLOY_ENV` | `hosted` | Refuses hosted-unsafe flags at startup and in the deploy preflight (`core/deploy_mode.py`) |
| Source overrides (DB table `source_overrides`) | `sport5_sport` on, `one_sport` on, `sportando` off | Sport5's code default still says "pilot, disabled" (#395) |

---

## 4. Sources

| Source | Type | Live | Articles stored (2026-12-15) |
|---|---|---|---|
| `walla_sport` | RSS | on | 4,448 |
| `israel_hayom_sport` | RSS + `/sport/` allowlist | on | 2,459 |
| `ynet_sport` | RSS | on | 1,903 |
| `one_sport` | public JSON (html_scrape adapter) | on (override, 2026-11-01, #258) | 3,460 |
| `sport5_sport` | news sitemaps + card subtitles (html_scrape adapter, whole site since 2026-11-30, #603) | on (override) | 2,048 |
| `eurohoops`, `sportando` | RSS, English | off | post-MVP, with translation |

A failed RSS fetch is recorded as a failure (#365), and so is a total Sport5 outage (#603) or a
total ONE outage (#439); one failing endpoint of several is still a success. Contract, URL hints,
probe history: [RSS_INGESTION.md](RSS_INGESTION.md).

URL dedup has one exception (#579, 2026-11-18): when a source rewrites a live blog into the
final report at the same URL, the stored live-ticker row is refreshed in place (title, facts,
anchors, cluster) so the report can reach the feed. Ticker-to-ticker updates and protected rows
are never refreshed; other title changes on a known URL are only counted
(`known_url_title_changed` in the run metrics). Details: RSS_INGESTION.md §2.

---

## 5. Backend

**Tables:** `articles`, `profiles` (incl. `profile_v2` JSON), `users`, `auth_sessions`,
`pending_registrations`, `user_identities`, `oauth_pending`, `pending_google_registrations`,
`password_reset_tokens`, `reauth_grants`, `usage_days`, `feedback_events`, `calibration_responses`, `calibration_headlines`
(legacy, unused), `sources`, `source_overrides`, `ingestion_runs` (incl. `metrics` JSON),
`scheduler_cycles`, `scheduler_lease`, `worker_status`, `story_clusters`, `cluster_edges`,
`notification_events`, `notification_story_members`, `notification_watermarks`,
`protected_articles`, `game_results`, `game_details`, `game_player_lines`,
`results_player_mappings`, `results_chosen_players`, `results_sync_state`, `results_sync_lease`,
`results_provider_health`. The ORM is `backend/app/db/orm_models.py`. Startup creates missing
tables, applies additive column migrations (fail-loud) and seeds empty tables. There is no
migration history (#198).

**API surface** (exact inventory: OpenAPI `/docs`; `tests/test_authz_inventory.py` enforces a
gate on every route):

| Surface | Access |
|---|---|
| `/health` | public |
| `/api/auth/*` (signup, login, logout, session, email verification, Google start/callback/link, password forgot/reset) | public; mutating routes CSRF-checked |
| `/api/me/*` (profile, feed, results, feedback, learning, never_show, interests, calibration, onboarding, password, account, Google connect/disconnect) | the session user's own data |
| `/api/taxonomy/catalog`, `/api/calibration/items`, `/api/calibration/preview`, `/api/articles[/{id}]`, `/api/feed-engine` | any session |
| `/api/feed/{user_id}`, `/api/debug/*`, `/api/profiles/*`, `/api/learning/{user_id}[/reset]`, `/api/feedback[/{user_id}]`, `/api/calibration/apply`, `/api/calibration/responses/{user_id}`, `/api/results/{user_id}`, `/api/results/sync[/state]` | admin (view-as / QA) |
| `/api/ingest/*`, `/api/scheduler/*`, `/api/notifications/*`, `/api/classify/*`, `/api/translations/*`, `/api/dev/*` | admin, router-level fail-closed; `/api/dev/*` also needs `ALLOW_DEV_RESET` and refuses the corpus without `ALLOW_CORPUS_DB_RESET` |

Auth details (pending registrations, Google auto-link to existing accounts, limits, the shared
CSRF/CORS origin list): [USER_PLATFORM.md](USER_PLATFORM.md). Known weaknesses: in-process rate
limiters ([../AUDIT_REPORT.md](../AUDIT_REPORT.md) M4; #200); login is limited per account, per
client IP and globally (H1 resolved), but hosted clients still share nginx's IP bucket.

---

## 6. Frontend

The consumer app is the **Signal UI** (approved 2026-11-13, milestone 15, on `main` since
2026-11-15): a navy collapsing header with the tabs הפיד שלי · תוצאות · העדפות; a lead block only
for a push, an important row, compact stream rows, a sticky side column and a results strip; a
filter panel (importance levels, leagues, sources); one `/preferences/:tab?` destination
(following · calibration · learned · muted); and a grouped results page with box-score dialogs.
The ops console (`/sources`, `/debug`, `/llm-qa`, admin only) keeps its own older shell. Visual
contract and engineering rules: [FRONTEND_DESIGN_SYSTEM.md](FRONTEND_DESIGN_SYSTEM.md); the
reference mock is in [design/2026-11-13-feed-direction/](design/2026-11-13-feed-direction/README.md).

| Route | Page | Access |
|---|---|---|
| `/login`, `/signup`, `/verify-email`, `/forgot-password`, `/reset-password` | auth | public |
| `/welcome` | onboarding (interests → calibration → feed) | session |
| `/` | feed | session |
| `/preferences[/calibration\|learned\|muted]`, `/results`, `/account` | product pages (`/interests`, `/calibration` redirect) | session |
| `/privacy` | privacy notice (#673) | public |
| `/sources`, `/debug`, `/llm-qa`, `/signups`, `/users`, `/analytics` | ops console (owner analytics: [ANALYTICS.md](ANALYTICS.md)) | admin |

**Data modes** (`VITE_DATA_MODE`): `backend` is the real product (same-origin `/api`: nginx on the
host, the Vite proxy in development; the server decides everything). `local` (the default when unset) renders mock data
through the **frozen** legacy JS engine (`src/engine/relevanceEngine.js`) in a lazy chunk; it is a
UI preview, not the product's intelligence.

**Public demo** (`frontend/demo.html` → `src/demo/`, `npm run build:demo` → `dist-demo/`): the
same `SignalFeedView`, read-only, from static snapshots (feed, results, allowlisted public
statistics, box scores, upcoming games). It mounts no router, auth or API client;
`npm run check:demo-bundle` enforces that in CI. Dark/light toggle persisted per device.

**Browser verification:** `npm run capture:ui` (hermetic, needs Chrome). The Vite 500 KB chunk
warning still fires in backend mode. Admin sessions fetch the debug feed (~15 MB) only while
`/debug` is open (#436, fixed 2026-12-15).

---

## 7. Profiles & relevance

**Engine:** Preference V2 over **ProfileV2** — scope affinities (sport, competition, team,
player, coach; level −2…+2; source explicit/calibration/learned), event affinities (global or
scoped deltas) and overrides (`always_push`, `never_show`, mute). Visibility comes from four-tier
competition matching (explicit evidence → legacy league → participant inference → membership
reach, the last capped at `feed`) plus closed-league reach for one-club NBA stories (#404,
capped at `feed`, never a push). Precedence: explicit > learned > calibration; scoped beats global.

**Live profiles are DB rows.** Changing seeds does not change them; live changes go through a
reviewed `backend/scripts/apply_*.py` run after a backup.

- **`guy`** (owner): Maccabi TLV basketball +2; EuroLeague, EuroCup, NBA, IBL +1; Hapoel Tel Aviv
  basketball at medium with scoped deltas (#257, applied); ACB/BSL/Greek/LBA/LNB −1; football and
  tennis −1; Deni Avdija and Oded Kattash +1. 66 event affinities: #585 (owner decision
  2026-11-18) removed the −1 on Maccabi `match_result` / `regular_season_result` /
  `match_summary`, so a Maccabi game result is `high_feed`. Maccabi news, interviews, analysis
  and opinion stay `feed` (`scripts/apply_585_maccabi_results_profile.py`). 6 `always_push` (Maccabi
  signing, major signing, negotiation, `club_governance`; NBA star trade; Deni major trade) and
  3 `never_show` (Maccabi pre-match, schedule, generic preview). Owner rules: no injury push
  (2026-11-04), a title is `high_feed` at most (2026-11-06), live coverage is hidden for every profile
  (score updates 2026-11-16; scoreless live headlines and Sport5 "לחצו למעקב" links 2026-12-13), a Maccabi game result is high (4+) but never a push (2026-11-18).
- **`casual_deni_fan`** (demo): Deni Avdija +2 only; pushes on a Deni major trade or relocation.
  Must not drift unintentionally — the gates check it.

**Push discipline:** push needs an explicit `always_push` match, and for signing, negotiation,
`club_governance` and trades also factual severity (a current agreement/completion, a concrete
step, or a completed trade) with the followed scope as a title subject (#192, #229, #618). Notifications are planned once per story
(cluster lineage) ([NOTIFICATIONS.md](NOTIFICATIONS.md)).

**Profile acquisition:** explicit interests ([INTERESTS.md](INTERESTS.md)), interest-aware
calibration ([CALIBRATION_V2.md](CALIBRATION_V2.md)), feedback learning
([FEEDBACK_LEARNING.md](FEEDBACK_LEARNING.md); ≥3 net consistent events, capped ±1, 90-day
half-life, derived at read time). Census calibration (#237) is an offline fourth path. Free-text
preference input was deliberately not built.

**Legacy topic model:** pre-V2 profiles still ship for the rollback engine and the frozen JS
engine; `docs/fixtures/profile_parity.json` pins them and drift tests enforce it.

---

## 8. Classification

Rules first, always; the LLM is gated (force-called on unknown sport, ambiguous club or low
confidence; skipped when rules are strong), and its proposals pass merge guardrails and semantic
event evidence. Specific event types need positive evidence; `news` is abstention. Contracts:
[ARTICLE_FACTS.md](ARTICLE_FACTS.md), [LLM_CLASSIFICATION.md](LLM_CLASSIFICATION.md), and the
numbered rule changelog [RSS_QUALITY_GUARDRAILS.md](RSS_QUALITY_GUARDRAILS.md).

**Structural limits (measured, not fixed):**
- **Person coverage:** besides 3 NBA players, only Maccabi and Hapoel Tel Aviv people are
  registered (#259); the roster is season data (#377).
- **Cross-sport clubs** (#194): `מכבי תל אביב`, `הפועל ת"א` without sport evidence stay
  `sport=unknown`; an LLM-proposed club survives only with explicit or corroborated basketball
  evidence (#61, #345).
- **`news` with no competition** dominates false hides (census #2: 71 of 76).
- **LLM failure with no sport** stays hidden (#409, owner decision); counted per run as
  `rules_fallback_unknown_sport`.
- Open classification issues: #380, #381, #382, #387, #388, #401, #403, #405, #408, #418, #441,
  #619 (handball reports stored as basketball/IBL/title_win).

**Story clustering (rule version 9, 2026-12-13).** Deterministic, contract
[CLUSTERING.md](CLUSTERING.md). Besides the lexical tiers A/B/C and the person-anchor rescue (N,
not for `news` or results), three narrow rescues now merge stories that every outlet words
differently, each whole-corpus reviewed edge by edge before merge:
- **tier H** (`news`): the same registered person headlined in both titles, a selection or
  ranking marker in both (נבחר, חמישיית, מצטייני, דירוג, טופ, מקום, מרוץ…), a shared context word
  (prefix-insensitive), within 6 h. 20 edges on the corpus, all true.
- **tier G** (results): the same result state, exactly the same two clubs on both sides, no third
  club or other club's player in the titles, both titles report the result (outside quotes and
  "למרות ההפסד"), agreeing title scorelines. 48 edges, all the same game.
- Result states no longer read the deal-reversal markers ("קרסה" in a game report).
Live coverage is hidden from every feed (`is_live_coverage`: score tickers, titles opening "חי,"/"חי:",
Sport5 "לחצו למעקב" links); it never reaches clustering's output.

---

## 9. Quality measurement

| Instrument | What | How |
|---|---|---|
| **Census gate** (#254) | 804 census #2 owner ratings, directional checks (shown precision, feed+ recall, push precision/recall/volume, ≥2-notch gaps, Deni drift). Two baselines: `stored` facts (relevance/profile changes) and `--facts rerun` (rules-only, for classifier/taxonomy changes) | `cd backend; .venv\Scripts\python scripts/feed_ground_truth.py gate --census [--facts rerun]`. Baselines in `docs/qa/census_gate*_baseline.json`; regenerate only after a reviewed delta ([RELEVANCE_CONTRACT.md](RELEVANCE_CONTRACT.md) §Quality gate) |
| **N05 gate** | 282 ratings on the frozen July corpus | `scripts/feed_ground_truth.py gate` ([qa/N05_FEED_GROUND_TRUTH.md](qa/N05_FEED_GROUND_TRUTH.md)) |
| Census #2 | 804 articles, all owner-rated | [qa/CENSUS_2026-10.md](qa/CENSUS_2026-10.md) |
| Census #3 | 300 articles (#241); fit half reviewed (n=150: precision 90%, feed+ recall 74%); held-out half **sealed** — when to open it is #426 | [qa/CENSUS_3_2026-11.md](qa/CENSUS_3_2026-11.md) |
| Rerun diff | in-memory rules-only rerun of the corpus vs ratings | `scripts/corpus_rerun_diff.py snapshot / compare` |

Binding lessons: read recall and shown precision separately; owner ratings carry about one notch
of noise, so re-rate large gaps before acting and never calibrate on n<5 or without a held-out
half; **never run a blanket rules-only backfill** — stored rows change only through targeted,
reviewed, backed-up correction scripts. Skills: `signal-real-data-qa`, `signal-quality-eval`.

---

## 10. Known limitations & risks

- **No alerting.** The containers restart on crash and at boot, but nothing tells the owner when
  ingestion stops; the dead-man check (healthchecks.io) is #634. The feed shows when it was last
  updated (#249), which is a signal, not an alert.
- **No off-host backup yet.** One host, one SQLite file. Each deploy takes a verified local copy;
  the nightly encrypted B2 backup is implemented but disabled until #639 (a writeFiles-only key)
  and a classic age recipient. Until then the PC's frozen cutover snapshot is the only copy off
  the host, and it does not hold anything ingested since 2026-12-15 01:33Z.
- **No email** from the host (SMTP not configured, #333): password reset cannot be delivered.
- **Unofficial results APIs.** ESPN works only through `site.web.api.espn.com` from the host
  (#635); the NBA's own CDN and stats APIs refuse it.
- **Telegram off**, so push stories reach nobody (#251).
- **No real usage** to train or validate the learning loop (milestone 10).
- **Recall:** roughly one wanted story in four is still hidden (census gate feed+ recall ≈ 74%);
  push recall is low (mostly institutional Maccabi news).
- **Platform debt:** no migration history (#198); signup/login abuse protection is a gate before
  widening access (#200); React 18 (#428; the FastAPI cap was lifted 2026-11-17, audit L9). See
  [../AUDIT_REPORT.md](../AUDIT_REPORT.md) for the 2026-11-17 audit.
- **Local worktree sprawl** on the owner's PC (40+ old worktrees) — housekeeping, not product.
- **Hosting plan doc** ([HOSTING_PLAN.md](HOSTING_PLAN.md)) is the pre-decision proposal; what was
  built and runs is [DEPLOYMENT.md](DEPLOYMENT.md).

---

## 11. Open work (GitHub, 2026-12-15)

- **M13 Off the owner's machine (finish the cutover):** #269 acceptance (48 h without a cycle gap
  over 15 min, running since 2026-12-15 01:34Z; one nightly off-host backup; docs done), which
  needs **#639** (owner: B2 writeFiles-only key through the master key, classic age recipient)
  → #266 backup + restore drill; #634 dead-man alert (#268 provisioning closed 2026-12-15);
  #262 hosted-model evaluation, #270 dev snapshots, #200 abuse gate, #319, #333 SMTP,
  #335 Google QA (the tailnet redirect URI is registered in the Google OAuth client, owner
  2026-12-15).
- **M17 One story, one card:** #508, #584, #608, #627–#631 (missed duplicates; week scan in the
  milestone's evidence).
- **Feed quality:** #619 handball misclassification; #583 census gate red.
- **M10 Live Pilot:** #22 PWA install, #251 Telegram (push precision fixed by #618), #252 pilot
  report, #253 owner acceptance, #364 clustering over-merges, #527.
- **M11 Census #3:** #423 follow-ups, #426 (owner decision: when to open the held-out half).
- **M16 Feed with life:** #590–#598 (team mark shipped; #602 open).
- **Unmilestoned:** feed UX (#484, #411), dependency upgrades (#428 and the Dependabot PRs
  #609–#614), #633 (tests reach api.one.co.il live), and the classification issues in §8.

---

## 12. Running and checking

Setup and commands: [../CLAUDE.md](../CLAUDE.md) §Commands, [../backend/README.md](../backend/README.md),
[../frontend/README.md](../frontend/README.md).

- **Live runtime = the host** ([DEPLOYMENT.md](DEPLOYMENT.md) §18). From the PC over Tailscale:
  `ssh -i ~/.ssh/signal_deploy deploy@<host> status` (also `validate|stage|deploy <sha>`,
  `unstage`, `rollback`);
  admin shell `ssh -i ~/.ssh/signal_admin ubuntu@<host>`. A release: merge → run
  `publish-images.yml` on `main` → `stage <sha>` → the owner checks the demo → `deploy <sha>`
  ([DEPLOYMENT.md](DEPLOYMENT.md) §10).
- **Host scripts and timers** (`/opt/signal/deploy`): after a merge that touches `deploy/`, refresh
  with `git -C /root/signal-src pull` then `sudo bash /root/signal-src/deploy/host/bootstrap.sh
  --admin-user ubuntu` (a locked host stays locked).
- **Read the live DB** only read-only, through a one-off container:
  `docker compose run --rm -T --no-deps api python …` with `sqlite3` `mode=ro`.
- **The PC's worker is retired:** `scripts\worker.ps1` must not start it (one writer). Its local
  corpus is the frozen cutover copy.
- **Environments (owner decision, 2026-12-15):** production = the host. The public demo is the
  GET-only staging view: new releases go there first, production only after the owner has
  looked; fresh data on request ([DEPLOYMENT.md](DEPLOYMENT.md) §10, §17). Development =
  the PC on a copy of the corpus, refreshed from a host backup **on the owner's request** (no
  scheduled dev snapshots for now, #270). Dev and prod share the API keys at the current scale.
- **Preview a branch locally:** `scripts\preview.ps1 -Worktree <path>` copies the PC's (frozen)
  corpus into the worktree and starts an isolated API (:8010) and web app (:5180) with
  `DEPLOY_ENV=dev`, no scheduler, no LLM, and provider calls answering 503.
- **Remote development:** `scripts/dev.sh` and `.devcontainer/` (`DEPLOY_ENV=dev`, empty DB);
  CI-exercised, no codespace created yet.
- **Corpus safety:** the live corpus is on the host. Back up before any write (the deploy script does;
  by hand `backup_db.py` inside a one-off container), corrections through id-listed, dry-run-default
  scripts only. On the PC, `backend/data/signal_sports.db` is the frozen pre-cutover copy and the
  rollback point: never delete it; work on copies (`DATABASE_URL=sqlite:///./data/<copy>.db`).
- **Demo publish:** on the host, `signal-demo.timer` (hourly); now: `sudo systemctl start
  signal-demo.service`; log: `journalctl -u signal-demo`.
- **Worker restart:** the deploy script recreates it and waits for a cycle; by hand, between
  cycles only (lease free); never clear the lease by hand.

---

## 13. Milestone history

| # | Milestone | Closed | Delivered | Contract |
|---|---|---|---|---|
| — | Base44 prototype → backend | 2026-06/07 | FastAPI + SQLite, RSS, Sport5 scraping, rules + LLM classification | — |
| 1 | Signal Intelligence Architecture v2 | 2026-07-08 | Taxonomy, ArticleFacts, event evidence, visibility tiers, Preference V2, Calibration V2, feedback learning | RELEVANCE_CONTRACT and layer docs |
| 2 | User Platform | 2026-07-10 | Accounts, cookie sessions, `/api/me/*`, fail-closed admin, onboarding | USER_PLATFORM |
| 3 | Classification & Feed Reliability | 2026-10-10 | Champion semantics, LLM-echo provenance, golden suite | RSS_QUALITY_GUARDRAILS |
| 4 | Explicit Interests & Onboarding v2 | 2026-07-11 | Follow/Star interests, catalog, calibration dataset v3 | INTERESTS |
| — | Corpus wipe and guard (#106) | 2026-07-12 | Target-database guard after a dev reset destroyed the corpus | `app/db/corpus_protection.py` |
| 5 | Real Story Clustering v1 | 2026-07-14 | Deterministic cross-source clustering | CLUSTERING |
| 6 | Feed De-duplication & Clustering Activation | 2026-07-18 | Story anchors, republish handling, activation with 0 over-merges | CLUSTERING |
| 7 | Automated Ingestion & Telegram Pilot | 2026-07-18 | Dedicated worker, durable lease, notification outbox, Telegram | SCHEDULER, NOTIFICATIONS |
| — | Feed freshness (36h) | 2026-07-18 | One freshness predicate for feed, clusters, push | FEED_FRESHNESS |
| — | Orbit frontend | 2026-07-31 | Consumer UI, superseded by milestone 15 | [archive](archive/frontend-concepts/orbit/README.md) |
| — | Personalized results (#178) | 2026-08-23 | Results page from the same follows | RESULTS |
| — | Repository audit (#186) | 2026-09-05 | Reliability fixes; debt filed as #196–#200 | [audits/2026-09-05.md](audits/2026-09-05.md) |
| 8 | Feed Quality — Recall & Push (N05) | 2026-09-16 | 282-rating ground truth and gate; push precision 41%→100%; LLM cost −45% | qa/N05_* |
| 9 | Census #2 & Classification Truth | 2026-10-10 | Census #2 (804); title-local events; Israeli cups; `club_governance` | qa/CENSUS_2026-10 |
| — | Census calibration (#237) + QA tooling | 2026-10-12 | Live-profile calibration with held-out check | PREFERENCE_MODEL_V2 |
| — | Hosted-stack repository prep (M13 part) | 2026-10-13 → 10-29 | Images, Compose, safety guards, backups, deploy tooling, Postgres groundwork — CI only | DEPLOYMENT |
| — | Auth track | 2026-10-21 | Email verification, Google sign-in, password reset, auto-link | USER_PLATFORM |
| — | Groq interim LLM | 2026-10-25 | Bake-off; production off Ollama onto `gpt-oss-20b` | qa/LLM_BAKEOFF_2026-10-25 |
| 12 | Israeli-basketball recall | 2026-11-01 | Maccabi/Hapoel TLV people (#259), Hapoel for Guy (#257), ONE enabled (#258) | TAXONOMY, PREFERENCE_MODEL_V2 |
| 14 | Implicit state machine fixes | 2026-11-08 | Scheduler takeover, notification claims, calibration clears, results never regress (#444–#450) | SCHEDULER, NOTIFICATIONS, RESULTS |
| — | Public demo (#458) | 2026-11-11 | Read-only Firebase demo of guy's feed, hourly | DEPLOYMENT §17 |
| 15 | New consumer UI (#461–#513) | merged 2026-11-15 (milestone still open) | Signal UI, filters, merged preferences, results redesign | FRONTEND_DESIGN_SYSTEM |
| — | Results providers & detail (#517–#538) | 2026-11-15/16 | ESPN, EuroLeague, Winner, Bamboo; health/fallback; box scores; demo results | RESULTS |
| — | Feed correctness from owner reports (2026-12-13) | 2026-12-13 | Trade pushes need a completed trade (#618/#621); clustering tiers H (honour, ranking; #622, #623) and G (same game; #624); live coverage hidden (#625); two reviewed row corrections | RELEVANCE_CONTRACT, CLUSTERING, RSS_QUALITY_GUARDRAILS §27–28 |
| — | Cutover to the host (#268, #269; M13 still open) | 2026-12-15 | OVH VPS, locked to Tailscale; real corpus moved with matching hash and counts; worker, API, web and the hourly demo publish on the host (#636); phone fixes #640–#642 (#436); ESPN host #635; docs #643 | DEPLOYMENT §18 |
