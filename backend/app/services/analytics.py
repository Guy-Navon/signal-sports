"""Owner analytics: recording (#673). Contract: docs/ANALYTICS.md.

The reader app sends small batches of allow-listed events; this module
validates, clamps and stores them. Everything is a measurement: a bad event
is dropped, never an error the reader sees. No IP, no raw User-Agent, no free
text, no screen recording. Server-side events (follow changes) are recorded
here too, so the owner's timeline shows what a reader changed and when.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.orm_models import AnalyticsEventRow, AnalyticsSessionRow, ProfileRow

log = logging.getLogger(__name__)

MAX_BATCH = 100
MAX_EVENTS_PER_SESSION = 5000
MAX_HEARTBEAT_SECONDS = 60
_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_SHORT = re.compile(r"^[\w:.\-|/ ]{1,80}$", re.UNICODE)
_DECISIONS = {"push", "high_feed", "feed", "low_feed", "hidden"}

# Client event types and what each may carry (docs/ANALYTICS.md).
CLIENT_TYPES = {
    "session_start",   # props: screen, standalone, referrer
    "screen_view",     # path
    "impression",      # article_id; props: pos, decision, section
    "article_open",    # article_id; props: pos, decision, section
    "heartbeat",       # props: s (active seconds since the last one, <= 60)
    "feed_filter",     # props: filters (list of pill ids)
    "more_shown",      # props: section
    "results_game",    # props: game
    "results_tab",     # props: tab
}
SERVER_TYPES = {"follows_changed", "results_players_changed"}


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def parse_user_agent(ua: Optional[str]) -> dict:
    """Coarse device facts only: device class, OS family, browser family."""
    ua = ua or ""
    if re.search(r"iPad|Tablet", ua) or (re.search(r"Android", ua) and not re.search(r"Mobile", ua)):
        device = "tablet"
    elif re.search(r"iPhone|iPod|Android|Mobile", ua):
        device = "mobile"
    else:
        device = "desktop"
    if re.search(r"iPhone|iPad|iPod", ua):
        os_name = "iOS"
    elif "Android" in ua:
        os_name = "Android"
    elif "Windows" in ua:
        os_name = "Windows"
    elif "Mac OS X" in ua or "Macintosh" in ua:
        os_name = "macOS"
    elif "Linux" in ua:
        os_name = "Linux"
    else:
        os_name = "other"
    for pattern, name in (
        (r"FBAN|FBAV|Instagram", "in-app (Meta)"),
        (r"WhatsApp", "in-app (WhatsApp)"),
        (r"SamsungBrowser", "Samsung"),
        (r"EdgA?/|Edg/", "Edge"),
        (r"CriOS|Chrome/", "Chrome"),
        (r"FxiOS|Firefox/", "Firefox"),
        (r"Safari/", "Safari"),
    ):
        if re.search(pattern, ua):
            browser = name
            break
    else:
        browser = "other"
    return {"device": device, "os": os_name, "browser": browser}


def _short(value: Any, limit: int = 80) -> Optional[str]:
    if not isinstance(value, str):
        return None
    value = value.strip()[:limit]
    return value if value and _SHORT.match(value) else None


def _int(value: Any, lo: int, hi: int) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return max(lo, min(hi, int(value)))


def _clean_path(value: Any) -> Optional[str]:
    if not isinstance(value, str) or not value.startswith("/"):
        return None
    return value.split("?", 1)[0].split("#", 1)[0][:100]


def _position_props(props: dict) -> dict:
    out: dict = {}
    pos = _int(props.get("pos"), 0, 1000)
    if pos is not None:
        out["pos"] = pos
    if props.get("decision") in _DECISIONS:
        out["decision"] = props["decision"]
    section = _short(props.get("section"), 20)
    if section:
        out["section"] = section
    return out


def _clean_props(kind: str, props: Any) -> dict:
    props = props if isinstance(props, dict) else {}
    if kind == "session_start":
        out = {}
        screen = props.get("screen")
        if isinstance(screen, str) and re.match(r"^\d{2,5}x\d{2,5}$", screen):
            out["screen"] = screen
        out["standalone"] = bool(props.get("standalone"))
        ref = _short(props.get("referrer"), 60)
        if ref:
            out["referrer"] = ref
        return out
    if kind in ("impression", "article_open"):
        return _position_props(props)
    if kind == "heartbeat":
        s = _int(props.get("s"), 0, MAX_HEARTBEAT_SECONDS)
        return {"s": s or 0}
    if kind == "feed_filter":
        filters = props.get("filters")
        if not isinstance(filters, list):
            return {"filters": []}
        return {"filters": [f for f in (_short(x, 40) for x in filters[:10]) if f]}
    if kind == "more_shown":
        section = _short(props.get("section"), 20)
        return {"section": section} if section else {}
    if kind == "results_game":
        game = _short(props.get("game"), 80)
        return {"game": game} if game else {}
    if kind == "results_tab":
        tab = _short(props.get("tab"), 30)
        return {"tab": tab} if tab else {}
    return {}


def _event_time(raw: Any, now: datetime) -> datetime:
    """The client's timestamp (ms since epoch) when it is plausible: batches
    are sent late, so the client's clock orders events; a wild clock falls
    back to the server's."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        try:
            t = datetime.fromtimestamp(raw / 1000, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return now
        if now - timedelta(hours=24) <= t <= now + timedelta(seconds=60):
            return min(t, now)
    return now


def record_batch(
    session: Session,
    *,
    user_id: str,
    session_id: str,
    events: Iterable[dict],
    user_agent: Optional[str],
    now: Optional[datetime] = None,
) -> int:
    """Store one batch from the reader app. Returns how many events were kept.
    A session id owned by another user, or an unknown shape, keeps nothing."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(session_id, str) or not _SESSION_ID.match(session_id):
        return 0
    visit = session.get(AnalyticsSessionRow, session_id)
    if visit is not None and visit.user_id != user_id:
        return 0
    if visit is None:
        visit = AnalyticsSessionRow(
            id=session_id, user_id=user_id, started_at=_iso(now), last_event_at=_iso(now),
            events=0, active_seconds=0, max_position=0, standalone=0,
            **parse_user_agent(user_agent),
        )
        session.add(visit)
    room = max(0, MAX_EVENTS_PER_SESSION - (visit.events or 0))
    events = list(events)[:MAX_BATCH]

    seen_impressions: set[str] = set()
    if any(isinstance(e, dict) and e.get("type") == "impression" for e in events):
        seen_impressions = set(session.execute(
            select(AnalyticsEventRow.article_id)
            .where(AnalyticsEventRow.session_id == session_id)
            .where(AnalyticsEventRow.type == "impression")
        ).scalars())

    kept = 0
    first_time: Optional[datetime] = None
    last_time: Optional[datetime] = None
    for raw in events:
        if kept >= room:
            break
        if not isinstance(raw, dict) or raw.get("type") not in CLIENT_TYPES:
            continue
        kind = raw["type"]
        article_id = _short(raw.get("article_id"), 80)
        if kind in ("impression", "article_open") and not article_id:
            continue
        if kind == "impression":
            if article_id in seen_impressions:
                continue
            seen_impressions.add(article_id)
        props = _clean_props(kind, raw.get("props"))
        when = _event_time(raw.get("t"), now)
        session.add(AnalyticsEventRow(
            user_id=user_id, session_id=session_id, type=kind, created_at=_iso(when),
            path=_clean_path(raw.get("path")), article_id=article_id, props=props or None,
        ))
        kept += 1
        first_time = when if first_time is None or when < first_time else first_time
        last_time = when if last_time is None or when > last_time else last_time
        if kind == "heartbeat":
            visit.active_seconds = (visit.active_seconds or 0) + props.get("s", 0)
        elif kind == "session_start":
            visit.standalone = 1 if props.get("standalone") else 0
            visit.screen = props.get("screen") or visit.screen
            visit.referrer = props.get("referrer") or visit.referrer
        if kind in ("impression", "article_open") and "pos" in props:
            visit.max_position = max(visit.max_position or 0, props["pos"])

    if kept:
        visit.events = (visit.events or 0) + kept
        if first_time is not None and _iso(first_time) < visit.started_at:
            visit.started_at = _iso(first_time)
        if last_time is not None and _iso(last_time) > visit.last_event_at:
            visit.last_event_at = _iso(last_time)
    session.commit()
    return kept


# ── Server-side events ───────────────────────────────────────────────────────

def follow_snapshot(session: Session, user_id: str) -> set[tuple[str, str]]:
    """The user's explicit positive follows as (scope, target_id) pairs."""
    from app.services.admin_users import follows_of

    session.expire_all()
    profile = session.get(ProfileRow, user_id)
    return {(f.scope, f.target_id) for f in follows_of(profile.profile_v2 if profile else None)}


def record_follow_change(session: Session, user_id: str, before: set, *, via: str) -> None:
    """Compare with ``before`` and store what was added and removed, if
    anything. Never raises: a failed measurement must not fail the save."""
    try:
        after = follow_snapshot(session, user_id)
        added, removed = sorted(after - before), sorted(before - after)
        if not added and not removed:
            return
        session.add(AnalyticsEventRow(
            user_id=user_id, session_id=None, type="follows_changed",
            created_at=_iso(datetime.now(timezone.utc)),
            props={"via": via,
                   "added": [t for _, t in added][:50],
                   "removed": [t for _, t in removed][:50]},
        ))
        session.commit()
    except Exception:
        session.rollback()
        log.warning("follow change not recorded for %s", user_id, exc_info=True)


def record_server_event(session: Session, user_id: str, kind: str, props: dict) -> None:
    assert kind in SERVER_TYPES
    try:
        session.add(AnalyticsEventRow(
            user_id=user_id, session_id=None, type=kind,
            created_at=_iso(datetime.now(timezone.utc)), props=props,
        ))
        session.commit()
    except Exception:
        session.rollback()
        log.warning("%s not recorded for %s", kind, user_id, exc_info=True)
