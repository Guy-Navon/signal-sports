"""Owner approval of self-service signups (#653) and the read-only users screen.

Mounted under /api with the admin include dependency (app.main), so every
route here is admin-only; mutations also pass the CSRF middleware.
"""

from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security_deps import require_admin
from app.db.database import get_session
from app.db.orm_models import ProfileRow, UserIdentityRow, UserRow
from app.services import admin_users, auth_service, owner_analytics, signup_decision_email

router = APIRouter()


class SignupItem(BaseModel):
    id: str
    email: str | None
    display_name: str | None
    created_at: str
    approval_status: str
    approval_decided_at: str | None
    # How the address was proven: "google_authoritative" | "link" | None.
    email_verified_method: str | None
    google: bool
    # Only on a decision (#667): "sent" | "not_sent" | "no_mailer" | "unchanged".
    notification: str | None = None


class SignupList(BaseModel):
    pending: int
    items: List[SignupItem]


def _item(session: Session, user: UserRow) -> SignupItem:
    profile = session.get(ProfileRow, user.id)
    google = (
        session.query(UserIdentityRow).filter(UserIdentityRow.user_id == user.id).first()
        is not None
    )
    return SignupItem(
        id=user.id,
        email=user.email,
        display_name=profile.display_name if profile is not None else None,
        created_at=user.created_at,
        approval_status=user.approval_status,
        approval_decided_at=user.approval_decided_at,
        email_verified_method=user.email_verified_method,
        google=google,
    )


@router.get("/admin/signups", response_model=SignupList)
def list_signups(
    status: Literal["pending", "rejected", "all"] = "pending",
    session: Session = Depends(get_session),
):
    statuses = {
        "pending": (auth_service.APPROVAL_PENDING,),
        "rejected": (auth_service.APPROVAL_REJECTED,),
        "all": (
            auth_service.APPROVAL_PENDING,
            auth_service.APPROVAL_REJECTED,
            auth_service.APPROVAL_APPROVED,
        ),
    }[status]
    rows = auth_service.list_signups(session, statuses)
    pending = len(auth_service.list_signups(session, (auth_service.APPROVAL_PENDING,)))
    return SignupList(pending=pending, items=[_item(session, u) for u in rows])


def _decide(session: Session, user_id: str, approve: bool, admin) -> SignupItem:
    try:
        user, notification = signup_decision_email.decide_and_notify(
            session, user_id=user_id, approve=approve, admin=admin)
    except auth_service.SignupDecisionError as exc:
        raise HTTPException(status_code=404 if exc.code == "not_found" else 409, detail=exc.code)
    item = _item(session, user)
    item.notification = notification
    return item


@router.post("/admin/signups/{user_id}/approve", response_model=SignupItem)
def approve_signup(
    user_id: str,
    session: Session = Depends(get_session),
    admin=Depends(require_admin),
):
    return _decide(session, user_id, True, admin)


@router.post("/admin/signups/{user_id}/reject", response_model=SignupItem)
def reject_signup(
    user_id: str,
    session: Session = Depends(get_session),
    admin=Depends(require_admin),
):
    return _decide(session, user_id, False, admin)


class FollowItem(BaseModel):
    scope: str
    target_id: str
    name: str


class UserItem(BaseModel):
    id: str
    email: str | None
    display_name: str | None
    role: str
    created_at: str
    approval_status: str
    google: bool
    email_verified: bool
    onboarding_completed_at: str | None
    interests_completed_at: str | None
    last_login_at: str | None
    last_seen_at: str | None
    active_sessions: int
    last_feed_view_at: str | None
    active_days_7: int
    active_days_30: int
    feed_views_30: int
    follows: List[FollowItem]


class UserList(BaseModel):
    total: int
    items: List[UserItem]


@router.get("/admin/users", response_model=UserList)
def list_users(session: Session = Depends(get_session)):
    """Every account with onboarding, follows and last activity. Read-only."""
    rows = admin_users.list_users(session, now=auth_service.utc_now())
    items = [UserItem.model_validate(r, from_attributes=True) for r in rows]
    return UserList(total=len(items), items=items)


# ── Owner analytics dashboard (#674, #675; docs/ANALYTICS.md) ───────────────
# Read-only. Shapes are plain dicts built by app.services.owner_analytics;
# the admin console is their only reader.

@router.get("/admin/analytics/people")
def analytics_people(days: int = Query(30, ge=1, le=365), session: Session = Depends(get_session)):
    """One row per reader: activity, opens, open rate, feedback, device."""
    return {"days": days, "items": owner_analytics.people(session, days=days, now=auth_service.utc_now())}


@router.get("/admin/analytics/people/{user_id}")
def analytics_person(user_id: str, days: int = Query(30, ge=1, le=365),
                     session: Session = Depends(get_session)):
    """One reader: metrics, follows vs what they open, and the full timeline."""
    result = owner_analytics.person(session, user_id, days=days, now=auth_service.utc_now())
    if result is None:
        raise HTTPException(status_code=404, detail="not_found")
    return {"days": days, **result}


@router.get("/admin/analytics/overview")
def analytics_overview(days: int = Query(30, ge=1, le=365), session: Session = Depends(get_session)):
    """Everyone together: KPIs vs the previous period, daily series, funnel,
    retention, hour x weekday heatmap, devices, live now, feed quality."""
    return {"days": days, **owner_analytics.overview(session, days=days, now=auth_service.utc_now())}
