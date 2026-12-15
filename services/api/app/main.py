"""ap-api, Phase 3 version: proves the API can reach SQL, Blob and Key Vault with its identity.

Phase 4 replaces this with the real API (login, intake gate, review, approvals).
"""
from __future__ import annotations

import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from uc3common.settings import get_settings
from uc3common.telemetry import setup

settings = get_settings()
log = setup(settings.service_name)
app = FastAPI(title="UC3 ap-api", version=settings.image_tag)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])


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
        n = conn.cursor().execute("SELECT COUNT(*) FROM accounting.creditors").fetchone()[0]
    return f"{n} creditors"


def check_blob() -> str:
    from azure.storage.blob import BlobServiceClient
    from uc3common.identity import credential

    svc = BlobServiceClient(settings.blob_url, credential=credential())
    names = [b.name for b in svc.get_container_client("documents").list_blobs(results_per_page=1)][:1]
    return f"documents container readable ({'not empty' if names else 'empty'})"


def check_key_vault() -> str:
    from azure.keyvault.secrets import SecretClient
    from uc3common.identity import credential

    client = SecretClient(settings.key_vault_uri, credential())
    client.get_secret("jwt-signing-key")  # value is never returned or logged
    return "jwt-signing-key present"


@app.get("/")
def root() -> dict:
    return {"service": "ap-api", "phase": 3, "version": settings.image_tag}


@app.get("/health")
def health() -> dict:
    """Liveness: fast, touches nothing outside the container."""
    return {"status": "ok"}


@app.get("/health/deep")
def health_deep() -> dict:
    checks = [_check("sql", check_sql), _check("blob", check_blob), _check("keyvault", check_key_vault)]
    return {"status": "ok" if all(c["ok"] for c in checks) else "degraded", "checks": checks}
