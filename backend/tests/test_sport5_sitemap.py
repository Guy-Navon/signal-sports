# The end-to-end test runs the admin-gated ingest route under admin_client.
"""Sport5 Google News sitemaps as the article list (#603).

The scraper used to read two basketball category pages only, so a Deni Avdija
injury story listed on the NBA pages never reached the corpus (2026-11-30), and
most cards carry no timestamp (64% of stored Sport5 rows used the ingest-time
fallback). The site's robots.txt declares Google News sitemaps that list every
article from the last two days with an exact publication time. The adapter now
reads them as the article list and uses the category pages only to fill in a
card subtitle by URL. With no readable sitemap the run is a recorded failure,
not a fallback to the mostly undated cards.

All tests are fixture-driven: httpx.get is patched, no test touches the live site.
"""

import pathlib
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.ingestion.adapters.base import SourceFetchError
from app.ingestion.adapters.factory import build_adapter
from app.ingestion.adapters.sport5_adapter import (
    Sport5ScrapeAdapter,
    canonical_article_url,
    parse_news_sitemap,
)
from app.ingestion.config import get_source_config

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
SITEMAP_XML = (FIXTURES / "sport5_news_sitemap.xml").read_text(encoding="utf-8")

BASE_URL = "https://www.sport5.co.il/"
SITEMAP_URL = "https://www.sport5.co.il/sitemap/articles/news-sitemap.xml"
NBA_SITEMAP_URL = "https://www.sport5.co.il/sitemap/nba/news-sitemap.xml"
HOME_URL = "https://www.sport5.co.il/"
HTTPX_GET = "app.ingestion.adapters.sport5_adapter.httpx.get"

INJURY_URL = "https://www.sport5.co.il/articles.aspx?FolderID=403&docID=569533"
INJURY_TITLE = "צפו: רגע הפציעה של דני אבדיה מול ניו אורלינס"
INJURY_SUBTITLE = "פורטלנד עדכנה לגבי מצבו של הכוכב הישראלי, שלא חזר למחצית השנייה"

# The NBA sitemap lists its stories on the nba. host; the www. URL serves the same
# article and is the identity every stored Sport5 row already uses.
NBA_SITEMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://nba.sport5.co.il/articles.aspx?FolderID=403&amp;docID=569533</loc>
    <news:news>
      <news:publication_date>2026-11-30T02:54:34+02:00</news:publication_date>
      <news:title><![CDATA[צפו: רגע הפציעה של דני אבדיה מול ניו אורלינס]]></news:title>
    </news:news>
  </url>
  <url>
    <loc>https://www.sport5.co.il/articles.aspx?FolderID=411&amp;docID=569526</loc>
    <news:news>
      <news:publication_date>2026-11-30T00:15:50+02:00</news:publication_date>
      <news:title><![CDATA[בפעם הרביעית ברצף: איטליה זכתה בדייויס]]></news:title>
    </news:news>
  </url>
</urlset>
"""

# Home-page cards: the injury story with its subtitle (no timestamp on the card),
# an older evergreen feature that is not in any sitemap, and the ToS footer link.
CARDS_HTML = f"""
<html><body>
<div class="card">
  <a href="/articles.aspx?FolderID=403&docID=569533">{INJURY_TITLE}</a>
  <p>{INJURY_SUBTITLE}</p>
</div>
<div class="card">
  <a href="/articles.aspx?FolderID=403&docID=560001">הקבוצה שלו: מסקנות מהבכורה של פורטלנד</a>
  <p>כתבת עומק ישנה שאין לה חותמת זמן בכרטיס</p>
