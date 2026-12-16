# Canonical Taxonomy — Entities & Competitions

Part of **Signal Intelligence Architecture v2** (PR 1 — taxonomy foundation).
The taxonomy is the single source of entity truth for both the deterministic
classifier (`backend/app/ingestion/classifier.py`) and the LLM entity
normalizer (`backend/app/classification/entity_normalizer.py`).

Location: `backend/app/taxonomy/`

| Module | Contents |
|---|---|
| `competitions.py` | `Competition(id, sport, kind, display_he, display_en)` — leagues, international club competitions, tournaments. `display_en` equals the legacy `article.league` string. |
| `entities.py` | `TaxonomyEntity` registry — teams, players, coaches with canonical IDs, Hebrew+English aliases, family names, competition memberships. |
| `resolver.py` | `resolve_entities(text, sport_context)` (free-text) and `resolve_mention(raw, sport_context)` (discrete LLM strings). |
| `integrity.py` | `validate_registry()` — data invariants, enforced by `tests/test_taxonomy_integrity.py`. |

## Core rules

1. **Canonical IDs, legacy names.** Every entity has a stable ID (`team:*`,
   `player:*`, `coach:*`) and a `legacy_name` — the display string used across
   `Article.entities`, profiles, and the relevance engine today. PR 1 emits
   legacy names everywhere (zero schema change); IDs become persistable
   article facts in the ArticleFacts PR.
