"""Public status snapshot (app/ops/public_status.py) and GET /api/status.

The widget and the public status page depend on the field names, and the
snapshot is published to the open internet, so these tests pin the key set,
the status derivation, the Israel-day bucketing, the always-valid fallback and
the no-leak rule (no error text, hosts or source ids ever)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app.api import routes_status
from app.ops import public_status
from app.ops.public_status import SnapshotCache, build_status, build_status_safely

NOW = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)   # 12:00 in Israel

TOP_KEYS = {
    "schemaVersion", "generatedAt", "status", "statusReasons", "version",
    "worker", "workerLastSeen", "api", "lastSync", "lastSyncResult",
    "lastSuccessfulSync", "nextSyncExpected", "articlesToday", "errorsToday",
    "sourcesOk", "sourcesTotal", "quality", "history", "corpus",
}
QUALITY_KEYS = {"shownPrecision", "feedRecall", "sampleSize", "measuredAt", "basis"}
HISTORY_KEYS = {"date", "articles", "errors", "cycleSuccessRate"}
CORPUS_KEYS = {"articlesTotal", "llmClassifiedShare", "storyClusters"}

SECRET_BITS = ("secret-host", "pid=", "Traceback", "http://", "walla_sport",
               "ynet_sport", "/app/data", "sqlite")


@pytest.fixture
def session(_application):
    from app.db.database import SessionLocal, init_db

    init_db()

    def wipe(s):
        for table in ("scheduler_cycles", "ingestion_runs", "worker_status"):
            s.execute(text(f"DELETE FROM {table}"))
        s.commit()

    with SessionLocal() as s:
        wipe(s)
        yield s
        wipe(s)


def _worker(session, state="idle", seen=NOW - timedelta(minutes=2), interval=300):
    session.execute(text(
        "INSERT INTO worker_status (id, last_seen_at, state, owner, interval_seconds) "
        "VALUES (1, :seen, :state, 'pid=1 host=secret-host', :interval)"
    ), {"seen": seen.isoformat(), "state": state, "interval": interval})
    session.commit()


_cycle_n = 0


def _cycle(session, status="succeeded", finished=NOW - timedelta(minutes=3), sources=None,
           error_summary=None):
    global _cycle_n
    _cycle_n += 1
    if sources is None:
        sources = [{"source_id": "walla_sport", "fetched": 5, "inserted": 2, "errors": []},
                   {"source_id": "ynet_sport", "fetched": 4, "inserted": 1, "errors": []}]
    session.execute(text(
        "INSERT INTO scheduler_cycles (id, trigger, requested_at, started_at, finished_at, "
        "status, error_summary, source_results, process_identity) VALUES "
        "(:id, 'scheduled', :req, :req, :fin, :status, :err, :src, 'pid=9 host=secret-host')"
    ), {"id": f"cycle_t{_cycle_n}", "req": (finished - timedelta(minutes=1)).isoformat(),
        "fin": finished.isoformat(), "status": status, "err": error_summary,
        "src": json.dumps(sources)})
    session.commit()


_run_n = 0


def _run(session, started, inserted=0, status="ok", error=None):
    global _run_n
    _run_n += 1
    session.execute(text(
        "INSERT INTO ingestion_runs (id, source_id, started_at, finished_at, status, "
        "fetched_count, inserted_count, skipped_duplicate_count, failed_count, error_message) "
        "VALUES (:id, 'walla_sport', :s, :s, :status, 0, :ins, 0, 0, :err)"
    ), {"id": f"run_t{_run_n}", "s": started.isoformat(), "status": status,
        "ins": inserted, "err": error})
    session.commit()


def _assert_shape(snap):
    assert set(snap) == TOP_KEYS
    if snap["quality"] is not None:
        assert set(snap["quality"]) == QUALITY_KEYS
    if snap["history"] is not None:
        assert len(snap["history"]) == 7
        assert all(set(day) == HISTORY_KEYS for day in snap["history"])
    if snap["corpus"] is not None:
        assert set(snap["corpus"]) == CORPUS_KEYS
    assert set(snap["statusReasons"]) <= set(public_status.REASONS)
    json.dumps(snap)  # always serializable


# ── Snapshot ────────────────────────────────────────────────────────────────

def test_healthy_production_is_operational(session):
    _worker(session)
    _cycle(session)
    _run(session, NOW - timedelta(hours=1), inserted=5)
    _run(session, NOW - timedelta(hours=2), inserted=3)

    snap = build_status(session, NOW)

    _assert_shape(snap)
    assert snap["status"] == "operational"
    assert snap["statusReasons"] == []
    assert snap["worker"] == "running"
    assert snap["api"] == "healthy"
    assert snap["lastSyncResult"] == "ok"
    assert snap["lastSync"] == "2026-12-15T09:57:00Z"
    assert snap["generatedAt"] == "2026-12-15T10:00:00Z"
    assert snap["nextSyncExpected"] == "2026-12-15T10:03:00Z"
    assert snap["articlesToday"] == 8
    assert snap["errorsToday"] == 0
    assert (snap["sourcesOk"], snap["sourcesTotal"]) == (2, 2)
    assert snap["history"][-1]["date"] == "2026-12-15"
    assert snap["history"][-1]["cycleSuccessRate"] == 1.0
    assert snap["history"][0]["date"] == "2026-12-09"
    assert snap["history"][0]["cycleSuccessRate"] is None


def test_quality_is_the_dated_offline_measurement(session):
    snap = build_status(session, NOW)
    q = snap["quality"]
    assert 0 < q["shownPrecision"] <= 1 and 0 < q["feedRecall"] <= 1
    assert q["sampleSize"] > 0
    datetime.strptime(q["measuredAt"], "%Y-%m-%d")


def test_today_is_the_israel_calendar_day(session):
    _worker(session)
    _cycle(session)
    # 22:30 UTC on the 14th is 00:30 on the 15th in Israel (UTC+2 in December).
    _run(session, datetime(2026, 12, 14, 22, 30, tzinfo=timezone.utc), inserted=4)
    # 21:30 UTC on the 14th is still the 14th in Israel.
    _run(session, datetime(2026, 12, 14, 21, 30, tzinfo=timezone.utc), inserted=7)

    snap = build_status(session, NOW)

    assert snap["articlesToday"] == 4
    assert snap["history"][-2] == {"date": "2026-12-14", "articles": 7, "errors": 0,
                                   "cycleSuccessRate": None}


def test_failures_count_as_errors_and_degrade(session):
    _worker(session)
    _cycle(session, status="succeeded", finished=NOW - timedelta(minutes=8))
    _cycle(session, status="failed", finished=NOW - timedelta(minutes=3),
           error_summary="OperationalError at /app/data/signal_sports.db on secret-host")
    _run(session, NOW - timedelta(minutes=4), status="error",
          error="Traceback ... http://walla.co.il/rss failed")

    snap = build_status(session, NOW)

    assert snap["status"] == "degraded"
    assert snap["statusReasons"] == ["last_sync_failed"]
    assert snap["lastSyncResult"] == "failed"
    assert snap["errorsToday"] == 2
    assert snap["history"][-1]["cycleSuccessRate"] == 0.5


def test_partial_cycle_maps_to_partial(session):
    _worker(session)
    _cycle(session, status="succeeded_with_warnings")
    assert build_status(session, NOW)["lastSyncResult"] == "partial"


def test_more_than_one_failing_source_degrades(session):
    _worker(session)
    bad = {"fetched": 0, "inserted": 0, "errors": ["HTTP 403 from http://x/secret-host"]}
    _cycle(session, status="succeeded_with_warnings", sources=[
        {"source_id": "a", "fetched": 3, "inserted": 1, "errors": []},
        {"source_id": "walla_sport", **bad}, {"source_id": "ynet_sport", **bad}])

    snap = build_status(session, NOW)

    assert (snap["sourcesOk"], snap["sourcesTotal"]) == (1, 3)
    assert "sources_failing" in snap["statusReasons"]
    assert snap["status"] == "degraded"


def test_stale_worker_with_recent_sync_is_degraded(session):
    _worker(session, seen=NOW - timedelta(hours=1))
    _cycle(session, finished=NOW - timedelta(minutes=40))

    snap = build_status(session, NOW)

    assert snap["worker"] == "error"
    assert snap["status"] == "degraded"
    assert "worker_stale" in snap["statusReasons"]
    assert snap["nextSyncExpected"] is None


def test_stopped_worker_and_cold_sync_is_down(session):
    _worker(session, state="stopped", seen=NOW - timedelta(days=1))
    _cycle(session, finished=NOW - timedelta(days=1))

    snap = build_status(session, NOW)

    assert snap["worker"] == "stopped"
    assert snap["status"] == "down"
    assert snap["statusReasons"] == ["worker_stopped", "sync_stale"]


def test_empty_database_is_down_not_an_error(session):
    snap = build_status(session, NOW)
    _assert_shape(snap)
    assert snap["status"] == "down"
    assert snap["worker"] is None
    assert snap["lastSync"] is None and snap["lastSyncResult"] is None
    assert snap["articlesToday"] == 0


def test_a_broken_section_becomes_null_and_degrades(session, monkeypatch):
    _worker(session)
    _cycle(session)

    def boom(_session):
        raise RuntimeError("no such table: story_clusters at /app/data on secret-host")

    monkeypatch.setattr(public_status, "_corpus_section", boom)
    snap = build_status(session, NOW)

    _assert_shape(snap)
    assert snap["corpus"] is None
    assert snap["status"] == "degraded"
    assert snap["statusReasons"] == ["partial_data"]
    assert snap["articlesToday"] is not None


def test_unreachable_database_still_returns_the_full_shape():
    def broken_factory():
        raise RuntimeError("unable to open database file /app/data/signal_sports.db")

    snap = build_status_safely(broken_factory, NOW)

    _assert_shape(snap)
    assert snap["status"] == "degraded"
    assert snap["statusReasons"] == ["partial_data"]
    assert "app/data" not in json.dumps(snap)


def test_snapshot_never_leaks_errors_hosts_or_source_ids(session):
    _worker(session)
    _cycle(session, status="failed", error_summary="boom on secret-host pid=1 /app/data sqlite",
           sources=[{"source_id": "walla_sport", "errors": ["Traceback http://walla"]}])
    _run(session, NOW - timedelta(minutes=5), status="error", error="Traceback sqlite http://x")

    blob = json.dumps(build_status(session, NOW))

    for bit in SECRET_BITS:
        assert bit not in blob, bit


def test_version_comes_from_the_image_sha(session, monkeypatch):
    monkeypatch.setenv("SIGNAL_GIT_SHA", "6CE2496ABCDEF0123456789")
    assert build_status(session, NOW)["version"] == "6ce2496abcde"
    monkeypatch.setenv("SIGNAL_GIT_SHA", "unknown")
    assert build_status(session, NOW)["version"] is None
    monkeypatch.setenv("SIGNAL_GIT_SHA", "x; rm -rf")
    assert build_status(session, NOW)["version"] is None


def test_cache_rebuilds_only_after_its_ttl():
    clock = [0.0]
    built = []
    cache = SnapshotCache(lambda: built.append(1) or {"n": len(built)}, 60, lambda: clock[0])

    assert cache.get() == {"n": 1}
    clock[0] = 59
    assert cache.get() == {"n": 1}
    clock[0] = 60
    assert cache.get() == {"n": 2}


# ── Route ───────────────────────────────────────────────────────────────────

@pytest.fixture
def fresh_route():
    routes_status.reset_for_tests()
    yield
    routes_status.reset_for_tests()


def test_route_is_public_cached_json(anonymous_client, session, fresh_route):
    _worker(session, seen=datetime.now(timezone.utc))
    _cycle(session, finished=datetime.now(timezone.utc))

    r = anonymous_client.get("/api/status")

    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers["cache-control"] == "public, max-age=60"
    assert r.headers["access-control-allow-origin"] == "*"
    body = r.json()
    _assert_shape(body)
    assert body["status"] == "operational"

    # Served from the snapshot cache: a data change inside the TTL is not seen.
    _cycle(session, status="failed", finished=datetime.now(timezone.utc))
    assert anonymous_client.get("/api/status").json() == body


def test_route_is_get_only(anonymous_client, fresh_route):
    for method in ("post", "put", "patch", "delete"):
        assert getattr(anonymous_client, method)("/api/status").status_code in (403, 405)


def test_route_rate_limits_per_client(anonymous_client, fresh_route):
    codes = [anonymous_client.get("/api/status").status_code
             for _ in range(routes_status.RATE_LIMIT_PER_MINUTE + 1)]

    assert codes[:-1] == [200] * routes_status.RATE_LIMIT_PER_MINUTE
    assert codes[-1] == 429
    r = anonymous_client.get("/api/status")
    assert r.json() == {"error": "rate_limited"}
    assert r.headers["retry-after"] == "60"


# ── Host publisher (deploy/status_snapshot.py, status-publish.sh) ─────────────

import importlib.util  # noqa: E402
from pathlib import Path  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def _load_deploy(name):
    spec = importlib.util.spec_from_file_location(f"{name}_status", REPO / "deploy" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def host_snapshot():
    return _load_deploy("status_snapshot")


def test_host_and_app_agree_on_the_key_set(host_snapshot):
    assert host_snapshot.TOP_LEVEL_KEYS == public_status.TOP_LEVEL_KEYS
    assert set(public_status.TOP_LEVEL_KEYS) == TOP_KEYS
    assert host_snapshot.SCHEMA_VERSION == public_status.SCHEMA_VERSION


def test_host_down_document_is_a_full_snapshot(host_snapshot):
    snap = host_snapshot.down_snapshot("2026-12-15T10:00:00Z")
    _assert_shape(snap)
    assert snap["status"] == "down"
    assert snap["api"] == "unhealthy"
    assert snap["statusReasons"] == ["api_unreachable"]


def test_host_accepts_only_a_well_formed_snapshot(host_snapshot, session):
    good = build_status(session, NOW)
    assert host_snapshot.validate(json.dumps(good).encode()) == good
    for bad in (b"", b"<html>502</html>", b"[]", b'{"status":"operational"}',
                json.dumps({**good, "status": "fine"}).encode(),
                json.dumps({**good, "schemaVersion": 2}).encode(),
                json.dumps({**good, "extra": 1}).encode(),
                b"{" + b" " * host_snapshot.MAX_BYTES + b"}"):
        assert host_snapshot.validate(bad) is None


def test_host_writes_down_when_the_api_does_not_answer(host_snapshot, tmp_path):
    out = tmp_path / "site" / "status.json"
    # Port 9 (discard) on loopback: nothing listens there.
    assert host_snapshot.main(["--url", "http://127.0.0.1:9/api/status", "--out", str(out)]) == 0
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert snap["status"] == "down" and snap["api"] == "unhealthy"


def test_status_site_config_is_public_json_with_short_cache():
    fp = _load_deploy("firebase_publish")
    config = fp.hosting_config(json.loads(
        (REPO / "deploy" / "firebase-status.json").read_text(encoding="utf-8")))
    headers = config["headers"][0]["headers"]
    assert headers["Access-Control-Allow-Origin"] == "*"
    assert headers["Cache-Control"] == "public, max-age=60"
    assert "rewrites" not in config


def test_status_site_requires_only_the_status_file(tmp_path):
    fp = _load_deploy("firebase_publish")
    (tmp_path / "status.json").write_text("{}", encoding="utf-8")
    assert set(fp.collect_files(tmp_path, ("/status.json",))) == {"/status.json"}
    with pytest.raises(fp.PublishError):
        fp.collect_files(tmp_path)  # the demo's required files are still the default


def test_status_timer_is_installed_not_enabled_and_never_uses_the_demo_site():
    script = (REPO / "deploy" / "status-publish.sh").read_text(encoding="utf-8")
    assert "signal-sports-status" in script and "signal-sports-demo" not in script
    assert "--require /status.json" in script
    assert "flock -n 9" in script
    timer = (REPO / "deploy" / "systemd" / "signal-status.timer").read_text(encoding="utf-8")
    assert "OnCalendar=*:0/5" in timer
    bootstrap = (REPO / "deploy" / "host" / "bootstrap.sh").read_text(encoding="utf-8")
    assert "signal-status.service signal-status.timer" in bootstrap
    assert "systemctl enable" not in bootstrap.split("signal-status.timer", 1)[1].split("\n", 3)[0]
