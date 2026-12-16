"""Tell a queued signup about the owner's decision by email (#667).

The decision (auth_service.decide_signup) is the product; this email is a
courtesy on top of it. It is sent only after the decision commits and only when
the state actually changed, and a missing mailer or a failed delivery never
blocks or undoes the decision: the caller reports the outcome to the admin.

The copy is a system message from Signal Sports, never signed by a person
(owner, 2026-12-16).
"""

from __future__ import annotations

import logging
from html import escape
from typing import Literal, Optional

from sqlalchemy.orm import Session

from app.db.orm_models import UserRow
from app.services import auth_service, mailer

logger = logging.getLogger(__name__)

Notification = Literal["sent", "not_sent", "no_mailer", "unchanged"]

_HTML_OPEN = (
    '<!doctype html><html lang="he" dir="rtl"><body dir="rtl" '
    'style="font-family:Arial,sans-serif;line-height:1.6;color:#111;">'
)
_HTML_CLOSE = "<p>— Signal Sports</p></body></html>"


def approval_email(to: str, app_url: Optional[str] = None) -> mailer.OutgoingEmail:
    link = app_url or mailer.app_public_url()
    subject = "החשבון שלך ב-Signal Sports אושר"
    text = (
        "שלום,\n\n"
        "שמחים שהצטרפת: החשבון שלך ב-Signal Sports אושר.\n"
        "מעכשיו הפיד מסונן לפי מה שבאמת מעניין אותך: הקבוצות, השחקנים והליגות שבחרת, "
        "בלי כל השאר.\n\n"
        f"כניסה ל-Signal Sports:\n{link}\n\n"
        "אפשר לעדכן תחומי עניין בכל רגע ממסך ההעדפות.\n\n"
        "— Signal Sports\n"
    )
    safe_link = escape(link, quote=True)
    html = (
        _HTML_OPEN
        + "<p>שלום,</p>"
        "<p>שמחים שהצטרפת: החשבון שלך ב-Signal Sports אושר.</p>"
        "<p>מעכשיו הפיד מסונן לפי מה שבאמת מעניין אותך: הקבוצות, השחקנים והליגות שבחרת, "
        "בלי כל השאר.</p>"
        f'<p><a href="{safe_link}" style="display:inline-block;padding:10px 18px;'
        'background:#111;color:#fff;text-decoration:none;border-radius:6px;">'
        "כניסה ל-Signal Sports</a></p>"
        "<p>אפשר לעדכן תחומי עניין בכל רגע ממסך ההעדפות.</p>"
        + _HTML_CLOSE
    )
    return mailer.OutgoingEmail(to=to, subject=subject, text=text, html=html)


def rejection_email(to: str) -> mailer.OutgoingEmail:
    subject = "עדכון לגבי ההרשמה ל-Signal Sports"
    text = (
        "שלום,\n\n"
        "תודה על ההתעניינות ב-Signal Sports.\n"
        "כרגע אין לנו מקום לחשבונות חדשים, ולכן לא יכולנו לאשר את ההרשמה.\n"
        "אנחנו מקווים לפתוח את השירות לעוד אנשים בהמשך.\n\n"
        "— Signal Sports\n"
    )
    html = (
        _HTML_OPEN
        + "<p>שלום,</p>"
        "<p>תודה על ההתעניינות ב-Signal Sports.</p>"
        "<p>כרגע אין לנו מקום לחשבונות חדשים, ולכן לא יכולנו לאשר את ההרשמה.</p>"
        "<p>אנחנו מקווים לפתוח את השירות לעוד אנשים בהמשך.</p>"
        + _HTML_CLOSE
    )
    return mailer.OutgoingEmail(to=to, subject=subject, text=text, html=html)


def notify(user: UserRow) -> Notification:
    """Send the email matching the user's (already committed) decision."""
    if not user.email:
        return "not_sent"
    configured = mailer.get_mailer()
    if configured is None:
        logger.warning("Signup decision email not sent: no mailer is configured")
        return "no_mailer"
    approved = user.approval_status == auth_service.APPROVAL_APPROVED
    message = approval_email(user.email) if approved else rejection_email(user.email)
    try:
        configured.send(message)
    except mailer.MailDeliveryError as exc:
        # Domain only, never the full address.
        logger.warning(
            "Signup decision email delivery failed (domain %s): %s",
            user.email.partition("@")[2], exc,
        )
        return "not_sent"
    return "sent"


def decide_and_notify(
    session: Session, *, user_id: str, approve: bool, admin: Optional[UserRow],
) -> tuple[UserRow, Notification]:
    """decide_signup, then the email when the state changed. Raises what
    decide_signup raises; nothing is sent for a refused decision."""
    existing = session.get(UserRow, user_id)
    before = existing.approval_status if existing is not None else None
    user = auth_service.decide_signup(session, user_id=user_id, approve=approve, admin=admin)
    if user.approval_status == before:
        return user, "unchanged"
    return user, notify(user)
