"""Complete, route-derived authorization inventory (#54 — review HIGH-2).

Three layers of proof over the routes the app registers. Routes are read from
the public router registry ``create_app`` records (``app.main.router_includes``),
cross-checked against the served OpenAPI schema, never from FastAPI's private
route internals (audit L9):

1. **Coverage guard** — every registered route must be classified in the
   POLICY inventory below. A new route added without an authorization
   classification fails this suite; nothing can silently exist outside the
   inventory.
2. **Dependency-truth guard** — for every route, the security dependency
   actually attached (``require_admin`` / ``require_session`` /
   ``require_user`` / none) is introspected from the route's dependant tree
   and must match the declared class. The matrix cannot drift from the code.
3. **Behavioral matrix** — expected-vs-actual per role on every route:
   anonymous and role=user are exercised against EVERY gated route (the gate
   rejects before the handler runs, so this is side-effect-free); admin
   allow-paths run against every admin route, with the few genuinely
   destructive handlers monkeypatched to no-ops (gate still runs; execution
   does not).

``/api/auth/*`` has its own semantics (public by design, never bypassed) and
is behaviorally covered by test_auth_core; here it is inventoried and checked
for having no role gate attached.
"""

import pytest

from app.core import security_deps
from app.db.database import SessionLocal
from app.db.orm_models import AuthSessionRow, ProfileRow, UserRow

# ── The authorization inventory (the single declared expectation) ─────────────
# Keys are "METHOD /path" exactly as registered.

PUBLIC = {
    "GET /health",
    "GET /api/status",
}

AUTH_SURFACE = {
    "POST /api/auth/signup",
    "POST /api/auth/login",
    "POST /api/auth/logout",
    "GET /api/auth/session",
    # Email verification (public by design: the token or password is the proof).
    "POST /api/auth/verification/peek",
    "POST /api/auth/verification/confirm",
    "POST /api/auth/verification/resend",
    # Google sign-in (state cookie + single-use pending row + PKCE + nonce).
    "POST /api/auth/google/start",
    "GET /api/auth/google/callback",
    # Third-party Google sign-up link (#329): token + Google round trip.
    "POST /api/auth/verification/google/peek",
    "POST /api/auth/verification/google/start",
    # Password reset by email (#200): the emailed token is the proof.
    "POST /api/auth/password/forgot",
    "POST /api/auth/password/reset/peek",
    "POST /api/auth/password/reset",
}

ME = {
    "GET /api/me/profile",
    "PUT /api/me/profile",
    "GET /api/me/feed",
    "GET /api/me/feed/freshness",
    "GET /api/me/results",
    "GET /api/me/results/players",
    "GET /api/me/results/players/catalog",
    "PUT /api/me/results/players",
    "GET /api/me/results/games/{game_id}/detail",
    "POST /api/me/feedback",
    "GET /api/me/feedback",
    "POST /api/me/analytics/events",
    "GET /api/me/learning",
    "POST /api/me/learning/reset",
    "POST /api/me/never_show",
    "GET /api/me/calibration/items",
    "GET /api/me/calibration/responses",
    "POST /api/me/calibration/responses",
    "POST /api/me/calibration/apply",
    "POST /api/me/onboarding/complete",
    "GET /api/me/interests",
    "PUT /api/me/interests",
    "POST /api/me/interests/complete",
    "POST /api/me/password",
    "POST /api/me/google/link",
    "DELETE /api/me/google",
}

# Signed in, approved or not (#653): a pending account may still delete itself.
ME_ACCOUNT = {
    "DELETE /api/me/account",
    "POST /api/me/account/delete/google/start",
}

SESSION = {
    "GET /api/calibration/items",
    "POST /api/calibration/preview",
    "GET /api/articles",
    "GET /api/articles/{article_id}",
    "GET /api/feed-engine",
    "GET /api/taxonomy/catalog",
}

