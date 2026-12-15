"""Publishing the public demo from the host (#636): deploy/firebase_publish.py.

Mocked HTTP only; no test reaches Firebase, Google or the network. The JWT is
signed by the real `openssl` binary and checked with `cryptography`, so the
signature format is proven, not assumed.
"""

import base64
import gzip
import hashlib
import importlib.util
import io
import json
import shutil
import sys
import urllib.error
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
SITE = "signal-sports-demo"


def _load():
    path = REPO / "deploy" / "firebase_publish.py"
    spec = importlib.util.spec_from_file_location("firebase_publish_636", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["firebase_publish_636"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fp():
    return _load()


@pytest.fixture
def site_dir(tmp_path):
    root = tmp_path / "site"
    (root / "assets").mkdir(parents=True)
    (root / "demo-data").mkdir()
    (root / "demo.html").write_text("<!doctype html><title>דמו</title>", encoding="utf-8")
    (root / "assets" / "index-abc.js").write_text("console.log(1)", encoding="utf-8")
    for name in ("feed.json", "results.json", "meta.json"):
        (root / "demo-data" / name).write_text(json.dumps({"file": name}), encoding="utf-8")
    return root


def _b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


@pytest.fixture
def credentials(tmp_path):
    rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    serialization = pytest.importorskip("cryptography.hazmat.primitives.serialization")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    creds = {
        "type": "service_account",
        "project_id": SITE,
        "client_email": f"demo-publisher@{SITE}.iam.gserviceaccount.com",
        "private_key": pem,
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    path = tmp_path / "firebase-demo.json"
    path.write_text(json.dumps(creds), encoding="utf-8")
    path.chmod(0o600)
    return path, key.public_key()


# ── hosting config: firebase.json stays the single source ──────────────────────

def test_real_firebase_json_converts_to_the_rest_config(fp):
    config = fp.hosting_config(json.loads((REPO / "firebase.json").read_text(encoding="utf-8")))
    assert config["rewrites"] == [{"glob": "**", "path": "/demo.html"}]
    by_glob = {h["glob"]: h["headers"] for h in config["headers"]}
    assert "Content-Security-Policy" in by_glob["**"]
    assert by_glob["/demo-data/**"]["Cache-Control"] == "no-cache, max-age=0"
    assert by_glob["/assets/**"]["Cache-Control"].endswith("immutable")
    # Every header rule of firebase.json survives, in order.
    sources = [h["source"] for h in json.loads((REPO / "firebase.json").read_text())["hosting"]["headers"]]
    assert [h["glob"] for h in config["headers"]] == sources


@pytest.mark.parametrize("extra", [
    {"redirects": [{"source": "/a", "destination": "/b", "type": 301}]},
    {"cleanUrls": True},
    {"ignore": ["firebase.json"]},
])
def test_unknown_or_changed_hosting_settings_are_refused(fp, extra):
    hosting = json.loads((REPO / "firebase.json").read_text(encoding="utf-8"))["hosting"]
    hosting.update(extra)
    with pytest.raises(fp.PublishError):
        fp.hosting_config({"hosting": hosting})


def test_regex_rules_are_refused_rather_than_mistranslated(fp):
    with pytest.raises(fp.PublishError):
        fp.hosting_config({"hosting": {"public": "x", "ignore": list(fp.EXPECTED_IGNORE),
                                       "rewrites": [{"regex": ".*", "destination": "/demo.html"}]}})


# ── files ──────────────────────────────────────────────────────────────────────

def test_collect_files_gzips_deterministically_and_skips_ignored(fp, site_dir):
    (site_dir / ".hidden").write_text("x")
    (site_dir / "node_modules").mkdir()
    (site_dir / "node_modules" / "x.js").write_text("x")
    (site_dir / "firebase.json").write_text("{}")
    first = fp.collect_files(site_dir)
    second = fp.collect_files(site_dir)
    assert sorted(first) == ["/assets/index-abc.js", "/demo-data/feed.json", "/demo-data/meta.json",
                             "/demo-data/results.json", "/demo.html"]
    assert first == second  # mtime=0: the same bytes hash the same every hour
    assert gzip.decompress(first["/demo.html"]).decode() == "<!doctype html><title>דמו</title>"


@pytest.mark.parametrize("missing", ["demo.html", "demo-data/feed.json", "demo-data/meta.json"])
def test_an_incomplete_site_is_refused(fp, site_dir, missing):
    (site_dir / missing).unlink()
    with pytest.raises(fp.PublishError):
        fp.collect_files(site_dir)


# ── credentials and the token ─────────────────────────────────────────────────

def test_jwt_is_signed_rs256_by_openssl(fp, credentials):
    if shutil.which("openssl") is None:
        pytest.skip("openssl not installed")
    padding = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.padding")
    hashes = pytest.importorskip("cryptography.hazmat.primitives.hashes")
    path, public_key = credentials
    creds = fp.load_credentials(path)
    assertion = fp.signed_assertion(creds, now=1_800_000_000)
    header, claims, signature = assertion.split(".")
    assert json.loads(_b64url_decode(header)) == {"alg": "RS256", "typ": "JWT"}
    body = json.loads(_b64url_decode(claims))
    assert body["iss"] == creds["client_email"]
    assert body["aud"] == "https://oauth2.googleapis.com/token"
    assert body["scope"] == "https://www.googleapis.com/auth/firebase.hosting"
    assert body["exp"] - body["iat"] == 3600
    public_key.verify(_b64url_decode(signature), f"{header}.{claims}".encode(),
                      padding.PKCS1v15(), hashes.SHA256())


def test_credentials_must_be_a_service_account_for_google(fp, tmp_path):
    path = tmp_path / "c.json"
    for bad in ({"type": "authorized_user"},
                {"type": "service_account", "client_email": "a@b", "private_key": "k",
                 "token_uri": "https://evil.example/token"}):
        path.write_text(json.dumps(bad))
        path.chmod(0o600)
        with pytest.raises(fp.PublishError):
            fp.load_credentials(path)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_credentials_readable_by_others_are_refused(fp, credentials):
    path, _ = credentials
    path.chmod(0o644)
    with pytest.raises(fp.PublishError, match="0600"):
        fp.load_credentials(path)


# ── the REST flow against a fake Firebase ─────────────────────────────────────

class FakeFirebase:
    """Records requests; answers like the Hosting REST API (v1beta1)."""

    def __init__(self, already_uploaded=(), fail_on=None):
        self.calls = []
        self.uploaded = {}
        self.already = set(already_uploaded)
        self.fail_on = fail_on
        self.populated = {}

    def __call__(self, request, timeout=None):
        url = request.full_url
        method = request.get_method()
        body = request.data
        self.calls.append((method, url))
        assert timeout is not None
        if self.fail_on and self.fail_on in url:
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, io.BytesIO(b'{"error":"denied"}'))
        if url == "https://oauth2.googleapis.com/token":
            assert b"grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer" in body
            return self._json({"access_token": "tok", "expires_in": 3600})
        assert request.get_header("Authorization") == "Bearer tok"
        base = f"https://firebasehosting.googleapis.com/v1beta1/sites/{SITE}"
        if method == "POST" and url == f"{base}/versions":
            self.config = json.loads(body)["config"]
            return self._json({"name": f"sites/{SITE}/versions/v1", "status": "CREATED"})
        if url == f"{base}/versions/v1:populateFiles":
            files = json.loads(body)["files"]
            self.populated.update(files)
            need = [h for h in files.values() if h not in self.already]
            return self._json({"uploadRequiredHashes": need,
                               "uploadUrl": f"https://upload-firebasehosting.googleapis.com/upload/sites/{SITE}/versions/v1/files"})
        if url.startswith(f"https://upload-firebasehosting.googleapis.com/upload/sites/{SITE}/versions/v1/files/"):
            digest = url.rsplit("/", 1)[1]
            assert hashlib.sha256(body).hexdigest() == digest
            self.uploaded[digest] = body
            return self._json({})
        if method == "PATCH" and url == f"{base}/versions/v1?update_mask=status":
            self.status = json.loads(body)["status"]
            return self._json({"name": f"sites/{SITE}/versions/v1", "status": self.status})
        if method == "POST" and url == f"{base}/releases?versionName=sites/{SITE}/versions/v1":
            return self._json({"name": f"sites/{SITE}/releases/r1"})
        raise AssertionError(f"unexpected {method} {url}")

    @staticmethod
    def _json(payload):
        return io.BytesIO(json.dumps(payload).encode())


@pytest.fixture
def no_signing(fp, monkeypatch):
    monkeypatch.setattr(fp, "signed_assertion", lambda creds, now=None: "a.b.c")
    return {"type": "service_account", "client_email": "x@y", "private_key": "k",
            "token_uri": "https://oauth2.googleapis.com/token"}


def test_publish_uploads_only_missing_files_then_finalizes_and_releases(fp, site_dir, monkeypatch, no_signing):
    files = fp.collect_files(site_dir)
    already = {hashlib.sha256(files["/assets/index-abc.js"]).hexdigest()}
    fake = FakeFirebase(already_uploaded=already)
    monkeypatch.setattr(fp, "urlopen", fake)
    result = fp.publish(site_dir, fp.hosting_config(json.loads((REPO / "firebase.json").read_text())),
                        SITE, no_signing)
    assert result == {"site": SITE, "version": f"sites/{SITE}/versions/v1", "files": 5, "uploaded": 4,
                      "release": f"sites/{SITE}/releases/r1"}
    assert len(fake.uploaded) == 4
    assert fake.status == "FINALIZED"
    assert fake.config["rewrites"] == [{"glob": "**", "path": "/demo.html"}]
    assert set(fake.populated) == set(files)
    # Release is the very last call: nothing goes live before every upload and the finalize.
    assert fake.calls[-1][1].endswith("releases?versionName=sites/" + SITE + "/versions/v1")


def test_a_failed_upload_abandons_the_version_and_never_releases(fp, site_dir, monkeypatch, no_signing):
    fake = FakeFirebase(fail_on="/files/")
    monkeypatch.setattr(fp, "urlopen", fake)
    with pytest.raises(fp.PublishError):
        fp.publish(site_dir, {"rewrites": []}, SITE, no_signing)
    assert fake.status == "ABANDONED"
    assert not any("releases" in url for _, url in fake.calls)


def test_transient_errors_are_retried_a_bounded_number_of_times(fp, monkeypatch):
    attempts = []

    def flaky(request, timeout=None):
        attempts.append(1)
        raise urllib.error.HTTPError(request.full_url, 503, "Unavailable", {}, io.BytesIO(b""))

    monkeypatch.setattr(fp, "urlopen", flaky)
    monkeypatch.setattr(fp.time, "sleep", lambda s: None)
    with pytest.raises(fp.PublishError):
        fp.request_json("GET", "https://firebasehosting.googleapis.com/v1beta1/x", token="tok")
    assert len(attempts) == fp.MAX_ATTEMPTS


def test_dry_run_sends_nothing(fp, site_dir, credentials, monkeypatch, capsys):
    path, _ = credentials
    monkeypatch.setattr(fp, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    code = fp.main(["--dir", str(site_dir), "--config", str(REPO / "firebase.json"), "--site", SITE,
                    "--credentials", str(path), "--dry-run"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["files"] == 5 and out["dry_run"] is True


# ── the web image carries the bundle; the host script wires the steps ─────────

def test_web_image_builds_and_guards_the_demo_bundle_outside_the_served_root():
    dockerfile = (REPO / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "npm run build:demo" in dockerfile
    assert "npm run check:demo-bundle" in dockerfile
    assert "/usr/share/signal-demo" in dockerfile
    assert "/usr/share/nginx/html/" not in dockerfile.split("dist-demo", 1)[1].splitlines()[0]
    allow = (REPO / "frontend" / ".dockerignore").read_text(encoding="utf-8")
    for needed in ("!demo.html", "!vite.demo.config.js", "!scripts/check-demo-bundle.mjs"):
        assert needed in allow


def test_host_script_skips_upload_on_failed_or_empty_export():
    script = (REPO / "deploy" / "demo-publish.sh").read_text(encoding="utf-8")
    export_at = script.index("export_demo_snapshot.py")
    upload_at = script.index("firebase_publish.py\" --dir")
    assert export_at < upload_at
    assert "exit 3" in script[export_at:upload_at]
    service = (REPO / "deploy" / "systemd" / "signal-demo.service").read_text(encoding="utf-8")
    assert "SuccessExitStatus=3" in service
    timer = (REPO / "deploy" / "systemd" / "signal-demo.timer").read_text(encoding="utf-8")
    assert "OnCalendar=hourly" in timer


def test_bootstrap_rerun_on_a_locked_host_keeps_public_ssh_closed():
    # A plain re-run (to install the demo units after git pull) used to add
    # `ufw allow 22/tcp` back on a host locked by an earlier --lock-ssh.
    script = (REPO / "deploy" / "host" / "bootstrap.sh").read_text(encoding="utf-8")
    assert '[ -f /etc/ssh/sshd_config.d/10-signal.conf ]' in script
    assert 'if [ "$LOCK_SSH" -eq 1 ] || [ "$ALREADY_LOCKED" -eq 1 ]; then\n    ufw delete allow 22/tcp' in script
    assert "signal-demo.service signal-demo.timer" in script
    assert 'install -m 0644 -o root -g root "$SRC_DEPLOY/../firebase.json" /opt/signal/deploy/firebase.json' in script


# ── staging gate (owner rule 2026-12-15): demo first, then production ─────────

def _forced_command_pattern():
    import re
    text = (REPO / "deploy" / "host" / "signal-deploy-ssh").read_text(encoding="utf-8")
    return re.compile(re.search(r"grep -Eqx '([^']+)'", text).group(1))


SHA40 = "a" * 40


@pytest.mark.parametrize("cmd", [f"stage {SHA40}", "unstage", f"deploy {SHA40}", f"deploy {SHA40} --class 2",
                                 f"validate {SHA40}", "rollback", "status"])
def test_forced_command_allows_the_staging_flow(cmd):
    assert _forced_command_pattern().fullmatch(cmd)


@pytest.mark.parametrize("cmd", [f"deploy {SHA40} --skip-staging", f"deploy {SHA40} --no-wait-cycle --skip-staging",
                                 f"stage {SHA40} --skip-staging", "stage abc", f"unstage {SHA40}",
                                 f"deploy {SHA40} --class 3", f"stage {SHA40}; rm -rf /"])
def test_forced_command_never_bypasses_the_staging_gate(cmd):
    assert not _forced_command_pattern().fullmatch(cmd)


def test_deploy_refuses_an_unstaged_release_before_touching_anything():
    script = (REPO / "deploy" / "signal-deploy.sh").read_text(encoding="utf-8")
    gate = script.index('is not on the demo (staged:')
    # The gate sits before digest resolution, the backup and the pin.
    assert gate < script.index('new_backend=$(resolve_digest')
    assert gate < script.index('pin_images "$new_backend" "$new_web"')
    # A successful deploy of the staged release drops the pin.
    assert 'rm -f "$STAGING_FILE"' in script[script.index('log "deployed $sha"'):]


def test_demo_publish_uses_the_staged_release_and_waits_when_asked():
    script = (REPO / "deploy" / "demo-publish.sh").read_text(encoding="utf-8")
    staging = script.index('STAGING_FILE="$SIGNAL_DEPLOY_DIR/staging.env"')
    assert 'export SIGNAL_BACKEND_IMAGE=$staged_backend' in script[staging:]
    assert 'SIGNAL_WEB_IMAGE=$staged_web' in script[staging:]
    # Digests only: a staged image must be pinned by sha256, never a moving tag.
    assert r"@sha256:[0-9a-f]\{64\}" in script
    assert "flock -w 900 9" in script
    # The export (which must see the staged image) comes after the staging choice.
    assert staging < script.index("python scripts/export_demo_snapshot.py")
