"""
Sport5 / ערוץ הספורט adapter: Google News sitemaps plus category-page cards.

Sport5 has no public RSS feed (confirmed in PR 8 + PR 10 research). Its
robots.txt declares Google News sitemaps instead (#603): every article of the
last two days with an exact publication time and its title. The adapter reads
them as the article list:

- ``sitemap_urls`` (the whole-site and NBA news sitemaps) give the articles.
  The NBA sitemap lists its stories on the nba. host; every URL is rewritten to
  the www. identity the stored rows use (``canonical_article_url``), so a story
  listed in both sitemaps and on a card is one item, and dedup keeps working.
- ``category_urls`` are scraped only to attach a card subtitle by URL (the
  sitemap has none). A card that is in no sitemap is dropped: most cards carry
  no timestamp, and an undated evergreen card would enter stamped "now".
- Failures (#439): when sitemaps are configured and none answers with a
  readable urlset, fetch() raises ``SourceFetchError`` with a short reason, even
  if the card pages answer. Falling back to the cards would bring back dozens of
  undated cards stamped "now" behind a run that looks healthy; the sitemaps
  cover two days, so a short outage loses nothing once they answer again. One
  sitemap failing costs only its entries, a card page failing costs only
  subtitles, and readable but empty sitemaps are a healthy empty result.
- A config without sitemaps keeps the card list (the pre-#603 scraper, card
  timestamps where present); it raises only when no page answers.

Static fetches only — httpx GET + BeautifulSoup / ElementTree. No browser
automation, no article-body scraping. Card anchors are identified by URL shape
(articles.aspx + docID query), not by CSS class names.
"""

import html
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.ingestion.adapters.base import RawSourceItem, SourceAdapter, SourceFetchError
from app.ingestion.subtitle import clean_subtitle

logger = logging.getLogger(__name__)

# Sport5 card timestamps are Israel local time. Prefer the IANA zone (DST-aware,
# via the tzdata package); fall back to a fixed UTC+2 if it is unavailable —
# an hour of DST drift is better than crashing or silently using UTC.
try:
    from zoneinfo import ZoneInfo
    _ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
except Exception:  # pragma: no cover — tzdata missing on this machine
    _ISRAEL_TZ = timezone(timedelta(hours=2))
    logger.warning("Asia/Jerusalem zone unavailable — Sport5 timestamps use fixed UTC+2")

# Anchors whose href contains both markers are article links
# (e.g. /articles.aspx?FolderID=274&docID=550732). Case-insensitive.
_ARTICLE_URL_MARKERS = ("articles.aspx", "docid=")

# Titles shorter than this are navigation labels / "read more" links, not headlines.
_MIN_TITLE_LENGTH = 15

# Subtitle candidates shorter than this are bylines/labels, not real subtitles.
_MIN_SUBTITLE_LENGTH = 10

# Card text that is a timestamp/byline, not a subtitle (e.g. "01.07.26 - 21:40").
_TIMESTAMP_RE = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{2,4}")

# Full card timestamp: "01.07.26 - 21:40" (DD.MM.YY or DD.MM.YYYY, Israel local time).
_CARD_TIMESTAMP_RE = re.compile(
    r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})\s*-\s*(\d{1,2}):(\d{2})"
)


def _parse_card_timestamp(text: str) -> Optional[datetime]:
    """Parse a Sport5 card timestamp to a UTC datetime, or None if not one.

    "01.07.26 - 21:40" → 2026-07-01 21:40 Asia/Jerusalem → UTC (DST-aware).
    Returns None for text without a timestamp or with impossible field values.
    """
    match = _CARD_TIMESTAMP_RE.search(text)
    if match is None:
        return None
    day, month, year, hour, minute = (int(g) for g in match.groups())
    if year < 100:
        year += 2000
    try:
        local = datetime(year, month, day, hour, minute, tzinfo=_ISRAEL_TZ)
    except ValueError:
        return None
    if not (2000 <= year <= 2100):
        return None
    return local.astimezone(timezone.utc)

_FETCH_TIMEOUT_SECONDS = 10.0
_USER_AGENT = "SignalSports/0.1 (+https://github.com/signal-sports; ingestion pilot)"

# ── News sitemaps (#603) ──────────────────────────────────────────────────────

_SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_NEWS_NS = "{http://www.google.com/schemas/sitemap-news/0.9}"
_CANONICAL_HOST = "www.sport5.co.il"
_CANONICAL_ARTICLE_RE = re.compile(
    r"^https://www\.sport5\.co\.il/articles\.aspx\?FolderID=\d+&docID=\d+$"
)


@dataclass(frozen=True)
class SitemapEntry:
    url: str
    title: str
    published_at: Optional[datetime]