</div>
<footer><a href="/articles.aspx?FolderID=413&docID=50633">תנאי השימוש ומדיניות פרטיות אתר ספורט 5</a></footer>
</body></html>
"""


def _resp(text: str) -> MagicMock:
    resp = MagicMock()
    resp.text = text
    resp.raise_for_status = MagicMock()
    return resp


def _http_error(status: int) -> MagicMock:
    resp = _resp("")
    resp.raise_for_status.side_effect = httpx.HTTPStatusError(
        str(status), request=MagicMock(), response=MagicMock(status_code=status)
    )
    return resp


def _serve(pages: dict):
    """httpx.get stand-in: a str is served as the body; an exception is raised;
    a MagicMock is returned as is (e.g. an HTTP error response)."""
    def get(url, **kwargs):
        page = pages[url]
        if isinstance(page, Exception):
            raise page
        if isinstance(page, MagicMock):
            return page
        return _resp(page)
    return get


def _adapter(sitemaps=(SITEMAP_URL, NBA_SITEMAP_URL), pages=(HOME_URL,)):
    return Sport5ScrapeAdapter(
        source_id="sport5_sport",
        category_urls=tuple(pages),
        base_url=BASE_URL,
        sitemap_urls=tuple(sitemaps),
    )


def _fetch(pages: dict, **kwargs):
    with patch(HTTPX_GET, side_effect=_serve(pages)):
        return _adapter(**kwargs).fetch()


# ── Sitemap parsing ───────────────────────────────────────────────────────────

class TestParseNewsSitemap:
    def test_entries_with_a_title_become_items(self):
        entries = parse_news_sitemap(SITEMAP_XML)
        # The entry without a <news:title> is skipped.
        assert [e.url for e in entries] == [
            "https://www.sport5.co.il/articles.aspx?FolderID=411&docID=569526",
            "https://www.sport5.co.il/articles.aspx?FolderID=64&docID=569518",
            "https://www.sport5.co.il/articles.aspx?FolderID=405&docID=569507",
            "https://www.sport5.co.il/articles.aspx?FolderID=274&docID=569470",
        ]

    def test_publication_date_is_converted_to_utc(self):
        entries = {e.url: e for e in parse_news_sitemap(SITEMAP_XML)}
        winter = entries["https://www.sport5.co.il/articles.aspx?FolderID=411&docID=569526"]
        summer = entries["https://www.sport5.co.il/articles.aspx?FolderID=405&docID=569507"]
        assert winter.published_at == datetime(2026, 11, 29, 22, 15, 50, tzinfo=timezone.utc)
        assert summer.published_at == datetime(2026, 7, 1, 16, 40, 21, tzinfo=timezone.utc)

    def test_missing_publication_date_is_none(self):
        entries = {e.url: e for e in parse_news_sitemap(SITEMAP_XML)}
        undated = entries["https://www.sport5.co.il/articles.aspx?FolderID=274&docID=569470"]
        assert undated.published_at is None

    def test_title_html_entities_and_spacing_are_normalised(self):
        entries = {e.url: e for e in parse_news_sitemap(SITEMAP_XML)}
        title = entries["https://www.sport5.co.il/articles.aspx?FolderID=405&docID=569507"].title
        assert title == "26 נק' לאבדיה בניצחון על גולדן סטייט"

    def test_nba_host_is_rewritten_to_the_www_identity(self):
        urls = [e.url for e in parse_news_sitemap(NBA_SITEMAP_XML)]
        assert urls[0] == INJURY_URL

    @pytest.mark.parametrize("bad", [
        "",
        "<html><body>not a sitemap</body></html>",
        "<urlset><url><loc>broken",
    ])
    def test_unparseable_or_foreign_document_raises(self, bad):
        with pytest.raises(ValueError):
            parse_news_sitemap(bad)

    def test_document_type_declarations_are_refused(self):
        # Entity expansion is the classic XML bomb; a news sitemap never needs a DTD.
        bomb = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]>'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>')
        with pytest.raises(ValueError):
            parse_news_sitemap(bomb)

    def test_a_valid_empty_sitemap_is_an_empty_list(self):
        empty = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        assert parse_news_sitemap(empty) == []


class TestCanonicalArticleUrl:
    @pytest.mark.parametrize("raw", [
        "https://nba.sport5.co.il/articles.aspx?FolderID=403&docID=569533",
        "https://m.sport5.co.il/articles.aspx?FolderID=403&docID=569533",
        "http://www.sport5.co.il/articles.aspx?docID=569533&FolderID=403",
        "https://www.sport5.co.il/Articles.aspx?folderid=403&docid=569533",
    ])
    def test_sport5_article_variants_share_one_identity(self, raw):
        assert canonical_article_url(raw) == INJURY_URL

    @pytest.mark.parametrize("raw", [
        "https://www.sport5.co.il/liga.aspx?FolderID=273",
        "https://www.sport5.co.il/articles.aspx?docID=569533",
        "https://evil.example/articles.aspx?FolderID=403&docID=569533",
        "https://notsport5.co.il/articles.aspx?FolderID=403&docID=569533",
    ])
    def test_anything_else_is_left_alone(self, raw):
        assert canonical_article_url(raw) == raw


# ── Fetch: sitemap list + card subtitles ─────────────────────────────────────

class TestSitemapFetch:
    def _items(self):
        return _fetch({SITEMAP_URL: SITEMAP_XML, NBA_SITEMAP_URL: NBA_SITEMAP_XML,
                       HOME_URL: CARDS_HTML})

    def test_the_injury_story_arrives_with_its_publication_time(self):
        items = {i.url: i for i in self._items()}
        story = items[INJURY_URL]
        assert story.title == INJURY_TITLE
        assert story.published_at == datetime(2026, 11, 30, 0, 54, 34, tzinfo=timezone.utc)
        assert story.source_id == "sport5_sport"

    def test_card_subtitle_is_attached_by_url(self):
        items = {i.url: i for i in self._items()}
        assert items[INJURY_URL].summary == INJURY_SUBTITLE

    def test_story_without_a_card_has_no_subtitle(self):
        items = {i.url: i for i in self._items()}
        assert items["https://www.sport5.co.il/articles.aspx?FolderID=64&docID=569518"].summary is None

    def test_card_only_stories_are_dropped(self):
        # Undated evergreen cards would otherwise enter the feed stamped "now".
        urls = {i.url for i in self._items()}
        assert "https://www.sport5.co.il/articles.aspx?FolderID=403&docID=560001" not in urls
        assert not any("FolderID=413" in u for u in urls)

    def test_story_in_both_sitemaps_is_listed_once(self):
        urls = [i.url for i in self._items()]
        assert len(urls) == len(set(urls))
        assert len(urls) == 5  # 4 titled entries + the NBA-only injury story

    def test_one_failed_sitemap_still_returns_the_other(self):
        items = _fetch({SITEMAP_URL: httpx.ConnectError("refused"),
                        NBA_SITEMAP_URL: NBA_SITEMAP_XML, HOME_URL: CARDS_HTML})
        assert {i.url for i in items} == {
            INJURY_URL, "https://www.sport5.co.il/articles.aspx?FolderID=411&docID=569526"}

    def test_failed_card_page_only_costs_the_subtitles(self):
        items = _fetch({SITEMAP_URL: SITEMAP_XML, NBA_SITEMAP_URL: NBA_SITEMAP_XML,
                        HOME_URL: httpx.ReadTimeout("slow")})
        story = next(i for i in items if i.url == INJURY_URL)
        assert story.published_at is not None
        assert story.summary is None


# ── Failure ───────────────────────────────────────────────────────────────────
# With sitemaps configured there is no fallback to the card list: the home page
# yields ~60 undated cards that would enter stamped "now" behind a run that looks
# healthy. A dead sitemap is a recorded failure; the two-day window refills it.

class TestFailure:
    def test_dead_sitemaps_are_a_failure_even_when_cards_answer(self):
        with pytest.raises(SourceFetchError) as raised:
            _fetch({SITEMAP_URL: _http_error(404), NBA_SITEMAP_URL: httpx.ConnectError("x"),
                    HOME_URL: CARDS_HTML})
        assert str(raised.value) == "http_404"

    def test_sitemaps_that_are_not_sitemaps_are_a_failure(self):
        with pytest.raises(SourceFetchError) as raised:
            _fetch({SITEMAP_URL: "<html>maintenance</html>",
                    NBA_SITEMAP_URL: "<html>maintenance</html>", HOME_URL: CARDS_HTML})
        assert str(raised.value) == "unparseable_sitemap"

    def test_empty_sitemaps_do_not_bring_back_the_cards(self):
        empty = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        assert _fetch({SITEMAP_URL: empty, NBA_SITEMAP_URL: empty, HOME_URL: CARDS_HTML}) == []

    def test_non_article_sitemap_entries_are_skipped(self):
        foreign = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
          <url><loc>https://www.sport5.co.il/liga.aspx?FolderID=273</loc>
            <news:news><news:title><![CDATA[עמוד קטגוריה ולא כתבה]]></news:title></news:news></url>
          <url><loc>https://evil.example/articles.aspx?FolderID=1&amp;docID=2</loc>
            <news:news><news:title><![CDATA[כתבה מאתר אחר לגמרי]]></news:title></news:news></url>
        </urlset>"""
        assert parse_news_sitemap(foreign) == []

    def test_total_failure_raises_a_short_reason(self):
        with pytest.raises(SourceFetchError) as raised:
            _fetch({SITEMAP_URL: _http_error(503), NBA_SITEMAP_URL: httpx.ConnectError("x"),
                    HOME_URL: httpx.ReadTimeout("slow")})
        reason = str(raised.value)
        assert reason == "http_503"
        assert "sport5" not in reason and "http" + "s://" not in reason

    def test_unreadable_sitemaps_and_no_cards_raise(self):
        with pytest.raises(SourceFetchError) as raised:
            _fetch({SITEMAP_URL: "<html/>", NBA_SITEMAP_URL: "<html/>",
                    HOME_URL: httpx.ConnectError("refused")})
        assert str(raised.value) == "unparseable_sitemap"

    def test_healthy_but_empty_is_not_a_failure(self):
        empty = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        assert _fetch({SITEMAP_URL: empty, NBA_SITEMAP_URL: empty,
                       HOME_URL: "<html><body></body></html>"}) == []

    def test_empty_sitemaps_with_dead_card_pages_are_still_healthy(self):
        # The sitemaps answered; they just list nothing. Not an outage.
        empty = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        assert _fetch({SITEMAP_URL: empty, NBA_SITEMAP_URL: empty,
                       HOME_URL: httpx.ConnectError("refused")}) == []

    def test_card_only_adapter_without_sitemaps_keeps_working(self):
        items = _fetch({HOME_URL: CARDS_HTML}, sitemaps=())
        assert INJURY_URL in {i.url for i in items}