ADMIN = {
    "GET /api/profiles",
    "GET /api/profiles/{user_id}",
    "PUT /api/profiles/{user_id}",
    "GET /api/feed/{user_id}",
    "GET /api/debug/feed/{user_id}",
    "GET /api/debug/shadow/{user_id}",
    "GET /api/results/{user_id}",
    "GET /api/results/{user_id}/games/{game_id}/detail",
    "POST /api/results/sync",
    "GET /api/results/sync/state",
    "POST /api/feedback",
    "GET /api/feedback/{user_id}",
    "GET /api/learning/{user_id}",
    "POST /api/learning/{user_id}/reset",
    "POST /api/profiles/{user_id}/never_show",
    "POST /api/calibration/apply",
    "GET /api/calibration/responses/{user_id}",
    "GET /api/calibration/headlines",
    "GET /api/ingest/sources",
    "PATCH /api/ingest/sources/{source_id}",
    "POST /api/ingest/run",
    "GET /api/ingest/runs",
    "GET /api/ingest/quality",
    "GET /api/ingest/scheduler/status",
    "POST /api/ingest/scheduler/run-now",
    "GET /api/ingest/source-health",
    # M7-4/#150 + M7-8/#154 — durable scheduler/notification observability.
    "GET /api/scheduler/health",
    "GET /api/scheduler/cycles",
    "GET /api/notifications/health",
    "GET /api/notifications/events",
    "GET /api/translations/status",
    "POST /api/translations/backfill",
    "GET /api/classify/status",
    "POST /api/classify/backfill",
    # Owner approval of signups (#653).
    "GET /api/admin/signups",
    "POST /api/admin/signups/{user_id}/approve",
    "POST /api/admin/signups/{user_id}/reject",
    # Owner's read-only users screen.
    "GET /api/admin/users",
    # Owner analytics dashboard (#674, #675).
    "GET /api/admin/analytics/people",
    "GET /api/admin/analytics/overview",
    "GET /api/admin/analytics/people/{user_id}",
}

# One external read-only client with its own token (#695); tests/test_reader_api.py.
READER = {
    "GET /api/reader/games",
    "GET /api/reader/articles",
}

# Admin gate PLUS an internal environment gate (deliberate double gate).
ADMIN_ENV = {
    "POST /api/dev/reset-rss-data",
    "POST /api/dev/benchmark/llm-gating",
}

INVENTORY = {}
for _keys, _cls in ((PUBLIC, "public"), (AUTH_SURFACE, "auth"), (ME, "me"), (ME_ACCOUNT, "me_account"),
                    (SESSION, "session"), (ADMIN, "admin"), (ADMIN_ENV, "admin+env"), (READER, "reader")):
    for _k in _keys:
        INVENTORY[_k] = _cls

# Destructive admin handlers: the GATE is exercised; the handler is replaced
# with a no-op so the behavioral matrix cannot ingest/reset anything.
_NEUTERED_FOR_ADMIN_CALL = {
    "POST /api/ingest/run",
    "POST /api/ingest/scheduler/run-now",
}

_PARAM_FILL = {
    "{user_id}": "guy",
    "{article_id}": "article_001",
    "{source_id}": "walla_sport",
}


_SECURITY_CALLS = (
    security_deps.require_admin,
    security_deps.require_session,
    security_deps.require_user,
    security_deps.require_account,
    security_deps.require_reader,
)


def _registered_routes(application):
    """Every route the app registers, as ("METHOD /path", security_deps) pairs.

    Walks the public router registry that ``create_app`` records on
    ``app.state.router_includes`` (see ``app.main.RouterInclude``), not
    FastAPI's internal ``app.routes`` table. FastAPI 0.141 stopped flattening
    ``include_router`` into APIRoute objects there (audit L9), so the old walk
    depended on private ``_IncludedRouter`` attributes. Each entry carries the
    include-level dependencies main.py passed, which are merged with the
    route's own dependant tree here.

    Completeness is not taken on trust: _registered_routes_checked compares
    the result with the app's OpenAPI schema, and the behavioral matrix below
    proves over HTTP that the declared gates actually hold.
    """
    from fastapi.routing import APIRoute
    out = []
    for inc in application.state.router_includes:
        include_deps = {
            dep.dependency.__name__
            for dep in inc.dependencies
            if getattr(dep, "dependency", None) in _SECURITY_CALLS
        }
        for route in inc.router.routes:
            assert isinstance(route, APIRoute), (
                f"Router included at prefix {inc.prefix!r} holds a "
                f"{type(route).__name__}; nested routers or non-API routes are "
                "not covered by this inventory — extend _registered_routes."
            )
            deps = include_deps | _security_deps_on(route)
            for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                out.append((f"{method} {inc.prefix}{route.path}", deps))
    return out


