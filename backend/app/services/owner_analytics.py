"""Owner analytics: reading (#674, #675). Contract: docs/ANALYTICS.md.

Read-only aggregation for the owner's dashboard over everything the app
records about a reader: the account rows, sign-ins, feed-load days, feedback
events (article opens and buttons, since day one) and the #673 visits and
events. Python-side aggregation: the beta is small and SQLite is local; keep
queries simple and bounded by the period.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.orm_models import (
    AnalyticsEventRow, AnalyticsSessionRow, ArticleRow, AuthSessionRow, FeedbackRow,
    ProfileRow, UsageDayRow, UserIdentityRow, UserRow,
)
from app.services.admin_users import _target_name, follows_of

ISRAEL = ZoneInfo("Asia/Jerusalem")
POSITIVE = {"more_like_this", "always_notify"}
NEGATIVE = {"less_like_this", "not_interested", "never_show", "mute_source"}
DECISIONS = ("push", "high_feed", "feed", "low_feed")


def _parse(stamp: Optional[str]) -> Optional[datetime]:
    if not stamp:
        return None
    try:
        dt = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _day(stamp: Optional[str]) -> Optional[str]:
    dt = _parse(stamp)
    return dt.astimezone(ISRAEL).date().isoformat() if dt else None


def _latest(*stamps: Optional[str]) -> Optional[str]:
    present = [s for s in stamps if s]
    return max(present, key=lambda s: _parse(s) or datetime.min.replace(tzinfo=timezone.utc)) if present else None


@dataclass
class Window:
    since: datetime
    until: datetime

    @property
    def since_iso(self) -> str:
        return self.since.isoformat()

    @property
    def since_day(self) -> str:
        return self.since.astimezone(ISRAEL).date().isoformat()

    def contains(self, stamp: Optional[str]) -> bool:
        dt = _parse(stamp)
        return dt is not None and self.since <= dt <= self.until


def window(days: int, now: datetime) -> Window:
    return Window(since=now - timedelta(days=days), until=now)


# ── Loading ──────────────────────────────────────────────────────────────────

@dataclass
class Data:
    users: list
    profiles: dict
    visits: list
    events: list
    feedback: list
    usage: list
    logins: list
    google: dict
    articles: dict


def load(session: Session, w: Window, *, user_id: Optional[str] = None) -> Data:
    """Every row the dashboard reads for the window (and one user, if given)."""
    def scoped(stmt, column):
        return stmt.where(column == user_id) if user_id else stmt

    users = list(session.execute(scoped(select(UserRow), UserRow.id)).scalars())
    profiles = {p.user_id: p for p in session.execute(scoped(select(ProfileRow), ProfileRow.user_id)).scalars()}
    visits = list(session.execute(scoped(
        select(AnalyticsSessionRow).where(AnalyticsSessionRow.last_event_at >= w.since_iso),
        AnalyticsSessionRow.user_id)).scalars())
    events = list(session.execute(scoped(
        select(AnalyticsEventRow).where(AnalyticsEventRow.created_at >= w.since_iso),
        AnalyticsEventRow.user_id)).scalars())
    feedback = [f for f in session.execute(scoped(
        select(FeedbackRow).where(FeedbackRow.created_at >= w.since_iso),
        FeedbackRow.user_id)).scalars() if not f.retracted]
    usage = list(session.execute(scoped(
        select(UsageDayRow).where(UsageDayRow.day >= w.since_day), UsageDayRow.user_id)).scalars())
    logins = list(session.execute(scoped(
        select(AuthSessionRow.user_id, AuthSessionRow.created_at, AuthSessionRow.user_agent)
        .where(AuthSessionRow.created_at >= w.since_iso), AuthSessionRow.user_id)).all())
    google: dict = {}
    for uid, last in session.execute(scoped(
            select(UserIdentityRow.user_id, UserIdentityRow.last_login_at), UserIdentityRow.user_id)):
        google[uid] = _latest(google.get(uid), last)

    article_ids = {f.article_id for f in feedback} | {e.article_id for e in events if e.article_id}
    articles = {}
    ids = list(article_ids)
    for start in range(0, len(ids), 500):
        for a in session.execute(select(ArticleRow).where(ArticleRow.id.in_(ids[start:start + 500]))).scalars():
            articles[a.id] = a
    return Data(users, profiles, visits, events, feedback, usage, logins, google, articles)


# ── Per-person metrics ───────────────────────────────────────────────────────

def _article_view(a: Optional[ArticleRow], article_id: str) -> dict:
    if a is None:
        return {"id": article_id, "title": None, "source": None, "url": None, "sport": None}
    return {"id": a.id, "title": a.title, "source": a.source_display_name, "url": a.url,
            "sport": a.sport, "competition": a.primary_competition,
            "entities": [_target_name("team" if e.startswith("team:") else "player", e)
                         for e in (a.entity_ids or [])][:6]}


def _person_metrics(user: UserRow, d: Data, w: Window) -> dict:
    uid = user.id
    visits = [v for v in d.visits if v.user_id == uid]
    events = [e for e in d.events if e.user_id == uid]
    feedback = [f for f in d.feedback if f.user_id == uid]
    usage = [u for u in d.usage if u.user_id == uid]
    opens = [f for f in feedback if f.action == "article_opened"]
    impressions = [e for e in events if e.type == "impression"]
    days = {u.day for u in usage} | {_day(v.started_at) for v in visits} | {_day(f.created_at) for f in feedback}
    days.discard(None)
    last_visit = max(visits, key=lambda v: v.last_event_at, default=None)
    profile = d.profiles.get(uid)
    follows = follows_of(profile.profile_v2 if profile else None)
    imp_by_decision = Counter((e.props or {}).get("decision") for e in impressions)
    open_by_decision = Counter((f.context or {}).get("decision") for f in opens)
    return {
        "id": uid,
        "email": user.email,
        "display_name": profile.display_name if profile else None,
        "role": user.role,
        "approval_status": user.approval_status or "approved",
        "created_at": user.created_at,
        "onboarded": user.onboarding_completed_at is not None,
        "follows": len(follows),
        "last_active_at": _latest(
            last_visit.last_event_at if last_visit else None,
            max((u.last_view_at for u in usage), default=None),
            max((f.created_at for f in feedback), default=None),
            user.last_login_at, d.google.get(uid)),
        "days_active": len(days),
        "visits": len(visits),
        "active_minutes": round(sum(v.active_seconds or 0 for v in visits) / 60),
        "feed_loads": sum(u.feed_views for u in usage),
        "impressions": len(impressions),
        "opens": len(opens),
        "open_rate": round(len(opens) / len(impressions), 3) if impressions else None,
        "positive": sum(1 for f in feedback if f.action in POSITIVE),
        "negative": sum(1 for f in feedback if f.action in NEGATIVE),
        "deepest_card": max((v.max_position or 0 for v in visits), default=0),
        "device": ({"device": last_visit.device, "os": last_visit.os, "browser": last_visit.browser,
                    "standalone": bool(last_visit.standalone)} if last_visit else None),
        "by_decision": {k: {"impressions": imp_by_decision.get(k, 0), "opens": open_by_decision.get(k, 0)}
                        for k in DECISIONS},
    }


def people(session: Session, *, days: int, now: datetime) -> list[dict]:
    w = window(days, now)
    d = load(session, w)
    rows = [_person_metrics(u, d, w) for u in d.users if u.role != "demo"]
    rows.sort(key=lambda r: (_parse(r["last_active_at"]) or datetime.min.replace(tzinfo=timezone.utc)),
              reverse=True)
    return rows


# ── One person ───────────────────────────────────────────────────────────────

def _interests(user_id: str, d: Data, follows: list) -> dict:
    """What the reader opens, by source / sport / competition / entity, and how
    that compares with what they chose to follow."""
    opens = [f for f in d.feedback if f.user_id == user_id and f.action == "article_opened"]
    by_source, by_sport, by_comp, by_entity = Counter(), Counter(), Counter(), Counter()
    for f in opens:
        a = d.articles.get(f.article_id)
        if a is None:
            continue
        by_source[a.source_display_name] += 1
        by_sport[a.sport] += 1
        if a.primary_competition:
            by_comp[a.primary_competition] += 1
        for e in a.entity_ids or []:
            by_entity[e] += 1
    followed = {f.target_id for f in follows}

    def named(counter: Counter, scope: str, n: int = 12) -> list[dict]:
        out = []
        for key, count in counter.most_common(n):
            s = scope if scope != "entity" else ("team" if key.startswith("team:") else "player")
            out.append({"id": key, "name": _target_name(s, key) if scope != "source" else key,
                        "opens": count, "followed": key in followed})
        return out

    return {
        "sources": named(by_source, "source"),
        "sports": named(by_sport, "sport"),
        "competitions": named(by_comp, "competition"),
        "entities": named(by_entity, "entity"),
        "followed_never_opened": [
            {"id": f.target_id, "name": f.name, "scope": f.scope}
            for f in follows
            if f.scope in ("team", "player") and by_entity.get(f.target_id, 0) == 0
        ],
    }


def _login_device(user_agent: Optional[str]) -> Optional[str]:
    if not user_agent:
        return None
    from app.services.analytics import parse_user_agent

    p = parse_user_agent(user_agent)
    return f"{p['os']} · {p['browser']}"


def timeline(user: UserRow, d: Data, w: Window) -> list[dict]:
    """Everything the reader did, newest first. Visits carry their screens,
    opens and filters; impressions and heartbeats are summarized on the visit."""
    uid = user.id
    items: list[dict] = []

    def add(at: Optional[str], kind: str, **fields):
        if at and w.contains(at):
            items.append({"at": at, "kind": kind, **fields})

    add(user.created_at, "signup")
    if user.approval_decided_at:
        add(user.approval_decided_at, "approval", status=user.approval_status)
    add(user.interests_completed_at, "interests_done")
    add(user.onboarding_completed_at, "onboarding_done")
    for login_uid, created_at, ua in d.logins:
        if login_uid == uid:
            add(created_at, "login", device=_login_device(ua))

    by_visit: dict = defaultdict(list)
    for e in d.events:
        if e.user_id != uid:
            continue
        if e.session_id:
            by_visit[e.session_id].append(e)
        elif e.type == "follows_changed":
            props = e.props or {}
            add(e.created_at, "follows_changed", via=props.get("via"),
                added=[_named_target(t) for t in props.get("added", [])],
                removed=[_named_target(t) for t in props.get("removed", [])])
        elif e.type == "results_players_changed":
            add(e.created_at, "results_players_changed",
                players=[_named_target(t) for t in (e.props or {}).get("players", [])])

    for v in d.visits:
        if v.user_id != uid:
            continue
        evs = sorted(by_visit.get(v.id, []), key=lambda e: e.created_at)
        steps = []
        impressions = 0
        for e in evs:
            p = e.props or {}
            if e.type == "impression":
                impressions += 1
            elif e.type == "screen_view":
                steps.append({"at": e.created_at, "kind": "screen", "path": e.path})
            elif e.type == "article_open":
                steps.append({"at": e.created_at, "kind": "open", "pos": p.get("pos"),
                              "decision": p.get("decision"), "section": p.get("section"),
                              "article": _article_view(d.articles.get(e.article_id), e.article_id)})
            elif e.type == "feed_filter":
                steps.append({"at": e.created_at, "kind": "filter", "filters": p.get("filters", [])})
            elif e.type in ("more_shown", "results_game", "results_tab"):
                steps.append({"at": e.created_at, "kind": e.type, **p})
        start, end = _parse(v.started_at), _parse(v.last_event_at)
        add(v.started_at, "visit", visit_id=v.id, ended_at=v.last_event_at,
            minutes=round((end - start).total_seconds() / 60, 1) if start and end else None,
            active_minutes=round((v.active_seconds or 0) / 60, 1),
            impressions=impressions, deepest_card=v.max_position or 0,
            device=v.device, os=v.os, browser=v.browser, standalone=bool(v.standalone),
            screen=v.screen, referrer=v.referrer, steps=steps)

    tracked_days = {_day(v.started_at) for v in d.visits if v.user_id == uid}
    for u in d.usage:
        if u.user_id == uid and u.day not in tracked_days:
            # Before visit tracking (#673) a day is known only by its feed loads.
            add(u.first_view_at, "feed_day", day=u.day, feed_loads=u.feed_views, last_at=u.last_view_at)

    # An open inside a tracked visit is already a step of that visit; the
    # feedback row (kept for history before #673) would only repeat it.
    tracked_opens = {e.article_id for e in d.events
                     if e.user_id == uid and e.type == "article_open" and e.session_id}
    for f in d.feedback:
        if f.user_id != uid:
            continue
        if f.action == "article_opened" and f.article_id in tracked_opens:
            continue
        ctx = f.context or {}
        add(f.created_at, "article_opened" if f.action == "article_opened" else "feedback",
            action=f.action, decision=ctx.get("decision"),
            article=_article_view(d.articles.get(f.article_id), f.article_id))

    items.sort(key=lambda i: _parse(i["at"]) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return items[:1000]


def _named_target(target_id: str) -> dict:
    if target_id.startswith("comp:"):
        scope = "competition"
    elif target_id.startswith("team:"):
        scope = "team"
    elif ":" in target_id:
        scope = "player"
    else:
        scope = "sport"
    return {"id": target_id, "name": _target_name(scope, target_id), "scope": scope}


def person(session: Session, user_id: str, *, days: int, now: datetime) -> Optional[dict]:
    w = window(days, now)
    d = load(session, w, user_id=user_id)
    if not d.users:
        return None
    user = d.users[0]
    profile = d.profiles.get(user.id)
    follows = follows_of(profile.profile_v2 if profile else None)
    return {
        "summary": _person_metrics(user, d, w),
        "follows": [{"scope": f.scope, "target_id": f.target_id, "name": f.name} for f in follows],
        "interests": _interests(user.id, d, follows),
        "activity_by_day": _activity_by_day(user.id, d, w),
        "timeline": timeline(user, d, w),
    }


def _activity_by_day(user_id: str, d: Data, w: Window) -> list[dict]:
    days: dict = defaultdict(lambda: {"visits": 0, "active_minutes": 0.0, "opens": 0, "feed_loads": 0})
    for v in d.visits:
        if v.user_id == user_id:
            day = days[_day(v.started_at)]
            day["visits"] += 1
            day["active_minutes"] += (v.active_seconds or 0) / 60
    for f in d.feedback:
        if f.user_id == user_id and f.action == "article_opened":
            days[_day(f.created_at)]["opens"] += 1
    for u in d.usage:
        if u.user_id == user_id:
            days[u.day]["feed_loads"] += u.feed_views
    return series(days, w, keys=("visits", "active_minutes", "opens", "feed_loads"))


def series(days: dict, w: Window, *, keys: Iterable[str]) -> list[dict]:
    """A continuous day-by-day series over the window (Israel days)."""
    out = []
    day = w.since.astimezone(ISRAEL).date()
    last = w.until.astimezone(ISRAEL).date()
    while day <= last:
        key = day.isoformat()
        row = days.get(key, {})
        out.append({"day": key, **{k: round(row.get(k, 0), 1) for k in keys}})
        day += timedelta(days=1)
    return out
