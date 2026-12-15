"""Public read-only status snapshot (app/ops/public_status.py).

``GET /api/status`` — no auth (the widget has no session), GET only, no
side effects beyond a cache rebuild at most once a minute. Rate limited per
client address. Errors never leak detail: a 429 carries a fixed body.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.db.database import SessionLocal
from app.ops.public_status import SnapshotCache, build_status_safely
from app.services.auth_service import FixedWindowLimiter

router = APIRouter()

RATE_LIMIT_PER_MINUTE = 30
CACHE_SECONDS = 60

# Behind nginx without --proxy-headers the address is the proxy's, so the
# per-address limit is effectively shared (the same caveat as the auth
# limiters, auth_service.client_address). The cache keeps every request cheap.
_limiter = FixedWindowLimiter(RATE_LIMIT_PER_MINUTE, 60, max_keys=5_000)
_cache = SnapshotCache(lambda: build_status_safely(SessionLocal), ttl_seconds=CACHE_SECONDS)

_HEADERS = {
    "Cache-Control": f"public, max-age={CACHE_SECONDS}",
    "Access-Control-Allow-Origin": "*",
}


def reset_for_tests() -> None:
    _cache.clear()
    _limiter.reset()


@router.get("/status")
def public_status(request: Request):
    key = request.client.host if request.client else "unknown"
    if not _limiter.check(key):
        return JSONResponse(
            {"error": "rate_limited"}, status_code=429,
            headers={"Retry-After": "60", "Access-Control-Allow-Origin": "*"},
        )
    return JSONResponse(_cache.get(), headers=_HEADERS)
