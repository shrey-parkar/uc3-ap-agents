"""ap-api: sign-in and users (Phase 4), uploads and the intake gate (Phase 5), health checks."""
from __future__ import annotations

import time

from fastapi import FastAPI

from uc3common.settings import get_settings
from uc3common.telemetry import setup

from .dashboard import router as dashboard_router
from .routes import router
from .routes_batches import router as batches_router
from .routes_master import router as master_router
from .routes_more import router as more_router
from .routes_review import router as review_router

settings = get_settings()
log = setup(settings.service_name)
app = FastAPI(title="UC3 ap-api", version=settings.image_tag)
# No CORS: the browser reaches the API through the website's own address (nginx /api/ proxy).
app.include_router(router)          # Phases 4-5 (lead)
app.include_router(review_router)   # Phase 7 (P4)
app.include_router(more_router)     # notifications, payment history, request changes, audit (0.9)
app.include_router(batches_router)  # Phase 9 (P4)
app.include_router(dashboard_router)  # Overview page (0.7.1)
app.include_router(master_router)   # suppliers, payment settings, exports (0.8.0)


def _check(name: str, fn) -> dict:
    started = time.perf_counter()
    try:
        detail = fn()
        return {"check": name, "ok": True, "detail": detail, "ms": round((time.perf_counter() - started) * 1000)}
    except Exception as exc:  # report the kind of failure, never secrets
        log.warning("health check %s failed: %s", name, type(exc).__name__)
        return {"check": name, "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:200]}",
                "ms": round((time.perf_counter() - started) * 1000)}


def check_sql() -> str:
    from uc3common.sql import connect

    with connect(settings) as conn:
        n = conn.cursor().execute("SELECT COUNT(*) FROM accounting.suppliers").fetchone()[0]
    return f"{n} suppliers"


def check_blob() -> str:
    from azure.storage.blob import BlobServiceClient
    from uc3common.auth import storage_credential

    svc = BlobServiceClient(settings.blob_url, credential=storage_credential(settings.storage_account))
    names = [b.name for b in svc.get_container_client("documents").list_blobs(results_per_page=1)][:1]
    return f"documents container readable ({'not empty' if names else 'empty'})"


def check_login_key() -> str:
    """Identity mode: the JWT signing key is in Key Vault. Keys mode: it is a Container Apps secret."""
    from uc3common import auth

    from .security import signing_key

    signing_key()  # raises if missing or too short; the value is never returned
    return "jwt-signing-key present (" + ("Container Apps secret" if auth.keys_mode() else "Key Vault") + ")"


@app.get("/")
def root() -> dict:
    from uc3common.auth import mode

    return {"service": "ap-api", "phase": 5, "version": settings.image_tag, "auth_mode": mode()}


@app.get("/health")
def health() -> dict:
    """Liveness: fast, touches nothing outside the container."""
    return {"status": "ok"}


@app.get("/health/deep")
def health_deep() -> dict:
    checks = [_check("sql", check_sql), _check("blob", check_blob), _check("login-key", check_login_key)]
    return {"status": "ok" if all(c["ok"] for c in checks) else "degraded", "checks": checks}
