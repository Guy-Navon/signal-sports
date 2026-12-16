"""The owner's users screen: one read-only row per account.

Built only from what the app already records: the users row (signup,
onboarding, approval, password login), Google identities (their last login),
auth sessions (last_seen_at, refreshed at most hourly), usage_days (feed views
per Israel day, #250) and the profile's explicit follows. Nothing new is
collected and nothing is written.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.orm_models import (
    AuthSessionRow, ProfileRow, UsageDayRow, UserIdentityRow, UserRow,
)
from app.taxonomy.competitions import COMPETITIONS
from app.taxonomy.entities import entity_by_id

_DAY_ZONE = ZoneInfo("Asia/Jerusalem")

_SPORT_NAMES = {
    "basketball": "כדורסל",
    "football": "כדורגל",
    "tennis": "טניס",
}

# Display order of follows: what the owner most wants to see first.
_SCOPE_ORDER = {"team": 0, "player": 1, "competition": 2, "sport": 3}


@dataclass
class Follow:
    scope: str
    target_id: str
    name: str


@dataclass
class UserSummary:
    id: str
    email: Optional[str]
    display_name: Optional[str]
    role: str
    created_at: str
    approval_status: str  # "approved" covers NULL (pre-gate, admin-created)
    google: bool
    email_verified: bool
    onboarding_completed_at: Optional[str]
    interests_completed_at: Optional[str]
    last_login_at: Optional[str]
    last_seen_at: Optional[str]
    active_sessions: int
    last_feed_view_at: Optional[str]
    active_days_7: int
    active_days_30: int
    feed_views_30: int
    follows: list[Follow] = field(default_factory=list)


def _target_name(scope: str, target_id: str) -> str:
    if scope == "sport":
        return _SPORT_NAMES.get(target_id, target_id)
    if scope == "competition":
        comp = COMPETITIONS.get(target_id)
        return comp.display_he if comp else target_id
    ent = entity_by_id(target_id)
    return ent.display_he if ent else target_id


def follows_of(profile_v2: Optional[dict]) -> list[Follow]:
    """Explicit positive scope affinities: what the user chose to follow.
    Learned or calibration affinities and exclusions are not follows."""
    out: list[Follow] = []
    seen: set[tuple[str, str]] = set()
    for aff in (profile_v2 or {}).get("scope_affinities") or []:
        if not isinstance(aff, dict):
            continue
        scope, target = aff.get("scope"), aff.get("target_id")
        if not scope or not target:
            continue
        if aff.get("source", "explicit") != "explicit" or (aff.get("level") or 0) <= 0:
            continue
        if (scope, target) in seen:
            continue
        seen.add((scope, target))
        out.append(Follow(scope=scope, target_id=target, name=_target_name(scope, target)))
    out.sort(key=lambda f: (_SCOPE_ORDER.get(f.scope, 9), f.name))
    return out


def _latest(*stamps: Optional[str]) -> Optional[str]:
    present = [s for s in stamps if s]
    return max(present) if present else None


def list_users(session: Session, *, now: datetime) -> list[UserSummary]:
    """Every account, most recently active first (then newest signup)."""
    now_iso = now.isoformat()
    today = now.astimezone(_DAY_ZONE).date()
    day_7 = (today - timedelta(days=6)).isoformat()
    day_30 = (today - timedelta(days=29)).isoformat()

    google_login: dict[str, Optional[str]] = {}
    for user_id, last in session.execute(
        select(UserIdentityRow.user_id, func.max(UserIdentityRow.last_login_at))
        .group_by(UserIdentityRow.user_id)
    ):
        google_login[user_id] = last

    seen: dict[str, tuple[Optional[str], int]] = {}
    for user_id, last, live in session.execute(
        select(
            AuthSessionRow.user_id,
            func.max(AuthSessionRow.last_seen_at),
            func.sum(case((AuthSessionRow.expires_at > now_iso, 1), else_=0)),
        ).group_by(AuthSessionRow.user_id)
    ):
        seen[user_id] = (last, int(live or 0))

    usage: dict[str, list[UsageDayRow]] = {}
    for row in session.execute(select(UsageDayRow)).scalars():
        usage.setdefault(row.user_id, []).append(row)

    profiles = {p.user_id: p for p in session.execute(select(ProfileRow)).scalars()}

    out: list[UserSummary] = []
    for user in session.execute(select(UserRow)).scalars():
        days = usage.get(user.id, [])
        last_seen, live_sessions = seen.get(user.id, (None, 0))
        profile = profiles.get(user.id)
        out.append(UserSummary(
            id=user.id,
            email=user.email,
            display_name=profile.display_name if profile else None,
            role=user.role,
            created_at=user.created_at,
            approval_status=user.approval_status or "approved",
            google=user.id in google_login,
            email_verified=user.email_verified_at is not None,
            onboarding_completed_at=user.onboarding_completed_at,
            interests_completed_at=user.interests_completed_at,
            last_login_at=_latest(user.last_login_at, google_login.get(user.id)),
            last_seen_at=last_seen,
            active_sessions=live_sessions,
            last_feed_view_at=_latest(*(d.last_view_at for d in days)),
            active_days_7=sum(1 for d in days if d.day >= day_7),
            active_days_30=sum(1 for d in days if d.day >= day_30),
            feed_views_30=sum(d.feed_views for d in days if d.day >= day_30),
            follows=follows_of(profile.profile_v2 if profile else None),
        ))

    def recency(u: UserSummary) -> str:
        return _latest(u.last_feed_view_at, u.last_seen_at, u.last_login_at) or ""

    out.sort(key=lambda u: (recency(u), u.created_at), reverse=True)
    return out
