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


# ── Overview (#675) ──────────────────────────────────────────────────────────

LIVE_MINUTES = 5
DEPTH_BUCKETS = ((1, 5), (6, 10), (11, 20), (21, 40), (41, 10_000))


def _readers(d: Data) -> list:
    return [u for u in d.users if u.role != "demo"]


def _active_days_by_user(d: Data) -> dict:
    days: dict = defaultdict(set)
    for u in d.usage:
        days[u.user_id].add(u.day)
    for v in d.visits:
        days[v.user_id].add(_day(v.started_at))
    for f in d.feedback:
        days[f.user_id].add(_day(f.created_at))
    for uid in days:
        days[uid].discard(None)
    return days


def _kpis(d: Data, w: Window) -> dict:
    readers = {u.id for u in _readers(d)}
    until_day = w.until.astimezone(ISRAEL).date().isoformat()
    active = {uid for uid, days in _active_days_by_user(d).items()
              if uid in readers and any(w.since_day <= day <= until_day for day in days)}
    visits = [v for v in d.visits if v.user_id in readers and w.contains(v.started_at)]
    events = [e for e in d.events if e.user_id in readers and w.contains(e.created_at)]
    feedback = [f for f in d.feedback if f.user_id in readers and w.contains(f.created_at)]
    impressions = sum(1 for e in events if e.type == "impression")
    opens = sum(1 for f in feedback if f.action == "article_opened")
    return {
        "readers": len(readers),
        "active_readers": len(active),
        "new_signups": sum(1 for u in _readers(d) if w.contains(u.created_at)),
        "visits": len(visits),
        "active_minutes": round(sum(v.active_seconds or 0 for v in visits) / 60),
        "impressions": impressions,
        "opens": opens,
        "open_rate": round(opens / impressions, 3) if impressions else None,
        "positive": sum(1 for f in feedback if f.action in POSITIVE),
        "negative": sum(1 for f in feedback if f.action in NEGATIVE),
    }


def _daily(d: Data, w: Window) -> list[dict]:
    readers = {u.id for u in _readers(d)}
    days: dict = defaultdict(lambda: {"active_readers": set(), "visits": 0, "opens": 0, "active_minutes": 0.0})
    for uid, active in _active_days_by_user(d).items():
        if uid in readers:
            for day in active:
                days[day]["active_readers"].add(uid)
    for v in d.visits:
        if v.user_id in readers and w.contains(v.started_at):
            row = days[_day(v.started_at)]
            row["visits"] += 1
            row["active_minutes"] += (v.active_seconds or 0) / 60
    for f in d.feedback:
        if f.user_id in readers and f.action == "article_opened" and w.contains(f.created_at):
            days[_day(f.created_at)]["opens"] += 1
    flat = {k: {**v, "active_readers": len(v["active_readers"])} for k, v in days.items()}
    return series(flat, w, keys=("active_readers", "visits", "opens", "active_minutes"))


def _funnel(d: Data) -> list[dict]:
    readers = _readers(d)
    active = _active_days_by_user(d)
    steps = [
        ("signed_up", "נרשמו", lambda u: True),
        ("approved", "אושרו", lambda u: (u.approval_status or "approved") == "approved"),
        ("onboarded", "השלימו הרשמה", lambda u: u.onboarding_completed_at is not None),
        ("first_feed", "פתחו את הפיד", lambda u: len(active.get(u.id, ())) >= 1),
        ("returned", "חזרו ביום נוסף", lambda u: len(active.get(u.id, ())) >= 2),
        ("regular", "פעילים 5+ ימים", lambda u: len(active.get(u.id, ())) >= 5),
    ]
    out, remaining = [], readers
    for key, label, test in steps:
        remaining = [u for u in remaining if test(u)]
        out.append({"key": key, "label": label, "count": len(remaining),
                    "people": [u.email or u.id for u in remaining][:50]})
    return out


