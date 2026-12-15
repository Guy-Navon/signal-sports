"""The web image's nginx limits sign-in floods per real client (#652).

With a public name, every request reaches nginx from Caddy (or from Tailscale
Serve through Docker's port proxy), so without the realip step every client
would share one address: one flood would lock everyone out of signing in, and
the app's per-client limiters would key on nginx.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONF = (ROOT / "frontend" / "nginx" / "default.conf").read_text(encoding="utf-8")
COMPOSE = (ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8")


def _location(head):
    match = re.search(rf"location {re.escape(head)} \{{(.*?)\n    \}}", CONF, re.S)
    assert match, f"no location {head} block"
    return match.group(1)


def test_sign_in_routes_are_rate_limited_but_the_session_probe_is_not():
    assert re.search(r"^limit_req_zone \$binary_remote_addr zone=signal_auth:", CONF, re.M)
    assert "limit_req zone=signal_auth" in _location("/api/auth/")
    assert "limit_req" not in _location("= /api/auth/session")
    assert "limit_req" not in _location("/api/")


def test_the_client_address_is_resolved_and_forwarded_as_a_single_value():
    assert "real_ip_header X-Forwarded-For;" in CONF
    # Overwrite, never append: a client-supplied chain must not reach uvicorn.
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in CONF
    assert "$proxy_add_x_forwarded_for" not in CONF
    assert '"--proxy-headers"' in COMPOSE


def test_caddy_never_shares_a_network_with_the_api():
    caddy = re.search(r"\n  caddy:\n(.*?)\n\n", COMPOSE, re.S).group(1)
    assert "networks: [edge]" in caddy
    api = re.search(r"\n  api:\n(.*?)\n\n", COMPOSE, re.S).group(1)
    assert "edge" not in api


def test_caddy_binds_the_public_address_not_every_address():
    # Tailscale Serve listens on :443 of the tailnet address; 0.0.0.0:443 fails.
    caddy = re.search(r"\n  caddy:\n(.*?)\n\n", COMPOSE, re.S).group(1)
    assert '"${SIGNAL_PUBLIC_BIND:-0.0.0.0}:443:443"' in caddy
    deploy = (ROOT / "deploy" / "signal-deploy.sh").read_text(encoding="utf-8")
    assert "set SIGNAL_PUBLIC_BIND" in deploy
