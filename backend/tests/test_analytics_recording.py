"""Owner analytics recording (#673, docs/ANALYTICS.md): the reader app's
batches are validated, clamped and stored; bad events are dropped without
failing the app; device facts come from the User-Agent without storing it;
follow changes are recorded server-side; an account's measurements go with it."""

import time
import uuid

from app.db.database import SessionLocal
from app.db.orm_models import AnalyticsEventRow, AnalyticsSessionRow, UsageDayRow
from app.services import analytics

IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1")


def _sid():
    return f"s{uuid.uuid4().hex}"


def _now_ms():
    return int(time.time() * 1000)


def _post(c, sid, events, ua=IPHONE):
    return c.post("/api/me/analytics/events", json={"session_id": sid, "events": events},
                  headers={"User-Agent": ua})


def _events(sid):
    with SessionLocal() as s:
        return s.query(AnalyticsEventRow).filter(AnalyticsEventRow.session_id == sid) \
            .order_by(AnalyticsEventRow.id).all()


def _visit(sid):
    with SessionLocal() as s:
        return s.get(AnalyticsSessionRow, sid)


def test_a_batch_creates_the_visit_with_device_facts(user_client):
    sid = _sid()
    t = _now_ms()
    r = _post(user_client, sid, [
        {"type": "session_start", "t": t, "props": {"screen": "390x844", "standalone": True,
                                                     "referrer": "wa.me"}},
        {"type": "screen_view", "t": t, "path": "/?utm=x"},
        {"type": "impression", "t": t, "article_id": "a1", "props": {"pos": 3, "decision": "high_feed",
                                                                      "section": "important"}},
        {"type": "article_open", "t": t + 5000, "article_id": "a1", "props": {"pos": 3, "decision": "high_feed"}},
        {"type": "heartbeat", "t": t + 30000, "props": {"s": 30}},
    ])
    assert r.status_code == 204
    visit = _visit(sid)
    assert visit.user_id == user_client.identity_user_id
    assert (visit.device, visit.os, visit.browser) == ("mobile", "iOS", "Safari")
    assert visit.standalone == 1 and visit.screen == "390x844" and visit.referrer == "wa.me"
    assert visit.events == 5 and visit.active_seconds == 30 and visit.max_position == 3
    rows = _events(sid)
    assert [e.type for e in rows] == ["session_start", "screen_view", "impression", "article_open", "heartbeat"]
    assert rows[1].path == "/"  # no query string kept
    assert rows[3].props == {"pos": 3, "decision": "high_feed"}


def test_bad_events_are_dropped_not_failed(user_client):
    sid = _sid()
    r = _post(user_client, sid, [
        {"type": "keystrokes", "props": {"text": "secret"}},
        {"type": "impression"},  # no article
        {"type": "heartbeat", "props": {"s": 99999}},
        {"type": "article_open", "article_id": "a2", "props": {"decision": "made-up", "pos": -4}},
        "not an object",
    ])
    assert r.status_code == 204
    rows = _events(sid)
    assert [e.type for e in rows] == ["heartbeat", "article_open"]
    assert rows[0].props == {"s": analytics.MAX_HEARTBEAT_SECONDS}
    assert rows[1].props == {"pos": 0}


def test_an_impression_counts_once_per_visit(user_client):
    sid = _sid()
    _post(user_client, sid, [{"type": "impression", "article_id": "a1", "props": {"pos": 1}}])
    _post(user_client, sid, [{"type": "impression", "article_id": "a1", "props": {"pos": 1}},
                             {"type": "impression", "article_id": "a2", "props": {"pos": 2}}])
    assert [e.article_id for e in _events(sid)] == ["a1", "a2"]


def test_a_visit_belongs_to_one_reader(user_client, client):
    from tests.conftest import _identity_client

    sid = _sid()
    _post(user_client, sid, [{"type": "screen_view", "path": "/"}])
    other = _identity_client(client.app, "user")
    try:
        _post(other, sid, [{"type": "screen_view", "path": "/results"}])
    finally:
        other.close()
    assert [e.path for e in _events(sid)] == ["/"]


def test_invalid_session_id_keeps_nothing(user_client):
    assert _post(user_client, "x", [{"type": "screen_view", "path": "/"}]).status_code == 204
    with SessionLocal() as s:
        assert s.get(AnalyticsSessionRow, "x") is None


def test_signed_out_is_refused(client):
    from fastapi.testclient import TestClient

    anon = TestClient(client.app)
    assert _post(anon, _sid(), [{"type": "screen_view", "path": "/"}]).status_code in (401, 403)


def test_wild_client_clock_falls_back_to_server_time(user_client):
    sid = _sid()
    _post(user_client, sid, [{"type": "screen_view", "path": "/", "t": 1}])
    assert _events(sid)[0].created_at.startswith(time.strftime("%Y-", time.gmtime()))


def test_user_agent_families():
    p = analytics.parse_user_agent
    assert p(IPHONE)["device"] == "mobile"
    android = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"
    assert p(android) == {"device": "mobile", "os": "Android", "browser": "Chrome"}
    win = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0"
    assert p(win) == {"device": "desktop", "os": "Windows", "browser": "Edge"}
    assert p(None)["os"] == "other"


def test_interest_changes_are_recorded_as_follow_events(user_client):
    uid = user_client.identity_user_id
    doc = user_client.get("/api/me/interests").json()
    assert user_client.put("/api/me/interests", json=_interests_with_team(doc)).status_code == 200
    with SessionLocal() as s:
        rows = s.query(AnalyticsEventRow).filter(AnalyticsEventRow.user_id == uid,
                                                 AnalyticsEventRow.type == "follows_changed").all()
    assert rows, "a follow change is recorded"
    assert "team:maccabi_tlv_bb" in rows[-1].props["added"]
    assert rows[-1].props["via"] == "interests"


def _interests_with_team(doc):
    """The interests PUT body with one more team followed, in the shape the
    GET returned (docs/INTERESTS.md)."""
    body = {k: v for k, v in doc.items() if k in ("follows", "event_preferences")}
    follows = list(body.get("follows") or [])
    follows.append({"scope": "team", "target_id": "team:maccabi_tlv_bb"})
    body["follows"] = follows
    return body


def test_deleting_the_account_deletes_its_measurements():
    from app.services import auth_service
    from app.db.orm_models import UserRow
    from app.services.auth_service import _delete_cascade

    uid = f"usr_{uuid.uuid4().hex[:10]}"
    with SessionLocal() as s:
        s.add(UserRow(id=uid, email=f"{uid}@example.com", role="user",
                      created_at=auth_service.iso(auth_service.utc_now())))
        s.add(AnalyticsSessionRow(id=f"s{uid}", user_id=uid, started_at="x", last_event_at="x"))
        s.add(AnalyticsEventRow(user_id=uid, session_id=f"s{uid}", type="screen_view", created_at="x"))
        s.add(UsageDayRow(user_id=uid, day="2026-12-16", feed_views=1, first_view_at="x", last_view_at="x"))
        s.commit()
        _delete_cascade(s, uid)
    with SessionLocal() as s:
        for model in (AnalyticsEventRow, AnalyticsSessionRow, UsageDayRow):
            assert s.query(model).filter(model.user_id == uid).count() == 0
