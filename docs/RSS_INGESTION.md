# Sources & Ingestion

**Status: living contract** for the configured news sources, the adapters that read
them, and what one ingestion pass does to an item before it becomes an article.
Last updated: 2026-12-14 (#439: a total ONE outage is recorded as a failure, §4; earlier: 2026-11-06 #365, a failed RSS fetch is recorded as a failure, §3 and §4; 2026-11-01 #258, ONE enabled by the owner after the 2026-10-30 probe; 2026-10-12 truth sweep, which absorbed the former `HEBREW_RSS_SOURCE.md`).

Related contracts: scheduling, the worker and the single-flight lease are in
[SCHEDULER.md](SCHEDULER.md). Source-level URL and language filters and the deterministic
classifier changelog are in [RSS_QUALITY_GUARDRAILS.md](RSS_QUALITY_GUARDRAILS.md). The
LLM gate and merge guardrails are in [LLM_CLASSIFICATION.md](LLM_CLASSIFICATION.md). The
facts stage is in [ARTICLE_FACTS.md](ARTICLE_FACTS.md), and story grouping is in
[CLUSTERING.md](CLUSTERING.md).

---

## 1. Configured sources

Code defaults live in `backend/app/ingestion/config.py`. A runtime override in the
`source_overrides` table wins over the code default. Overrides are set from the Sources page
toggle or `PATCH /api/ingest/sources/{source_id}` (body `{"enabled": bool}`), and they survive
restarts. Every runtime consumer resolves the effective state through
`app/ingestion/source_state.py`: run-all ingestion, the scheduler, `GET /api/ingest/sources`
and source health.

| source_id | Display | Type | Code default | **Live state (local DB, re-checked 2026-11-01)** | Endpoint |
|---|---|---|---|---|---|
| `walla_sport` | וואלה ספורט | rss | enabled | enabled | `https://rss.walla.co.il/feed/7` |
| `israel_hayom_sport` | ישראל היום ספורט | rss + `/sport/` allowlist | enabled | enabled | `https://www.israelhayom.co.il/rss.xml` |
| `ynet_sport` | ynet ספורט | rss | enabled | enabled | `https://www.ynet.co.il/Integration/StoryRss3.xml` |
| `sport5_sport` | ערוץ הספורט | html_scrape (pilot): news sitemaps + card subtitles | **disabled** | **enabled by override** | sitemaps `https://www.sport5.co.il/sitemap/{articles,nba}/news-sitemap.xml` (#603); cards from the home page and `world.aspx?FolderID=4467` (basketball hub) |
| `one_sport` | ONE ספורט | html_scrape (public JSON) | enabled | **enabled by override (2026-11-01)** | `https://api.one.co.il/JSON/v6/Articles/Category/{1,2,3,5,7,155}` |
| `eurohoops` | Eurohoops | rss (English) | disabled | disabled | `https://www.eurohoops.net/feed/` |
| `sportando` | Sportando | rss (English/Italian) | disabled | disabled (override) | `https://sportando.basketball/feed/` |

**The live state now differs from the code defaults only for Sport5.** Until 2026-11-01 ONE also
differed. Both overrides were already in
the 2026-07-10 backup (`signal_sports.pre_reliability_backfill.backup.db`), and `one_sport` has
no `ingestion_runs` row in that backup, in the July 18 frozen copy or in the live DB. So ONE was
switched off within five days of being added (2026-07-05), before it ever ran on a schedule.
The `source_overrides` table stores no timestamp or reason, and no commit, doc or issue records
why. From the 2026-07-12 rebuild after the #106 wipe until 2026-11-01 the corpus held **zero** ONE
articles; the owner enabled ONE on 2026-11-01 (#258, see below).
`sport5_sport` has run on every cycle; it is a production source in practice, even though the
code still labels it a pilot.

**Owner decision, 2026-11-01 (#258): ONE is enabled** (runtime override `one_sport=true`, set
after the probe below). Its first live cycle (2026-11-01 06:26 UTC) fetched and inserted 50
articles with 0 failures. 15 of its 25 LLM calls hit Groq free-plan 429s during the post-outage
backlog burst and fell back to rules; at the steady ~30 calls a day this is not expected to
recur. **Sport5 stays enabled by override**; removing its code-default "pilot" label is a
separate follow-up (#395). To roll back ONE, switch its Sources card to כבוי.

**#258 probe, 2026-10-30.** `backend/scripts/one_sport_probe.py`
runs the real `OneSportAdapter.fetch()` (six GETs, the adapter's own headers), with no DB
writes. It reads a corpus copy opened `mode=ro`.

- **ONE works today. The API has not changed.** All six category endpoints returned HTTP 200 JSON
  with 10 items each. The adapter parsed 48 unique Hebrew items, every one with a date and a
  subtitle; it skipped 6 video items and dropped 6 cross-endpoint duplicates, and no item
  failed to parse. None of the 48 URLs is in the corpus. 13 of the 48 (27%) come from the
  basketball lists (category 2 Israeli, 5 world); the deterministic classifier calls 11 of them
  basketball (23%). That is about 68 items a day from the list rates, against about 104 a day
  from the four live Hebrew sources (686 new articles over the 6.6 days the copy covers). The
  LLM gate would call the LLM for 23 of the 48. Over the same window, the live sources' call
  rate was 27%, at about 1.2 s a call. Of the 25 items published before the copy's last run, about 5 have a same-story
  article from another source (a title-token heuristic). That includes 2 of the 6 Israeli
  basketball items. Two of the four unmatched ones, a Hapoel Emek coach candidate and Meir's
  army status, have no article anywhere in the corpus.
- **Finding: ONE URL sport hints almost never fire.** 45 of 48 URLs are the generic
  `/Article/<id>.html` shape; only 2 carried a category id. The endpoint category is a much
  stronger sport signal, but the adapter does not keep it. Carrying it into the hint would be a
  separate, reviewed change (`signal-classification-change`). The adapter is not broken.
- **Sport5 also works today.** The same day, the fetch-only `source_probe.py` parsed 10 cards
  (newest 43 h old: the basketball page updates slowly). Over the last 30 days it had 2,790
  runs, 0 errors and 93 new articles (about 3 a day). 214 of its 216 stored articles (99%) are
  basketball.
- **Recommendation (adopted 2026-11-01):** enable ONE, then review its first day in Debug per
  `signal-real-data-qa`. Done through the same override the Sources page toggle writes (the ONE
  ספורט card; `PATCH /api/ingest/sources/one_sport` with `{"enabled": true}` as the admin), so the
  card switches it back off. Promoting Sport5 out of "pilot" in `config.py` is #395.

English sources and translation are **post-MVP**: the product is Hebrew-only. Do not re-enable
`eurohoops` or `sportando` as a side effect of other work. The translation path they need is
preserved but disabled ([TITLE_TRANSLATION.md](TITLE_TRANSLATION.md)).

### Per-source notes

- **Walla Sport.** Feed 7 is the sport section (about 30 items per fetch). Article URLs are
  uniformly `sports.walla.co.il/item/<id>` and carry **no category signal**, so Walla can never
  have URL sport hints. Its sport comes from keywords, entities and the gated LLM. Walla
  `<description>` is the article's lede paragraph, and `clean_subtitle()` cuts it at the last
  complete sentence within 240 characters.
- **Israel Hayom Sport.** The feed is a general 100-item news feed, of which about 21 items are
  sport. `allowed_url_patterns=("/sport/",)` keeps only sport items and counts the rest as
  `skipped_filtered`. Because the feed holds only 100 items, the 5-minute cadence is what keeps
  sport items from aging out between fetches.
- **Ynet Sport.** Official RSS 2.0, about 30 items per fetch. `description` holds a thumbnail
  block plus a teaser, and the subtitle cleaner keeps the teaser. The non-standard `tags`
  element is not stored.
- **Sport5.** It has no public RSS, but its `robots.txt` declares Google News sitemaps, and
  since #603 (2026-11-30) they are the article list: `sitemap/articles` (the whole site, about 70
  articles a day over a rolling two days) and `sitemap/nba` (about 12 a day). Each entry has an
  exact publication time, a title, keywords and an image; the adapter keeps the URL, the title and
  the time. The NBA sitemap lists stories on `nba.sport5.co.il`; every Sport5 article URL is
  rewritten to `https://www.sport5.co.il/articles.aspx?FolderID=F&docID=D`, the identity all
  stored rows use, so a story in both sitemaps and on a card is one item. The `games` and `video`
  sitemaps are not read. The sitemap has no subtitle, so the adapter also scrapes the home page
  and the basketball hub (`world.aspx?FolderID=4467`) and attaches a card's subtitle by URL. On
  2026-11-30 the cards covered 19 of the 20 newest sitemap entries; older entries on a first run
  arrive without one. A card that is in no sitemap is dropped, because most cards carry no
  timestamp and an undated evergreen card would enter stamped "now". There is no fallback to the
  card list while sitemaps are configured (see §4). Cards are found by URL shape (`articles.aspx`
  + `docID=`), and sitemap entries must canonicalise to that shape too; card subtitles and
  `DD.MM.YY - HH:MM` timestamps are parsed, with Israel time converted to UTC.
  - **Why it changed:** until #603 the adapter scraped only Israeli basketball (`FolderID=273`)
    and EuroLeague (`404`, #580). The Deni Avdija injury stories of 2026-11-30 were listed only
    on the NBA pages and never arrived, and 328 of 516 stored Sport5 rows (64%) carried the
    ingest-time fallback because their card had no timestamp. The first sitemap fetch listed 166
    articles, of which 6 were already stored.
  - The footer legal folder is blocked with `blocked_url_patterns=("folderid=413&",)` (#97). That
    folder now also carries a few general-interest articles (2 of 143 on 2026-11-30); they stay
    blocked. A dead or unreadable sitemap is a recorded failure (§4), a card-page redesign only
    costs subtitles, and neither crashes a run.
- **ONE.** It has no news RSS: the probes return 404, and `sites.one.co.il/rss/video/itunes` is
  podcast media. The adapter reads the public JSON article lists that the ONE homepage calls,
  using `Title.Main` → title, `Title.Secondary` → subtitle, `URL.PC` → URL, and `Date` (Israel
  local time) → UTC. It skips `IsVideo=true` items and never fetches article bodies. Each
  category endpoint returns its newest 10 items (2026-10-30). While the worker runs, the 5-minute
  cadence loses nothing. The busiest list (category 1, Israeli football) spans only about 8 h,
  so a longer worker outage drops items. `backend/scripts/one_sport_probe.py` is the read-only health and impact probe
  (`--db <copy>`, `--save-raw`, `--replay`).

### URL sport hints (`backend/app/classification/source_hints.py`)

A hint is the **first** sport check in the deterministic classifier and overrides an LLM sport
in merge Guardrail 7. Every rule is source-scoped, so there are no generic URL patterns.

| Source | Basketball | Football | Tennis | No hint (falls through) |
|---|---|---|---|---|
| `israel_hayom_sport` | `/sport/israeli-basketball/`, `/sport/world-basketball/` | `/sport/world-soccer/`, `/sport/israeli-soccer/` | — | `/sport/other-sports/`, `/sport/opinions-sport/` |
| `ynet_sport` | `/sport/israelibasketball/`, `/sport/worldbasketball/` | `/sport/worldsoccer/`, `/sport/worldcup…`, `/sport/israelisoccer/` | `/sport/tennis/` | `/sport/article/`, `livegame.ynet.co.il` |
| `sport5_sport` | `FolderID=274` (exact value) | — | — | every other folder (11840/405/416 are deliberately unmapped: too little evidence) |
| `one_sport` | category ids 2, 5 in `/Article/NN-NN/<id>,…` | ids 1, 3, 155 | — | id 7 and generic `/Article/<id>.html` (45 of 48 fetched URLs on 2026-10-30, so the hint rarely fires) |
| `walla_sport` | — | — | — | always (no category in the URL) |

### Candidates probed and rejected

The probes ran in PR 8 and PR 10 (June 2026). Before probing again, check the history here
and in `backend/scripts/probe_hebrew_rss.py`.

| Source | What was tried | Outcome |
|---|---|---|
| Walla | `feed/1`, `/2`, `/5`, `/7`, `/22`, `/31` | `feed/7` is sport. **Accepted** |
| Israel Hayom | `/rss.xml`, `/rss/sport.xml`, `/sport/rss.xml`, `/sport/?feed=rss2`, `/sport/feed/` | only `/rss.xml` is valid. **Accepted with a URL allowlist** |
| Ynet | `AjaxRSSFeed.aspx?type=1025/1026/1027`, `/sport/rss`, `/sport/feed` | all 404. The official `Integration/StoryRss3.xml` was found later. **Accepted** |
| ONE | `/rss`, `/feed/`, `/sport/rss`, `/rss.xml`, homepage `<link>` scan | no news RSS. **Accepted via the public JSON API** |
| Sport5 | RSS endpoint variants | no public feed. **Scraping pilot**, then the Google News sitemaps from `robots.txt` (#603) |
| Maariv | sport-category RSS variants | returns general news. Rejected |
| X/Twitter | — | rate-limited, needs auth, short-form. Deferred |

---

## 2. What one ingestion pass does

Every trigger (worker tick, startup catch-up, `POST /api/ingest/run`,
`POST /api/ingest/scheduler/run-now`) goes through `orchestrate_cycle()` in
`app/ingestion/orchestration.py`, behind the durable single-flight lease. Per source,
`run_ingestion()` → `_run_source()` (`app/ingestion/ingestion_service.py`) runs these steps:

```
adapter.fetch()                       adapters/factory.py → rss | sport5 | one; a raise fails this source only (§4)
  → _should_filter()                  blocked_url_patterns → allowed_url_patterns → allowed_languages
  → URL dedup                         article id = rss_<sha1(url)[:20]>; existing URL → skipped_duplicate,
                                      except a stale live-ticker row rewritten as the final report → refresh (#579)
  → _normalise()                      new items and refreshed rows:
      language detection              (URL path → Unicode script → Italian heuristic → source default)
      translation                     disabled in the MVP; Hebrew never translates
      published_at normalisation      missing → bounded ingest-time fallback; >15 min future → clamped (#174)
      source URL sport hint
      deterministic classify()        title first; the subtitle only fills gaps
      LLM gate → provider → merge     Hebrew broad sources only, when CLASSIFICATION_PROVIDER != disabled
      league/sport normalisation, basketball entity enrichment
      build_article_facts()           evidence-weighted sport, explicit competitions, entity_ids, trace
      post-facts event re-validation  event semantic evidence; unsupported → news (+ abstention reason)
  → insert (articles)                 or refresh_from_source() for a refreshed row (#579)
  → story-anchor enrichment           always on, deterministic (#141)
  → clustering stage                  CLUSTERING_ENABLED; failure leaves articles unclustered
```

After all sources, the cycle runs notification planning, then dispatch (Telegram, when
enabled), then the results sync (when enabled and not throttled), then retention cleanup
(currently disabled). Each stage failure degrades the cycle to `succeeded_with_warnings` and
never invalidates the ingestion. See [SCHEDULER.md](SCHEDULER.md) and
[NOTIFICATIONS.md](NOTIFICATIONS.md).

**Stored rows are never reclassified by ingestion**, with one narrow exception (the stale
live-ticker refresh below). A classifier change reaches only newly ingested articles. Correcting stored rows is a separate, explicit decision: a targeted, reviewed
correction script, or `POST /api/classify/backfill`. Never run a blanket rules-only backfill. It
destroys LLM-assisted facts (F-N05-6 in [qa/N05_FEED_GROUND_TRUTH.md](qa/N05_FEED_GROUND_TRUTH.md)).

### Article fields written at ingestion

| Field | Value |
|---|---|
| `id` | `rss_<sha1_of_url[:20]>`, stable and deterministic |
| `source`, `source_display_name`, `url` | from the config and the item |
| `title` | the raw Hebrew title (the translated title only when translation is active) |
| `original_title`, `translated_title` | `None` for Hebrew-native articles |
| `subtitle` | cleaned `<description>` / card text: HTML stripped, sentence-aware, ≤240 characters |
| `published_at`, `published_at_meta` | normalised publication time, UTC, plus its provenance (NULL = source-provided). This is the feed-freshness clock ([FEED_FRESHNESS.md](FEED_FRESHNESS.md)) |
| `sport`, `league`, `entities`, `event_type`, `event_certainty`, `importance`, `confidence`, `tags` | classification result after merge, facts and event validation |
| `primary_competition`, `article_competitions`, `entity_ids`, `classification_trace`, `taxonomy_version` | ArticleFacts ([ARTICLE_FACTS.md](ARTICLE_FACTS.md)) |
| `classified_by`, `classification_provider`, `classification_reason`, `classification_confidence` | LLM provenance (`rules`, `llm`, `llm+rules_guardrail`, `rules_fallback_*`); a provider label such as `ollama:qwen2.5:3b-instruct` |
| `story_anchors`, `anchor_validator_version`, `cluster_id` | clustering facts ([CLUSTERING.md](CLUSTERING.md)) |

### Deduplication vs clustering

URL dedup (`app/ingestion/dedup.py`) is exact: the same URL is the same article. It is
independent of **story clustering**, which groups different URLs that report one real-world
story, cross-source and intra-source. Clustering is active in production and documented in
[CLUSTERING.md](CLUSTERING.md). The two mechanisms never share state.

### Stale live-ticker refresh (#579)

ONE, ynet and Walla rewrite a live blog ("רבע 1, 05:12: מכבי תל אביב - אולימפיאקוס 5:2")
into the final report **at the same URL**. Plain URL dedup kept the ticker title, and the
live-score hide rule ([RELEVANCE_CONTRACT.md](RELEVANCE_CONTRACT.md), owner rule 2026-11-16)
kept the story out of every feed. `_known_url_action()` in `ingestion_service.py` now decides
what a known URL means:

| Stored title | Fetched title | Action |
|---|---|---|
| live ticker (`is_live_score_update`) | not a ticker, different text | **refresh** the row in place |
| live ticker | another ticker | duplicate: the row stays hidden; refreshing would churn every cycle |
| not a ticker | different text | duplicate, counted as `known_url_title_changed` (measurement only) |
| any | same text (ignoring outer whitespace) | duplicate |

A refresh runs the normal `_normalise()` path (language, rules, LLM gate, merge, ArticleFacts)
and `article_repository.refresh_from_source()` overwrites the title and classification fields
while keeping `id`, `url` and `source`. `published_at` moves forward only. Story anchors are
cleared and the row goes through anchor enrichment and clustering with the cycle's new rows, so
`reconcile_scope` moves it out of the ticker cluster. The previous title, event type and time
are kept in `classification_trace.refreshed_from` (`reason: live_ticker_rewritten`). A row in
`protected_articles` (human-rated ground truth) is never refreshed; it is counted as
`refresh_skipped_protected`. The three counters are in the run `metrics` JSON, and
`refreshed` is also on `SourceIngestResult` and the cycle summaries.

---

## 3. Run results and persistence

`POST /api/ingest/run` returns one `SourceIngestResult` per source (`app/models/ingestion.py`):

- **counts:** `fetched`, `inserted`, `refreshed` (#579), `skipped_filtered`, `skipped_duplicate`, `failed`, `errors`
- **timing and LLM:** `fetch_ms`, `total_ms`, `llm_attempts`, `llm_successes`, typed
  fallbacks (`connect_error`, `timeout`, `http_error`, `bad_response_shape`, `unparseable_json`,
  `low_confidence`, plus the legacy `timeout_or_parse` sum), `llm_avg_ms`, `llm_p95_ms`,
  `llm_skipped`, and the skip and call reasons
- **clustering:** `clustering_ran`, `clusters_created`, `articles_appended_to_clusters`,
  `articles_left_unclustered`, `clusters_removed`, `clustering_failed`, `clustering_error`

Persisted per source and run in `ingestion_runs`: the counts except `skipped_filtered`,
`status`, `error_message`, `cycle_id`, and the **`metrics` JSON** (the LLM dependency metrics,
schema v2, issue #31; see [LLM_CLASSIFICATION.md](LLM_CLASSIFICATION.md)). Per cycle,
`scheduler_cycles` holds the trigger, status, per-source summary, notification and cleanup
summaries, and a config snapshot.

### A failed fetch vs a quiet source (#365)

When `adapter.fetch()` raises, that source's run has `status = error`, `fetched_count = 0`,
`failed_count = 1` and `error_message = "Fetch error for <source>: <reason>"`. `failed` otherwise
counts items, so `failed = 1` with `fetched = 0` means the fetch itself. The source's other stages
see no items, and the next source runs as usual. There is no fetch checkpoint: a failed fetch
writes no articles, and URL dedup makes the next good fetch pick up whatever the feed still lists.

The cycle ends `succeeded_with_warnings`, or `failed` when no source fetched or inserted anything.
A `failed` cycle counts in `consecutive_failures` and `ingestion_degraded`, and does not move
`last_successful_cycle`, so the feed's "updated N minutes ago" line
([FEED_FRESHNESS.md](FEED_FRESHNESS.md)) stops advancing and warns after 30 minutes. Source health
shows `freshness = error` with the message, and `/api/scheduler/health` lists the source in
`last_source_failures`.

A source with `status = ok` and `fetched_count = 0` was reachable and listed nothing, for the RSS
adapter. The scrape adapters do not make this distinction yet (§4).

### Operating endpoints (admin-gated)

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/ingest/run[?source_id=X]` | One cycle, all effectively-enabled sources or one source (a single-source run works even when the source is disabled). Returns 409 `ingestion_already_running` while the lease is held |
| `POST` | `/api/ingest/scheduler/run-now` | Same path as a scheduled tick |
| `GET` | `/api/ingest/sources` | Sources with type, `is_pilot` and the effective `enabled` |
| `PATCH` | `/api/ingest/sources/{source_id}` | Runtime enable/disable (a persisted override) |
| `GET` | `/api/ingest/source-health` | Per-source freshness: `disabled` → `never_run` → `error` → `stale` (latest run older than 2× the interval) → `healthy` |
| `GET` | `/api/ingest/runs`, `/api/ingest/quality` | The run log, and the classification quality report (incl. the `unknown_sport` block, #194) |
| `GET` | `/api/scheduler/health`, `/api/scheduler/cycles` | Worker liveness and cycle history ([SCHEDULER.md](SCHEDULER.md)) |

The Sources page (ops console, backend mode) drives all of these.

---

## 4. Adapters

| Module | Role |
|---|---|
| `adapters/base.py` | `RawSourceItem(source_id, url, title, published_at, summary)`, the `SourceAdapter.fetch()` interface and `SourceFetchError` |
| `adapters/factory.py` | `build_adapter(cfg)` maps `source_type` (and, for `html_scrape`, the source id) to an adapter. Everything after `fetch()` is identical for every source type |
| `adapters/rss_adapter.py` | feedparser. Skips entries without a link or title; uses `published_parsed`/`updated_parsed` |
| `adapters/sport5_adapter.py` | httpx + ElementTree for the news sitemaps (a DTD is refused) + BeautifulSoup (`html.parser`) for the cards. The fixture-only tests use `tests/fixtures/sport5_news_sitemap.xml` and `tests/fixtures/sport5_category.html` |
| `adapters/one_adapter.py` | the ONE public JSON lists. Malformed items are tolerated one by one; no readable list at all raises `SourceFetchError` (#439) |

**Failures differ by adapter.** Whatever an adapter raises is caught per source in `_run_source()`
(`ingestion_service.py`), so one source's outage never stops another source.

- **RSS raises `SourceFetchError`** (#365) when `feedparser.parse` raises (for example a read
  timeout), when HTTP `status >= 400` (even if the body has entries), when the result is `bozo`
  with no entries (a connection error, an HTML page, XML too broken to yield an entry), or when it
  has no entries and no feed `version` (`not_a_feed`: an empty body, non-feed XML). The last rule is
  what catches a dead target behind a redirect, because after following one feedparser overwrites
  `status` with the 3xx, so `302 -> 404` shows `status = 302`. The message is a short reason only
  (`http_403`, `URLError`, `SAXParseException`, `not_a_feed`), because it is persisted and exception
  text can carry a URL; the full detail goes to the log.
- **RSS stays a success** for a `bozo` feed that has entries (many real feeds are slightly
  malformed), a valid feed with no entries (RSS, Atom and RDF all carry a `version`), a feed behind
  a followed redirect, and a result with no `status`. The adapter sends no conditional requests, and
  a 304 would still count as empty, not failed.
- **Known limits of the RSS rule:** behind a redirect the error status stays hidden, so a target
  that answers an error status with a valid feed body reads as that feed: entries ingest, and a
  valid empty feed reads as empty. A valid empty feed served with a non-XML content type is `bozo`,
  so it reads as a failure.
- **Sport5 raises `SourceFetchError`** (#603, the Sport5 half of #439) when no sitemap answers
  with a readable `urlset`, even if the card pages answer. The reason is the first failing
  endpoint's (`http_404`, `ConnectError`, `unparseable_sitemap`). Falling back to the cards was
  rejected in review: the home page yields about 60 undated cards that would enter stamped "now"
  behind a run that looks healthy, while the sitemaps' two-day window refills a short outage. A
  partial failure stays a success and costs only its part: one failed sitemap loses its entries,
  a failed card page loses subtitles. Readable sitemaps with no entries are a healthy empty
  result. A config without sitemaps keeps the card list and raises only when no page answers.
- **ONE raises `SourceFetchError`** (#439) when none of its category endpoints answers with a
  readable article list. The reason is the first failing endpoint's: `http_<status>`, the error
  class (`ConnectError`, `ReadTimeout`), `unparseable_payload` (a body that is not JSON) or
  `unexpected_payload` (JSON without the `Data.Articles` object, i.e. an API change). As with
  Sport5, a partial failure stays a success and costs only that endpoint's items, and readable
  lists with no articles are a healthy empty result. A single endpoint that keeps failing is
  therefore visible only in the log and in `scripts/one_sport_probe.py`, the same limit #605
  tracks for one Sport5 sitemap.

## 5. Adding or changing a source

Use the `signal-source-onboarding` skill (`.claude/skills/`). In short: confirm what the site
actually serves, using this doc's probe history. Add an `RSSSourceConfig` entry, with
`allowed_url_patterns` or `blocked_url_patterns` and `allowed_languages` as needed. Add a
source-scoped URL hint only with live-page verification and corpus evidence. Use fixture-based
tests, never the live site. Then update the table in §1 and the sources section of
[CURRENT_PROJECT_STATE.md](CURRENT_PROJECT_STATE.md).
