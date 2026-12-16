# Owner analytics

**Status:** milestone "Owner analytics — know what every reader does" (#673–#676).
Recording (#673), the people dashboard (#674), the overview (#675) and the daily summary
email (#676) are implemented.

Purpose: during the private beta the owner wants to know, per person, what every reader
does in the app: is the feed good for them, and what do they actually care about. This is
measurement, not product logic: nothing here changes a feed decision.

## Owner decisions (2026-12-16)

- Per-person detail (the beta readers are people the owner knows), viewed at least daily.
- Built in-house; data stays on the host. **No screen recording or session replay** and no
  third-party analytics (the owner: crosses privacy).
- Readers are told: one line under the sign-in / sign-up buttons (`PrivacyNote`) linking a
  short Hebrew privacy page (`/privacy`, `frontend/src/pages/Privacy.jsx`).
- Only admins see the data.

## What is recorded

| Source | Where | Since |
|---|---|---|
| Account lifecycle: signup, approval, onboarding, interests, last login | `users`, `user_identities` | always |
| Sign-ins (each login is a session row), last session ping (hourly) | `auth_sessions` | always |
| Feed loads per Israel day | `usage_days` (#250) | 2026-10 |
| Article opens and feedback buttons, with the decision at click time | `feedback_events` (`article_opened` is passive, never learning evidence) | always |
| App visits, screens, card impressions, opens with position, active time, device | `analytics_sessions`, `analytics_events` (#673) | 2026-12-16 deploy |
| Follow changes (added / removed targets, via interests, profile or calibration), results players | `analytics_events` with no session (server-side) | #673 |

### Visits (`analytics_sessions`)

One row per tab life (`sessionStorage` id, random, client generated). Device class, OS family
and browser family are parsed from the User-Agent when the visit is created
(`app/services/analytics.py::parse_user_agent`); **the raw header and the IP are never
stored**. Also: installed-to-home-screen flag, screen size, referrer host (another site's
host only), event count, active seconds (sum of heartbeats), deepest feed card seen.

### Events (`analytics_events`)

Allow-listed types; anything else is dropped. Props are clamped and stripped server-side.

| Type | Fields |
|---|---|
| `session_start` | `screen`, `standalone`, `referrer` |
| `screen_view` | `path` (no query string or hash) |
| `impression` | `article_id`; `pos`, `decision`, `section`. Half the card on screen; once per article per visit |
| `article_open` | `article_id`; `pos`, `decision`, `section` (`member` = a cluster member link) |
| `heartbeat` | `s`: visible seconds since the last one (≤ 60) |
| `feed_filter` | `filters`: the pill ids now selected |
| `more_shown` | `section` |
| `results_game`, `results_tab` | `game` / `tab` |
| `follows_changed` (server) | `via`, `added`, `removed` (target ids) |
| `results_players_changed` (server) | `players` |

`pos` is the card's 1-based order among the page's cards; `section` is the feed layout
block (`lead`, `important`, `stream`, `latest`, `brief`, `member`).

## How it is sent

`frontend/src/analytics/tracker.js`, started by the product shell (`useAnalytics`) only
when `analyticsEnabled` (backend mode and the reader's own session, never an admin
view-as, so the owner's own browsing is not recorded). Never imported by the public demo
(the demo bundle guard forbids its `/api/` path). Events queue in memory and leave in
batches to `POST /api/me/analytics/events` every 15 s, when 30 are queued, on an article
click and when the page is hidden (`keepalive`). Card facts come from `data-aid` /
`data-decision` on the feed's links (`SignalFeedView`).

The endpoint (`require_user`, public on the proxy like every `/api/me/*`) answers 204 even
when it drops events: a measurement never fails the app. Limits: 100 events per batch,
5000 per visit; a visit id owned by another user keeps nothing; client timestamps older
than 24 h or in the future fall back to the server clock.

## The dashboard (console → **נתונים**, `/analytics`)

Admin only: console route (`RequireOpsRole`) and `require_admin` on the API
(`app/api/routes_admin.py`), open on the public name like the other admin screens
(`deploy/caddy/Caddyfile`). Read-only; built by `app/services/owner_analytics.py`. The period
(`?d=1|7|30|90`) bounds every number; `?u=<user id>` opens one person.

**People** (`GET /api/admin/analytics/people?days=N`): one row per account (demo profiles
excluded), most recently active first: last activity, active days (visits, feed loads and
feedback by Israel day), visits, active time, opens / impressions and open rate, positive /
negative feedback, deepest card, last device, and impressions / opens per decision level.
Opens are counted from `feedback_events` (`article_opened`, available since day one);
impressions exist only since #673, so an open rate is shown only when there were impressions.

**One person** (`GET /api/admin/analytics/people/{id}?days=N`):
- tiles: the numbers above;
- activity by day: active minutes and opened articles (two single-series bar charts);
- open rate per decision level ("is the feed right for them?": `high_feed` should be opened
  more than `feed` and `low_feed`);
- interests: what they open by team/player, source, sport and competition, marked ★ when
  followed, plus follows they never opened;
- timeline, newest first, grouped by Israel day: signup, approval, onboarding and interests
  completion, each sign-in (device from the session's User-Agent, parsed on read), follow
  changes, every visit with its steps (screens, opens with card position / section / decision,
  filters, "more", results games) and a summary of impressions and active time, feedback
  buttons with the article, and — for days before #673 — the day's feed-load count. An open
  inside a tracked visit is shown once (as a visit step).

**Overview** (tab "סקירה כללית", `GET /api/admin/analytics/overview?days=N`), all readers
together (demo profiles excluded), refreshed every minute while open:
- **live**: visits with an event in the last 5 minutes (who, current screen, since when) and
  the last hour's readers and opens;
- **KPIs** with the same-length previous period: active readers / readers, visits, active
  time, new signups, opens, open rate, positive and negative feedback;
- **daily series**: active readers, visits, opens, active minutes (one chart each, no dual axis);
- **funnel** (all time): signed up → approved → onboarded → opened the feed → came back on
  another day → active 5+ days, with who stopped before each step;
- **retention**: signup-week cohorts (Sunday weeks, Israel time), share active in each later week;
- **heatmap**: weekday × hour (Israel time) of visit starts and article opens (before #673,
  the day's first feed load);
- **feed quality**: open rate per decision level and per feed section, scroll depth (deepest
  card per visit), the latest negative feedback with the article and its decision, stories
  shown most and never opened, and the most opened teams/players, sources, sports, competitions;
- **devices**: device class, OS, browser of each reader's latest visit; installed count.

## Daily summary email (#676)

`app/services/owner_digest.py`, called by the worker after every cycle (`app/worker.py`).
Off while `OWNER_DIGEST_TO` is empty (comma-separated recipients, set on the host in
`/etc/signal/prod.env`; template `deploy/signal.env.example`). From `OWNER_DIGEST_HOUR`
(default 8) Israel time it sends a Hebrew summary of **yesterday** (Israel day): the numbers,
each active reader (visits or feed loads, minutes, opens with the article titles, feedback,
device), new signups, pending approvals, quiet readers (active before, nothing for 3+ days,
or approved but onboarding not completed), negative feedback, and a link to
`APP_PUBLIC_URL/analytics`. One row per day in `owner_digests` makes it once-only; a failed
delivery is retried on later cycles up to 3 times; no configured mailer is recorded and not
retried. It never raises into the cycle.

## Retention and deletion

Kept for the beta (no retention job). Deleting an account deletes its `usage_days`,
`analytics_sessions` and `analytics_events` with the rest of its rows
(`auth_service._delete_cascade`).

## Tests

`backend/tests/test_analytics_recording.py`, `test_owner_analytics.py`, `test_owner_digest.py`,
`frontend/src/analytics/tracker.test.js`, `frontend/src/pages/Analytics*.test.jsx`,
`frontend/src/pages/Privacy.test.jsx`; route gates in `tests/test_authz_inventory.py`.
