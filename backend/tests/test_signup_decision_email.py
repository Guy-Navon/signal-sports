"""#667: the user hears about the owner's decision on their signup by email.

The decision is the product; the email is a courtesy. Mail never blocks or
undoes a decision, and only a change of state sends anything.
"""

import uuid

import pytest

from app.db.database import SessionLocal
from app.db.orm_models import UserRow
from app.services import auth_service, mailer, signup_decision_email
from tests.conftest import signup_and_verify

PASSWORD = "a long enough passphrase"


@pytest.fixture(autouse=True)
def _approval_on(monkeypatch):
    monkeypatch.setenv("ALLOW_INSECURE_AUTH_BYPASS", "false")
    monkeypatch.setenv("AUTH_SIGNUP_ENABLED", "true")
    monkeypatch.setenv("AUTH_SIGNUP_ALLOWED_EMAILS", "")
    monkeypatch.setenv("AUTH_SIGNUP_APPROVAL_REQUIRED", "true")
    monkeypatch.setenv("APP_PUBLIC_URL", "https://signal.example.test")
    auth_service.reset_rate_limiters()


def _queued(client):
    from fastapi.testclient import TestClient

    email = f"reader-{uuid.uuid4().hex[:8]}@example.com"
    assert signup_and_verify(TestClient(client.app), email, PASSWORD).status_code == 200
    with SessionLocal() as session:
        user_id = session.query(UserRow).filter(UserRow.email == email).one().id
    mailer.MEMORY_OUTBOX.clear()  # drop the verification email
    return email, user_id


def _sent_to(email):
    return [m for m in mailer.MEMORY_OUTBOX if m.to == email]


def test_approving_sends_one_welcome_email(client, admin_client):
    email, user_id = _queued(client)

    response = admin_client.post(f"/api/admin/signups/{user_id}/approve")

    assert response.status_code == 200
    assert response.json()["notification"] == "sent"
    [message] = _sent_to(email)
    assert "אושר" in message.subject
    assert "https://signal.example.test" in message.text
    assert "https://signal.example.test" in message.html
    assert 'dir="rtl"' in message.html


def test_rejecting_sends_one_polite_email_without_a_link_into_the_app(client, admin_client):
    email, user_id = _queued(client)

    response = admin_client.post(f"/api/admin/signups/{user_id}/reject")

    assert response.json()["notification"] == "sent"
    [message] = _sent_to(email)
    assert "אין לנו מקום" in message.text
    assert "https://signal.example.test" not in message.text


def test_the_emails_are_system_messages_not_signed_by_a_person(client, admin_client):
    email, user_id = _queued(client)
    admin_client.post(f"/api/admin/signups/{user_id}/approve")
    admin_client.post(f"/api/admin/signups/{user_id}/reject")

    for message in _sent_to(email):
        for body in (message.text, message.html):
            assert "גיא" not in body
            assert "Guy" not in body
            assert "Signal Sports" in body


def test_a_repeated_decision_sends_nothing_and_a_reversal_sends_the_new_state(client, admin_client):
    email, user_id = _queued(client)
    admin_client.post(f"/api/admin/signups/{user_id}/approve")

    again = admin_client.post(f"/api/admin/signups/{user_id}/approve")
    assert again.json()["notification"] == "unchanged"
    assert len(_sent_to(email)) == 1

    reversed_ = admin_client.post(f"/api/admin/signups/{user_id}/reject")
    assert reversed_.json()["notification"] == "sent"
    assert "אין לנו מקום" in _sent_to(email)[-1].text


def test_no_mailer_leaves_the_decision_standing(client, admin_client, monkeypatch):
    email, user_id = _queued(client)
    monkeypatch.setenv("MAIL_BACKEND", "")

    response = admin_client.post(f"/api/admin/signups/{user_id}/approve")

    assert response.status_code == 200
    assert response.json()["approval_status"] == "approved"
    assert response.json()["notification"] == "no_mailer"
    assert _sent_to(email) == []


def test_a_delivery_failure_leaves_the_decision_standing(client, admin_client, monkeypatch):
    email, user_id = _queued(client)

    def boom(self, message):
        raise mailer.MailDeliveryError("SMTPServerDisconnected")

    monkeypatch.setattr(mailer.MemoryMailer, "send", boom)
    response = admin_client.post(f"/api/admin/signups/{user_id}/reject")

    assert response.status_code == 200
    assert response.json()["approval_status"] == "rejected"
    assert response.json()["notification"] == "not_sent"


def test_the_shell_fallback_also_notifies_on_apply_only(client):
    from scripts import approve_user

    email, _user_id = _queued(client)
    lines = []
    with SessionLocal() as session:
        approve_user.run(session, email=email, out=lines.append)
    assert _sent_to(email) == []
    with SessionLocal() as session:
        approve_user.run(session, email=email, apply=True, out=lines.append)
    assert len(_sent_to(email)) == 1
    assert "email: sent" in lines[-1]


def test_html_escapes_the_link():
    message = signup_decision_email.approval_email("a@example.com", 'https://x.test/"><b>')
    assert '"><b>' not in message.html