def _retention(d: Data, now: datetime) -> list[dict]:
    """Signup weeks (Sunday start, Israel time): share of the cohort active in
    each later week. Weeks that have not happened yet are None."""
    active = _active_days_by_user(d)

    def week_start(day_iso: str):
        day = datetime.fromisoformat(day_iso).date()
        return day - timedelta(days=(day.weekday() + 1) % 7)

    this_week = week_start(now.astimezone(ISRAEL).date().isoformat())
    cohorts: dict = defaultdict(list)
    for u in _readers(d):
        signup = _day(u.created_at)
        if signup:
            cohorts[week_start(signup)].append(u.id)
    out = []
    for start in sorted(cohorts):
        members = cohorts[start]
        weeks = []
        for k in range(0, 8):
            target = start + timedelta(days=7 * k)
            if target > this_week:
                break
            hit = sum(1 for uid in members
                      if any(week_start(day) == target for day in active.get(uid, ())))
            weeks.append(round(hit / len(members), 3))
        out.append({"week": start.isoformat(), "size": len(members), "weeks": weeks})
    return out


def _heatmap(d: Data, w: Window) -> list[list[int]]:
    """7 x 24 (Sunday first, Israel hours): visit starts plus article opens."""
    grid = [[0] * 24 for _ in range(7)]
    readers = {u.id for u in _readers(d)}

    def bump(stamp):
        dt = _parse(stamp)
        if dt and w.contains(stamp):
            local = dt.astimezone(ISRAEL)
            grid[(local.weekday() + 1) % 7][local.hour] += 1

    for v in d.visits:
        if v.user_id in readers:
            bump(v.started_at)
    for f in d.feedback:
        if f.user_id in readers and f.action == "article_opened":
            bump(f.created_at)
    if not any(v.user_id in readers for v in d.visits):
        for u in d.usage:  # before visit tracking: the day's first feed load
            if u.user_id in readers:
                bump(u.first_view_at)
    return grid


def _devices(d: Data) -> dict:
    latest: dict = {}
    for v in d.visits:
        if v.user_id not in latest or v.last_event_at > latest[v.user_id].last_event_at:
            latest[v.user_id] = v
    count = lambda attr: Counter(getattr(v, attr) or "other" for v in latest.values()).most_common()  # noqa: E731
    return {
        "device": count("device"),
        "os": count("os"),
        "browser": count("browser"),
        "installed": sum(1 for v in latest.values() if v.standalone),
        "readers": len(latest),
    }


def _live(d: Data, now: datetime) -> dict:
    emails = {u.id: (u.email or u.id) for u in d.users}
    names = {uid: p.display_name for uid, p in d.profiles.items()}
    cutoff = now - timedelta(minutes=LIVE_MINUTES)
    hour = now - timedelta(hours=1)
    last_screen: dict = {}
    for e in sorted(d.events, key=lambda e: e.created_at):
        if e.type == "screen_view" and e.session_id:
            last_screen[e.session_id] = e.path
    now_rows = [
        {"user_id": v.user_id, "email": emails.get(v.user_id), "name": names.get(v.user_id),
         "since": v.started_at, "last_event_at": v.last_event_at, "screen": last_screen.get(v.id),
         "device": v.device, "os": v.os}
        for v in d.visits if (_parse(v.last_event_at) or now) >= cutoff
    ]
    hour_events = [e for e in d.events if (_parse(e.created_at) or hour) > hour and e.session_id]
    hour_opens = [f for f in d.feedback if f.action == "article_opened" and (_parse(f.created_at) or hour) > hour]
    return {
        "now": sorted(now_rows, key=lambda r: r["last_event_at"], reverse=True),
        "last_hour": {
            "readers": len({e.user_id for e in hour_events} | {f.user_id for f in hour_opens}),
            "opens": len(hour_opens),
            "events": len(hour_events),
        },
    }


