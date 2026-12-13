# Preference Model V2 — Affinity Scorer (issue #32)

**2026-10-30 - Hapoel Tel Aviv basketball for Guy (#257).** The owner decided on 2026-10-26
that `feed` is the baseline for Hapoel Tel Aviv basketball coverage in Guy's profile, with
`high_feed` where justified. The decision applies to his profile only. Before, Guy reached Hapoel
only through `comp:ibl` / `comp:euroleague` membership reach. That reach is limited to
team-anchored events, so club news with no competition evidence was hidden. Seed entries:
`team:hapoel_tlv_bb` at medium (0), plus Hapoel-scoped deltas `news +2` and `match_result`,
`interview`, `analysis`, `opinion`, `club_governance +1`. The scoped deltas fire only when the
Hapoel follow is the base, which means no followed competition matched. Club news is
low-importance in the corpus (−1), which is why news gets +2: base 1 + 2 − 1 lands at `feed`,
the same level as Maccabi news. Medium-importance news reaches `high_feed`. A high (+1) follow
was rejected: the entity boost would move 84 competition-matched Hapoel stories from `feed`
to `high_feed`, and the owner rated most of them `feed`. A related engine change: membership-ceiling
backing now needs level ≥ +1, the same threshold as the boost (step 6). Otherwise the medium follow
would have lifted the ceiling on 14 Hapoel transfer stories, golden C9 among them, which the owner
pinned at `feed`. Real-corpus diff (3,785 articles): Guy 46 hidden → `feed` and 1 → `high_feed`.
Push 16 → 16. Every other profile has 0 flips. Persisted with `scripts/apply_257_hapoel_profile.py`
(applied to the live `guy` row; verified 2026-11-17: Hapoel follow present, 69 event affinities).
Legacy topics are unchanged, so the `PREFERENCE_ENGINE=legacy` rollback does not include #257.
An interests-page save that leaves the Hapoel follow as shown keeps its medium level
([INTERESTS.md](INTERESTS.md), off-tier managed levels).

**2026-10-12 - First census calibration (#237).** Two owner-approved explicit entries
in Guy's profile: `team:maccabi_tlv_bb × candidate = -1` (Maccabi speculation: high_feed
-> feed) and `comp:euroleague × news = +1` (general EuroLeague stories: low_feed -> feed).
Method: census #2 after the owner's blind review of the 58 largest disagreements, split
into seeded fit and held-out halves. Only biases found on the fit half and confirmed on
the held-out half were proposed. Held-out exact went 324 -> 333 of 402, and 17 of 18 flips
moved closer to the owner's rating. Shown precision, recall and push did not change. A
third candidate (`comp:ibl × match_result = -1`) was dropped: its signal was mixed (5
closer, 3 further). Persisted via `scripts/apply_237_profile_calibration.py`. The fit/held-out
analysis is reproducible with `scripts/census_calibration_fit.py` (read-only; `--candidate` scores
a proposed change on both halves).
[Census review and method](qa/CENSUS_2026-10.md).

**2026-12-13 - Trade push evidence (#618).** With attention present, `major_trade` and
`star_trade` overrides also need `attention.development == "completed_trade"` and, for
team/player scopes, the target in `attention.subject_entity_ids` (a person named only after
"של" is not a subject). Stored trade rows carry `other_event` and so do not push.

**2026-09-11 - Additional push evidence (#192).** Step 8 remains the only path
to push. When `classification_trace.attention` is present, signing,
major_signing, negotiation and injury overrides additionally require a current
agreement/completion, imminent renewal or injury, plus the target's factual
subject ID for team/player scopes. Missing historical metadata preserves the
legacy override behavior; refreshed rows and future ingestion carry evidence.
Relocation player overrides always require `event.subject_entity_ids`.
Existing analysis/interview affinities now receive positively classified events.
[Measured rollout and limitations](qa/N05_FEED_QUALITY_IMPLEMENTATION.md).

**Status: ACTIVE.** `GET /api/feed` is served by the v2 engine since
2026-07-08 (post-shadow-checkpoint flip). Rollback path:
`PREFERENCE_ENGINE=legacy` env var — the legacy topic engine remains fully
functional and tested. The JS engine (`frontend/src/engine/relevanceEngine.js`)
is **frozen** at its pre-v2 feature set (local/demo mode only) and receives
no port, by explicit architecture decision.

## The model (`app/models/profile_v2.py`)

`ProfileV2` is a JSON payload on the profiles row (`profile_v2` column, soft
migration), coexisting with legacy `topics`:

- **`scope_affinities`** — graded interest per scope:
  `{scope: sport|competition|team|player, target_id, level, source,
  evidence_count, updated_at}`. Levels: exclude(-2), low(-1), medium(0),
  high(+1), very_high(+2). Targets are canonical taxonomy ids (`comp:*`,
  `team:*`, `player:*`/`coach:*`) or bare sport names — validated.
- **`event_affinities`** — `{scope_ref|null, event_type, delta -2..+2}`.
  A scoped entry beats the global one; event aliases are honored.
- **`overrides`** — `{kind: mute|never_show|always_push, scope, target_id,
  event_type?}`. Explicit-only. **Exact event match — no alias widening**
  (shadow analysis caught the alias map turning NBA `major_trade` into a
  `star_trade` push).

**Provenance contract:** for a duplicate (scope, target), the signal
hierarchy (#34) is **explicit > learned > calibration** — a learned entry
never overrides an explicit one, and repeated real-feed feedback refines
synthetic calibration answers (`effective_scope_affinities()`; the same
authority resolution applies to duplicate event affinities in the scorer).

## Writers of the model

The scorer never cares WHO wrote an entry — provenance is data. Writers:

- **Explicit interests** (issue #77, `docs/INTERESTS.md`): the Follow/Star
  acquisition surface writes `source="explicit"` scope affinities (levels
  0..+2 via the kind-sensitive tier mapping) and global explicit event
  deltas (preset expansion). It manages ONLY that subset — negative
  explicit levels, scoped explicit deltas, overrides, and everything
  calibration/learned stay untouched on every PUT.
- **Calibration** (issue #33): `source="calibration"` scope/event entries;
  re-apply replaces only calibration-sourced entries.
- **Learning** (issue #34): `source="learned"` entries derived at read time
  from the feedback event log; never persisted into the profile row.

## The scorer (`app/services/preference_engine.py`)

Layered, monotonic by construction; every step emits a structured
contribution `{step, scope, effect, detail}` plus a Hebrew reasoning line:

1. **Hard constraints** — disabled/muted sources, live coverage
   (`live_score_update`, `app/classification/live_score.py::is_live_coverage`; owner rule
   2026-11-16, widened 2026-12-13 to live coverage without a score: a title that opens with
   "חי," / "חי:" or invites to follow live, "לחצו למעקב"; broadcast announcements stay),
   legacy muted_topics, `mute`/`never_show` overrides. Absolute.
2. **Base visibility** — best matching followed scope. Matching **reuses the
   visibility layer** instead of re-deriving it: competition scopes call
   `relevance_engine.match_competition_names()` (the four-tier #29/#40
   machinery — explicit / legacy / participant_inference / membership, same
   match_kind vocabulary); team/player scopes use the entity_ids-first
   identity contract (with the sport-compatibility guard); sport scopes use
   `article.sport`. Base points: very_high→3, high→2, medium→1, low→0.
   **Max points win** (adding an affinity never lowers a decision, with the one
   closed-league exception below); ties
   break toward the broader scope so a followed entity inside a followed
   broad scope reads as base + boost. An **exclude** hides unless a strictly
   more specific matched affinity is non-exclude (team follow beats sport
   exclude; team exclude beats competition follow). **When no competition,
   team or player scope matched**, competition scopes are retried with
   closed-league reach (#404, `RELEVANCE_VISIBILITY_CONTRACT.md` tier 5): a game
   story about one NBA club that never names the NBA reaches a followed NBA as a
   `membership` match. A sport match does not block the retry (calibration writes
   a `sport:basketball` entry for every profile, and the interests page writes
   sport follows at 0). A matched team or player does, so the retry never adds
   an NBA base plus an entity boost to a story the user already sees.
   **A rescued story never pushes:** if the story pushes without the rescue, that
   scoring is returned unchanged; otherwise every `always_push` is withheld
   (trace `override … withheld always_push:closed_league_rescue`).
   Competition `mute`/`never_show` do match through closed-league reach, on every
   story. **Monotonicity exception:** a medium or low (0/−1) follow of the club
   itself blocks the retry, so adding `team:san_antonio_spurs` at 0 to Guy turns
   an unnamed Spurs game from `feed` into `low_feed`.
3. **Entity boost** — +1 when base came from a competition/sport scope and a
   followed (level ≥ +1) team/player is on the article.
4. **Event delta** — scoped-then-global lookup, aliases honored.
5. **Importance** — very_high **+1 only when score ≥ 1** (importance
   modulates within legitimate visibility, it never creates it — without
   this gate every very_high World Cup story leaked to low_feed through
   Guy's low-interest football scope); low/very_low −1.
6. **Membership ceiling** — a base matched via diffuse `membership` reach
   with no followed-entity backing (a matched team/player at level ≥ +1,
   #257) caps at feed (legacy #29 parity);
   `participant_inference` and `explicit` are never capped.
7. **Threshold** — ≤0 hidden, 1 low_feed, 2 feed, ≥3 high_feed.
8. **always_push overrides** — **the only path to push**. Fire when the
   target matches the article and nothing above hid it. No boost, delta, or
   importance combination can reach push.

`matched_topic` on v2 results is the **canonical scope id**
(`team:maccabi_tlv_bb`, `comp:euroleague`), not the legacy topic_id — three
old API tests were updated accordingly at the flip.

## Surfaces

- `GET /api/debug/shadow/{user_id}` — both engines score every article;
  returns agreement summary + per-article traces for disagreements.
- `GET /api/feed-engine` — which engine serves the feed.
- `PUT /api/profiles/{user_id}` — the first profile mutation endpoint;
  pydantic validation (levels, target/scope shape, override kinds), path
  user_id authoritative.
- Debug page → "מנוע v2 (shadow)" tab (backend mode) renders the report.
- Seed profiles carry v2 payloads; pre-existing DBs are backfilled on
  startup only when `profile_v2` is NULL (a user-edited profile is never
  overwritten).

## Shadow checkpoint (Fable review, 2026-07-08 — pre-flip)

Real local DB, 241 articles, both demo profiles, after two seed-tuning
iterations driven by the disagreement list:

| Profile | Agreement | Promoted | Demoted | Push legacy/v2 |
|---|---|---|---|---|
| guy | 232/241 (96.3%) | 6 | 3 | 13 / 13 |
| casual_deni_fan | 241/241 (100%) | 0 | 0 | 2 / 2 |

Issues found by the analysis and fixed before the flip:
1. very_high importance created visibility at base-0 scopes (~45 World
   Cup/Wimbledon leaks) → importance gate (layer 5).
2. Maccabi `news` articles rode the very-high base to high_feed (~15) →
   `news` −1 scoped delta in the seed.
3. Event-alias widening let `major_trade` fire the `star_trade` push
   override (2 false pushes) → overrides match exact event types only.

Remaining 9 disagreements — accepted, each explainable:
- 5 promotions low_feed→feed: very_high-importance football `title_win`
  stories (real World Cup titles surface at feed per the product text;
  several are classifier `title_win` false positives — classification
  faults, not preference faults).
- 3 demotions low_feed→hidden: a low-importance Maccabi friendly and two
  low-importance `schedule` items — noise the product wants gone.
- Push discipline: exact parity, both profiles.

## Known deliberate divergences from legacy

- ACB/BSL/Greek/LBA/LNB articles with no matching major-event delta are
  hidden regardless of importance fallback (legacy `high_importance_only`
  gave medium-importance leftovers low_feed) — more selective, per product.
- A Deni signing-type article is visible for the Deni fan (legacy
  `signing: hidden` rule hid it) — judged a legacy bug.
- Low-importance friendlies/schedule items can drop to hidden (legacy
  pinned low_feed).

## Non-goals delivered elsewhere

Calibration inference produces v2 affinities in #33; feedback learning
derives `source="learned"` entries in #34 (never overriding explicit) —
see `docs/FEEDBACK_LEARNING.md`;
observability wrap-up in #35.
