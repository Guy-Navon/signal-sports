"""Owner approval of self-service signups (#653).

Open signup admits anyone, but with AUTH_SIGNUP_APPROVAL_REQUIRED (default on)
the new account starts *pending*: it can sign in and see that it waits, and
nothing else, until an admin approves it. The allowlist stays the owner's
approval given in advance. Route-level denial for every gated route is proven
in test_authz_inventory; this file covers the journeys.
"""

import uuid

import pytest

from app.db.database import SessionLocal
from app.db.orm_models import AuthSessionRow, UserRow
from app.services import auth_service, google_oauth
from tests.conftest import signup_and_verify

PASSWORD = "a long enough passphrase"


@pytest.fixture(autouse=True)
def _approval_on(monkeypatch):
    monkeypatch.setenv("ALLOW_INSECURE_AUTH_BYPASS", "false")
    monkeypatch.setenv("AUTH_SIGNUP_ENABLED", "true")
    monkeypatch.setenv("AUTH_SIGNUP_ALLOWED_EMAILS", "")
    monkeypatch.setenv("AUTH_SIGNUP_APPROVAL_REQUIRED", "true")
    auth_service.reset_rate_limiters()


def _email(prefix="reader"):
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def _user(email):
    with SessionLocal() as session:
        return session.query(UserRow).filter(UserRow.email == email).one()


def _fresh(client):
    from fastapi.testclient import TestClient

    return TestClient(client.app)


def _password_signup(client, email):
    c = _fresh(client)
    response = signup_and_verify(c, email, PASSWORD)
    assert response.status_code == 200, response.text
    return c


def test_open_signup_creates_a_pending_account_that_can_use_nothing(client):
    email = _email()
    c = _password_signup(client, email)

    assert _user(email).approval_status == "pending"
    session = c.get("/api/auth/session").json()
    assert session["user"]["approval_status"] == "pending"
    feed = c.get("/api/me/feed")
    assert feed.status_code == 403
    assert feed.json()["detail"] == "approval_pending"
    assert c.get("/api/articles").status_code == 403
    assert c.post("/api/auth/logout").status_code == 200


@pytest.mark.parametrize("env", [
    {"AUTH_SIGNUP_APPROVAL_REQUIRED": "false"},
    {"AUTH_SIGNUP_ALLOWED_EMAILS": "__EMAIL__"},
    {"AUTH_SIGNUP_ENABLED": "false", "AUTH_SIGNUP_ALLOWED_EMAILS": "__EMAIL__"},
])
def test_no_queue_when_approval_is_off_or_the_address_is_allowlisted(client, monkeypatch, env):
    email = _email("invited")
    for key, value in env.items():
        monkeypatch.setenv(key, value.replace("__EMAIL__", email))
    c = _password_signup(client, email)

    assert _user(email).approval_status is None
    assert c.get("/api/me/feed").status_code == 200


def test_a_new_google_account_is_pending_and_an_existing_one_is_not(client):
    email = f"g-{uuid.uuid4().hex[:8]}@gmail.com"
    claims = {"sub": f"sub-{uuid.uuid4().hex}", "email": email, "email_verified": True}
    with SessionLocal() as session:
        user, _token = google_oauth.sign_in(session, dict(claims), user_agent=None)
        assert user.approval_status == "pending"

    existing = f"old-{uuid.uuid4().hex[:8]}@gmail.com"
    with SessionLocal() as session:
        auth_service.create_user_with_profile(session, email=existing, password=PASSWORD)
    with SessionLocal() as session:
        linked, _token = google_oauth.sign_in(session, {
            "sub": f"sub-{uuid.uuid4().hex}", "email": existing, "email_verified": True,
        }, user_agent=None)
        assert linked.approval_status is None


def test_admin_lists_and_approves_and_the_account_starts_working(client, admin_client):
    email = _email()
    c = _password_signup(client, email)
    user_id = _user(email).id

    listing = admin_client.get("/api/admin/signups").json()
    assert listing["pending"] >= 1
    assert user_id in [item["id"] for item in listing["items"]]

    approved = admin_client.post(f"/api/admin/signups/{user_id}/approve")
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"
    row = _user(email)
    assert row.approval_decided_by == admin_client.identity_user_id
    assert c.get("/api/me/feed").status_code == 200
    assert user_id not in [i["id"] for i in admin_client.get("/api/admin/signups").json()["items"]]


def test_rejecting_ends_the_sessions_and_blocks_sign_in_use(client, admin_client):
    email = _email()
    c = _password_signup(client, email)
    user_id = _user(email).id

    rejected = admin_client.post(f"/api/admin/signups/{user_id}/reject")
    assert rejected.status_code == 200
    with SessionLocal() as session:
        assert session.query(AuthSessionRow).filter(AuthSessionRow.user_id == user_id).count() == 0
    assert c.get("/api/me/feed").status_code == 401

    again = _fresh(client)
    assert again.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    denied = again.get("/api/me/feed")
    assert denied.status_code == 403
    assert denied.json()["detail"] == "approval_rejected"
    listing = admin_client.get("/api/admin/signups?status=rejected").json()
    assert user_id in [i["id"] for i in listing["items"]]


def test_a_pending_account_can_delete_itself(client):
    email = _email()
    c = _password_signup(client, email)
    response = c.request("DELETE", "/api/me/account", json={"current_password": PASSWORD})
    assert response.status_code == 200, response.text
    with SessionLocal() as session:
        assert session.query(UserRow).filter(UserRow.email == email).count() == 0


def test_only_queued_user_accounts_can_be_decided(client, admin_client, user_client):
    # A pre-gate account (approval_status NULL), an admin and a demo fixture
    # are never in the queue: the owner cannot lock them out from here.
    for target in (user_client.identity_user_id, admin_client.identity_user_id, "guy"):
        response = admin_client.post(f"/api/admin/signups/{target}/reject")
        assert response.status_code == 409, target
    assert admin_client.post("/api/admin/signups/nobody/approve").status_code == 404
    assert user_client.get("/api/me/feed").status_code == 200


def test_role_user_cannot_see_or_decide_the_queue(user_client):
    assert user_client.get("/api/admin/signups").status_code == 403
    assert user_client.post("/api/admin/signups/x/approve").status_code == 403


def test_the_shell_fallback_lists_dry_runs_and_applies(client):
    from scripts import approve_user

    email = _email()
    _password_signup(client, email)
    lines = []
    with SessionLocal() as session:
        assert approve_user.run(session, out=lines.append) == 0
        assert any(email in line and "pending" in line for line in lines)
        assert approve_user.run(session, email=email, out=lines.append) == 0
    assert _user(email).approval_status == "pending"
    with SessionLocal() as session:
        assert approve_user.run(session, email=email, apply=True, out=lines.append) == 0
    assert _user(email).approval_status == "approved"
    with SessionLocal() as session:
        assert approve_user.run(session, email="nobody@example.com", apply=True, out=lines.append) == 1
