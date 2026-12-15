#!/usr/bin/env python3
"""Signal Sports — upload the public demo to Firebase Hosting from the host (#636).

    python3 firebase_publish.py --dir SITE_DIR --config firebase.json \
        --site signal-sports-demo --credentials /etc/signal/firebase-demo.json [--dry-run]

Run as root by deploy/demo-publish.sh. Uses the Firebase Hosting REST API
(v1beta1) the way `firebase deploy --only hosting` does:

  1. create a version whose config (headers, rewrites) comes from firebase.json,
     the single source the PC's firebase CLI also read;
  2. populateFiles with the sha256 of each gzipped file: Firebase answers with
     the hashes it does not have yet, and only those are uploaded;
  3. finalize the version, then release it. Nothing goes live before every upload
     succeeded; on any failure the version is abandoned and the site keeps
     serving the previous release.

Python standard library only (the host has no pip packages), plus the `openssl`
binary to sign the service-account JWT (RS256). The key file is a Google
service-account JSON key with the Firebase Hosting Admin role only; root 0600 on
the host, never in a container, image, git, issue or chat.

Exit 0 published (or checked with --dry-run); 1 failed. Prints one JSON line.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://firebasehosting.googleapis.com/v1beta1"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/firebase.hosting"
# firebase.json's "ignore", which collect_files implements literally. A change
# there must change the code too, so a different list is refused.
EXPECTED_IGNORE = ("firebase.json", "**/.*", "**/node_modules/**")
REQUIRED_FILES = ("/demo.html", "/demo-data/feed.json", "/demo-data/meta.json")
KNOWN_HOSTING_KEYS = {"public", "ignore", "rewrites", "headers"}
MAX_ATTEMPTS = 4
TIMEOUT_SECONDS = 60
POPULATE_BATCH = 1000

# Indirection so tests can replace the network.
urlopen = urllib.request.urlopen


class PublishError(RuntimeError):
    pass


# ── config ──────────────────────────────────────────────────────────────────

def hosting_config(firebase_json: dict) -> dict:
    """firebase.json's hosting section → the REST API's ServingConfig.

    Only what our firebase.json uses is translated; anything else is refused
    rather than silently dropped (a dropped header would change the live site).
    """
    hosting = firebase_json.get("hosting")
    if not isinstance(hosting, dict):
        raise PublishError("firebase.json has no hosting section")
    unknown = set(hosting) - KNOWN_HOSTING_KEYS
    if unknown:
        raise PublishError(f"firebase.json hosting settings not supported here: {sorted(unknown)}")
    if tuple(hosting.get("ignore", ())) != EXPECTED_IGNORE:
        raise PublishError(f"firebase.json ignore must be {list(EXPECTED_IGNORE)} (collect_files implements it)")

    config: dict = {}
    rewrites = []
    for rule in hosting.get("rewrites", []):
        if set(rule) != {"source", "destination"}:
            raise PublishError(f"unsupported rewrite rule: {rule}")
        rewrites.append({"glob": rule["source"], "path": rule["destination"]})
    if rewrites:
        config["rewrites"] = rewrites
    headers = []
    for rule in hosting.get("headers", []):
        if set(rule) != {"source", "headers"}:
            raise PublishError(f"unsupported header rule: {rule}")
        headers.append({"glob": rule["source"],
                        "headers": {h["key"]: h["value"] for h in rule["headers"]}})
    if headers:
        config["headers"] = headers
    return config


# ── files ───────────────────────────────────────────────────────────────────

def _ignored(relative: Path) -> bool:
    parts = relative.parts
    if relative.as_posix() == "firebase.json":
        return True
    return any(part.startswith(".") or part == "node_modules" for part in parts)


def collect_files(root: Path, required: tuple[str, ...] = REQUIRED_FILES) -> dict[str, bytes]:
    """'/path' → gzipped bytes. mtime=0 keeps the bytes (and hashes) stable, so
    an unchanged asset is never uploaded again."""
    root = Path(root)
    files: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if _ignored(relative):
            continue
        files["/" + relative.as_posix()] = gzip.compress(path.read_bytes(), compresslevel=9, mtime=0)
    missing = [name for name in required if name not in files]
    if missing:
        raise PublishError(f"the site is incomplete, missing {missing}; nothing published")
    return files


# ── credentials ─────────────────────────────────────────────────────────────

def load_credentials(path: Path) -> dict:
    path = Path(path)
    try:
        mode = path.stat().st_mode
    except OSError as exc:
        raise PublishError(f"credentials file not readable: {path}") from exc
    if os.name == "posix" and stat.S_IMODE(mode) & 0o077:
        raise PublishError(f"{path} must be mode 0600 (it holds a private key)")
    try:
        creds = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PublishError(f"credentials file is not JSON: {path}") from exc
    if creds.get("type") != "service_account":
        raise PublishError("credentials must be a service-account key")
    for field in ("client_email", "private_key", "token_uri"):
        if not creds.get(field):
            raise PublishError(f"credentials lack {field}")
    if creds["token_uri"] != TOKEN_URI:
        raise PublishError(f"unexpected token_uri; only {TOKEN_URI} is used")
    return creds


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign_rs256(private_key_pem: str, data: bytes) -> bytes:
    # The key goes to a 0600 file in a private temp dir, never to argv or the
    # environment, and is removed right after signing.
    with tempfile.TemporaryDirectory(prefix="fbsign-") as workdir:
        key_path = os.path.join(workdir, "key.pem")
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(private_key_pem)
        result = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_path],
                                input=data, capture_output=True, check=False)
    if result.returncode != 0 or not result.stdout:
        raise PublishError("openssl could not sign the token request")
    return result.stdout


def signed_assertion(creds: dict, now: int | None = None) -> str:
    issued = int(time.time() if now is None else now)
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = _b64url(json.dumps({
        "iss": creds["client_email"],
        "scope": SCOPE,
        "aud": TOKEN_URI,
        "iat": issued,
        "exp": issued + 3600,
    }, separators=(",", ":")).encode())
    signature = _b64url(_sign_rs256(creds["private_key"], f"{header}.{claims}".encode()))
    return f"{header}.{claims}.{signature}"


def access_token(creds: dict) -> str:
    form = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": signed_assertion(creds),
    }).encode()
    answer = request_json("POST", TOKEN_URI, data=form,
                          content_type="application/x-www-form-urlencoded")
    token = answer.get("access_token")
    if not token:
        raise PublishError("the token endpoint returned no access token")
    return token


# ── HTTP ────────────────────────────────────────────────────────────────────

def request_json(method: str, url: str, *, token: str | None = None, body: dict | None = None,
                 data: bytes | None = None, content_type: str = "application/json") -> dict:
    """One API call, retried on 429/5xx/network errors a bounded number of times.
    Error bodies are summarised, never echoed whole (they may quote a request)."""
    if body is not None:
        data = json.dumps(body).encode()
    headers = {"Content-Type": content_type}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    last = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                raw = response.read()
            return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
            if exc.code != 429 and exc.code < 500:
                raise PublishError(f"{method} {_redact(url)} failed: {last}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = type(exc).__name__
        if attempt < MAX_ATTEMPTS:
            time.sleep(2 ** attempt)
    raise PublishError(f"{method} {_redact(url)} failed after {MAX_ATTEMPTS} attempts: {last}")


def _redact(url: str) -> str:
    return url.split("?", 1)[0]


# ── publish ─────────────────────────────────────────────────────────────────

def publish(root: Path, config: dict, site: str, creds: dict,
            required: tuple[str, ...] = REQUIRED_FILES) -> dict:
    files = collect_files(root, required)
    token = access_token(creds)
    version = request_json("POST", f"{API}/sites/{site}/versions", token=token,
                           body={"config": config})["name"]
    try:
        hashes = {name: hashlib.sha256(blob).hexdigest() for name, blob in files.items()}
        by_hash = {digest: files[name] for name, digest in hashes.items()}
        required: set[str] = set()
        upload_url = ""
        names = sorted(hashes)
        for start in range(0, len(names), POPULATE_BATCH):
            batch = {name: hashes[name] for name in names[start:start + POPULATE_BATCH]}
            answer = request_json("POST", f"{API}/{version}:populateFiles", token=token,
                                  body={"files": batch})
            required.update(answer.get("uploadRequiredHashes", []))
            upload_url = answer.get("uploadUrl") or upload_url
        if required and not upload_url.startswith("https://upload-firebasehosting.googleapis.com/"):
            raise PublishError("populateFiles returned no usable upload URL")
        for digest in sorted(required):
            if digest not in by_hash:
                raise PublishError("Firebase asked for a file this site does not have")
            request_json("POST", f"{upload_url}/{digest}", token=token, data=by_hash[digest],
                         content_type="application/octet-stream")
        request_json("PATCH", f"{API}/{version}?update_mask=status", token=token,
                     body={"status": "FINALIZED"})
    except Exception:
        try:
            request_json("PATCH", f"{API}/{version}?update_mask=status", token=token,
                         body={"status": "ABANDONED"})
        except PublishError:
            pass
        raise
    release = request_json("POST", f"{API}/sites/{site}/releases?versionName={version}",
                           token=token, body={})
    return {"site": site, "version": version, "files": len(files), "uploaded": len(required),
            "release": release.get("name", "")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--dir", required=True, type=Path, help="the built site (demo.html, assets, demo-data)")
    parser.add_argument("--config", required=True, type=Path, help="firebase.json")
    parser.add_argument("--site", required=True, help="Firebase Hosting site id")
    parser.add_argument("--credentials", required=True, type=Path, help="service-account JSON key (0600)")
    parser.add_argument("--dry-run", action="store_true", help="check files, config and key; send nothing")
    parser.add_argument("--require", action="append", metavar="/PATH",
                        help="a file the site must contain (repeatable); default: the demo's files")
    args = parser.parse_args(argv)
    required = tuple(args.require) if args.require else REQUIRED_FILES
    try:
        config = hosting_config(json.loads(args.config.read_text(encoding="utf-8")))
        creds = load_credentials(args.credentials)
        if args.dry_run:
            files = collect_files(args.dir, required)
            print(json.dumps({"site": args.site, "files": len(files), "dry_run": True}))
            return 0
        print(json.dumps(publish(args.dir, config, args.site, creds, required)))
        return 0
    except PublishError as exc:
        print(f"firebase_publish: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