def canonical_article_url(url: str) -> str:
    """One identity per Sport5 article: https://www.sport5.co.il/articles.aspx?FolderID=F&docID=D.

    The sitemaps list NBA stories on nba.sport5.co.il and mobile links on
    m.sport5.co.il; the www. URL serves the same article and is what every
    stored row uses. Anything that is not a Sport5 articles.aspx URL with both
    a FolderID and a docID is returned unchanged.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = (parts.hostname or "").lower()
    if host != "sport5.co.il" and not host.endswith(".sport5.co.il"):
        return url
    if not parts.path.lower().endswith("/articles.aspx"):
        return url
    query = {k.lower(): v for k, v in parse_qs(parts.query).items()}
    folder = (query.get("folderid") or [""])[0]
    doc = (query.get("docid") or [""])[0]
    if not (folder.isdigit() and doc.isdigit()):
        return url
    return f"https://{_CANONICAL_HOST}/articles.aspx?FolderID={folder}&docID={doc}"


def _parse_sitemap_date(text: Optional[str]) -> Optional[datetime]:
    """W3C datetime from <news:publication_date> → UTC. Naive values are Israel time."""
    if not text or not text.strip():
        return None
    try:
        value = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=_ISRAEL_TZ)
    return value.astimezone(timezone.utc)


def _clean_title(text: Optional[str]) -> str:
    return " ".join(html.unescape(text or "").split())


def parse_news_sitemap(xml_text: str) -> list[SitemapEntry]:
    """Entries of a Google News sitemap, in document order.

    Raises ValueError when the text is not a sitemap urlset (an HTML error page,
    a truncated body) or declares a DTD: a news sitemap never needs one, and
    refusing it rules out entity-expansion bombs. A valid urlset with no
    entries is []. Entries that are not a Sport5 articles.aspx page (after
    canonical_article_url) or have no title are skipped; an entry without a
    usable date keeps published_at None (ingest-time fallback downstream).
    """
    upper = xml_text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("document type declarations are not allowed")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError("not well-formed XML") from exc
    if root.tag != f"{_SITEMAP_NS}urlset":
        raise ValueError("not a sitemap urlset")

    entries: list[SitemapEntry] = []
    for node in root.findall(f"{_SITEMAP_NS}url"):
        loc = (node.findtext(f"{_SITEMAP_NS}loc") or "").strip()
        news = node.find(f"{_NEWS_NS}news")
        if not loc or news is None:
            continue
        url = canonical_article_url(loc)
        if not _CANONICAL_ARTICLE_RE.match(url):
            continue  # not a Sport5 article page (same rule as the card anchors)
        title = _clean_title(news.findtext(f"{_NEWS_NS}title"))
        if not title:
            continue
        entries.append(SitemapEntry(
            url=url,
            title=title,
            published_at=_parse_sitemap_date(news.findtext(f"{_NEWS_NS}publication_date")),
        ))
    return entries


def _failure_reason(exc: Exception) -> str:
    """Short, URL-free reason for the run record (see SourceFetchError)."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = getattr(exc.response, "status_code", None)
        return f"http_{status}" if isinstance(status, int) else "http_error"
    return type(exc).__name__


def _is_article_href(href: str) -> bool:
    href_lower = href.lower()
    return all(marker in href_lower for marker in _ARTICLE_URL_MARKERS)


