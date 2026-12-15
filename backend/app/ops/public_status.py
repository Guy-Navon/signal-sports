"""Public, read-only production status snapshot (iPhone widget, status page).

One builder, two ways out:
  - ``GET /api/status`` (app/api/routes_status.py): no auth, rate limited,
    served from a ~60 s in-process cache. Reachable only where the API is
    (the tailnet; the host has no public ingress by design).
  - ``scripts/export_status.py`` writes the same JSON to a file, which
    ``deploy/status-publish.sh`` uploads to a static Firebase Hosting site
    every few minutes: public HTTPS with nothing inbound on the host.

Contract (README "Public status"): field names are stable within
``schemaVersion``. The snapshot carries ONLY aggregate counts, enum values,
dates and timestamps: never error text, hostnames, process identities,
source ids, paths, settings or user data. ``test_public_status.py`` pins the
key set so an addition is a deliberate, reviewed change.

Every section is computed independently: a section that fails becomes
``null`` and adds ``partial_data`` to ``statusReasons`` (status at least
``degraded``), so the snapshot is always valid JSON.

A dead host cannot report itself ``down``: readers must treat a
``generatedAt`` older than ~20 minutes (published file) as down.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from sqlalchemy import text

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
HISTORY_DAYS = 7

try:  # Israel calendar day, like usage_days.
    from zoneinfo import ZoneInfo

    _ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
except Exception:  # pragma: no cover - tzdata missing
    _ISRAEL_TZ = timezone(timedelta(hours=2))

_QUALITY_FILE = Path(__file__).with_name("quality_snapshot.json")
_QUALITY_KEYS = ("shownPrecision", "feedRecall", "sampleSize", "measuredAt", "basis")

# scheduler_cycles.status -> lastSyncResult
_SYNC_RESULT = {
    "succeeded": "ok",
    "succeeded_with_warnings": "partial",
    "failed": "failed",
    "abandoned": "failed",
}
_OK_CYCLE = ("succeeded", "succeeded_with_warnings")
_FAILED_CYCLE = ("failed", "abandoned")

# The only values statusReasons may carry.
REASONS = (
    "worker_stopped",      # the worker exited cleanly (state=stopped)
    "worker_stale",        # the worker claims a loop but its heartbeat is old
    "worker_unknown",      # no worker heartbeat row at all
    "last_sync_failed",    # the newest finished cycle failed or was abandoned
    "sync_stale",          # no successful cycle within 3x the expected cadence
    "sources_failing",     # more than one source reported errors last cycle
    "partial_data",        # a snapshot section could not be computed
    "api_unreachable",     # set only by the host publisher (deploy/status_snapshot.py)
)

# The full top-level key set, in order. deploy/status_snapshot.py (stdlib only,
# runs on the host) builds its "down" document with exactly these keys; a test
# keeps the two in step.
TOP_LEVEL_KEYS = (
    "schemaVersion", "generatedAt", "status", "statusReasons", "version",
    "worker", "workerLastSeen", "api", "lastSync", "lastSyncResult",
    "lastSuccessfulSync", "nextSyncExpected", "articlesToday", "errorsToday",
    "sourcesOk", "sourcesTotal", "quality", "history", "corpus",
)


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc(iso: Optional[str]) -> Optional[datetime]:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _z(dt: Optional[datetime]) -> Optional[str]:
    """ISO-8601 UTC with a Z suffix, whole seconds."""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _israel_day(dt: datetime) -> date:
    return dt.astimezone(_ISRAEL_TZ).date()


def _version() -> Optional[str]:
    sha = os.environ.get("SIGNAL_GIT_SHA", "").strip().lower()
    if not sha or sha == "unknown" or not all(c in "0123456789abcdef" for c in sha):
        return None
    return sha[:12]


def _load_quality() -> dict:
    data = json.loads(_QUALITY_FILE.read_text(encoding="utf-8"))
    return {k: data[k] for k in _QUALITY_KEYS}


# ── Sections ─────────────────────────────────────────────────────────────────

def _worker_section(session, now: datetime) -> dict:
    from app.ingestion.orchestration import worker_liveness

    live = worker_liveness(session)
    # Same rule as worker_liveness ("running" = an active loop state and a
    # heartbeat within interval + max run), measured against the snapshot's
    # own clock so the snapshot is internally consistent.
    seen = _utc(live["last_seen_at"])
    running = (live["state"] in ("starting", "idle") and seen is not None
               and (now - seen).total_seconds() <= (live["allowance_seconds"] or 0))
    if not live["present"]:
        worker = None
    elif running:
        worker = "running"
    elif live["state"] == "stopped":
        worker = "stopped"
    else:  # claims a loop, heartbeat gone cold: crashed or wedged
        worker = "error"
    return {
        "worker": worker,
        "workerLastSeen": _z(_utc(live["last_seen_at"])),
        "interval": live["interval_seconds"] or 300,
        "allowance": live["allowance_seconds"],
    }


def _sync_section(session, now: datetime, interval: int, allowance: Optional[int]) -> dict:
    last = session.execute(text(
        "SELECT status, finished_at, source_results FROM scheduler_cycles "
        "WHERE status NOT IN ('skipped_active_run','running') AND finished_at IS NOT NULL "
        "ORDER BY finished_at DESC LIMIT 1"
    )).fetchone()
    success = session.execute(text(
        "SELECT finished_at FROM scheduler_cycles "
        "WHERE status IN ('succeeded','succeeded_with_warnings') "
        "ORDER BY finished_at DESC LIMIT 1"
    )).fetchone()

    sources_ok = sources_total = None
    last_sync = last_result = None
    if last:
        last_sync = _utc(last[1])
        last_result = _SYNC_RESULT.get(last[0])
        raw = last[2]
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(parsed, list):
            sources_total = len(parsed)
            sources_ok = sum(1 for s in parsed if isinstance(s, dict) and not s.get("errors"))

    last_success = _utc(success[0]) if success else None
    allowance = allowance or interval + 900
    success_age = (now - last_success).total_seconds() if last_success else None
    return {
        "lastSync": last_sync,
        "lastSyncResult": last_result,
        "lastSuccess": last_success,
        "syncStale": success_age is None or success_age > 3 * allowance,
        "sourcesOk": sources_ok,
        "sourcesTotal": sources_total,
    }


def _history_section(session, now: datetime) -> list[dict]:
    """Per Israel day, oldest first, today (partial) last."""
    today = _israel_day(now)
    days = [today - timedelta(days=i) for i in range(HISTORY_DAYS - 1, -1, -1)]
    buckets = {d: {"articles": 0, "errors": 0, "ok": 0, "finished": 0} for d in days}
    # A generous UTC lower bound; exact bucketing happens in Python.
    lo = (now - timedelta(days=HISTORY_DAYS + 1)).isoformat()

    for started_at, status, inserted in session.execute(text(
        "SELECT started_at, status, inserted_count FROM ingestion_runs WHERE started_at >= :lo"
    ), {"lo": lo}):
        dt = _utc(started_at)
        b = buckets.get(_israel_day(dt)) if dt else None
        if b is None:
            continue
        b["articles"] += int(inserted or 0)
        if status == "error":
            b["errors"] += 1

    for requested_at, status in session.execute(text(
        "SELECT requested_at, status FROM scheduler_cycles WHERE requested_at >= :lo"
    ), {"lo": lo}):
        dt = _utc(requested_at)
        b = buckets.get(_israel_day(dt)) if dt else None
        if b is None or status in ("skipped_active_run", "running"):
            continue
        b["finished"] += 1
        if status in _OK_CYCLE:
            b["ok"] += 1
        elif status in _FAILED_CYCLE:
            b["errors"] += 1

    return [
        {
            "date": d.isoformat(),
            "articles": buckets[d]["articles"],
            "errors": buckets[d]["errors"],
            "cycleSuccessRate": (round(buckets[d]["ok"] / buckets[d]["finished"], 3)
                                 if buckets[d]["finished"] else None),
        }
        for d in days
    ]


def _corpus_section(session) -> dict:
    total, llm = session.execute(text(
        "SELECT COUNT(*), SUM(CASE WHEN classified_by LIKE 'llm%' THEN 1 ELSE 0 END) "
        "FROM articles"
    )).fetchone()
    clusters = session.execute(text("SELECT COUNT(*) FROM story_clusters")).scalar()
    return {
        "articlesTotal": int(total or 0),
        "llmClassifiedShare": round((llm or 0) / total, 3) if total else None,
        "storyClusters": int(clusters or 0),
    }


def _section(name: str, fn: Callable[[], Any], failed: list[str]) -> Any:
    try:
        return fn()
    except Exception:  # noqa: BLE001 - a broken section must never break the snapshot
        # Name only: exception text may carry SQL, paths or values.
        logger.warning("public status: section %s unavailable", name)
        failed.append(name)
        return None


# ── Status derivation ───────────────────────────────────────────────────────

def derive_status(worker: Optional[str], sync: Optional[dict], failed_sections: list[str]
                  ) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if worker == "stopped":
        reasons.append("worker_stopped")
    elif worker == "error":
        reasons.append("worker_stale")
    elif worker is None:
        reasons.append("worker_unknown")
    if sync:
        if sync["lastSyncResult"] == "failed":
            reasons.append("last_sync_failed")
        if sync["syncStale"]:
            reasons.append("sync_stale")
        if (sync["sourcesTotal"] is not None
                and sync["sourcesTotal"] - sync["sourcesOk"] > 1):
            reasons.append("sources_failing")
    if failed_sections:
        reasons.append("partial_data")

    sync_known = sync is not None
    if worker != "running" and sync_known and sync["syncStale"]:
        status = "down"
    elif reasons:
        status = "degraded"
    else:
        status = "operational"
    return status, reasons


# ── Builder ─────────────────────────────────────────────────────────────────

def build_status(session, now: Optional[datetime] = None) -> dict:
    """Compute the snapshot. Read-only; never raises for a data problem."""
    now = now or _now()
    failed: list[str] = []

    w = _section("worker", lambda: _worker_section(session, now), failed)
    interval = (w or {}).get("interval") or 300
    allowance = (w or {}).get("allowance")
    sync = _section("sync", lambda: _sync_section(session, now, interval, allowance), failed)
    history = _section("history", lambda: _history_section(session, now), failed)
    corpus = _section("corpus", lambda: _corpus_section(session), failed)
    quality = _section("quality", _load_quality, failed)

    worker = w["worker"] if w else None
    status, reasons = derive_status(worker, sync, failed)

    today = history[-1] if history else None
    next_expected = None
    if worker == "running" and w and w["workerLastSeen"]:
        next_expected = _z(_utc(w["workerLastSeen"]) + timedelta(seconds=interval))

    return {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": _z(now),
        "status": status,
        "statusReasons": reasons,
        "version": _version(),
        "worker": worker,
        "workerLastSeen": w["workerLastSeen"] if w else None,
        "api": "healthy",
        "lastSync": _z(sync["lastSync"]) if sync else None,
        "lastSyncResult": sync["lastSyncResult"] if sync else None,
        "lastSuccessfulSync": _z(sync["lastSuccess"]) if sync else None,
        "nextSyncExpected": next_expected,
        "articlesToday": today["articles"] if today else None,
        "errorsToday": today["errors"] if today else None,
        "sourcesOk": sync["sourcesOk"] if sync else None,
        "sourcesTotal": sync["sourcesTotal"] if sync else None,
        "quality": quality,
        "history": history,
        "corpus": corpus,
    }


def build_status_safely(session_factory, now: Optional[datetime] = None) -> dict:
    """``build_status`` on a fresh session; if even the session fails, a
    minimal all-null ``degraded`` snapshot (still the full key set)."""
    try:
        with session_factory() as session:
            return build_status(session, now)
    except Exception:  # noqa: BLE001
        logger.warning("public status: database unavailable")
        snap = dict.fromkeys(TOP_LEVEL_KEYS)
        snap.update(schemaVersion=SCHEMA_VERSION, generatedAt=_z(now or _now()),
                    status="degraded", statusReasons=["partial_data"],
                    version=_version(), api="healthy")
        return snap


class SnapshotCache:
    """One cached snapshot, rebuilt at most once per ``ttl_seconds``.

    Requests between rebuilds get the same dict; only one thread rebuilds at a
    time. In-process and single-worker, like the auth limiters (the hosted API
    runs one uvicorn worker)."""

    def __init__(self, builder: Callable[[], dict], ttl_seconds: float = 60.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._builder = builder
        self._ttl = ttl_seconds
        self._clock = clock
        self._value: Optional[dict] = None
        self._built_at = 0.0
        self._lock = threading.Lock()

    def get(self) -> dict:
        with self._lock:
            if self._value is None or self._clock() - self._built_at >= self._ttl:
                self._value = self._builder()
                self._built_at = self._clock()
            return self._value

    def clear(self) -> None:
        with self._lock:
            self._value = None
