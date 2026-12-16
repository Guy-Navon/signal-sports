"""Owner analytics dashboard reads (#674, docs/ANALYTICS.md): per-person
metrics, interests vs follows, and the timeline merge every recorded source:
account rows, sign-ins, feed-load days, feedback, visits and their events."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.db.database import SessionLocal
from app.db.orm_models import (
    AnalyticsEventRow, AnalyticsSessionRow, ArticleRow, AuthSessionRow, FeedbackRow,
    ProfileRow, UsageDayRow, UserRow,
)
from app.services import owner_analytics

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _app_tables(client):
    """The app fixture creates the schema in the temp DB."""


def _iso(dt):
    return dt.isoformat()


def _ago(**kw):
    return _iso(NOW - timedelta(**kw))


def _article(session, **over):
    aid = f"art_{uuid.uuid4().hex[:8]}"
    row = ArticleRow(
        id=aid, source="ynet", source_display_name="ynet", url=f"https://example.com/{aid}",
        title="מכבי ניצחה", language="he", published_at=_ago(hours=5), sport="basketball",
        entities=[], event_type="match_result", importance="medium", tags=[],
        entity_ids=["team:maccabi_tlv_bb"], primary_competition="comp:euroleague",
    )
    for k, v in over.items():
        setattr(row, k, v)
    session.add(row)
    return aid


def _reader(session):
    uid = f"usr_{uuid.uuid4().hex[:10]}"
    session.add(UserRow(id=uid, email=f"{uid}@example.com", role="user", created_at=_ago(days=4),
                        onboarding_completed_at=_ago(days=4), approval_status="approved",
                        approval_decided_at=_ago(days=4)))
    session.add(ProfileRow(
        user_id=uid, display_name="אבא", profile_type="custom", topics=[], muted_topics=[],
        muted_sources=[], followed_entities=[],
        profile_v2={"scope_affinities": [
            {"scope": "team", "target_id": "team:maccabi_tlv_bb", "level": 2, "source": "explicit"},
            {"scope": "team", "target_id": "team:hapoel_tlv_bb", "level": 1, "source": "explicit"},
        ]},
    ))
    return uid


def _seed():
    with SessionLocal() as s:
        uid = _reader(s)
        a1 = _article(s)
        a2 = _article(s, source_display_name="ספורט 5", sport="football", entity_ids=[],
                      primary_competition=None, title="כדורגל")
        visit = f"v{uuid.uuid4().hex}"
        s.add(AnalyticsSessionRow(id=visit, user_id=uid, started_at=_ago(hours=2), last_event_at=_ago(hours=1, minutes=50),
                                  device="mobile", os="iOS", browser="Safari", standalone=1, screen="390x844",
                                  events=6, active_seconds=300, max_position=12))
        for kind, art, props, when in (
            ("screen_view", None, None, _ago(hours=2)),
            ("impression", a1, {"pos": 1, "decision": "high_feed"}, _ago(hours=2)),
            ("impression", a2, {"pos": 2, "decision": "low_feed"}, _ago(hours=2)),
            ("article_open", a1, {"pos": 1, "decision": "high_feed", "section": "important"}, _ago(hours=1, minutes=58)),
            ("feed_filter", None, {"filters": ["basketball"]}, _ago(hours=1, minutes=55)),
        ):
            s.add(AnalyticsEventRow(user_id=uid, session_id=visit, type=kind, created_at=when,
                                    path="/" if kind == "screen_view" else None, article_id=art, props=props))
        s.add(AnalyticsEventRow(user_id=uid, session_id=None, type="follows_changed", created_at=_ago(days=1),
                                props={"via": "interests", "added": ["team:hapoel_tlv_bb"], "removed": []}))
        s.add(FeedbackRow(id=str(uuid.uuid4()), user_id=uid, article_id=a1, action="article_opened",
                          created_at=_ago(hours=1, minutes=58), context={"decision": "high_feed"}, retracted=0))
        s.add(FeedbackRow(id=str(uuid.uuid4()), user_id=uid, article_id=a2, action="not_interested",
                          created_at=_ago(hours=1, minutes=52), context={"decision": "low_feed"}, retracted=0))
        # A day before visit tracking existed: known only by its feed loads.
        s.add(UsageDayRow(user_id=uid, day=(NOW - timedelta(days=3)).date().isoformat(), feed_views=4,
                          first_view_at=_ago(days=3), last_view_at=_ago(days=3)))
        s.add(AuthSessionRow(token_hash=f"h{uid}", user_id=uid, created_at=_ago(days=3),
                             expires_at=_iso(NOW + timedelta(days=20)), user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) Safari/604.1"))
        s.commit()
        return uid, a1, a2


def test_person_row_metrics():
    uid, _, _ = _seed()
    with SessionLocal() as s:
        row = next(r for r in owner_analytics.people(s, days=30, now=NOW) if r["id"] == uid)
    assert row["visits"] == 1
    assert row["active_minutes"] == 5
    assert row["impressions"] == 2 and row["opens"] == 1 and row["open_rate"] == 0.5
    assert row["negative"] == 1 and row["positive"] == 0
    assert row["deepest_card"] == 12
    assert row["days_active"] == 2  # the tracked visit day + the older feed-load day
    assert row["device"] == {"device": "mobile", "os": "iOS", "browser": "Safari", "standalone": True}
    assert row["by_decision"]["high_feed"] == {"impressions": 1, "opens": 1}
    assert row["by_decision"]["low_feed"] == {"impressions": 1, "opens": 0}


def test_demo_profiles_are_not_people():
    with SessionLocal() as s:
        s.add(UserRow(id=f"demo_{uuid.uuid4().hex[:6]}", role="demo", created_at=_ago(days=1)))
        s.commit()
        assert all(r["role"] != "demo" for r in owner_analytics.people(s, days=30, now=NOW))


def test_person_interests_compare_opens_with_follows():
    uid, _, _ = _seed()
    with SessionLocal() as s:
        detail = owner_analytics.person(s, uid, days=30, now=NOW)
    interests = detail["interests"]
    assert interests["sources"][0] == {"id": "ynet", "name": "ynet", "opens": 1, "followed": False}
    maccabi = next(e for e in interests["entities"] if e["id"] == "team:maccabi_tlv_bb")
    assert maccabi["followed"] is True and maccabi["opens"] == 1
    assert [f["id"] for f in interests["followed_never_opened"]] == ["team:hapoel_tlv_bb"]


def test_timeline_merges_every_source_newest_first():
    uid, a1, _ = _seed()
    with SessionLocal() as s:
        items = owner_analytics.person(s, uid, days=30, now=NOW)["timeline"]
    kinds = [i["kind"] for i in items]
    # The open is a step of its visit, not repeated from the feedback row.
    assert "article_opened" not in kinds
    for expected in ("visit", "feedback", "follows_changed", "feed_day", "login",
                     "signup", "approval", "onboarding_done"):
        assert expected in kinds, expected
    stamps = [owner_analytics._parse(i["at"]) for i in items]
    assert stamps == sorted(stamps, reverse=True)
    visit = next(i for i in items if i["kind"] == "visit")
    assert visit["impressions"] == 2 and visit["active_minutes"] == 5.0 and visit["standalone"] is True
    assert [st["kind"] for st in visit["steps"]] == ["screen", "open", "filter"]
    assert visit["steps"][1]["article"]["title"] == "מכבי ניצחה"
    assert visit["steps"][1]["decision"] == "high_feed"
    follow = next(i for i in items if i["kind"] == "follows_changed")
    assert follow["added"][0]["id"] == "team:hapoel_tlv_bb" and follow["added"][0]["name"] != "team:hapoel_tlv_bb"
    login = next(i for i in items if i["kind"] == "login")
    assert login["device"] == "iOS · Safari"
    assert next(i for i in items if i["kind"] == "feed_day")["feed_loads"] == 4


def test_window_excludes_older_activity():
    uid, _, _ = _seed()
    with SessionLocal() as s:
        detail = owner_analytics.person(s, uid, days=1, now=NOW)
    kinds = {i["kind"] for i in detail["timeline"]}
    assert "feed_day" not in kinds and "signup" not in kinds
    assert len(detail["activity_by_day"]) == 2  # yesterday and today, Israel days


def test_routes_are_admin_only(admin_client, user_client):
    assert user_client.get("/api/admin/analytics/people").status_code == 403
    assert admin_client.get("/api/admin/analytics/people?days=7").status_code == 200
    assert admin_client.get("/api/admin/analytics/people/nobody").status_code == 404
    r = admin_client.get(f"/api/admin/analytics/people/{user_client.identity_user_id}")
    assert r.status_code == 200 and set(r.json()) >= {"summary", "follows", "interests", "timeline"}
    assert admin_client.get("/api/admin/analytics/people?days=0").status_code == 422


# ── Overview (#675) ──────────────────────────────────────────────────────────

def test_overview_kpis_quality_and_live():
    uid, a1, a2 = _seed()
    with SessionLocal() as s:
        # A visit still going on right now.
        s.add(AnalyticsSessionRow(id=f"v{uuid.uuid4().hex}", user_id=uid, started_at=_ago(minutes=3),
                                  last_event_at=_ago(minutes=1), device="mobile", os="iOS", browser="Safari",
                                  events=1, active_seconds=0, max_position=0))
        s.commit()
        o = owner_analytics.overview(s, days=7, now=NOW)
    k = o["kpis"]
    assert k["active_readers"] >= 1 and k["opens"] >= 1 and k["impressions"] >= 2
    assert o["previous"]["visits"] == 0  # nothing tracked the week before
    assert len(o["daily"]) == 8
    assert o["feed"]["by_decision"]["high_feed"]["opens"] >= 1
    assert any(n["article"]["id"] == a2 for n in o["feed"]["negative"])
    assert any(row["article"]["id"] == a2 for row in o["feed"]["dead"])  # seen, never opened
    assert all(row["article"]["id"] != a1 for row in o["feed"]["dead"])
    assert any(b["visits"] for b in o["feed"]["depth"] if b["bucket"] == "11-20")
    assert any(r["user_id"] == uid for r in o["live"]["now"])
    assert len(o["heatmap"]) == 7 and all(len(row) == 24 for row in o["heatmap"])
    assert sum(map(sum, o["heatmap"])) >= 2


def test_funnel_and_retention():
    uid, _, _ = _seed()
    with SessionLocal() as s:
        stuck = f"usr_{uuid.uuid4().hex[:10]}"
        s.add(UserRow(id=stuck, email=f"{stuck}@example.com", role="user", created_at=_ago(days=2)))
        s.commit()
        o = owner_analytics.overview(s, days=30, now=NOW)
    funnel = {step["key"]: step for step in o["funnel"]}
    assert funnel["signed_up"]["count"] >= funnel["onboarded"]["count"] >= funnel["returned"]["count"]
    assert f"{uid}@example.com" in funnel["returned"]["people"]
    assert f"{stuck}@example.com" not in funnel["onboarded"]["people"]
    assert o["retention"] and all(0 <= x <= 1 for row in o["retention"] for x in row["weeks"])
    assert all(row["weeks"][0] is not None for row in o["retention"])


def test_overview_route_is_admin_only(admin_client, user_client):
    assert user_client.get("/api/admin/analytics/overview").status_code == 403
    r = admin_client.get("/api/admin/analytics/overview?days=7")
    assert r.status_code == 200
    assert set(r.json()) >= {"kpis", "previous", "daily", "funnel", "retention", "heatmap", "devices", "live", "feed"}
