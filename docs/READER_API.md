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
- **Bounded.** 60 requests a minute; windows and limits below.

## `GET /api/reader/games`

| Parameter | Default | Meaning |
|---|---|---|
| `competition` | all | `comp:*` id, up to 10, repeatable |
| `team` | any | `team:*` id |
| `days_back`, `days_ahead` | 2, 7 | 0 to 14 each |
| `limit` | 100 | Up to 200. The games nearest to now are kept |

Games by start time, from the provider that currently serves each competition. `source` and `synced_at` say
where a row came from and when it was last refreshed. `overdue: true` means the game started more than four
hours ago and no result is stored: the result is unknown, not "not played".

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
Title and subtitle are the source's own; link to the article and do not copy it.

## Turning it on

1. `python3 -c "import secrets,hashlib; t=secrets.token_urlsafe(32); print(t, hashlib.sha256(t.encode()).hexdigest())"`
2. Put the hash in `READER_TOKEN_SHA256` in the host's `signal.env`, the token in the client's own settings,
   and recreate the `api` container. An empty value turns it off again; a new pair replaces the old one.
3. Give the client a private path to the `web` container. A container on the same host cannot use the
   Tailscale address or the loopback port, so this needs a small Docker network shared by the two. That is a
   deployment change with its own approval, not part of this feature.
