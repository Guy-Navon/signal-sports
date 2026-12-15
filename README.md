<div align="center">

# 📶 Signal Sports

**A personalized, Hebrew-first sports news intelligence feed.**<br>
Read only the few stories that matter to *you*, without checking seven sports sites.

[![Repository checks](https://github.com/Guy-Navon/signal-sports/actions/workflows/checks.yml/badge.svg)](https://github.com/Guy-Navon/signal-sports/actions/workflows/checks.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL-003B57?logo=sqlite&logoColor=white)

<img src="docs/assets/readme/feed-2026-12.png" alt="Guy's real feed on 2026-12-13: four lead stories across the top, a strip of followed results, and the rest of the ranking below" width="900">

<sub>The real feed of the `guy` profile on 2026-12-13, from a copy of the live corpus: 55 stories passed
the filter (18 of them important) out of 13,652 ingested reports. The four lead stories are one
event (Deni Avdija named to the NBA Cup all-tournament team) from four sites that clustering did
not merge, a known gap (<a href="https://github.com/Guy-Navon/signal-sports/issues/508">#508</a>).</sub>

</div>

---

## Contents

[Why](#why) · [Real examples](#real-examples-two-days-two-readers) · [How it works](#how-it-works) ·
[Engineering](#engineering) · [Quality](#how-quality-is-measured) · [Tech stack](#tech-stack) ·
[Quick start](#quick-start) · [Status API](#public-status-api) · [Status](#status-and-limitations) · [Docs](#docs)

## Why

Sports news is noisy. A Maccabi Tel Aviv negotiation can matter more to one reader than a
Champions League result, and a regular-season NBA game can be essential to one fan and pure
noise to another.

Signal Sports answers one question:

> **What sports news is actually worth this user's attention right now?**

It does not try to answer "what sports news exists?". Facts about an article are computed once;
the *decision* is computed separately for every user, so one reader can get a story as `push`
while another never sees it.

| Decision | Meaning |
|---|---|
| `push` | Urgent. Rare by design, and only from an explicit "always notify me" rule |
| `high_feed` | Important for this user |
| `feed` | Normal relevance |
| `low_feed` | Visible, low priority |
| `hidden` | Not in the feed; visible only in the debug view |

## Real examples: two days, two readers

Every headline below is a real article that the worker ingested from Israeli sports sites,
scored by the production engine against two live profiles:

- **Guy**, a basketball power user: Maccabi Tel Aviv basketball first, then the EuroLeague, the
  EuroCup, the NBA and the Israeli league, plus Deni Avdija and Oded Kattash. Football and tennis
  are turned down.
- **Casual Deni fan**, who follows Deni Avdija and nothing else.

In the 48 hours to the morning of 2026-12-12 the sources published **417 articles** (165 football,
142 basketball, 5 tennis, 105 with no confidently known sport). **Guy sees 99 of them** (22 as
important); none of the football stories reaches him. **The Deni fan sees 18.** Each got one
push, and that push was wrong (see [below](#push-rare-by-design-and-currently-wrong)).

| Headline (source) | Facts the classifier extracted | Guy | Deni fan |
|---|---|---|---|
| [מדהים: דני אבדיה ממשיך לטפס בדירוג ה-MVP של ה-NBA](https://sports.walla.co.il/item/3879206) (Walla) | basketball · NBA · Deni Avdija · `news` | `high_feed` | `high_feed` |
| ["דני אבדיה וג'ה מוראנט? זה נראה נורא רק למראית עין"](https://www.sport5.co.il/articles.aspx?FolderID=8166&docID=571839) (Sport5) | basketball · NBA · Deni Avdija · `news` | `feed` | `high_feed` |
| [בדרך אל הים: מכבי תל אביב הפסידה גם לווירטוס בולוניה](https://sports.walla.co.il/item/3879196) (Walla) | basketball · EuroLeague · Maccabi TLV, Virtus Bologna · `match_result` | `high_feed` | `hidden` |
| [הזעזוע בהפועל ת"א מתקרב: סקאריולו צפוי להחליף את איטודיס כבר בסוף החודש](https://www.ynet.co.il/sport/israelibasketball/article/syhg9coemg) (Ynet) | basketball · EuroLeague · Hapoel TLV · `negotiation` | `high_feed` | `hidden` |
| [50 הפרש למיאמי, ניצחון ענק לדטרויט על פילדלפיה](https://www.one.co.il/Article/541366.html) (ONE, also Ynet) | basketball · NBA · Detroit, Philadelphia · `match_result` | `feed` | `hidden` |
| [אחרי 22 שנה: ה-NBA בדרך לצרף שתי קבוצות חדשות](https://www.one.co.il/Article/541330.html) (ONE) | basketball · NBA · Charlotte · `news` | `low_feed` | `hidden` |

What the table shows:

- **The same article gets different decisions.** A regular-season Detroit win is normal feed for
  someone who follows the whole NBA and noise for someone who follows one player.
- **The Deni fan rates Deni higher than Guy does.** For Guy, Deni is one interest among many. For
  the fan, he is the only one.
- **Maccabi results are important, never urgent.** A Maccabi loss is `high_feed` for Guy, by an
  explicit owner rule; a Maccabi result never triggers a push.
- **Weaker interests are kept but pushed down.** League news with no followed team lands at
  `low_feed`; football, which Guy turned down, disappears.

Each visible card carries a Hebrew "why" line built from the actual contribution path, for
example *"מכבי תל אביב (כדורסל) ברשימת המעקב שלך"* or
*"NBA ברשימת המעקב שלך · בכתבה: דני אבדיה"*.

### Push: rare by design, and currently wrong

Push comes only from explicit `always_push` rules (Guy has six: Maccabi signings, negotiations and
governance, NBA star trades, and a Deni Avdija trade) behind a factual severity gate. In the 30
days to 2026-12-12 the engine scored 5 articles `push` for Guy and 4 for the Deni fan, and **none of
them was a real push event**. Four came from the Deni trade rule firing on someone else's trade or
on a retrospective, for example
[טרייד ענק ב-NBA: חברו של דני אבדיה ישחק עם דני וולף ובן שרף](https://www.israelhayom.co.il/sport/world-basketball/article/22043794)
(Israel Hayom, 2026-12-11): Deni is named, but the trade is his friend's. Telegram delivery has
been off since September, so nothing was sent. The fix is tracked in
[#618](https://github.com/Guy-Navon/signal-sports/issues/618).

### A real cluster, and real misses

That trade was reported by Israel Hayom, Ynet and Sport5, and the three reports form one card
listing all three sources. The card takes the highest decision among the members the reader can
see: `push` for Guy, from Israel Hayom's copy; for the Deni fan, the Ynet and Sport5 copies, which
do not name Deni, are `hidden` and never appear in the card.

Clustering still misses merges. Maccabi's loss to Virtus Bologna on 2026-12-11 was reported four
times: Ynet's and ONE's copies of the same report were grouped, while Walla's and Israel Hayom's
stayed separate, so Guy got three `high_feed` cards for one game.

Classification can also be wrong, not only unsure. Four reports that the Holon handball team won
the league's first round, two of them with `כדוריד` (handball) in the title, were stored as
basketball · Israeli league · `title_win`, and their card reached Guy as `high_feed`
([#619](https://github.com/Guy-Navon/signal-sports/issues/619)). Abstaining (`sport=unknown`) would
have been right.

Recall misses have one main root: a story that names no registered team or person. Israel Hayom's
[מכבי תל אביב השיקה מדים מיוחדים לציון 120 להקמת המועדון](https://www.israelhayom.co.il/sport/article/22034901)
(2026-12-10) names the club in full, but `מכבי תל אביב` alone is shared by the football and
basketball clubs, and nothing in the text says which, so the article has no entity and is
`hidden` for Guy. In the October census, 71 of 76 wrongly hidden stories had no competition, and
34 had no entity.

## How it works

```mermaid
flowchart LR
    A["Hebrew sports sources<br/>Walla · Ynet · Israel Hayom<br/>Sport5 · ONE"] --> B["Fetch · filter<br/>URL dedup"]
    B --> C["Rules classifier"]
    C -->|"unsure"| L["LLM proposal"]
    L --> G["Merge guardrails<br/>+ event evidence"]
    C -->|"confident"| G
    G --> D[("ArticleFacts<br/>sport · competition<br/>entities · event type")]
    D --> E["Story anchors<br/>+ clustering"]
    E --> F{"Per-user<br/>Preference V2"}
    F --> H["hidden · low_feed · feed<br/>high_feed · push"]
    H --> N["Telegram planner<br/>(one push per story)"]
```

1. **Ingest.** A background worker pulls five Hebrew sources every 5 minutes: three RSS feeds,
   Sport5's Google News sitemaps and ONE's public JSON.
2. **Understand.** Every article becomes user-independent *facts*. The classifier abstains when
   it is unsure, because a false fact is worse than a missing one.
3. **Group.** Reports about the same story collapse into one card, listing all its sources.
4. **Decide per user.** Each user's preference profile turns the facts into one of five
   decisions, with an explanation.

## Engineering

### Runtime topology

```
Phone / desktop (Tailscale) ──HTTPS, tailnet only──┐
                                                   ▼
 One VPS, Docker Compose (images from GHCR, pinned by digest)
   web     nginx: the built React app + same-origin proxy of /api
                                 ▼
   api     uvicorn app.main:app :8000      serves requests, never schedules
                                 │
                 SQLite (WAL)  /srv/signal/prod/data/signal_sports.db
                                 │
   worker  python -m app.worker            5-min cycles behind a durable lease
                                 │
          LLM (Groq, OpenAI-compatible)   results providers   Telegram Bot API (off)

Public demo:  hourly on the host: read-only export of guy's feed → Firebase Hosting
```

This runs on one VPS since 2026-12-15 (`DEPLOY_ENV=hosted`); development runs the same processes
locally (Vite + uvicorn) on a copy of the data. The API and the worker are separate
processes sharing one SQLite file in WAL mode. The worker takes a **single-flight lease** row before each cycle, so a restart or a second worker cannot run
overlapping cycles. A heartbeat row (`worker_status`) shows whether the worker is alive.

### One ingestion cycle

`app/ingestion/orchestration.py::orchestrate_cycle`:

1. acquire the lease;
2. for each enabled source: fetch (RSS via `feedparser`; Sport5 via its Google News sitemaps plus
   card subtitles, with `httpx` + BeautifulSoup; ONE via its public JSON) → sport-section filter →
   URL dedup → classify → insert;
3. compute story anchors and update clusters;
4. plan notifications per story, then dispatch them through an outbox;
5. sync game results and box scores, each competition from its routed provider (see
   [Results](#tech-stack)), throttled, with finished games cached permanently;
6. release the lease and record the run, with per-source metrics and failure reasons.

A failed source degrades the cycle instead of failing it. A source that returns nothing is a
success, not an error.

### Classification: rules first, LLM second, guardrails always

Classification answers one question, *what is this article about?*, once per article and for no
particular user. It never looks at a profile, and a relevance change never needs re-classification.
The whole process runs per article inside `_normalise` in `app/ingestion/ingestion_service.py`.
The principle at every stage: **when the evidence is not there, abstain** (`sport=unknown`, no
entity, `event_type=news`). A wrong fact reaches the feed as truth; a missing one only costs recall.

```mermaid
flowchart TD
    I["Title · subtitle · URL · source"] --> R["1. Rules classifier<br/>(always runs)"]
    R --> GT{"2. LLM gate<br/>are the rules unsure?"}
    GT -->|"no (~60%)"| N["5. Normalize<br/>league ↔ sport · club enrichment"]
    GT -->|"yes (~40%)"| LLM["3. LLM proposal<br/>strict JSON, closed enums"]
    LLM -->|"failed / confidence < 0.65"| N
    LLM --> M["4. Merge guardrails<br/>rules evidence vetoes the LLM"]
    M --> N
    N --> F["6. ArticleFacts<br/>sport / entity / competition triangle"]
    F --> E["7. Final event check<br/>semantic evidence, title first"]
    E --> S[("Article row<br/>facts + classified_by + trace")]
```

**Input.** The Hebrew title is the primary signal. The subtitle (the RSS summary) only fills gaps
and never overrides the title. The URL is used for league hints (`/eurocup/`), and for Israel Hayom
its section path (`/sport/israeli-basketball/`) gives a near-authoritative *source sport hint*
(`classification/source_hints.py`).

**1. Rules classifier** (`ingestion/classifier.py::classify`). Deterministic, free and testable,
and it runs on every article, also as the fallback and the guardrail source for the LLM:

- **Sport**: the source hint, then sport keywords; then a named club person ("a player of X"
  proves the sport); then entities that all agree on one sport.
- **Entities**: aliases from the taxonomy. A cross-sport club name with no sport evidence
  (`מכבי תל אביב`, `הפועל ירושלים`) resolves to *no* entity and gets the `ambiguous_club` tag.
  Bare `מכבי` or `הפועל` never resolve.
- **Subtitle gap-filling**: only when the title left the sport unknown or found no entity. A
  person named only in the subtitle proves the sport but does not make the article about their club.
- **League**: an explicit competition keyword, a few entity rules (Deni Avdija → NBA; a WNBA story
  is never NBA), then a membership-derived league that is kept for display only.
- **Event type** (`classification/event_evidence.py`): keyword evidence with a certainty
  (`confirmed`, `probable`, `weak`). Then importance, confidence and tags are derived from the result.

**2. LLM gate** (`classification/gating.py`). Only for the five Hebrew broad sources, only when a
provider is configured, and only while the per-run circuit breaker is closed. It *forces* a call for
`ambiguous_club`, unknown sport, or rules confidence below 0.55. It *skips* when a clear league
keyword matches a resolved league, when a source hint agrees and there is already context, when
the result is strong (league plus confidence ≥ 0.80, or entity plus a specific event plus
confidence ≥ 0.75), and for generic `news` (a probe showed the LLM changed 0 of 16 of those).
Every decision records its reason. About 40% of the stored articles were sent to the LLM, most of
them because the rules could not tell the sport.

**3. LLM proposal** (`classification/prompt.py`, `providers.py`). Title and subtitle go in; a
strict JSON object comes out, with closed enums for sport, league and event type, at temperature 0.
The prompt says to answer `unknown` rather than guess, and never to judge whether a user should see
the article. Providers are pluggable: `openai_compat` (currently `gpt-oss-20b` on Groq, an interim
choice after a [bake-off](docs/qa/LLM_BAKEOFF_2026-10-25.md)), Ollama, Gemini, or `disabled`. A
failure (timeout, HTTP error, unparseable JSON) keeps the rules result as
`rules_fallback_after_llm_failure`, and a confidence below 0.65 keeps it as
`rules_fallback_low_confidence`. Failures are typed and counted per run.

**4. Merge guardrails** (`classification/merge.py`). The LLM *proposes*; it wins by default
except where deterministic evidence says otherwise:

| Guardrail | Rule |
|---|---|
| 0 | Unsupported sport (MMA, UFC, boxing) → `unknown`, whatever the LLM said |
| 1 · 1b | A football Maccabi club, or unambiguous single-sport vocabulary, beats a contradicting LLM sport |
| 2 · 3 | The LLM said `unknown` sport or no league, and the rules found one → the rules value |
| 4 | The rules found a specific event and the LLM said `news` → the rules event |
| 4b | Every LLM event type needs semantic evidence in the text, or it falls back to the rules event or `news` (and a rejected championship loses its `very_high`) |
| 5 | Importance is never lowered below the rules' importance |
| 6 | A league forces its sport (EuroLeague → basketball) |
| 7 | The source URL hint fills the sport, but never overrides committed contradicting vocabulary |

Entities are then the rules' entities pruned to the final sport, plus LLM entities that normalize
to a known canonical name. The row is marked `llm` or `llm+rules_guardrail`.

**5. Normalize.** One league/sport compatibility pass for both paths, so no row can store an
impossible pair. When the final sport is basketball, an Israeli club the title names in full (the
`ambiguous_club` case) is added as an entity.

**6. ArticleFacts** (`classification/facts.py::build_article_facts`). The authority on what is
stored. It scans explicit competition evidence in the title and subtitle (never the URL: short
tokens like `nba` false-match slugs), resolves the sport by an evidence-weight order in which
explicit evidence can override a weaker incoming sport, and drops entities of the wrong sport. A
cross-sport club that came from the LLM or from enrichment, not from the text, survives only with
explicit sport evidence (or, for basketball, a deterministic cue the LLM did not produce): an LLM
sport guess must not be laundered into a trusted fact. It derives `primary_competition` (explicit
evidence only), canonical `entity_ids`, and records every conflict in the trace.

**7. Final event check** (`_apply_post_facts_event_validation`). The event is re-validated against
the final sport. Evidence found only in the subtitle caps certainty at `probable`. Title-local
events (`title_win`, `grand_slam_winner`, `major_trade`, `schedule`) with no evidence in the title
become `news`, because a championship word in a subtitle is almost always an epithet for someone
else. A championship that is not confirmed loses `very_high`. A `news` row stores *why* it abstained.

**Output.** The `Article` row holds the facts (sport, league, competitions, entity ids, event type
and certainty, importance), `classified_by` (`rules`, `llm`, `llm+rules_guardrail` or a
`rules_fallback_*` value), the LLM's provider, confidence and one-line reason, the taxonomy version,
and a full `classification_trace` of every stage, which the debug panel shows. Stored facts change
afterwards only through reviewed, backed-up correction scripts, after an in-memory rerun diff of the
whole corpus. Full contracts: [ARTICLE_FACTS](docs/ARTICLE_FACTS.md),
[LLM_CLASSIFICATION](docs/LLM_CLASSIFICATION.md), [RSS_QUALITY_GUARDRAILS](docs/RSS_QUALITY_GUARDRAILS.md).

Of the 13,493 stored articles (to 2026-12-12), 60% were classified by rules alone and 28% with the
LLM involved. Another 9% fell back to rules after an LLM failure (478 of them in July, 216 in
October, 284 in November and 114 in the first twelve days of December; the recent ones are mostly
Groq rate limits on a cycle's first burst) and 3% on low LLM confidence; each run counts these so an outage's cost is
visible.

**Taxonomy** (`app/taxonomy/`) is the single source of entity truth: 117 entities (79 teams,
31 players, 2 coaches, 5 executives) and 23 competitions. Bare family names like `מכבי` or `הפועל`
never resolve to a club on their own. Teams also carry their colours, a short code and verified
jersey numbers, which the feed uses for its team mark.

### Relevance: Preference V2

A profile (`ProfileV2`) holds three kinds of things:

- **Scope affinities**: sport, competition, team, player or coach, each at a level from −2 to +2,
  tagged with where it came from (explicit, calibration or learned).
- **Event affinities**: deltas for event types, global or scoped (for example *Maccabi × candidate −1*).
- **Overrides**: `always_push`, `never_show` and mute.

Scoring an article:

1. **Visibility.** Does any followed scope match? Matching runs in four tiers: explicit
   competition, legacy league, participant-set inference, then team-membership reach (capped at
   `feed`). If nothing matches, the article is `hidden`.
2. **Affinity layers.** Add the matched scope and event affinities. For the same target, explicit
   beats learned beats calibration, and a scoped entry beats a global one.
3. **Learned adjustments** from feedback. These activate after 3 or more consistent events, are
   capped at ±1, decay with a 90-day half-life, never create an exclusion, and are derived at read
   time rather than written into the profile.
4. **Overrides.** `never_show` hides. `always_push` can raise a story to `push`, but only behind a
   **factual severity gate**: a completed agreement, an imminent renewal or a concrete governance
   step, with the followed scope as the subject of the headline. A boost or a high importance on
   its own never produces a push.

Profiles are populated in three ways: picking interests from the taxonomy catalog, calibration
on 77 synthetic headlines, and feedback ("more / less like this").

### Clustering

Clustering is deterministic, with no embeddings and no LLM. Candidates within a time window are
compared through validated story anchors (subject, transaction verb, event state), Hebrew
transliteration skeletons and claim compatibility. A shared name is necessary but never enough on
its own. On top of that:

- one slot per source per story;
- `analysis` and `interview` are never clustered;
- a live-ticker report is recognized by the title's live position alone, so live in-game score
  updates stay out of every feed;
- clustering never changes an article's score. Collapse happens *after* per-user scoring: a card's
  decision is the highest decision among the members **that user can see**, and hidden members
  never appear.

Notifications are planned per story lineage, so one story produces at most one push even when
five outlets report it.

### Persistence and safety

- **SQLite + SQLAlchemy 2.0**, 34 tables, additive soft migrations at startup that fail loudly.
  Postgres exists only as CI-rehearsed groundwork.
- **The corpus is evidence.** It holds the article ids of every human rating, so code guards
  refuse resets, and stored facts change only through reviewed, backed-up correction scripts
  (`backend/scripts/apply_*.py`). There is never a blanket re-classification.
- **Auth:** Argon2 passwords, HttpOnly cookie sessions, origin and fetch-metadata CSRF checks, email
  verification, Google sign-in, fail-closed admin routers. `DEPLOY_ENV=hosted` refuses dangerous
  dev flags at startup.

### Code and tests

| | |
|---|---|
| Backend | ~36k lines of Python in `backend/app/`, **4,631 pytest tests** |
| Frontend | ~17k lines of JS/JSX in `frontend/src/` (without tests and the design lab), **1,083 Vitest tests**, ESLint + TypeScript checks on JS |
| CI | `checks.yml` (backend + frontend on every PR) · `images.yml` (Docker images, compose smoke test, backup/restore, deploy, host bootstrap and Postgres rehearsals) · `devcontainer.yml` · `lock-refresh.yml` (hash-pinned `requirements.lock`) · `publish-images.yml` |

### Design decisions

| Decision | Why |
|---|---|
| Rules before the LLM | Deterministic, testable, free and fast. The LLM covers the uncertain minority and can be switched off |
| Abstain rather than guess | A wrong fact reaches the feed as truth. A missing fact only costs recall, which is measured |
| Facts separate from decisions | One classification serves every user, and a relevance change never needs re-classification |
| Push only from explicit rules | Push loses its meaning if a score can trigger it. Guy's profile has 6 `always_push` rules in total |
| No embeddings for clustering | Every merge is explainable, and a wrong merge can be traced to one anchor |
| SQLite | One machine, one writer process, WAL for concurrent reads. The hosted stack keeps SQLite; Postgres is only CI-rehearsed groundwork |

## How quality is measured

Unit tests prove the engine does what it was told. **Owner ratings** prove whether it was told the
right thing:

- **Census gate.** 804 articles, each rated by the owner. The engine must not regress. Baseline
  for Guy (2026-11-01): shown precision 95.9%, feed-or-higher recall 73.9%. On the 2026-12-12
  snapshot: 95.8% and 72.5%, the same as on 2026-11-18. **The gate fails** on recall and on one
  extra two-notch disagreement ([#583](https://github.com/Guy-Navon/signal-sports/issues/583)).
  Push on the census rows: 1 of 2 pushes was rated push, and 1 of 7 rated pushes is pushed. The
  Deni profile must not drift (0 flips).
- **N05 gate.** 282 ratings on a frozen July corpus: Guy shown precision 98.3%, push 7/7.
- **Census #3.** 300 articles from November, rated blind, with a sealed held-out half.
- Rerun diffs of the whole corpus, in memory, before any classifier change.

Precision and recall are always read separately, never as one accuracy number. One-notch
disagreements are treated as rating noise.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite 6, Tailwind, TanStack Query, framer-motion. Hebrew/RTL UI with a separate ops console |
| Backend | FastAPI, Python 3.13, SQLAlchemy 2.0 on SQLite (WAL) |
| Worker | Scheduled ingestion cycles behind a single-flight lease |
| Classification | Rules first, then an optional LLM behind guardrails: `openai_compat` (Groq `gpt-oss-20b` in production), Ollama, Gemini or `disabled` |
| Results | Per-competition routing: ESPN (NBA), the EuroLeague's official feed (EuroLeague, EuroCup), Ligat Winner (Israeli basketball and cups), Bamboo (Israeli Premier League); TheSportsDB for everything else and as the fallback when a route goes stale |
| Push | Telegram Bot API (delivery off) |
| Packaging | Public Docker images on GHCR and a Compose stack on a VPS (live since 2026-12-15); deploys by digest with automatic rollback |
| Public demo | Static, read-only export on Firebase Hosting, published hourly from the host |

## What's inside

<table>
<tr>
<td width="50%" valign="top">

### 🎯 Preferences that mean something
Not just on/off toggles. Follow competitions, teams and players, star the ones you must not miss,
and turn each kind of news (transfers, injuries, results, interviews) up or down. What
calibration and feedback learned is listed separately, so it is always clear where a preference
came from.

<img src="docs/assets/readme/preferences-2026-12.png" alt="Preferences page, the what-I-follow tab: players picked for the results page, then a search for teams, leagues and players">

</td>
<td width="50%" valign="top">

### 🏀 Results that are about you
Only games of the teams and leagues you follow, with no general scoreboard: your teams' latest
games first, then scores by day, tonight's schedule, and stat lines for the players you pick.

<img src="docs/assets/readme/results-2026-12.png" alt="Results page: the followed teams' latest games, then real scores by day">

</td>
</tr>
<tr>
<td width="62%" valign="top">

### 🔍 A debug panel that explains every decision
Every article, including the hidden ones, with the full decision path, so a wrong decision is
easy to spot.

<img src="docs/assets/readme/debug-2026-12.png" alt="Debug panel viewing as Guy: every article in the corpus by decision tier">

</td>
<td width="38%" valign="top">

### 📱 Built for the phone
The same feed at a 390 px phone width. Each story row carries a team mark (the club's colours
and a jersey, no logos). The owner opens it over Tailscale.

<img src="docs/assets/readme/feed-mobile-2026-12.png" alt="The feed on a phone-sized screen" width="260">

</td>
</tr>
</table>

All screenshots show real data. They were taken on 2026-12-13 from a copy of the live database, with
Telegram and outbound network off.

**Also:** onboarding (interest picker plus calibration), feedback learning, a private Telegram push
pilot (off), accounts with email verification, password reset and Google sign-in, an ops console
for sources, ingestion runs, LLM QA and profile comparison, and a
[public read-only demo](https://signal-sports-demo.web.app) of Guy's feed and scores.

## Repository structure

```
signal-sports/
├── frontend/        React + Vite + Tailwind (Hebrew/RTL product UI, ops console, public demo entry)
├── backend/
│   ├── app/
│   │   ├── ingestion/       sources, adapters, rules classifier, cycle orchestration
│   │   ├── classification/  LLM gate, providers, merge guardrails, ArticleFacts, event evidence
│   │   ├── taxonomy/        entities and competitions (the single source of truth)
│   │   ├── services/        Preference V2 engine, feed, learning, calibration, auth
│   │   ├── clustering/      deterministic story clustering
│   │   ├── notifications/   planner, outbox, dispatcher, Telegram
│   │   ├── results/         results providers, routing, box-score sync
│   │   ├── qa/              gate logic shared by CI and the local corpus tools
│   │   └── worker.py        the scheduler process
│   ├── scripts/     corpus tools: gates, census, rerun diff, demo export, reviewed correction scripts
│   └── tests/
├── deploy/          hosted-stack Compose, host bootstrap, deploy/backup/restore scripts
├── scripts/         check.ps1, preview.ps1, dev.sh; worker.ps1 / demo-publish.ps1 (PC, retired)
├── docs/            contracts, current state, QA evidence
└── .claude/skills/  Claude Code project workflows
```

## Quick start

```powershell
# backend (from backend/)
python -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r requirements.lock
.venv\Scripts\python -m uvicorn app.main:app --reload        # http://127.0.0.1:8000/docs

# scheduler worker (from backend/, on a copy of the data; the live worker runs on the host)
.venv\Scripts\python -m app.worker                            # needs SCHEDULER_ENABLED=true

# frontend (from frontend/)
npm ci
npm run dev                                                 # http://localhost:5173
```

> **Tip:** `VITE_DATA_MODE=local` runs the frontend on bundled sample data without a backend.
> `VITE_DATA_MODE=backend` (in `frontend/.env.local`) uses the real API.
> `powershell -File scripts\preview.ps1 -Worktree <path>` runs a branch next to the live stack, on
> a copy of the corpus, with Telegram and outbound network off.

**Checks** (the same as CI): `powershell -File scripts\check.ps1` (`-Backend` or `-Frontend` for
one side), or `cd backend; .venv\Scripts\python -m pytest tests -q` and
`cd frontend; npm run lint; npm run typecheck; npm run test; npm run build`.
Details: [backend/README.md](backend/README.md), [frontend/README.md](frontend/README.md).

## Public status API

A read-only health snapshot for an iPhone widget, a status page or an uptime check. It
carries only counts, enum values and timestamps: no error text, hosts, source names or user data.

- **Public file:** `https://signal-sports-status.web.app/status.json`. The host fetches the
  snapshot every 5 minutes and uploads it to its own static Firebase site; the host itself stays
  private ([deploy/status-publish.sh](deploy/status-publish.sh), timer `signal-status.timer`).
  If the API does not answer, the file says `"status": "down"`, `"api": "unhealthy"`.
- **On the tailnet:** `GET /api/status`. No auth and GET only, 30 requests a minute per client,
  served from a 60-second cache ([app/ops/public_status.py](backend/app/ops/public_status.py)).
- **Staleness:** a dead host publishes nothing. Treat a `generatedAt` older than 20 minutes as down.

Field names are stable within `schemaVersion`. Any part that cannot be computed is `null`
and adds `partial_data`, so the document is always valid JSON.

```jsonc
{
  "schemaVersion": 1,
  "generatedAt": "2026-12-15T10:00:00Z",     // ISO 8601 UTC everywhere
  "status": "operational",                    // operational | degraded | down
  "statusReasons": [],                        // worker_stopped | worker_stale | worker_unknown |
                                              // last_sync_failed | sync_stale | sources_failing |
                                              // partial_data | api_unreachable
  "version": "6ce2496abcde",                  // deployed git sha (12), or null
  "worker": "running",                        // running | stopped | error (stale heartbeat) | null
  "workerLastSeen": "2026-12-15T09:58:00Z",
  "api": "healthy",                           // healthy | unhealthy
  "lastSync": "2026-12-15T09:57:00Z",         // newest finished ingestion cycle
  "lastSyncResult": "ok",                     // ok | partial | failed | null
  "lastSuccessfulSync": "2026-12-15T09:57:00Z",
  "nextSyncExpected": "2026-12-15T10:03:00Z",
  "articlesToday": 142,                       // new articles stored, Israel calendar day
  "errorsToday": 3,                           // failed cycles + failed source runs, same day
  "sourcesOk": 6, "sourcesTotal": 7,          // in the newest cycle
  "quality": {                                // offline measurement against owner ratings, NOT live
    "shownPrecision": 0.958, "feedRecall": 0.725,
    "sampleSize": 804, "measuredAt": "2026-11-18", "basis": "census_gate_owner_ratings"
  },
  "history": [                                // 7 Israel days, oldest first, today last
    { "date": "2026-12-15", "articles": 142, "errors": 3, "cycleSuccessRate": 0.98 }
  ],
  "corpus": { "articlesTotal": 41250, "llmClassifiedShare": 0.62, "storyClusters": 9800 }
}
```

**`status`:** `down` when the worker is not running and no cycle has succeeded within 3× the
expected cadence. `degraded` when any reason is listed. Otherwise `operational`. `quality` changes
only when [quality_snapshot.json](backend/app/ops/quality_snapshot.json) is updated after a census
gate run.

## Status and limitations

As of 2026-12-15:

- **Runs on a VPS since 2026-12-15.** API, web and the worker run in Docker Compose on one
  small VM, private over Tailscale; the phone and the desktop reach it only through the tailnet.
  The worker ingests every 5 minutes and restarts with Docker. The real database moved with a
  matching hash and row counts ([DEPLOYMENT.md](docs/DEPLOYMENT.md) §18,
  [#269](https://github.com/Guy-Navon/signal-sports/issues/269)).
- **Not finished:** the nightly encrypted off-host backup is built but not running yet
  ([#639](https://github.com/Guy-Navon/signal-sports/issues/639)), and nothing alerts when
  ingestion stops ([#634](https://github.com/Guy-Navon/signal-sports/issues/634)).
- **The hosted beta is private.** Sign-up is closed; accounts need the owner's approval.
- **The public demo** ([signal-sports-demo.web.app](https://signal-sports-demo.web.app)) is
  read-only and republished every hour from the host.
- **Telegram push is off** since 2026-09-13. The last real push was on 2026-07-24. Wrong trade
  pushes were fixed on 2026-12-13 ([#618](https://github.com/Guy-Navon/signal-sports/issues/618));
  turning it back on is [#251](https://github.com/Guy-Navon/signal-sports/issues/251).
- **Real usage is close to zero**: 6 accounts and 10 feedback events ever.
  The feedback-learning loop has never run on real usage.
- **The census gate is red** since 2026-11-18 (feed-or-higher recall 72.5% against a 73.9%
  baseline, [#583](https://github.com/Guy-Navon/signal-sports/issues/583)).
- **Recall gap:** stories that name no registered team or person are often hidden. Outside
  Maccabi and Hapoel Tel Aviv, Israeli-league players and coaches are not in the taxonomy yet.
- **Hebrew only.** English sources (Eurohoops, Sportando) and title translation are post-MVP.

## Docs

Start here (cold start, no history needed):

- [docs/CURRENT_PROJECT_STATE.md](docs/CURRENT_PROJECT_STATE.md): **the authoritative current
  state**. Status at a glance, architecture, production config, open work and how to run.
- [docs/RELEVANCE_CONTRACT.md](docs/RELEVANCE_CONTRACT.md): the umbrella contract (pipeline map,
  decision semantics, architecture invariants, quality gate).
- [CLAUDE.md](CLAUDE.md) and [docs/PRODUCT_UNDERSTANDING.md](docs/PRODUCT_UNDERSTANDING.md):
  product intent and vision. [AGENTS.md](AGENTS.md): the branch-and-PR delivery workflow.
- [docs/README.md](docs/README.md): the index of every active and archived doc.

<details>
<summary><b>Layer contracts</b></summary>

[ARTICLE_FACTS](docs/ARTICLE_FACTS.md) ·
[RELEVANCE_VISIBILITY_CONTRACT](docs/RELEVANCE_VISIBILITY_CONTRACT.md) ·
[PREFERENCE_MODEL_V2](docs/PREFERENCE_MODEL_V2.md) · [INTERESTS](docs/INTERESTS.md) ·
[CALIBRATION_V2](docs/CALIBRATION_V2.md) · [FEEDBACK_LEARNING](docs/FEEDBACK_LEARNING.md) ·
[TAXONOMY](docs/TAXONOMY.md) · [LLM_CLASSIFICATION](docs/LLM_CLASSIFICATION.md) ·
[RSS_QUALITY_GUARDRAILS](docs/RSS_QUALITY_GUARDRAILS.md) · [RSS_INGESTION](docs/RSS_INGESTION.md) ·
[CLUSTERING](docs/CLUSTERING.md) · [FEED_FRESHNESS](docs/FEED_FRESHNESS.md) ·
[SCHEDULER](docs/SCHEDULER.md) · [NOTIFICATIONS](docs/NOTIFICATIONS.md) ·
[RESULTS](docs/RESULTS.md) · [USER_PLATFORM](docs/USER_PLATFORM.md) ·
[FRONTEND_DESIGN_SYSTEM](docs/FRONTEND_DESIGN_SYSTEM.md) ·
[MOBILE_REMOTE_ACCESS](docs/MOBILE_REMOTE_ACCESS.md) · [DEPLOYMENT](docs/DEPLOYMENT.md) ·
[HOSTING_PLAN](docs/HOSTING_PLAN.md) · [TITLE_TRANSLATION](docs/TITLE_TRANSLATION.md) (post-MVP)

</details>

**Evidence:** [docs/qa/](docs/qa/) holds the census and N05 ground truth, gate baselines and their
data files. [AUDIT_REPORT.md](AUDIT_REPORT.md) is the latest repository audit (2026-11-17);
[docs/audits/2026-09-05.md](docs/audits/2026-09-05.md) is the September one.

---

<div align="center">
<sub>Security reports: see <a href="SECURITY.md">SECURITY.md</a>.</sub>
</div>
