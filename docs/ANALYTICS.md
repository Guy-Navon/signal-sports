# Owner analytics

**Status:** milestone "Owner analytics — know what every reader does" (#673–#676).
Recording (#673) is implemented; the dashboard (#674, #675) and the daily email (#676)
are described here as they land.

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

## Retention and deletion

Kept for the beta (no retention job). Deleting an account deletes its `usage_days`,
`analytics_sessions` and `analytics_events` with the rest of its rows
(`auth_service._delete_cascade`).

## Tests

`backend/tests/test_analytics_recording.py`, `frontend/src/analytics/tracker.test.js`,
`frontend/src/pages/Privacy.test.jsx`; route gates in `tests/test_authz_inventory.py`.
