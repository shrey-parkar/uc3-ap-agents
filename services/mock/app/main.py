"""mock-accounting / mock-stock, Phase 3 version: one image, two apps (SERVICE_NAME decides).

Phase 4 adds the real endpoints (suppliers, invoices, goods-received …).
"""
from __future__ import annotations

from fastapi import FastAPI

from uc3common.settings import get_settings
from uc3common.telemetry import setup

settings = get_settings()
log = setup(settings.service_name)
app = FastAPI(title=f"UC3 {settings.service_name}", version=settings.image_tag)

COUNT_QUERY = {
    "mock-accounting": "SELECT COUNT(*) FROM accounting.suppliers",
    "mock-stock": "SELECT COUNT(*) FROM stock.goods_received_lines",
}


@app.get("/")
def root() -> dict:
    return {"service": settings.service_name, "phase": 3, "version": settings.image_tag}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/health/deep")
def health_deep() -> dict:
    from uc3common.sql import connect

    query = COUNT_QUERY.get(settings.service_name, "SELECT 1")
    try:
        with connect(settings) as conn:
            n = conn.cursor().execute(query).fetchone()[0]
        return {"status": "ok", "checks": [{"check": "sql", "ok": True, "detail": f"{n} rows"}]}
    except Exception as exc:
        log.warning("sql check failed: %s", type(exc).__name__)
        return {"status": "degraded", "checks": [{"check": "sql", "ok": False, "detail": type(exc).__name__}]}