class Sport5ScrapeAdapter(SourceAdapter):
    def __init__(
        self,
        source_id: str,
        category_urls: tuple[str, ...],
        base_url: str,
        sitemap_urls: tuple[str, ...] = (),
    ) -> None:
        self.source_id = source_id
        self.category_urls = category_urls
        self.base_url = base_url
        self.sitemap_urls = sitemap_urls

    def fetch(self) -> list[RawSourceItem]:
        reasons: list[str] = []
        if self.sitemap_urls:
            entries, sitemaps_read = self._fetch_sitemaps(reasons)
            if sitemaps_read == 0:
                # No readable sitemap: a dead source, not a quiet day (#439).
                raise SourceFetchError(reasons[0])
            cards, _ = self._fetch_cards(reasons)
            subtitles = {card.url: card.summary for card in cards if card.summary}
            items = [
                RawSourceItem(
                    source_id=self.source_id,
                    url=entry.url,
                    title=entry.title,
                    published_at=entry.published_at,
                    summary=subtitles.get(entry.url),
                )
                for entry in entries
            ]
            logger.info(
                "Fetched %d items from %s (sitemaps; %d with a card subtitle)",
                len(items), self.source_id, sum(1 for i in items if i.summary),
            )
            return items

        # No sitemaps configured: the cards are the list (pre-#603 scraper).
        cards, pages_read = self._fetch_cards(reasons)
        if pages_read == 0 and reasons:
            raise SourceFetchError(reasons[0])
        logger.info("Fetched %d items from %s (scrape)", len(cards), self.source_id)
        return cards

    # ── helpers ───────────────────────────────────────────────────────────────

    def _fetch_sitemaps(self, reasons: list[str]) -> tuple[list[SitemapEntry], int]:
        """Entries of every sitemap that answered (deduplicated by URL), and how
        many sitemaps answered with a readable urlset."""
        entries: list[SitemapEntry] = []
        seen: set[str] = set()
        sitemaps_read = 0
        for sitemap_url in self.sitemap_urls:
            try:
                parsed = parse_news_sitemap(self._get(sitemap_url))
            except ValueError as exc:
                logger.error("Sport5 sitemap unreadable for %s (%s): %s",
                             self.source_id, sitemap_url, exc)
                reasons.append("unparseable_sitemap")
                continue
            except Exception as exc:
                logger.error("Sport5 sitemap fetch failed for %s (%s): %s",
                             self.source_id, sitemap_url, exc)
                reasons.append(_failure_reason(exc))
                continue
            sitemaps_read += 1
            for entry in parsed:
                if entry.url not in seen:
                    seen.add(entry.url)
                    entries.append(entry)
        return entries, sitemaps_read

    def _fetch_cards(self, reasons: list[str]) -> tuple[list[RawSourceItem], int]:
        """Card items from every category page, and how many pages answered."""
        items: list[RawSourceItem] = []
        seen_urls: set[str] = set()
        pages_read = 0
        for page_url in self.category_urls:
            try:
                page = self._get(page_url)
            except Exception as exc:
                logger.error("Sport5 fetch failed for %s (%s): %s",
                             self.source_id, page_url, exc)
                reasons.append(_failure_reason(exc))
                continue
            pages_read += 1
            try:
                items.extend(self._parse_page(page, seen_urls))
            except Exception as exc:  # defensive: parsing must never crash ingestion
                logger.error(
                    "Sport5 parse failed for %s (%s): %s", self.source_id, page_url, exc
                )
        return items, pages_read

    @staticmethod
    def _get(url: str) -> str:
        response = httpx.get(
            url,
            timeout=_FETCH_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers={"User-Agent": _USER_AGENT},
        )
        response.raise_for_status()
        return response.text

    def _parse_page(self, page_html: str, seen_urls: set[str]) -> list[RawSourceItem]:
        soup = BeautifulSoup(page_html, "html.parser")
        items: list[RawSourceItem] = []

        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if not href or not _is_article_href(href):
                continue

            url = canonical_article_url(urljoin(self.base_url, href))
            if url in seen_urls:
                continue

            title = anchor.get_text(separator=" ", strip=True)
            if len(title) < _MIN_TITLE_LENGTH:
                continue

            seen_urls.add(url)
            items.append(
                RawSourceItem(
                    source_id=self.source_id,
                    url=url,
                    title=title,
                    # None when the card shows no timestamp → ingestion falls
                    # back to now(UTC), same as RSS entries without a date.
                    published_at=self._extract_card_published_at(anchor),
                    summary=self._extract_card_subtitle(anchor, title),
                )
            )

        return items

    @staticmethod
    def _card_containers(anchor):
        """Yield up to two ancestor containers that belong to this card only.

        Stops climbing once a container spans other articles (a card list,
        not this card) — otherwise card-level extraction would steal a
        neighbouring card's subtitle or timestamp.
        """
        own_href = anchor["href"].strip()
        container = anchor.parent
        for _ in range(2):
            if container is None:
                return
            hrefs = {
                a["href"].strip()
                for a in container.find_all("a", href=True)
                if _is_article_href(a["href"])
            }
            if hrefs - {own_href}:
                return
            yield container
            container = container.parent

    @classmethod
    def _extract_card_subtitle(cls, anchor, title: str) -> Optional[str]:
        """Best-effort subtitle from the article card surrounding the anchor.

        Sport5 category cards usually place a descriptive paragraph right under
        the headline anchor. Take the first paragraph-like text that is not the
        title itself, not a timestamp/byline, and long enough to be a real
        subtitle. Returns None when nothing qualifies — subtitle is optional,
        same as RSS entries without a <description>.
        """
        for container in cls._card_containers(anchor):
            for candidate in container.find_all(["p", "h4", "span"]):
                # Skip text that lives inside the headline anchor itself.
                if candidate.find_parent("a") is not None:
                    continue
                text = clean_subtitle(candidate.get_text(" ", strip=True) or "")
                if (
                    text
                    and text != title
                    and len(text) >= _MIN_SUBTITLE_LENGTH
                    and not _TIMESTAMP_RE.match(text)
                ):
                    return text
        return None

    @classmethod
    def _extract_card_published_at(cls, anchor) -> Optional[datetime]:
        """Publish time from the card's timestamp text ("01.07.26 - 21:40").

        Sport5 cards show the publish time as Israel local time next to the
        headline. Returns a UTC datetime, or None when the card has no
        parseable timestamp (the ingestion service then falls back to now).
        """
        for container in cls._card_containers(anchor):
            for candidate in container.find_all(["span", "p", "time", "div"]):
                if candidate.find_parent("a") is not None:
                    continue
                published = _parse_card_timestamp(
                    candidate.get_text(" ", strip=True) or ""
                )
                if published is not None:
                    return published
        return None