def _feed_quality(d: Data, w: Window) -> dict:
    readers = {u.id for u in _readers(d)}
    events = [e for e in d.events if e.user_id in readers and w.contains(e.created_at)]
    feedback = [f for f in d.feedback if f.user_id in readers and w.contains(f.created_at)]
    imp = Counter((e.props or {}).get("decision") for e in events if e.type == "impression")
    opn = Counter((f.context or {}).get("decision") for f in feedback if f.action == "article_opened")
    by_section_imp = Counter((e.props or {}).get("section") for e in events if e.type == "impression")
    by_section_open = Counter((e.props or {}).get("section") for e in events if e.type == "article_open")
    depth = Counter()
    for v in d.visits:
        if v.user_id in readers and w.contains(v.started_at) and v.max_position:
            for lo, hi in DEPTH_BUCKETS:
                if lo <= v.max_position <= hi:
                    depth[f"{lo}-{hi}" if hi < 10_000 else f"{lo}+"] += 1
    emails = {u.id: (u.email or u.id) for u in d.users}
    negative = sorted((f for f in feedback if f.action in NEGATIVE), key=lambda f: f.created_at, reverse=True)
    opened_ids = {f.article_id for f in feedback if f.action == "article_opened"}
    seen = Counter(e.article_id for e in events if e.type == "impression")
    seen_by = defaultdict(set)
    for e in events:
        if e.type == "impression":
            seen_by[e.article_id].add(e.user_id)
    dead = [(aid, n) for aid, n in seen.most_common() if aid not in opened_ids][:15]

    def top(key):
        c = Counter()
        for f in feedback:
            if f.action != "article_opened":
                continue
            a = d.articles.get(f.article_id)
            if a is None:
                continue
            if key == "entity":
                for e in a.entity_ids or []:
                    c[e] += 1
            else:
                value = getattr(a, key)
                if value:
                    c[value] += 1
        out = []
        for k, n in c.most_common(12):
            if key == "entity":
                name = _target_name("team" if k.startswith("team:") else "player", k)
            elif key == "sport":
                name = _target_name("sport", k)
            elif key == "primary_competition":
                name = _target_name("competition", k)
            else:
                name = k
            out.append({"id": k, "name": name, "opens": n})
        return out

    return {
        "by_decision": {k: {"impressions": imp.get(k, 0), "opens": opn.get(k, 0)} for k in DECISIONS},
        "by_section": [{"section": s, "impressions": by_section_imp.get(s, 0), "opens": by_section_open.get(s, 0)}
                       for s in ("lead", "important", "stream", "latest", "brief")],
        "depth": [{"bucket": (f"{lo}-{hi}" if hi < 10_000 else f"{lo}+"),
                   "visits": depth.get(f"{lo}-{hi}" if hi < 10_000 else f"{lo}+", 0)} for lo, hi in DEPTH_BUCKETS],
        "negative": [
            {"at": f.created_at, "user": emails.get(f.user_id), "user_id": f.user_id, "action": f.action,
             "decision": (f.context or {}).get("decision"),
             "article": _article_view(d.articles.get(f.article_id), f.article_id)}
            for f in negative[:30]
        ],
        "dead": [{"article": _article_view(d.articles.get(aid), aid), "impressions": n,
                  "readers": len(seen_by[aid])} for aid, n in dead],
        "top_sources": top("source_display_name"),
        "top_sports": top("sport"),
        "top_competitions": top("primary_competition"),
        "top_entities": top("entity"),
    }


def overview(session: Session, *, days: int, now: datetime) -> dict:
    w = window(days, now)
    previous = Window(since=w.since - (w.until - w.since), until=w.since)
    everything = load(session, window(3650, now))
    current = load(session, w)
    return {
        "kpis": _kpis(current, w),
        "previous": _kpis(load(session, previous), previous),
        "daily": _daily(current, w),
        "funnel": _funnel(everything),
        "retention": _retention(everything, now),
        "heatmap": _heatmap(current, w),
        "devices": _devices(current),
        "live": _live(load(session, window(1, now)), now),
        "feed": _feed_quality(current, w),
    }