def _openapi_operations(application):
    """Public view of what FastAPI actually serves, independent of the registry."""
    methods = {"get", "put", "post", "delete", "patch"}
    return {
        f"{method.upper()} {path}"
        for path, item in application.openapi()["paths"].items()
        for method in item
        if method in methods
    }


def _registered_routes_checked(application):
    """_registered_routes, but an empty or incomplete result is a failure."""
    routes = _registered_routes(application)
    assert routes, (
        "Route introspection returned NOTHING, so the authorization inventory "
        "would pass vacuously."
    )
    walked = {key for key, _ in routes}
    served = _openapi_operations(application)
    assert walked == served, (
        "The router registry and the served OpenAPI schema disagree, so a route "
        "is registered outside app.main.router_includes() (or hidden from the "
        "schema). Register every router through router_includes(). "
        f"Not in registry: {sorted(served - walked)}; "
        f"not served: {sorted(walked - served)}"
    )
    return routes


def _security_deps_on(route):
    """Which security callables guard this route (recursive dependant walk)."""
    found = set()
    seen = set()

    def walk(dep):
        if id(dep) in seen:
            return
        seen.add(id(dep))
        call = getattr(dep, "call", None)
        if call in _SECURITY_CALLS:
            found.add(call.__name__)
        for sub in getattr(dep, "dependencies", []):
            walk(sub)

    walk(route.dependant)
    return found

_EXPECTED_DEP = {
    "public": set(),
    "auth": set(),
    "me": {"require_user"},
    "me_account": {"require_account"},
    "session": {"require_session"},
    "admin": {"require_admin"},
    "admin+env": {"require_admin"},
    "reader": {"require_reader"},
}


def _fill(path):
    for token, value in _PARAM_FILL.items():
        path = path.replace(token, value)
    return path


@pytest.fixture(autouse=True)
def _enforced(client, monkeypatch):
    monkeypatch.setenv("ALLOW_INSECURE_AUTH_BYPASS", "false")
    client.cookies.clear()
    yield
    with SessionLocal() as session:
        session.query(AuthSessionRow).delete(synchronize_session=False)
        session.query(UserRow).filter(UserRow.role != "demo").delete(synchronize_session=False)
        session.query(ProfileRow).filter(
            ~ProfileRow.user_id.in_(["guy", "casual_deni_fan"])
        ).delete(synchronize_session=False)
        session.commit()


# ── 1 + 2: coverage guard and dependency truth ────────────────────────────────

def test_every_registered_route_is_classified(client, _application):
    unclassified = [
        key for key, _ in _registered_routes_checked(_application) if key not in INVENTORY
    ]
    assert unclassified == [], (
        "Routes exist outside the authorization inventory — classify them in "
        f"tests/test_authz_inventory.py: {unclassified}"
    )


def test_every_classified_route_is_registered(client, _application):
    registered = {key for key, _ in _registered_routes_checked(_application)}
    ghosts = [key for key in INVENTORY if key not in registered]
    assert ghosts == [], f"Inventory lists routes that do not exist: {ghosts}"


def test_attached_security_dependency_matches_declared_class(client, _application):
    mismatches = []
    for key, actual in _registered_routes_checked(_application):
        expected = _EXPECTED_DEP[INVENTORY[key]]
        if actual != expected:
            mismatches.append(f"{key}: declared={expected or '{}'} attached={actual or '{}'}")
    assert mismatches == [], "\n".join(mismatches)


# ── 3: behavioral matrix, every route × role ──────────────────────────────────

def _gated_routes(_application):
    return [
        (key, deps) for key, deps in _registered_routes_checked(_application)
        if INVENTORY[key] in ("me", "me_account", "session", "admin", "admin+env")
    ]


