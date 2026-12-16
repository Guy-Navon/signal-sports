"""Approve or reject a pending signup from the host's shell (#653).

The owner normally decides on the console's "בקשות הצטרפות" screen. This is
the fallback when the UI is not at hand.

GUARDED, in the repository's convention:
  * with no address it LISTS the queue (pending, then rejected) and changes nothing;
  * with --email it is a dry run by default; ``--apply`` is required to write;
  * only an account that entered the queue (a self-service signup) and holds
    role=user can be decided: admins, demo fixtures and accounts created before
    the gate are refused and left unchanged;
  * rejecting ends the account's sessions; an approval can be reversed;
  * an applied change emails the user the decision (#667), like the console.

It acts on the database DATABASE_URL points at (backend/.env is loaded the same
way the API loads it). Never run it against a database you did not mean.

Usage (from backend/):
    .venv\Scripts\python.exe scripts/approve_user.py                              # list the queue
    .venv\Scripts\python.exe scripts/approve_user.py --email friend@gmail.com     # dry run
    .venv\Scripts\python.exe scripts/approve_user.py --email friend@gmail.com --apply
    .venv\Scripts\python.exe scripts/approve_user.py --email friend@gmail.com --reject --apply
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Callable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="List, approve or reject pending signups (dry run by default).")
    parser.add_argument("--email", help="the account to decide; omit to list the queue")
    parser.add_argument("--reject", action="store_true", help="reject instead of approve")
    parser.add_argument("--apply", action="store_true", help="write the decision (default: dry run)")
    return parser


def run(
    session,
    *,
    email: str | None = None,
    reject: bool = False,
    apply: bool = False,
    out: Callable[[str], None] = print,
) -> int:
    from app.services import auth_service

    if not email:
        rows = auth_service.list_signups(
            session, (auth_service.APPROVAL_PENDING, auth_service.APPROVAL_REJECTED))
        if not rows:
            out("The queue is empty.")
        for row in rows:
            out(f"{row.approval_status:9} {row.created_at}  {row.email}  ({row.id})")
        return 0

    user = auth_service.get_user_by_email(session, email)
    if user is None:
        out(f"No account for {email!r}. Nothing changed.")
        return 1
    if user.role != "user" or user.approval_status is None:
        out(f"{user.email} is not in the approval queue (role={user.role}, "
            f"approval_status={user.approval_status}). Nothing changed.")
        return 1
    verb = "reject" if reject else "approve"
    if not apply:
        out(f"DRY RUN: would {verb} {user.email} ({user.id}), now {user.approval_status}. "
            "Re-run with --apply to write.")
        return 0
    from app.services import signup_decision_email

    decided, notification = signup_decision_email.decide_and_notify(
        session, user_id=user.id, approve=not reject, admin=None)
    out(f"APPLIED: {decided.email} ({decided.id}) is now {decided.approval_status}; "
        f"email: {notification}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    env_file = pathlib.Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        try:
            from dotenv import load_dotenv
            load_dotenv(env_file, override=False)
        except ImportError:
            pass

    from app.db.database import SessionLocal, init_db

    init_db()
    with SessionLocal() as session:
        return run(session, email=args.email, reject=args.reject, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
