import hashlib
import hmac
import logging
import os
import threading
from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_session
from app.db.orm_models import UserRow
from app.services.auth_service import FixedWindowLimiter, get_session_user

logger = logging.getLogger(__name__)


def allow_insecure_auth_bypass() -> bool:
    return os.environ.get("ALLOW_INSECURE_AUTH_BYPASS", "false").strip().lower() in {
        "1", "true", "yes", "on",
    }


def signup_enabled() -> bool:
    """Whether POST /api/auth/signup may create accounts (#265).

    Default true, so local development and the test suite behave as before; a
    hosted deployment sets AUTH_SIGNUP_ENABLED=false (deploy/signal.env.example).
    """
    return os.environ.get("AUTH_SIGNUP_ENABLED", "true").strip().lower() not in {
        "0", "false", "no", "off",
    }


def signup_allowed_for(email: str) -> bool:
    """Whether a registration for ``email`` may start.

    Open signup admits anyone. Closed signup admits only the normalized
    addresses in AUTH_SIGNUP_ALLOWED_EMAILS, and only ever as a *pending*
    registration: the list never activates an address whose ownership has not
    been proven (by the emailed link for password signups).
    """
    if signup_enabled():
        return True
    from app.services.email_verification import allowed_signup_emails

    return email.strip().lower() in allowed_signup_emails()


def signup_approval_required() -> bool:
    """AUTH_SIGNUP_APPROVAL_REQUIRED (#653): a self-service signup that open
    signup admitted starts *pending* and can use nothing until an admin
    approves it. Default true (safe). Closed signup never creates a pending
    account: the allowlist is the owner's approval given in advance."""
    return os.environ.get("AUTH_SIGNUP_APPROVAL_REQUIRED", "true").strip().lower() not in {
        "0", "false", "no", "off",
    }


def initial_approval_status(email: str) -> str | None:
    """approval_status for a NEW self-service account: "pending" when it was
    admitted only because signup is open and approval is required; None
    (approved) for allowlisted addresses or when approval is off."""
    from app.services import auth_service
    from app.services.email_verification import allowed_signup_emails

    if not signup_approval_required():
        return None
    if email.strip().lower() in allowed_signup_emails():
        return None
    return auth_service.APPROVAL_PENDING if signup_enabled() else None


def validate_auth_startup_config() -> None:
    if allow_insecure_auth_bypass() and settings.auth_cookie_secure:
        raise RuntimeError(
            "Refusing to start with ALLOW_INSECURE_AUTH_BYPASS=true and "
            "AUTH_COOKIE_SECURE=true. The bypass is local/plain-HTTP only."
        )
    if allow_insecure_auth_bypass():
        logger.warning("")
        logger.warning("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        logger.warning("!! ALLOW_INSECURE_AUTH_BYPASS=true is active.")
        logger.warning("!! Legacy/ops authorization dependencies will be bypassed.")
        logger.warning("!! /api/auth/* still requires real auth behavior.")
        logger.warning("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        logger.warning("")


def auth_enforced_for_legacy_surface() -> bool:
    return not allow_insecure_auth_bypass()


def _cookie_token(request: Request) -> str | None:
    return request.cookies.get(settings.auth_cookie_name)


def get_current_user(
    request: Request,
    session: Session = Depends(get_session),
) -> UserRow | None:
    return get_session_user(session, _cookie_token(request))


def _deny_unapproved(user: UserRow | None) -> None:
    """#653: a pending or rejected account is signed in but may use nothing
    beyond the auth surface and its own account deletion (require_account)."""
    from app.services import auth_service

    if user is not None and not auth_service.is_approved(user):
        detail = (
            "approval_rejected"
            if user.approval_status == auth_service.APPROVAL_REJECTED
            else "approval_pending"
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def require_account(current_user: UserRow | None = Depends(get_current_user)) -> UserRow:
    """Signed in, approved or not (#653). Only for what a pending account must
    still be able to do: delete itself."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return current_user


def require_user(current_user: UserRow | None = Depends(get_current_user)) -> UserRow:
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    _deny_unapproved(current_user)
    return current_user


def require_admin(
    request: Request,
    current_user: UserRow | None = Depends(get_current_user),
) -> UserRow | None:
    if allow_insecure_auth_bypass():
        if request.url.path.startswith("/api/auth/"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Auth routes cannot use insecure bypass",
            )
        return current_user
    if current_user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required")
    return current_user


def require_session(
    current_user: UserRow | None = Depends(get_current_user),
) -> UserRow | None:
    """Session-gated product surface, any role (User Platform PR 5, #53).

    Applies to product data that is not user-scoped (calibration items/preview,
    articles, feed-engine). Unlike require_user (the /me surface), this gate
    honors ALLOW_INSECURE_AUTH_BYPASS - the bypass restores the pre-auth open
    behavior on this surface only.
    """
    _deny_unapproved(current_user)
    if allow_insecure_auth_bypass():
        return current_user
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return current_user


READER_RATE_LIMIT_PER_MINUTE = 60
_reader_limiter = FixedWindowLimiter(READER_RATE_LIMIT_PER_MINUTE, 60)
_reader_slot = threading.Lock()


def require_reader(request: Request) -> Iterator[None]:
    """The one external read-only client (#695, docs/READER_API.md).

    Its credential is a bearer token of its own, stored here only as a SHA-256
    in READER_TOKEN_SHA256. Unset means the routes do not exist (404). A user
    session, the admin included, does not open them, the token opens nothing
    else, and ALLOW_INSECURE_AUTH_BYPASS does not apply.

    One request at a time: each may read a whole window of articles, and many
    together would hold up the single worker for the app's own users.
    """
    expected = os.environ.get("READER_TOKEN_SHA256", "").strip().lower()
    if len(expected) != 64:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    given = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    if scheme.lower() != "bearer" or not hmac.compare_digest(given, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Counted after the check, so wrong tokens cannot use up the client's share.
    if not _reader_limiter.check("reader"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests",
            headers={"Retry-After": "60"},
        )
    # Refused and not queued: a waiting request would hold a thread that users need.
    if not _reader_slot.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Another request is still running",
            headers={"Retry-After": "2"},
        )
    try:
        yield
    finally:
        _reader_slot.release()