# ── Config and factory ────────────────────────────────────────────────────────

class TestSport5SitemapConfig:
    def test_config_reads_both_news_sitemaps(self):
        cfg = get_source_config("sport5_sport")
        assert cfg.sitemap_urls == (SITEMAP_URL, NBA_SITEMAP_URL)

    def test_card_pages_are_the_home_page_and_the_basketball_hub(self):
        cfg = get_source_config("sport5_sport")
        assert cfg.category_urls == (
            "https://www.sport5.co.il/",
            "https://www.sport5.co.il/world.aspx?FolderID=4467",
        )

    def test_factory_passes_the_sitemaps(self):
        cfg = get_source_config("sport5_sport")
        adapter = build_adapter(cfg)
        assert isinstance(adapter, Sport5ScrapeAdapter)
        assert adapter.sitemap_urls == cfg.sitemap_urls

    def test_other_sources_have_no_sitemaps(self):
        for source_id in ("walla_sport", "israel_hayom_sport", "ynet_sport", "one_sport"):
            assert get_source_config(source_id).sitemap_urls == ()


# ── End to end ────────────────────────────────────────────────────────────────

class TestSport5SitemapIngestion:
    def _pages(self):
        cfg = get_source_config("sport5_sport")
        pages = {url: "<html><body></body></html>" for url in cfg.category_urls}
        pages[cfg.category_urls[0]] = CARDS_HTML
        pages[SITEMAP_URL] = SITEMAP_XML
        pages[NBA_SITEMAP_URL] = NBA_SITEMAP_XML
        return pages

    def test_injury_story_is_stored_with_real_time_and_subtitle(self, admin_client):
        from app.db.database import SessionLocal
        from app.db.orm_models import ArticleRow

        with patch(HTTPX_GET, side_effect=_serve(self._pages())):
            resp = admin_client.post("/api/ingest/run?source_id=sport5_sport")
        assert resp.status_code == 200
        result = resp.json()["sources"][0]
        assert (result["fetched"], result["failed"]) == (5, 0)

        with SessionLocal() as session:
            row = session.query(ArticleRow).filter(ArticleRow.url == INJURY_URL).one()
            assert row.title == INJURY_TITLE
            assert row.subtitle == INJURY_SUBTITLE
            assert row.published_at_meta is None  # source-provided, not the ingest fallback
            assert row.sport == "basketball"
            assert "player:deni_avdija" in (row.entity_ids or [])

    def test_total_outage_is_recorded_as_a_failure(self, admin_client):
        with patch(HTTPX_GET, side_effect=httpx.ConnectError("refused")):
            resp = admin_client.post("/api/ingest/run?source_id=sport5_sport")
        assert resp.status_code == 200
        result = resp.json()["sources"][0]
        assert (result["fetched"], result["failed"]) == (0, 1)
        assert result["errors"] == ["Fetch error for sport5_sport: ConnectError"]
