# Reader API

A read-only way for **one** external application of the owner to use what Signal already collected:
schedules, results and classified articles (#695). Code: `backend/app/api/routes_reader.py`; gate:
`require_reader` in `backend/app/core/security_deps.py`. Off by default.

## Rules

- **Read only.** GET routes over stored rows. No provider or model is called and nothing is written.
- **Its own credential.** `Authorization: Bearer <token>`. Signal keeps only the token's SHA-256, in
  `READER_TOKEN_SHA256`. Empty means off: the routes answer 404. The token opens nothing else, and no user
  session, the admin's included, opens these routes.
- **Not on the public name.** The Caddyfile hides every `/api` path it does not list
  (`tests/test_public_proxy_policy.py`).
- **Nothing personal.** No profile, decision, score, rating, feedback or classification trace.
- **Independent.** Signal does not know whether a client exists. A client must work when Signal does not answer.
- **Bounded.** One request at a time and 60 a minute, otherwise 429 with `Retry-After`; windows and limits below.

## `GET /api/reader/games`

| Parameter | Default | Meaning |
|---|---|---|
| `competition` | all | `comp:*` id, up to 10, repeatable. Exact: `comp:ibl` is the league only; the cups are `comp:winner_cup` and `comp:il_super_cup` |
| `team` | any | `team:*` id |
| `days_back`, `days_ahead` | 2, 7 | 0 to 14 each |
| `limit` | 100 | Up to 200. The games nearest to now are kept |

Games by start time, from the provider that currently serves each competition, with the same fallback the app
uses when a provider goes stale. `source` and `synced_at` say where a row came from and when it was last
refreshed. `overdue: true` means the game started more than four hours ago and no result is stored: the result
is unknown, not "not played".

`time_known: false` means the source gave no hour. `start_time` is then a placeholder: only its date, in
Israel time, is meaningful, and `overdue` is never true. It is read from the stored midnight, so a TheSportsDB
game that really starts at 00:00 UTC is also reported as unknown. EuroLeague and EuroCup hours that the league
has not confirmed are not marked: that flag is not stored.

A stored game without a readable start time is left out.

An empty `games` list means "no games" only if the data is there:

- `results_enabled: false`: results are switched off; `competitions` and `games` are empty.
- `competitions`: those asked for, or every collected one, each with `id`, `he`, `en`, `source` and
  `last_success_at`, when that provider last answered for it. `null` means never: there is no data. An old time
  means the list may be out of date.

EuroLeague and EuroCup games from the league's own source (`euroleague`) are never `live`: they stay
`scheduled` until the result is in.

## `GET /api/reader/articles`

| Parameter | Default | Meaning |
|---|---|---|
| `competition` | all | `comp:*` id, up to 10, repeatable |
| `entity` | any | `team:*`, `player:*` or `coach:*` id |
| `sport` | any | `basketball`, `football`, ... |
| `hours` | 36 | 1 to 168 |
| `limit` | 20 | Up to 50; `more` counts the stories left out |

Newest first, one entry per story cluster, with the story's other articles in `also_in`. The classification
can be wrong or missing: an article without a recognized entity or competition is not found by that filter.
Title and subtitle are the source's own, except that the title of an article in another language is a Hebrew
translation when translation is on (`language` is the original's). Link to the article and do not copy it.

## Turning it on

1. `python3 -c "import secrets,hashlib; t=secrets.token_urlsafe(32); print(t, hashlib.sha256(t.encode()).hexdigest())"`
2. Put the hash in `READER_TOKEN_SHA256` in the host's `/etc/signal/prod.env`, the token in the client's own
   settings, and recreate the `api` container. A host set up before this feature has no such line: add
   `READER_TOKEN_SHA256=` first, since `set-secret.sh` only fills a key that is already listed. An empty
   value turns it off again; a new pair replaces the old one.
3. Give the client a private path to `/api/reader/` only. A container on the same host cannot use the
   Tailscale address or the loopback port, so this needs a small internal Docker network. Do not put `web` or
   `api` on it: that opens the whole API to the client, and the client to a public-facing container. Use a small
   relay that forwards only these GET routes. That is a deployment change with its own approval, not part of
   this feature.
