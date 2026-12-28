"""Read-only API for one external client of the owner (#695, docs/READER_API.md).

Serves what the worker already stored: games and classified articles. It never
calls a provider or a model and never writes. Nothing here is per user: no
profile, decision, rating or debug field leaves through these routes.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Annotated, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security_deps import require_reader
from app.db.database import get_session
from app.models.article import Article
from app.repositories import article_repository, game_result_repository
from app.results import health, settings, status as st
from app.results.providers import active_provider_map
from app.services.freshness import query_floor
from app.taxonomy.competitions import COMPETITIONS
from app.taxonomy.entities import entity_by_id

router = APIRouter(dependencies=[Depends(require_reader)])

# A start time in the past with no result yet, beyond the longest game.
STALE_AFTER = timedelta(hours=4)

# These providers store a game whose hour is not published at midnight in this zone.
MIDNIGHT_MEANS_NO_HOUR = {"winner": ZoneInfo("Asia/Jerusalem"), "thesportsdb": timezone.utc}

Competitions = Annotated[list[str], Query(max_length=10)]
TeamOrPlayer = Annotated[Optional[str], Query(max_length=80)]


class Named(BaseModel):
    id: str
    he: str
    en: str


class ReaderTeam(BaseModel):
    id: Optional[str]
    name: str
    name_he: Optional[str]
    score: Optional[int]


class ReaderGame(BaseModel):
    id: str
    competition: Named
    stage: Optional[str]
    # scheduled | live | final | postponed | cancelled | unknown
    status: str
    start_time: Optional[str]
    # False: only the date of start_time is meaningful, in Israel time.
    time_known: bool
    home: ReaderTeam
    away: ReaderTeam
    source: str
    synced_at: str
    # Should have ended by now, but no result was stored: do not report it as not played.
    # Never true when the hour is not known.
    overdue: bool


class ReaderCompetition(Named):
    # The provider that serves it now.
    source: str
    # When that provider last answered for it, even with no games. None = never.
    last_success_at: Optional[str]


class GamesResponse(BaseModel):
    generated_at: datetime
    # False: results are switched off, so an empty list says nothing.
    results_enabled: bool
    # The competitions asked for, or every collected one.
    competitions: list[ReaderCompetition]
    games: list[ReaderGame]


class ReaderSource(BaseModel):
    name: str
    url: str


class ReaderArticle(BaseModel):
    id: str
    title: str
    subtitle: Optional[str]
    language: str
    source: str
    url: str
    published_at: datetime
    sport: str
    competitions: list[Named]
    entities: list[Named]
    event_type: str
    event_certainty: str
    importance: str
    # The same story elsewhere, as Signal clustered it.
    also_in: list[ReaderSource]


class ArticlesResponse(BaseModel):
    generated_at: datetime
    articles: list[ReaderArticle]
    # Stories that matched beyond the limit.
    more: int


@router.get("/reader/games", response_model=GamesResponse)
def reader_games(
    response: Response,
    competition: Competitions = [],
    team: TeamOrPlayer = None,
    days_back: Annotated[int, Query(ge=0, le=14)] = 2,
    days_ahead: Annotated[int, Query(ge=0, le=14)] = 7,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    session: Session = Depends(get_session),
):
    """Stored games around now, in order of start time."""
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    if not settings.results_enabled():
        return GamesResponse(generated_at=now, results_enabled=False, competitions=[], games=[])
    since, until = now - timedelta(days=days_back), now + timedelta(days=days_ahead)
    active_providers = active_provider_map(session, now=now)
    rows = game_result_repository.list_games(
        session,
        competition_ids=competition or None,
        team_ids=[team] if team else None,
        # Loose on purpose: text order, so a day of margin. Exact below.
        since_iso=(since - timedelta(days=1)).date().isoformat(),
        active_providers=active_providers,
    )
    games = []
    for row in rows:
        start = _time(row.start_time)
        if start is None:
            continue
        # A game without a known hour can be at any time of its day.
        latest = start if _time_known(row, start) else start + timedelta(days=1)
        if since <= latest and start <= until:
            games.append((start, row))
    games.sort(key=lambda pair: (pair[0], pair[1].id))
    # Around now, the nearest games are the ones worth keeping.
    while len(games) > limit:
        games.pop(0 if now - games[0][0] > games[-1][0] - now else -1)
    return GamesResponse(
        generated_at=now,
        results_enabled=True,
        competitions=_collected(session, competition or settings.tracked_competitions(), active_providers),
        games=[_game(row, start, now) for start, row in games],
    )


@router.get("/reader/articles", response_model=ArticlesResponse)
def reader_articles(
    response: Response,
    competition: Competitions = [],
    entity: TeamOrPlayer = None,
    sport: Annotated[Optional[str], Query(max_length=30)] = None,
    hours: Annotated[int, Query(ge=1, le=168)] = 36,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    session: Session = Depends(get_session),
):
    """Recent articles, newest first, one entry per story."""
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    recent = [
        a for a in article_repository.get_rss_articles(session, published_at_floor=query_floor(cutoff))
        if a.published_at >= cutoff
    ]
    recent.sort(key=lambda a: (a.published_at, a.id), reverse=True)
    stories: dict[str, list[Article]] = {}
    for article in recent:
        stories.setdefault(article.cluster_id or article.id, []).append(article)

    def wanted(a: Article) -> bool:
        return (
            (not competition or not set(competition).isdisjoint(_competition_ids(a)))
            and (entity is None or entity in a.entity_ids)
            and (sport is None or a.sport == sport)
        )

    # The entry is the newest article that matches; the rest of its story is listed with it.
    found = []
    for story in stories.values():
        lead = next((a for a in story if wanted(a)), None)
        if lead is not None:
            found.append((lead, [a for a in story if a.id != lead.id]))
    found.sort(key=lambda pair: (pair[0].published_at, pair[0].id), reverse=True)
    return ArticlesResponse(
        generated_at=now,
        articles=[_article(lead, others) for lead, others in found[:limit]],
        more=max(0, len(found) - limit),
    )


def _collected(session: Session, ids: list[str], active_providers) -> list[ReaderCompetition]:
    routes, default = active_providers
    served = {i: routes.get(i, default) for i in ids}
    success = health.last_success_by(session, [(source, i) for i, source in served.items()])
    return [
        ReaderCompetition(**_competition(i).model_dump(), source=source,
                          last_success_at=success[(source, i)])
        for i, source in served.items()
    ]


def _time_known(row, start: datetime) -> bool:
    zone = MIDNIGHT_MEANS_NO_HOUR.get(row.provider)
    return zone is None or start.astimezone(zone).time() != time.min


def _game(row, start: datetime, now: datetime) -> ReaderGame:
    def side(team_id, name, score) -> ReaderTeam:
        entity = entity_by_id(team_id) if team_id else None
        return ReaderTeam(
            id=team_id, name=name, name_he=entity.display_he if entity else None, score=score
        )

    waiting = row.status in (st.SCHEDULED, st.LIVE, st.UNKNOWN)
    time_known = _time_known(row, start)
    return ReaderGame(
        id=row.id,
        competition=_competition(row.competition_id),
        stage=row.stage,
        status=row.status,
        start_time=start.astimezone(timezone.utc).isoformat(),
        time_known=time_known,
        home=side(row.home_team_id, row.home_team_name, row.home_score),
        away=side(row.away_team_id, row.away_team_name, row.away_score),
        source=row.provider,
        synced_at=row.last_synced_at,
        overdue=waiting and time_known and now - start > STALE_AFTER,
    )


def _article(article: Article, others: list[Article]) -> ReaderArticle:
    entities = [e for e in map(entity_by_id, article.entity_ids) if e]
    return ReaderArticle(
        id=article.id,
        title=article.title,
        subtitle=article.subtitle,
        language=article.language,
        source=article.source_display_name,
        url=article.url,
        published_at=article.published_at,
        sport=article.sport,
        competitions=[_competition(c) for c in _competition_ids(article)],
        entities=[Named(id=e.id, he=e.display_he, en=e.display_en) for e in entities],
        event_type=article.event_type,
        event_certainty=article.event_certainty,
        importance=article.importance,
        also_in=[ReaderSource(name=o.source_display_name, url=o.url) for o in others[:10]],
    )


def _competition_ids(article: Article) -> list[str]:
    ids = [article.primary_competition, *article.article_competitions]
    return list(dict.fromkeys(i for i in ids if i))


def _competition(competition_id: str) -> Named:
    known = COMPETITIONS.get(competition_id)
    return Named(
        id=competition_id,
        he=known.display_he if known else competition_id,
        en=known.display_en if known else competition_id,
    )


def _time(value: Optional[str]) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed and parsed.tzinfo is None else parsed