def test_anonymous_denied_on_every_gated_route(anonymous_client, _application):
    failures = []
    for key, _route in _gated_routes(_application):
        method, path = key.split(" ", 1)
        response = anonymous_client.request(method, _fill(path), json={})
        if response.status_code != 401:
            failures.append(f"{key}: {response.status_code}")
    assert failures == [], "\n".join(failures)


def test_role_user_matrix_on_every_gated_route(user_client, _application):
    failures = []
    for key, _route in _gated_routes(_application):
        method, path = key.split(" ", 1)
        cls = INVENTORY[key]
        response = user_client.request(method, _fill(path), json={})
        if cls in ("admin", "admin+env"):
            ok = response.status_code == 403
        else:  # me / me_account / session: past the gate; domain statuses acceptable
            ok = response.status_code not in (401, 403)
        if not ok:
            failures.append(f"{key} [{cls}]: {response.status_code}")
    assert failures == [], "\n".join(failures)


def test_pending_and_rejected_accounts_denied_everywhere_but_self_deletion(
    user_client, _application
):
    """#653: an account awaiting approval (or rejected) holds a real session
    but every gated route answers 403, except deleting the account itself."""
    from app.services import auth_service

    for status in (auth_service.APPROVAL_PENDING, auth_service.APPROVAL_REJECTED):
        with SessionLocal() as session:
            row = session.get(UserRow, user_client.identity_user_id)
            row.approval_status = status
            session.commit()
        failures = []
        for key, _route in _gated_routes(_application):
            method, path = key.split(" ", 1)
            cls = INVENTORY[key]
            response = user_client.request(method, _fill(path), json={})
            if cls == "me_account":
                ok = response.status_code not in (401, 403)
            elif cls in ("admin", "admin+env"):
                ok = response.status_code == 403
            else:
                ok = response.status_code == 403 and f"approval_{status}" in response.text
            if not ok:
                failures.append(f"{status} {key} [{cls}]: {response.status_code}")
        assert failures == [], "\n".join(failures)
        assert user_client.get("/api/auth/session").json()["user"]["approval_status"] == status


def test_admin_passes_gate_on_every_admin_route(admin_client, _application, monkeypatch):
    # Neuter destructive handlers: the dependency gate still runs (that's the
    # assertion); ingestion itself must not. Since M7-1 (#147) the ingest
    # endpoints call the orchestration service, so that is what gets stubbed.
    from app.api import routes_ingest
    from app.ingestion.orchestration import CycleResult

    def _stub_cycle(trigger, source_id=None):
        return CycleResult(cycle_id="cycle_authz_stub", status="succeeded")

    monkeypatch.setattr(routes_ingest, "orchestrate_cycle", _stub_cycle)
    monkeypatch.delenv("ALLOW_DEV_RESET", raising=False)

    failures = []
    for key, _route in _gated_routes(_application):
        cls = INVENTORY[key]
        if cls not in ("admin", "admin+env"):
            continue
        method, path = key.split(" ", 1)
        response = admin_client.request(method, _fill(path), json={})
        if cls == "admin":
            ok = response.status_code not in (401, 403)
        else:
            # admin+env: the OUTER admin gate passed; the INNER env gate holds
            # (403 whose detail names the env flag — not an authz denial).
            ok = response.status_code == 403 and "ALLOW_DEV_RESET" in response.text
        if not ok:
            failures.append(f"{key} [{cls}]: {response.status_code} {response.text[:80]}")
    assert failures == [], "\n".join(failures)


def test_admin_env_double_gate_opens_with_flag(
    anonymous_client, admin_client, _application, monkeypatch
):
    """The inner env gate is real: with ALLOW_DEV_RESET=true an admin passes
    both gates on the benchmark route (422/other domain status — provider is
    disabled in tests), while anonymous still hits the outer 401."""
    monkeypatch.setenv("ALLOW_DEV_RESET", "true")
    assert anonymous_client.post("/api/dev/benchmark/llm-gating").status_code == 401
    response = admin_client.post("/api/dev/benchmark/llm-gating")
    assert response.status_code not in (401, 403)
