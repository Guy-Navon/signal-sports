"""Owner analytics: the daily summary email (#676). Contract: docs/ANALYTICS.md.

Once per Israel day, from OWNER_DIGEST_HOUR (default 8) Israel time, the
worker emails OWNER_DIGEST_TO a Hebrew summary of yesterday: the numbers,
each active reader, who went quiet, opened articles, negative feedback and
pending approvals, with a link to the dashboard. Off while OWNER_DIGEST_TO is
empty. A durable row per day (owner_digests) makes it once-only; a failed
delivery is retried on later cycles up to MAX_ATTEMPTS. Never raises into the
cycle.
"""

from __future__ import annotations

import logging
import os
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from html import escape
from typing import Optional

from sqlalchemy.orm import Session

from app.db.orm_models import OwnerDigestRow, UserRow
from app.services import mailer, owner_analytics
from app.services.owner_analytics import ISRAEL, NEGATIVE, POSITIVE, Window

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
QUIET_DAYS = 3
_DAY_NAMES = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"]
_FEEDBACK = {
    "less_like_this": "פחות כאלה", "not_interested": "לא מעניין", "never_show": "אל תציג שוב",
    "mute_source": "השתקת מקור", "more_like_this": "עוד כאלה", "always_notify": "תמיד להתריע",
}


def recipients() -> list[str]:
    raw = os.environ.get("OWNER_DIGEST_TO", "")
    return [r.strip() for r in raw.split(",") if "@" in r.strip()]


def send_hour() -> int:
    try:
        return max(0, min(23, int(os.environ.get("OWNER_DIGEST_HOUR", "8"))))
    except ValueError:
        return 8


def _day_window(day) -> Window:
    start = datetime.combine(day, time(0, 0), tzinfo=ISRAEL)
    return Window(since=start.astimezone(timezone.utc),
                  until=(start + timedelta(days=1)).astimezone(timezone.utc) - timedelta(microseconds=1))


def build(session: Session, day, *, now: datetime) -> dict:
    """The summary of one Israel day, as plain data (rendered below)."""
    w = _day_window(day)
    d = owner_analytics.load(session, w)
    readers = [u for u in d.users if u.role != "demo"]
    names = {uid: (p.display_name or None) for uid, p in d.profiles.items()}
    label = lambda u: names.get(u.id) or u.email or u.id  # noqa: E731

    people = []
    for u in readers:
        visits = [v for v in d.visits if v.user_id == u.id and w.contains(v.started_at)]
        feedback = [f for f in d.feedback if f.user_id == u.id and w.contains(f.created_at)]
        loads = sum(x.feed_views for x in d.usage if x.user_id == u.id and x.day == day.isoformat())
        if not visits and not feedback and not loads:
            continue
        opens = [f for f in feedback if f.action == "article_opened"]
        last = max(visits, key=lambda v: v.last_event_at, default=None)
        people.append({
            "name": label(u), "visits": len(visits), "feed_loads": loads,
            "minutes": round(sum(v.active_seconds or 0 for v in visits) / 60),
            "opens": len(opens),
            "positive": sum(1 for f in feedback if f.action in POSITIVE),
            "negative": sum(1 for f in feedback if f.action in NEGATIVE),
            "device": f"{last.os} · {last.browser}" if last else None,
            "articles": [(d.articles[f.article_id].title, d.articles[f.article_id].source_display_name)
                         for f in opens if f.article_id in d.articles][:8],
        })
    people.sort(key=lambda p: (p["minutes"], p["opens"], p["visits"]), reverse=True)

    # Quiet: active before, nothing for QUIET_DAYS days (all-time view).
    history = owner_analytics.load(session, owner_analytics.window(365, now))
    active_days = owner_analytics._active_days_by_user(history)
    quiet = []
    for u in readers:
        days = sorted(active_days.get(u.id, ()))
        if days:
            gap = (day - datetime.fromisoformat(days[-1]).date()).days
            if gap >= QUIET_DAYS:
                quiet.append({"name": label(u), "days": gap})
        elif u.onboarding_completed_at is None and (u.approval_status or "approved") == "approved":
            quiet.append({"name": label(u), "days": None})

    by_id = {u.id: u for u in d.users}
    negative = [
        {"who": label(by_id[f.user_id]) if f.user_id in by_id else f.user_id,
         "action": _FEEDBACK.get(f.action, f.action),
         "title": d.articles[f.article_id].title if f.article_id in d.articles else f.article_id,
         "decision": (f.context or {}).get("decision")}
        for f in sorted(d.feedback, key=lambda f: f.created_at)
        if f.action in NEGATIVE and w.contains(f.created_at)
    ]
    k = owner_analytics._kpis(d, w)
    pending = session.query(UserRow).filter(UserRow.approval_status == "pending").count()
    top = Counter(a for p in people for a in p["articles"]).most_common(5)
    return {
        "day": day, "kpis": k, "people": people, "quiet": quiet, "negative": negative,
        "pending": pending, "new_signups": [label(u) for u in readers if w.contains(u.created_at)],
        "top_articles": [{"title": t, "source": s, "readers": n} for (t, s), n in top],
    }