2. **Family names never resolve.** "מכבי", "הפועל", "עירוני", 'בית"ר' (and the
   English forms) are club-family markers, not aliases. A bare family mention
   resolves to **no** team and is recorded as a `family_mention`. This is the
   root fix for Maccabi Ramat Gan / Maccabi Kiryat Gat headlines being
   attributed to Maccabi Tel Aviv. The one narrow use of a family mention is
   `resolve_family_by_opponent()` (#585): the facts stage may keep an
   LLM-proposed club when the title's bare family name has exactly one club
   sharing an international competition with a named opponent
   ([ARTICLE_FACTS.md](ARTICLE_FACTS.md), the #345 exception).
3. **Longest match wins.** All alias occurrences are matched longest-first;
   shorter aliases overlapping an accepted span are discarded, so
   "מכבי רמת גן" can never surface the bare "מכבי" inside it.
   Matching also folds hyphen-class characters (`-` `־` `–` `—`) to spaces on
   both sides (#190), so "הפועל באר-שבע" and "הפועל באר שבע" are one name. The
   fold is length-preserving, which keeps alias span offsets valid for the
   former-affiliation adjacency window.
4. **Cross-sport ambiguity abstains.** "מכבי תל אביב" / "הפועל תל אביב" /
   "הפועל ירושלים" exist as TWO entities (basketball + football) sharing
   aliases. Without sport evidence the resolver reports the mention as
   `ambiguous` and emits nothing; `classify()` tags the article
   `ambiguous_club` and the LLM gate force-calls. A dual-sport club's bare
   name is an entity mention, **not** sport evidence (the old
   `"הפועל ירושלים" → basketball-context` rule was exactly the mechanism that
   classified Hapoel Jerusalem football stories as basketball).
5. **Guarded entities** (`guarded=True`): clubs whose bare Hebrew name usually
   means the football section — European multi-sport clubs (Real Madrid,
   Barcelona, Olympiacos, …) and Israeli clubs whose other-sport namesake is not
   in this registry (Ironi Ness Ziona, Maccabi Ashdod). They resolve only with
   matching sport evidence.

   **The one exemption** (`full_name_disambiguates=True`, #190): a guarded entity
   may resolve on its FULL canonical name without sport evidence, when the
   other-sport namesake carries a *different* full name. `עירוני נס ציונה` is
   safe because the football club is *Sektzia* Ness Ziona. Only the bare town
   form collides. Maccabi Ashdod is guarded but deliberately does **not** declare
   the flag: no corpus article names that club in full, so its display name is an
   assumption rather than evidence, and the guard alone resolves its rows.

   This flag is **explicit metadata and must never be inferred** from "is this a
   full name". Real Madrid and Bayern Munich share their full name across
   football and basketball, so for them no part of the name proves the sport and
   evidence stays mandatory. Attempting to derive the rule instead of declaring
   it broke exactly those clubs (see `tests/test_competition_recall_190.py`).

   Why the exemption is needed at all: guarded clubs were in a **circular
   dependency**. The entity required sport evidence, and the article's sport was
   `unknown` *because* no entity had resolved.
6. **Coach → team is data.** Oded Kattash implies Maccabi Tel Aviv Basketball
   through his registry `team_id`, not a hardcoded rule. When he changes
   clubs, fix the data.
7. **Memberships carry an optional season slot** —
   `memberships: ((competition_id, season|None), …)` with `None` = current.
   Temporal membership can be added later without schema change. The
   competition model (ArticleFacts / relevance PRs) distinguishes
   *primary competition* (explicit article evidence), *article competitions*
   (explicit evidence), and *membership-derived reach* (computed at scoring
   time from this registry, never persisted per-article).

## Derived views (single source of truth)

- `classifier._FOOTBALL_MACCABI_KW` — football מכבי-family club aliases,
  derived from the registry (used by sport-detection ordering + LLM guardrail 1).
- `classifier._BASKETBALL_ENRICHMENT_PHRASES` — all unguarded Israeli
  Basketball League clubs (post-LLM entity injection).
- `entity_normalizer._ENTITY_ALIASES` / `_ALIAS_TO_CANONICAL` — basketball-side
  view for LLM mention normalization.
- `entity_normalizer._BASKETBALL_CLUB_ENTITIES` — guard set: `guarded` entities
  plus basketball clubs sharing an alias with a football club.
- `GET /api/taxonomy/catalog` (`api/routes_taxonomy.py`, issue #78) — the
  interest-picker browse/search projection: sports → competitions (curated
  order) → teams/people with he/en display names and search aliases. The
  `selectable` flags come from `taxonomy/policy.py` — the SAME functions the
  interests validation (#77) uses, defined once. Non-selectable today:
  EPL / La Liga / Bundesliga / UCL (zero member clubs + `ALLOWED_LEAGUES`
  gap — "abstention beats guessing": never offer a scope the classifier
  cannot prove). Tennis Grand Slams are selectable competition-only.
  Removing an id from `NON_SELECTABLE_COMPETITIONS` is the single switch
  once taxonomy/classifier coverage lands.
- `frontend/src/data/teamIdentity.generated.json` (`export.build_identity_export`,
  #591): every team with its Hebrew name and jersey colours (`primary` body,
  `secondary` trim, `null` when unknown), every person with a `team_id` and an
  optional jersey `number`, and a legacy-name index. Read by
  `frontend/src/components/signal-ui/teamIdentity.js` for the feed's team mark
  (#592). The frozen local-mode engine does not read it; it reads only
  `taxonomyReach.generated.json`, whose shape is unchanged.

## Extending the registry

Add a `TaxonomyEntity` (and `Competition` if needed) in
`backend/app/taxonomy/entities.py`. Run `tests/test_taxonomy_integrity.py` —
it enforces: memberships exist and match the entity's sport, domestic
competition ∈ memberships, no family name as an alias, unique legacy names,
shared aliases only across different sports, coach/player `team_id` validity.
No other file needs to change; every registry addition permanently converts a
class of LLM calls into deterministic hits (the taxonomy is the gating
function — see the LLM-as-exception architecture principle).

**Team identity** (colours, jersey numbers) lives in
`backend/app/taxonomy/identity.py`, not on `TaxonomyEntity`: `TEAM_COLORS`
(id → primary, secondary, source), `JERSEY_NUMBERS` (id → number string,
source) and `IDENTITY_PENDING` (team id → why it has no palette yet). Every
entry needs a source; colours are facts (no logos or crests) and are never
adjusted for contrast, because visibility is the mark's job (#592).
`validate_registry()` checks ids, uppercase `#RRGGBB` hex, distinct colours,
jersey format `0|00|1–99`, and that every pending team is real and has no
colours. Jersey numbers move with transfers, so they ride with roster upkeep (#377).

*2026-11, #591:* colours for 29 NBA teams and 13 European/Israeli clubs
(Maccabi and Hapoel Tel Aviv, Olympiacos, Panathinaikos, Fenerbahçe, Partizan,
Crvena zvezda, Barcelona, Bayern, Virtus, Olimpia Milano, Žalgiris, Monaco),
all with the source "unverified (brief #591)" until checked against the teams'
own sites.

*2026-11-24, follow-up:* 20 more clubs got colours from their Wikipedia
infoboxes (colour names; hex approximated): the remaining Winner League clubs
with a stated palette, Hapoel Jerusalem, Budućnost, Real Madrid, Valencia,
Baskonia, Anadolu Efes, Dubai, ASVEL and Utah. Still without colours: Paris
(pending; Wikipedia states none), Bnei Herzliya, Hapoel Galil Gilboa, Hapoel
HaEmek, Emek Yizrael and all football clubs. Jersey numbers from Wikipedia:
Deni Avdija 8 and Jalen Brunson 11. LeBron James now plays for the 76ers per
Wikipedia; his `team_id` and number wait for roster upkeep (#377) because the team move can change clustering and feed decisions. `TEAM_CODES` adds a 3-letter chest code per
team (official NBA tricodes; Signal's own codes elsewhere), unique and checked
by `validate_registry()`, exported as `code`.

## Roster maintenance: club people (`implies_team`, #377)

A recurring routine, not a one-off fix. The #259 people (Maccabi and Hapoel Tel Aviv players
plus Itoudis) carry `team_id` and `implies_team`: a title mention attaches the **registry**
club. A player who moved but was not updated attaches the old club to ordinary stories; a new
signing resolves to nothing until registered. There is no automatic expiry. #377 stays open
as the recurring task.

**When:** at each transfer window and at the season rollover (summer), and whenever a story
shows a registered person at a different club. Re-check the other people of the same clubs
too (`coach:oded_kattash`, the Maccabi executives): their `team_id` is data in the same way,
though `roster_review.py` lists only the `implies_team` block.

**Steps** (from `backend/`, on a branch; never edit the checkout that runs the live worker. A
worktree has no `.venv`: use the main checkout's interpreter):

1. List what is registered now:
   `.venv\Scripts\python.exe scripts\roster_review.py`
   It prints every `implies_team` person by club, with aliases, next to the club's official
   page: basket.co.il [team 2111 (Maccabi)](https://basket.co.il/team.asp?TeamId=2111&lang=en)
   and [team 2112 (Hapoel)](https://basket.co.il/team.asp?TeamId=2112&lang=en). Compare the
   two. "Inactive" on those pages means on the club but not registered domestically: keep
   them. A headline is not a roster source (the Tamir Blatt correction in
   [qa/BASKETBALL_PEOPLE_259.md](qa/BASKETBALL_PEOPLE_259.md)).
2. For alias safety, make a verified copy of the corpus and search it (both read-only; never
   query the live file):
   `.venv\Scripts\python.exe scripts\backup_db.py`, run in the backend of the checkout that
   holds the corpus (or pass `--src`); it prints `backup written: <path>`. Then
   `.venv\Scripts\python.exe scripts\roster_review.py --db <that path> "טופין" "ג'ייקוב טופין"`.
   It lists the rows that mention the name **as the resolver matches a club-person alias**:
   any geresh spelling, hyphens folded, and a standalone word (a prefix such as `ל`/`ו` is
   allowed, a letter after it is not). It also prints the raw substring count beside it; a
   hit inside a longer word (`מדריד` for `מדר`) is not a collision, because every
   `_club_person` alias is word-bounded. It skips the week-sample holdout rows. It refuses a
   file named `signal_sports.db` or one with `-wal`/`-shm` sidecars (a live WAL database).
   Delete the copy afterwards.
3. Edit the `_club_person(...)` entries in `backend/app/taxonomy/entities.py` (the "Israeli-league
   basketball people (#259)" block):
   - **New signing:** add an entry if he is on the official roster **and** named in the corpus
     (the #259 selection; the signing reports usually supply the mention). Use the full Hebrew
     name, spelling variants seen in the corpus and the English name. Add the bare surname only
     if every listed mention (not every raw substring hit) is this person; otherwise list the
     surname in the full-name-only table of qa/BASKETBALL_PEOPLE_259.md and add the colliding
     text to
     `TestCollisionsStayUnresolved` in `tests/test_basketball_people_259.py`. `_club_person`
     makes every alias word-bounded and adds the geresh variants.
   - **Moved between the two clubs** (as Madar did, Hapoel → Maccabi, before #259): change
     `team_id`.
   - **Left both clubs:** delete the entry. Do not retarget him to another club: the batch is
     scoped to Maccabi and Hapoel Tel Aviv (enforced by `test_basketball_people_259.py`), and
     widening it is its own decision. Removing an id is safe for stored rows; readers skip
     unknown ids.
   - Update the selection comment above the block (date checked) and the roster table and the
     check date in qa/BASKETBALL_PEOPLE_259.md.
4. Regenerate the frontend export (needed when an entry is added or removed; harmless otherwise,
   because the export carries ids, kinds and memberships, not `team_id`):
   `.venv\Scripts\python.exe scripts\generate_taxonomy_export.py`, then commit
   `frontend/src/data/taxonomyReach.generated.json`.
5. Run the tests:
   `.venv\Scripts\python.exe -m pytest tests/test_taxonomy_integrity.py tests/test_entity_resolver.py tests/test_taxonomy_export_freshness.py tests/test_basketball_people_259.py -q`,
   then the full backend suite (`-m pytest tests/ -q`) and `npm run test` in `frontend/`.
6. Verify a changed person on a title, in memory (no DB):
   `.venv\Scripts\python.exe -X utf8 -c "from app.ingestion.classifier import classify; r = classify('טופין: אני מרוצה מהעונה', language='he'); print(r.sport, r.entities)"`
   prints `basketball ['Hapoel Tel Aviv Basketball']` today (the title names only the player).
   A removed person prints `unknown []` for the same kind of title.
7. Open a PR with the roster diff and the check date. The change reaches articles ingested
   after the worker runs the new code.

**Never backfill stored articles with the registry.** `team_id` is today's club. A rules-only
backfill or reclassification would attach it to past stories (a July transfer story about a
player who has since moved). Stored rows keep the facts they were ingested with.

## Followable people (#661 — 2026-12-16)

A first batch of 23 people the user can follow (plain `player` entities, **not**
`implies_team`: the person is the entity, the club is not implied). Chosen from corpus demand
and approved by the owner; evidence, alias review and measured effect in
[docs/qa/PEOPLE_661.md](qa/PEOPLE_661.md). Built with `_person()` in `entities.py`: every alias
word-bounded, `team_id` only when the club is in the taxonomy (NBA), none for football players
abroad and tennis players.

- **Same roster duty as #377:** `team_id` is today's club (Giannis moved to Miami). Re-check at
  each transfer window; never backfill stored rows.
- **Coaches are not in this batch.** A coach mention is stored as his club, never as himself,
  so a coach follow matches nothing (`coach:oded_kattash`: 0 of 81 headlines). Fixing that is a
  classifier change of its own (#661 follow-up).
- **Side effect, fixed by #663:** a title that names only people stopped taking clubs from the
  subtitle, so NBA roundups lost their NBA reach. Since #663 a game-result title naming only
  people takes the subtitle's clubs again (docs/LLM_CLASSIFICATION.md, subtitle gap-filling).

## Accepted trade-off (PR 1)

Colloquial bare-"מכבי" headlines meaning Maccabi Tel Aviv lose deterministic
entity recall (correctness over recall, by explicit product decision). Partial
recovery paths: full-name mention in the subtitle, the Kattash link, and the
LLM path (`sport_unknown` / `ambiguous_club` force-calls). Full recovery comes
with evidence-weighted resolution in the ArticleFacts PR.

## Coverage audit (#40 Part A — 2026-07-07)

Registry state after the #40 Part A expansion, distinguishing **repository
coverage** (what is registered), **real-world coverage** (whether that is the
complete current competition), and **season-aware uncertainty** (facts that
rot as rosters change). Memberships have no season data yet (`season=None`
means "current"); every claim below is anchored to the **2025–26 season** and
must be re-audited when seasons roll over.

| Competition | Repository | Real-world assessment | Uncertainty |
|---|---|---|---|
| NBA | 30/30 teams | Complete (franchise set is stable). `closed=True` (#404): its clubs play no other competition | Low |
| EuroLeague | 20/20 clubs (2025-26) | Complete for 2025-26 | Annual: promotion/licence changes each season |
| Israeli Basketball League | 18 clubs | Near-complete; promoted/relegated edge clubs may be missing. `team:hapoel_haemek` added 2026-09-16 (see below) | Annual roster churn; verify at season start |
| WNBA | `comp:wnba` (parent `comp:nba`, `push_via_parent=False`), **no memberships** | Added 2026-11-06 (#403): "wnba" used to read as `comp:nba` through the substring. No clubs registered: WNBA clubs share city names with NBA clubs. In a story `is_wnba_story` calls WNBA (`resolver.py`; the first competition or NBA club nickname named in the title decides, then the subtitle), the facts stage drops NBA clubs | Hebrew transliterations are not aliases: the corpus writes the Latin name |
| Israeli basketball cups | `comp:winner_cup`, `comp:il_super_cup` (parent `comp:ibl`) | Added 2026-10-10 (#230). No memberships: every IBL club plays them, and following the IBL follows them | Super Cup aliases are qualified forms only (see below) |
| Basketball Champions League | `comp:bcl`, **no memberships** | Added 2026-11-02 (#407). Corpus: Hapoel Holon and Bnei Herzliya play it in 2026-27; memberships deliberately not registered (see below) | Entrant list is season data; bare name shared with UEFA |
| EuroCup | 1 club (Hapoel Jerusalem) | Deliberately sparse — EuroCup lineup is volatile; register on coverage evidence | High |
| Spanish ACB | 4 clubs (Real Madrid, Barcelona, Baskonia, Valencia) | Partial by design — EuroLeague clubs only; no non-EL ACB club has appeared in ingested coverage | Medium |
| Turkish BSL | 2 clubs (Fenerbahce, Anadolu Efes) | Partial by design — zero non-EL BSL mentions in the real DB | Medium |
| Greek Basket League | 2 clubs (Olympiacos, Panathinaikos) | Partial by design — zero non-EL Greek mentions in the real DB | Medium |
| Italian LBA | 2 clubs (Virtus, Olimpia Milano) | Partial by design | Medium |
| French LNB | 3 clubs (Monaco, ASVEL, Paris) | Partial by design | Medium |
| Israeli football | 13 clubs | Top-coverage clubs only; intentionally not audited here (not a tracked basketball competition) | — |

Audit decisions (evidence-based, from the real 150-article local DB):

- **NBA completed** (6 → 30). Materiality: the #29 QA hidden-row case
  ("ברוקלין ניצחה את סקרמנטו") and mock finals/trade articles referencing
  Heat/Suns/Hornets. Alias safety documented inline in `entities.py` (the
  resolver is a substring scanner — no common-word bare aliases, no
  football-brand collisions, no bare LA forms).
- **EuroLeague completed for 2025-26** (12 → 20): Baskonia, Valencia (guarded),
  Olimpia Milano (guarded), ASVEL, Paris (guarded), Bayern (guarded),
  Zalgiris, Dubai (guarded). Clubs whose domestic league is untracked (German
  BBL, Lithuanian LKL, ABA) carry only the EuroLeague membership, per the
  Partizan/Crvena Zvezda precedent — **do not** register a domestic
  competition without registering the competition itself.
- **IBL**: added Ironi Kiryat Ata (real-DB mention), Hapoel Beer Sheva BC and
  Hapoel Haifa BC (established top-flight clubs). Hapoel Haifa FC registered
  simultaneously so the shared "הפועל חיפה" forms stay cross-sport ambiguous.
  NOT added for lack of current-season evidence: Maccabi Rishon LeZion, Hapoel
  Afula, Elitzur Netanya (register on coverage evidence, with the same
  cross-sport care), Maccabi Haifa BC (would make the very common football
  "מכבי חיפה" ambiguous — needs coverage evidence to justify that cost).
- **Non-EL domestic clubs abroad** (ACB/BSL/Greek/LBA/LNB): audited and
  deliberately NOT expanded — zero mentions in ingested coverage; speculative
  aliases for clubs like AEK/Aris/Galatasaray carry real false-positive risk
  (football brand names) with no measured benefit. Revisit when English
  basketball sources (Sportando, Eurohoops) are onboarded.

After any registry change: regenerate the frontend artifact with
`backend/.venv/Scripts/python.exe backend/scripts/generate_taxonomy_export.py`
and commit `frontend/src/data/taxonomyReach.generated.json`
(`tests/test_taxonomy_export_freshness.py` fails loudly otherwise).

## Nickname breadth audit (#64 R6 Q3 — 2026-07-11)

Decision (product owner): **do not broaden nicknames.** Colloquial colour
nicknames are kept OUT of the registry; abstention is the correct behaviour and
is now test-locked (`TestNicknameAbstentionQ3` in `tests/test_entity_resolver.py`).

Evidence from a read-only pass over the 404-article real corpus with the current
classifier — per-candidate incremental recall (nickname is the *sole* club
evidence, sport is resolvable, entity currently unresolved) vs precision cost:

| Nickname | Corpus hits | Safe incremental | Why it fails the alias-safety bar |
|---|---|---|---|
| הצהובים / צהובים (yellows → Maccabi TLV) | ~16–23 | ~2 | Ambiguous *within basketball* — Maccabi Ramat Gan / Kiryat Gat are also "Maccabi/yellow", so a unique resolution lets one club capture another's articles; redundant (full "מכבי ת״א" co-present in nearly all hits); bare "צהוב" ⊂ "כרטיס צהוב" (yellow card). Registering on all yellow clubs → abstains → 0 value. |
| האדומים / אדומים (reds → Hapoel) | ~20–22 | 0 | Every Hapoel club (Jerusalem/TLV/Holon/Haifa/Beer Sheva) **and** Manchester United **and** red-card contexts. Confirmed false positives on the real corpus ("יונייטד סיכמה עם צ'לסי", "בבלגיה חגגו", "יותר מליונל מסי"). |
| הירוקים (greens → M. Haifa / Panathinaikos) | 5 | 0 | Cross-club, all redundant (full name co-present), football-only. |
| Punctuation / transliteration normalization | — | 0 | The registry already enumerates ASCII **and** gershayim per abbreviated club (`'בית"ר ירושלים'` + `"בית״ר ירושלים"`, `'מכבי ת"א'` + `"מכבי ת״א"` + `"מכבי תא"`); a normalization layer resolves no additional real headline. |

Architectural note: the resolver's abstention is **not** cross-sport only — the
`len(candidates) > 1 → ambiguous` branch in `resolve_entities` is sport-agnostic,
so a shared alias hosted on every club that bears it would abstain within a
single sport too. The blocker for nicknames was never a missing mechanism; it is
the ambiguity/redundancy of the specific nicknames above.

Out of scope (a sport-resolution gap, not a nickname gap): ~15–20 hidden
Guy-relevant off-court Israeli-club business/ownership stories (e.g. "רקנאטי
רוכשת… מכבי ת״א") resolve `sport=unknown` → cross-sport-ambiguous → abstain. The
alias already exists; the article's **sport** cannot be proven. Tracked
separately from Q3.

## Ground-truth coverage audit (#190 — 2026-09-11)

Unlike the #40 audit above, which asked *"is the competition complete?"*, this one
asked *"which registry gaps are measurably hiding articles the user wanted?"* —
driven by the 282 hand-rated items in `docs/qa/N05_FEED_GROUND_TRUTH.md`.

**The diagnosis that mattered.** 25 of Guy's 34 false-hides carried no resolved
competition, and **24 of those 25 had no resolved *entity* at all**. The failure
was one layer earlier than "missing competition membership": there was nothing
for competition inference to work from. Participant-set inference could not have
fixed a single one of them.

Registry changes, each traced to hidden articles:

| Change | Cause | Evidence |
|---|---|---|
| `team:hapoel_galil_elyon` **added** | A different club from `team:hapoel_galil_gilboa`, which was the only one registered — so `גליל עליון` resolved to nothing | 10 corpus mentions, all basketball → unguarded |
| `team:maccabi_ashdod` **added**, guarded | Absent entirely | 7 mentions: 4 basketball, 1 football, 2 unknown (incl. `מ.ס אשדוד`) → **guarded**, so the bare town form needs basketball evidence. Full club name **unverified** — every corpus mention is the bare town form |
| `team:hapoel_eilat` — bare `אילת` alias | Only `הפועל אילת` was an alias | 9 mentions, all basketball |
| `team:ironi_ness_ziona` — `full_name_disambiguates` | Guarded, so it could never resolve while sport was unknown, and the sport was unknown because nothing resolved | see Core rule 5 |
| `team:hapoel_beer_sheva_bb` — hyphen fold | `הפועל באר-שבע` failed where `הפועל באר שבע` resolved | see Core rule 3 |

**Measured result** (`scripts/feed_ground_truth.py gate`): Guy's false hide
**19.4% → 18.2%**, shown precision **held at 98.2%** while the shown set grew
from 110 to 114 rated items — all four newly-shown items were ones he wanted.
`casual_deni_fan`: zero drift.

### Deliberately not done

- **Israeli national teams** (7 of the 25 hidden rows: `נבחרת ישראל`,
  `נבחרת העתודה`, `נבחרת הנוער`, women's). A new entity kind plus new
  competitions, and — because profiles are DB rows, not re-seeded from code — it
  additionally needs a profile mutation before anything would surface. Deferred
  as a product decision; the senior team alone was scoped and is tracked
  separately.
- **Israeli-league players** (6 rows). The registry holds **3 players total**, all
  NBA. These articles name a player and never a club, so nothing else can catch
  them — but an Israeli-league roster is season-volatile and needs a maintenance
  policy first. Tracked as its own issue. (Since done: #259 registered the Maccabi and
  Hapoel Tel Aviv people, and the policy is
  [Roster maintenance](#roster-maintenance-club-people-implies_team-377), #377.)
- ~~**`העמק`**~~ — **resolved 2026-09-16.** Owner's answer: Hapoel HaEmek is its
  own club — the merger of Hapoel Afula and the former Hapoel Gilboa/Galil, playing
  in the top league — and is *not* `team:emek_yizrael_bb`. Registered as
  `team:hapoel_haemek` (`הפועל העמק`, bare `העמק`, English forms), `comp:ibl`.
  Evidence: 7 corpus mentions, all basketball, all stored `entities=[]`; all seven
  now resolve. Bare `העמק` passed the same bar as bare `אילת` — no football club in
  the registry carries the form, and it is not a substring of `עמק יזרעאל`. Known
  incidental hit: `בית החולים העמק` (the Afula hospital) — accepted, same class as
  the mention-vs-subject limitation below. `team:hapoel_galil_gilboa` is kept for
  historical coverage of the predecessor; no `הפועל עפולה` alias was added (zero
  corpus mentions). Not backfilled: the 7 rows are all pre-cutoff, and #208 measured
  this club's recall value at well under 1pp.
- **Israeli basketball cups — added 2026-10-10 (#230).** Census #2 found `גביע ווינר`
  (16 corpus rows, 14 with no competition, 4 stored football) and the Super Cup (33 rows
  mention it, 25 with no competition) missing. Registered `comp:winner_cup`
  (`גביע ווינר`, `גביע וינר`, `winner cup`) and `comp:il_super_cup`. The cup names are
  also basketball context in `classifier._BASKETBALL_CTX_KW`, mirroring `ליגת ווינר`, so
  `הפועל ירושלים` / `מכבי תל אביב` resolve to their basketball twins in cup coverage.
  - **Bare `סופרקאפ` is deliberately NOT an alias.** The corpus uses it for a EuroLeague
    pre-season super cup, a French basketball one (ASVEL) and French football (Lens).
    Only the qualified forms `הסופרקאפ החברתי` / `הסופר קאפ הישראלי` (and spacing
    variants) are aliases, so most Super Cup coverage still has no competition. Context
    rules (`מכבי`/`הפועל` + `היכל מנורה`) were considered and not added: that is
    classifier logic, not registry data.
  - `גביע ווינר` is safe as a bare alias: Winner sponsors the basketball league, and
    football's league cup is `גביע הטוטו`. Longest-first matching makes
    `גביע ווינר סל` the cup, not the league (`ווינר סל` used to claim it as IBL).
  - **`parent="comp:ibl"`** (new optional `Competition` field, validated in
    `integrity.py`: the parent must exist, share the sport, and be a root). The owner
    decided that following the IBL follows its cups. The relation is
    **relevance-time only** (`RELEVANCE_VISIBILITY_CONTRACT.md` tier 1b); the
    article's competition fact stays the cup. It is not exported to the frozen JS engine.
    Child competitions are **not selectable and not listed** in the interest catalog
    (`policy.competition_selectable`, `build_catalog`): they are followed through the parent.
- **Closed leagues — 2026-11-02 (#404).** New optional `Competition` field `closed`
  (default `False`): the league's clubs play in no other competition, so a story about a
  member club belongs to it even when the text never names it. Set only for `comp:nba`
  (the NBA Cup, preseason and Summer League are NBA-run). Like `parent`, it is
  **relevance-time only** (`RELEVANCE_VISIBILITY_CONTRACT.md` tier 5) and not exported
  to the frozen JS engine. It is a fact about the real league, never a reading of the
  registry: a club with one registered membership is not enough (Hapoel Holon is IBL-only
  here and plays the Basketball Champions League; Partizan carries only the EuroLeague
  because the ABA League is untracked). `integrity.py` rejects a team that is a member of
  a closed competition and of any other one, and a closed competition with a parent.
- **`push_via_parent` — added 2026-11-06 (#403).** Optional `Competition` field, default `True`:
  whether the parent's `always_push` rules reach a child competition. A cup is the parent's own
  tournament, so it stays `True`. `comp:wnba` sets `False`: the owner rated a WNBA title high, not
  push, so an NBA follower still sees the WNBA through the parent and the NBA's push rules stop
  there. Relevance-time only, like `parent`.
- **Club executives — added 2026-10-10 (#229, taxonomy half).** Census #2 found that 6
  of the owner's 8 pushes are Maccabi institutional stories, and two had no entity at
  all (`דיץ הגיש בקשה לסעד זמני: ההתפתחות במכבי`: an investor plus the bare family
  name). New entity kind **`executive`** (`exec:*` ids, `team_id` required in practice),
  following the coach precedent: a mention emits the **team**, not the person. Registered
  for `team:maccabi_tlv_bb`: Shimon Mizrahi, the Recanati family, Richard Dietz, Jason
  Levin and Arik Shtilman.
  - **Alias safety.** Full names only for common surnames: bare `מזרחי` also names
    ex-player Avi Mizrahi and a Beer Sheva lineup, and `לוין` is common. Bare `רקנאטי`
    (16 corpus mentions) and `שטילמן` (9) are all this saga. Bare `דיץ` hit
    `רטקו מלאדיץ'` as a raw substring, so it is **word-bounded**. That uses a new opt-in
    `word_bounded_aliases` field: the resolver accepts it only as a standalone Hebrew
    word (prefix chain allowed, no letter or geresh after). Every other alias still
    matches as before.
  - Executives are **not followable**: they are absent from the interest catalog,
    `policy.scope_target_selectable` rejects them, and ProfileV2 accepts only
    `player:`/`coach:` targets. They are followed through their club.
  - Real-corpus effect (deterministic rerun, 2,370 rows): 5 saga stories move from
    hidden to feed for Guy (one rated push, one high). One subtitle-only Hapoel mention
    drops, because the title now resolves its subject (Mizrahi → Maccabi). Push and
    Deni are unchanged.
- **Israeli-league basketball people — added 2026-10-25, revised 2026-10-26 (#259).**
  Maccabi and Hapoel Tel Aviv share their names with football clubs. A story that names
  only the club resolves to nothing (#345), and the facts stage rightly refuses the LLM's
  guess. A counterfactual on the week sample showed that relaxing that guard shows five
  football Maccabi stories the owner rated hide. A player or coach name is real evidence
  instead. 28 players and Hapoel's coach (Dimitris Itoudis) are registered, each with
  `team_id` (`team:maccabi_tlv_bb` / `team:hapoel_tlv_bb`) and the new flag
  **`implies_team`**.
  - **Two kinds of evidence.** A mention always proves **basketball**. It implies the
    **club** (emitted like an executive's, without the person) only when the person is in
    the **title** and the text is not about a national team (`נבחרת`). A subtitle-only or
    national-team mention proves the sport alone; the club then needs the text itself to
    name it. The person is not followable (absent from the catalog, rejected by `policy`).
    Deni, LeBron and Brunson are unchanged: they still emit themselves.
  - **Selection.** On the club's 2026-27 roster on the Israeli league's official site
    (basket.co.il team pages, checked 2026-10-26) **and** named in the corpus. Roster names
    with no corpus mention are left out. Full list, sources, per-alias evidence and the
    measured alternatives: [qa/BASKETBALL_PEOPLE_259.md](qa/BASKETBALL_PEOPLE_259.md).
  - **Alias safety.** Every alias is word-bounded. A bare surname is registered only when
    every corpus hit is this person. Full names only for `קלארק` (Caitlin Clark), `הורד`
    (a Hebrew verb), `בלאט` (David Blatt), `בראיינט` (Kobe), `לידיי` (`לידיים`), `קופי`,
    `קרינגטון`, `ליף`, `וואלאס`, `האנטר`, `גינת`, `טימור` and `ג'רמן`. `בריסט` is safe only
    word-bounded (`בריסטול`), and `מדר` only word-bounded (`מדריד`, `מדריך`).
    **Spelling variants:** `_geresh_variants` adds the `'` / `׳` / `` ` `` forms; the corpus
    writes `ג`ייקוב טופין` and `ג`ייסון לוין`. Jason Levin (#229) gets the same variants.
  - **Season data.** `team_id` is this season's club. Re-check at every roster change,
    like a coach, with the [roster maintenance](#roster-maintenance-club-people-implies_team-377)
    routine. Do not backfill old articles with it: it would attach today's club to a past
    transfer story.
- **Basketball Champions League — added 2026-11-02 (#407).** Census #3 (fit half) found
  `סאנוגו כיכב, הפועל חולון ניצחה לראשונה בליגת האלופות` stored football / UEFA Champions
  League and hidden (owner: feed). In the frozen 2026-11-01 corpus (held-out rows excluded)
  72 rows say `ליגת האלופות` / `champions league`: 65 are football (UEFA, plus one Asian
  Champions League Two row) and 7 are the FIBA Basketball Champions League. No handball or
  volleyball row. Registered `comp:bcl` (basketball, `international_league`), listed after
  EuroCup and **selectable** (owner decision 2026-11-02). It has 4 calibration items
  (`calibration_v2/dataset.py`, the EuroCup shape). Guy's profile does not follow it; that
  stays the owner's choice.
  - **Aliases.** Qualified forms only: `ליגת האלופות של פיב"א` (and `פיב״א` / `פיבא`),
    `ליגת האלופות בכדורסל`, `basketball champions league`, `fiba champions league`, and
    `BCL` as a whole Latin word only (2 corpus rows, both basketball; `abcl` does not match).
  - **The bare name is shared, like a cross-sport twin club.** `ליגת האלופות` /
    `champions league` belong to neither competition's keyword list. The facts stage maps
    them to `comp:bcl` when the text proves basketball and to `comp:ucl` otherwise
    (`sport_guards.shared_champions_league_sport`; rule in
    [RSS_QUALITY_GUARDRAILS.md](RSS_QUALITY_GUARDRAILS.md) §22). `comp:ucl` therefore has no
    keyword of its own.
  - **No memberships, deliberately.** The corpus shows Hapoel Holon and Bnei Herzliya in
    the 2026-27 BCL, but a `comp:bcl` membership would turn a Holon–Herzliya IBL game's
    singleton participant intersection `{comp:ibl}` into `{comp:ibl, comp:bcl}`, and
    participant inference abstains on that (RELEVANCE_VISIBILITY_CONTRACT tier 3). It would
    also add nothing the IBL membership does not already reach for team-anchored events.
    BCL coverage names the competition, so explicit evidence carries it. The entrant list
    is unverified beyond the corpus.
  - **Stored rows.** The 11 corpus rows the change reclassifies keep their old facts until
    the owner runs `backend/scripts/apply_407_champions_league.py` (id-listed, dry run by
    default; `--apply` plus `--i-know-this-is-the-live-corpus` on the live DB, after a
    backup). It rewrites only sport, league, competitions, entities and the trace. It refuses
    rows with LLM-assisted facts and rows whose event or importance would change. Dry run on
    the 2026-11-02 live backup: 11 to correct, 0 refused. Guy and Deni get no decision
    change, and none of the rows is inside the 36-hour feed window.
  - Not added: `צ'מפיונס` (6 corpus rows, all football, 3 already `comp:ucl` through the
    bare name elsewhere in the text). It is a football-only colloquialism and outside this issue.
- **Bare family names** (`בהפועל`) stay unresolvable. That abstention is a
  designed success mode, not a remaining gap.

### Known limitation this audit exposed

Bare aliases surface **incidental mentions**: an opponent from last season
(`נגד אשדוד`), a player's former club, a former coach
(`המאמן לשעבר של עירוני נס ציונה` — the former-affiliation window is adjacency-based
and does not cover a marker separated by `של`). All six such cases were
subtitle-only, so the corpus correction was scoped to **title evidence** as a
conservative proxy for subject-hood. Mention-vs-subject is the proper fix and
belongs to #193 — this change increases its blast radius and is a reason to
prioritise it.

- **NBA alias mismatches — #415.** A rules-only rerun of the 2026-11-01 corpus copy
  (4,281 rows) found NBA city and nickname aliases firing on unrelated words. Fixes:
  - **`deni` is a whole word.** The Latin alias sat inside "denied", "Denis", "Denise",
    "denim" and could tag Deni Avdija on unrelated English text. `word_bounded_aliases` now
    also works for Latin aliases (no ASCII letter or digit on either side; a Hebrew letter,
    `-` or `'s` beside it is fine). The corpus has 2 `deni` hits, both real (0 lost).
  - **`context_aliases`** (new `TaxonomyEntity` field): a bare city or nickname resolves only
    with basketball evidence: the caller's `basketball` sport context, an NBA/basketball word
    in the text, or another basketball entity named beside it. Applied to `קינגס` (Kings
    Kangwa, a footballer), `שארלוט` (Princess Charlotte, Charlotte FC), `שיקגו` (Chicago
    marathon, baseball) and `מילווקי` (Brewers). `סקרמנטו` was measured correct on every
    corpus hit and is not guarded.
  - **`דנבר` is word-bounded** (it sat inside `גולדנברג`).
  - **Bare `באקס` removed** (`הבאקס`, `מילווקי באקס` stay). It is also ב+אקס ("באקס ה-NBA").
    Both corpus hits were wrong. Note `classifier.py` still lists bare `באקס` as a sport
    keyword.
  - Not changed: `ניקס`/Knicks (the Yavne case is not in this corpus copy), and `שיקגו קאבס`
    still resolves the Cavaliers via `קאבס` (Cubs), and that counts as basketball evidence for the Bulls.
