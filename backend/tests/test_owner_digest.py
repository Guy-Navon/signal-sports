"""Owner daily summary email (#676, docs/ANALYTICS.md): off unless a
recipient is set; once per Israel day after the send hour; retried a few
times on failure; never raises; the text names each active reader."""

from datetime import datetime, timedelta, timezone

import pytest

from app.db.database import SessionLocal
from app.db.orm_models import OwnerDigestRow
from app.services import mailer, owner_digest
from tests.test_owner_analytics import NOW, _seed

# 2026-12-20 12:00 UTC = 14:00 Israel; the summary covers 2026-12-19.
DAY = "2026-12-19"


@pytest.fixture(autouse=True)
def _mail(monkeypatch, client):
    monkeypatch.setenv("OWNER_DIGEST_TO", "owner@example.com")
    monkeypatch.setenv("OWNER_DIGEST_HOUR", "8")
    monkeypatch.setenv("MAIL_BACKEND", "memory")
    mailer.MEMORY_OUTBOX.clear()
    with SessionLocal() as s:
        s.query(OwnerDigestRow).delete()
        s.commit()


def _run(now=NOW):
    with SessionLocal() as s:
        return owner_digest.maybe_send_daily(s, now=now)


def test_off_without_a_recipient(monkeypatch):
    monkeypatch.setenv("OWNER_DIGEST_TO", "")
    assert _run() is None
    assert mailer.MEMORY_OUTBOX == []


def test_not_before_the_send_hour():
    early = datetime(2026, 12, 20, 4, 0, tzinfo=timezone.utc)  # 06:00 Israel
    assert _run(early) is None
    assert mailer.MEMORY_OUTBOX == []


def test_sends_once_per_day():
    _seed()
    assert _run() == "sent"
    assert _run(NOW + timedelta(minutes=5)) is None
    assert len(mailer.MEMORY_OUTBOX) == 1
    with SessionLocal() as s:
        row = s.get(OwnerDigestRow, DAY)
    assert row.status == "sent" and row.attempts == 1


def test_summary_names_readers_and_negative_feedback():
    _seed()
    # The seeded visit is 2 hours before NOW (the 20th): summarize the 20th.
    _run(NOW + timedelta(days=1))
    msg = mailer.MEMORY_OUTBOX[-1]
    assert msg.to == "owner@example.com"
    assert msg.subject.startswith("סיגנל · סיכום יום")
    assert "אבא" in msg.text
    assert "כתבות נפתחו" in msg.text
    assert '"לא מעניין"' in msg.text
    assert "/analytics" in msg.text
    assert 'dir="rtl"' in msg.html


def test_failed_delivery_is_retried_then_given_up(monkeypatch):
    class Broken:
        def send(self, message):
            raise mailer.MailDeliveryError("down")

    monkeypatch.setattr(mailer, "get_mailer", lambda: Broken())
    for _ in range(owner_digest.MAX_ATTEMPTS):
        assert _run() == "failed"
    assert _run() is None
    with SessionLocal() as s:
        assert s.get(OwnerDigestRow, DAY).attempts == owner_digest.MAX_ATTEMPTS


def test_no_mailer_is_recorded_not_retried(monkeypatch):
    monkeypatch.setattr(mailer, "get_mailer", lambda: None)
    assert _run() == "no_mailer"
    assert _run() is None


def test_never_raises(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bug")

    monkeypatch.setattr(owner_digest, "build", boom)
    assert _run() is None
