#!/usr/bin/env python3
"""Signal Sports — produce the public status file on the host (status-publish.sh).

    python3 status_snapshot.py --url http://127.0.0.1:8080/api/status --out DIR/status.json

Fetches the API's own cached snapshot over loopback (app/ops/public_status.py)
and checks it before anything is published: a JSON object with the expected
schemaVersion, the exact top-level key set and a known status. Anything else
(no answer, an error status, a malformed body) produces an explicit ``down``
document instead (``api: "unhealthy"``, reason ``api_unreachable``), so an
uptime monitor sees the outage rather than a stale "operational".

Python standard library only (the host has no pip packages). Never copies
response text or error detail into the file. Exit 0 = a file was written
(either kind); 1 = it could not be written.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
# Keep in step with app/ops/public_status.py::TOP_LEVEL_KEYS (a test checks).
TOP_LEVEL_KEYS = (
    "schemaVersion", "generatedAt", "status", "statusReasons", "version",
    "worker", "workerLastSeen", "api", "lastSync", "lastSyncResult",
    "lastSuccessfulSync", "nextSyncExpected", "articlesToday", "errorsToday",
    "sourcesOk", "sourcesTotal", "quality", "history", "corpus",
)
STATUSES = ("operational", "degraded", "down")
MAX_BYTES = 64 * 1024


def _now_z() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def down_snapshot(generated_at: str | None = None) -> dict:
    snap = dict.fromkeys(TOP_LEVEL_KEYS)
    snap.update(schemaVersion=SCHEMA_VERSION, generatedAt=generated_at or _now_z(),
                status="down", statusReasons=["api_unreachable"], api="unhealthy")
    return snap


def validate(body: bytes) -> dict | None:
    """The parsed snapshot if it is well-formed, else None."""
    if len(body) > MAX_BYTES:
        return None
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if (not isinstance(data, dict) or tuple(data) != TOP_LEVEL_KEYS
            or data.get("schemaVersion") != SCHEMA_VERSION
            or data.get("status") not in STATUSES):
        return None
    return data


def fetch(url: str, timeout: float = 10.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - loopback URL from argv
            if resp.status != 200:
                return None
            return validate(resp.read(MAX_BYTES + 1))
    except Exception:  # noqa: BLE001 - any failure means "unreachable"
        return None


def write_atomic(path: Path, snap: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".status-", dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--url", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    snap = fetch(args.url)
    kind = "api" if snap is not None else "down"
    if snap is None:
        snap = down_snapshot()
    try:
        write_atomic(args.out, snap)
    except OSError as exc:
        print(f"status_snapshot: cannot write {args.out}: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(json.dumps({"source": kind, "status": snap["status"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
