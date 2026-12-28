"""The public vhost's path policy (#652) matches the app's routes.

deploy/caddy/Caddyfile serves the app on a public name and hides everything
under /api that the reader app does not need. This suite reads the Caddyfile's
matchers, evaluates them the way Caddy does (case-insensitive; exact, or a
prefix when the pattern ends in ``*``), and compares the result for EVERY
route the app serves with the declaration below. A new route therefore fails
here until someone decides whether the public internet may reach it.
"""

import re
from pathlib import Path

import pytest

from tests.test_authz_inventory import _openapi_operations

CADDYFILE = Path(__file__).resolve().parents[2] / "deploy" / "caddy" / "Caddyfile"

# Reachable on the tailnet only: ops, dev, debug and unused-by-the-UI routes.
# Everything else the app serves is reachable on the public name (each route
# keeps its own auth gate; tests/test_authz_inventory.py owns those).
TAILNET_ONLY = {
    "POST /api/dev/reset-rss-data",
    "POST /api/dev/benchmark/llm-gating",
    "GET /api/debug/feed/{user_id}",
    "GET /api/debug/shadow/{user_id}",
    "GET /api/ingest/sources",
    "PATCH /api/ingest/sources/{source_id}",
    "POST /api/ingest/run",
    "GET /api/ingest/runs",
    "GET /api/ingest/quality",
    "GET /api/ingest/scheduler/status",
    "POST /api/ingest/scheduler/run-now",
    "GET /api/ingest/source-health",
    "GET /api/scheduler/health",
    "GET /api/scheduler/cycles",
    "GET /api/notifications/health",
    "GET /api/notifications/events",
    "GET /api/translations/status",
    "POST /api/translations/backfill",
    "GET /api/classify/status",
    "POST /api/classify/backfill",
    "POST /api/results/sync",
    "GET /api/results/sync/state",
    "GET /api/calibration/headlines",
    # Session-scoped but not called by the UI: no reason to expose them.
    "GET /api/articles",
    "GET /api/articles/{article_id}",
    "GET /api/feed-engine",
    # The owner's other application reads these privately (#695).
    "GET /api/reader/games",
    "GET /api/reader/articles",
}


def _matcher_patterns(text, name):
    """(include patterns, exclude patterns) of the named matcher, block or one-line form."""
    block = re.search(rf"@{name} \{{\n(.*?)\n\s*\}}", text, re.S)
    if block:
        include, exclude = [], []
        for line in block.group(1).splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("not path "):
                exclude += line[len("not path "):].split()
            elif line.startswith("path "):
                assert not include, f"@{name}: several `path` lines are ANDed by Caddy; use one"
                include += line[len("path "):].split()
            else:
                raise AssertionError(f"@{name}: unexpected matcher line {line!r}")
        return include, exclude
    one_line = re.search(rf"@{name} path (.+)", text)
    assert one_line, f"matcher @{name} not found in {CADDYFILE}"
    return one_line.group(1).split(), []


def _caddy_path_match(pattern, path):
    assert "*" not in pattern[:-1], f"only trailing * is modelled here: {pattern}"
    pattern, path = pattern.lower(), path.lower()
    if pattern.endswith("*"):
        return path.startswith(pattern[:-1])
    return path == pattern


def _any(patterns, path):
    return any(_caddy_path_match(p, path) for p in patterns)


@pytest.fixture(scope="module")
def policy():
    text = CADDYFILE.read_text(encoding="utf-8")
    t_inc, t_exc = _matcher_patterns(text, "tailnet_only")
    o_inc, o_exc = _matcher_patterns(text, "ops")
    assert "respond @tailnet_only 404" in text and "respond @ops 404" in text

    def public(path):
        hidden = (_any(t_inc, path) and not _any(t_exc, path)) or (_any(o_inc, path) and not _any(o_exc, path))
        return not hidden

    return public


def _concrete(path_template):
    return re.sub(r"\{[^}]+\}", "x1", path_template)


def test_every_route_is_public_or_tailnet_only_as_declared(_application, policy):
    served = _openapi_operations(_application)
    assert served, "no routes found: the check would pass vacuously"
    wrong = []
    for key in sorted(served):
        _, path = key.split(" ", 1)
        expected = key not in TAILNET_ONLY
        if policy(_concrete(path)) != expected:
            wrong.append(f"{key}: {'public' if expected else 'tailnet-only'} expected")
    assert not wrong, (
        "deploy/caddy/Caddyfile disagrees with TAILNET_ONLY for: " + "; ".join(wrong)
        + ". Decide whether the public internet may reach each route, then update "
        "the Caddyfile and this list together.")


def test_tailnet_only_names_only_routes_that_exist(_application):
    stale = TAILNET_ONLY - _openapi_operations(_application)
    assert not stale, f"TAILNET_ONLY lists routes the app no longer serves: {sorted(stale)}"


@pytest.mark.parametrize("path, public", [
    ("/docs", False), ("/docs/oauth2-redirect", False), ("/redoc", False), ("/openapi.json", False),
    ("/api/DEV/reset-rss-data", False),  # Caddy matches paths case-insensitively
    ("/api/unknown-future-route", False),
    ("/", True), ("/login", True), ("/pending", True), ("/signups", True),
    ("/assets/index-abc123.js", True), ("/health", True), ("/robots.txt", True),
])
def test_non_route_paths(policy, path, public):
    assert policy(path) is public


def test_public_vhost_is_kept_out_of_search_engines():
    text = CADDYFILE.read_text(encoding="utf-8")
    assert 'X-Robots-Tag "noindex' in text
    assert re.search(r'respond /robots\.txt "User-agent: \*\nDisallow: /\n" 200', text)
    assert "admin off" in text
