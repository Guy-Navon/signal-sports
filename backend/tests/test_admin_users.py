"""Owner's users screen: who exists, did they finish onboarding, what do they
follow, and when were they last active. Read-only, admin-only, built from data
the app already records (users, sessions, Google identities, usage_days,
profiles); nothing new is collected."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.db.database import SessionLocal
from app.db.orm_models import (
    AuthSessionRow, ProfileRow, UsageDayRow, UserIdentityRow, UserRow,
)
from app.services import admin_users

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _app_tables(client):
    """The app fixture creates the schema in the temp DB."""


def _iso(dt):
    return dt.isoformat()


def _make_user(session, **over):
    uid = f"usr_{uuid.uuid4().hex[:10]}"
    row = UserRow(
        id=uid, email=f"{uid}@example.com", role="user",
        created_at=_iso(NOW - timedelta(days=20)),
    )
    for key, value in over.items():
        setattr(row, key, value)
    session.add(row)
    session.add(ProfileRow(
        user_id=uid, display_name="קורא", profile_type="custom",
        topics=[], muted_topics=[], muted_sources=[], followed_entities=[],
    ))
    session.commit()
    return uid


def _row(uid):
    with SessionLocal() as session:
        rows = admin_users.list_users(session, now=NOW)
    return next(r for r in rows if r.id == uid)


def test_a_fresh_account_shows_no_activity():
    with SessionLocal() as session:
        uid = _make_user(session)
    row = _row(uid)
    assert row.onboarding_completed_at is None
    assert row.follows == []
    assert row.last_login_at is None
    assert row.last_seen_at is None
    assert row.last_feed_view_at is None
    assert row.active_days_7 == 0 and row.active_days_30 == 0
    assert row.feed_views_30 == 0
    assert row.active_sessions == 0


def test_follows_are_explicit_positive_affinities_with_hebrew_names():
    with SessionLocal() as session:
        uid = _make_user(session, onboarding_completed_at=_iso(NOW - timedelta(days=19)))
        profile = session.get(ProfileRow, uid)
        profile.profile_v2 = {
            "version": 2,
            "scope_affinities": [
                {"scope": "team", "target_id": "team:maccabi_tlv_bb", "level": 2, "source": "explicit"},
                {"scope": "player", "target_id": "player:deni_avdija", "level": 1, "source": "explicit"},
                {"scope": "competition", "target_id": "comp:euroleague", "level": 1, "source": "explicit"},
                {"scope": "sport", "target_id": "basketball", "level": 1, "source": "explicit"},
                # Not a follow: excluded, or inferred by learning.
                {"scope": "team", "target_id": "team:maccabi_tlv_fc", "level": -2, "source": "explicit"},
                {"scope": "team", "target_id": "team:maccabi_ashdod", "level": 1, "source": "learned"},
            ],
            "event_affinities": [], "overrides": [],
        }
        session.commit()
    row = _row(uid)
    assert row.onboarding_completed_at is not None
    kinds = {f.scope: f for f in row.follows}
    assert set(kinds) == {"team", "player", "competition", "sport"}
    assert kinds["team"].target_id == "team:maccabi_tlv_bb"
    assert kinds["team"].name and kinds["team"].name != "team:maccabi_tlv_bb"
    assert kinds["sport"].name == "כדורסל"
    # Teams first, then people, competitions, sports.
    assert [f.scope for f in row.follows] == ["team", "player", "competition", "sport"]


def test_unknown_follow_target_falls_back_to_its_id():
    with SessionLocal() as session:
        uid = _make_user(session)
        session.get(ProfileRow, uid).profile_v2 = {
            "scope_affinities": [
                {"scope": "team", "target_id": "team:gone_club", "level": 1, "source": "explicit"},
            ],
        }
        session.commit()
    assert [f.name for f in _row(uid).follows] == ["team:gone_club"]


def test_activity_from_logins_sessions_and_feed_days():
    with SessionLocal() as session:
        uid = _make_user(session, last_login_at=_iso(NOW - timedelta(days=3)))
        session.add(UserIdentityRow(
            provider="google", subject=f"sub-{uid}", user_id=uid, email=None,
            created_at=_iso(NOW - timedelta(days=20)),
            last_login_at=_iso(NOW - timedelta(days=1)),
        ))
        session.add(AuthSessionRow(
            token_hash=f"h-{uid}-live", user_id=uid,
            created_at=_iso(NOW - timedelta(days=1)), expires_at=_iso(NOW + timedelta(days=10)),
            last_seen_at=_iso(NOW - timedelta(hours=2)),
        ))
        session.add(AuthSessionRow(
            token_hash=f"h-{uid}-old", user_id=uid,
            created_at=_iso(NOW - timedelta(days=40)), expires_at=_iso(NOW - timedelta(days=5)),
            last_seen_at=_iso(NOW - timedelta(days=6)),
        ))
        for days_ago, views in ((0, 3), (2, 1), (10, 4), (45, 7)):
            stamp = NOW - timedelta(days=days_ago)
            session.add(UsageDayRow(
                user_id=uid, day=stamp.date().isoformat(), feed_views=views,
                first_view_at=_iso(stamp), last_view_at=_iso(stamp),
            ))
        session.commit()
    row = _row(uid)
    # The later of the password login and the Google login.
    assert row.last_login_at == _iso(NOW - timedelta(days=1))
    assert row.last_seen_at == _iso(NOW - timedelta(hours=2))
    assert row.active_sessions == 1
    assert row.last_feed_view_at == _iso(NOW)
    assert row.active_days_7 == 2
    assert row.active_days_30 == 3
    assert row.feed_views_30 == 8
    assert row.google is True


def test_most_recently_active_first_then_newest():
    with SessionLocal() as session:
        idle = _make_user(session, created_at=_iso(NOW - timedelta(days=1)))
        active = _make_user(session, created_at=_iso(NOW - timedelta(days=90)))
        session.add(UsageDayRow(
            user_id=active, day=NOW.date().isoformat(), feed_views=1,
            first_view_at=_iso(NOW), last_view_at=_iso(NOW),
        ))
        session.commit()
    with SessionLocal() as session:
        ids = [r.id for r in admin_users.list_users(session, now=NOW)]
    assert ids.index(active) < ids.index(idle)


def test_route_is_admin_only_and_lists_accounts(admin_client, user_client):
    assert user_client.get("/api/admin/users").status_code == 403
    response = admin_client.get("/api/admin/users")
    assert response.status_code == 200, response.text
    body = response.json()
    ids = [item["id"] for item in body["items"]]
    assert user_client.identity_user_id in ids
    assert body["total"] == len(body["items"])
    item = next(i for i in body["items"] if i["id"] == user_client.identity_user_id)
    for key in ("email", "role", "created_at", "approval_status", "follows",
                "last_login_at", "last_seen_at", "active_days_7", "active_days_30"):
        assert key in item
    # No secrets ever leave the server.
    assert "password_hash" not in item