def render(summary: dict, *, to: str, dashboard_url: str) -> mailer.OutgoingEmail:
    day = summary["day"]
    k = summary["kpis"]
    day_name = _DAY_NAMES[(day.weekday() + 1) % 7]
    subject = f"סיגנל · סיכום יום {day_name} {day.day}.{day.month} · {k['active_readers']} קוראים פעילים"
    lines = [
        f"סיכום יום {day_name}, {day.day}.{day.month}.{day.year}",
        "",
        f"קוראים פעילים: {k['active_readers']} מתוך {k['readers']}",
        f"ביקורים: {k['visits']} · זמן באפליקציה: {k['active_minutes']} דק׳",
        f"כתבות נפתחו: {k['opens']}" + (f" (מתוך {k['impressions']} שהוצגו)" if k["impressions"] else ""),
        f"משוב: {k['positive']} חיובי · {k['negative']} שלילי",
    ]
    if summary["new_signups"]:
        lines.append(f"הרשמות חדשות: {', '.join(summary['new_signups'])}")
    if summary["pending"]:
        lines.append(f"ממתינים לאישור שלך: {summary['pending']}")
    lines += ["", "מי היה פעיל:"]
    if not summary["people"]:
        lines.append("  אף אחד.")
    for p in summary["people"]:
        bits = [f"{p['visits']} ביקורים" if p["visits"] else f"{p['feed_loads']} טעינות פיד",
                f"{p['minutes']} דק׳", f"{p['opens']} כתבות נפתחו"]
        if p["positive"] or p["negative"]:
            bits.append(f"משוב {p['positive']}+ / {p['negative']}−")
        if p["device"]:
            bits.append(p["device"])
        lines.append(f"• {p['name']}: {' · '.join(bits)}")
        for title, source in p["articles"]:
            lines.append(f"    – {title} ({source})")
    if summary["quiet"]:
        lines += ["", "שקטים:"]
        for q in summary["quiet"]:
            lines.append(f"• {q['name']}: " + (f"אין פעילות {q['days']} ימים" if q["days"] else "הרשמה לא הושלמה"))
    if summary["negative"]:
        lines += ["", "משוב שלילי:"]
        for n in summary["negative"]:
            lines.append(f"• {n['who']} · \"{n['action']}\" · {n['title']}")
    lines += ["", f"לוח הנתונים: {dashboard_url}"]
    text = "\n".join(lines)
    html = ('<div dir="rtl" style="font-family:Arial,sans-serif;font-size:14px;line-height:1.6">'
            + "".join(f"<div>{escape(line) or '&nbsp;'}</div>" for line in lines[:-1])
            + f'<div><a href="{escape(dashboard_url)}">לוח הנתונים</a></div></div>')
    return mailer.OutgoingEmail(to=to, subject=subject, text=text, html=html)


def maybe_send_daily(session: Session, *, now: Optional[datetime] = None) -> Optional[str]:
    """Send yesterday's summary if it is time and it was not sent yet.
    Returns the outcome (``sent`` | ``failed`` | ``no_mailer``) or None when
    nothing was due. Never raises."""
    try:
        to = recipients()
        if not to:
            return None
        now = now or datetime.now(timezone.utc)
        local = now.astimezone(ISRAEL)
        if local.hour < send_hour():
            return None
        day = local.date() - timedelta(days=1)
        row = session.get(OwnerDigestRow, day.isoformat())
        if row is not None and (row.status != "failed" or row.attempts >= MAX_ATTEMPTS):
            return None
        smtp = mailer.get_mailer()
        if row is None:
            row = OwnerDigestRow(day=day.isoformat(), status="failed", attempts=0, updated_at=now.isoformat())
            session.add(row)
        if smtp is None:
            row.status, row.updated_at = "no_mailer", now.isoformat()
            session.commit()
            log.warning("owner digest for %s not sent: no mailer configured", day)
            return "no_mailer"
        summary = build(session, day, now=now)
        url = f"{mailer.app_public_url()}/analytics"
        status = "sent"
        for address in to:
            try:
                smtp.send(render(summary, to=address, dashboard_url=url))
            except Exception:
                status = "failed"
                log.warning("owner digest for %s failed for one recipient", day, exc_info=True)
        row.status, row.attempts, row.updated_at = status, (row.attempts or 0) + 1, now.isoformat()
        session.commit()
        return status
    except Exception:
        session.rollback()
        log.warning("owner digest skipped", exc_info=True)
        return None
