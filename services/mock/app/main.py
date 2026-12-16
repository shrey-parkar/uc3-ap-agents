"""mock-accounting and mock-stock: one image, two apps (SERVICE_NAME decides which routes exist).

They stand in for the group's accounting and stock systems. Internal only (no internet ingress),
read-only in Phase 4; booking invoices and recording payments arrive with the agents (Phases 6-9).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query

from uc3common.settings import get_settings
from uc3common.telemetry import setup

from .repo import MockRepo, get_repo

settings = get_settings()
log = setup(settings.service_name)
app = FastAPI(title=f"UC3 {settings.service_name}", version=settings.image_tag)

COUNT_QUERY = {
    "mock-accounting": "SELECT COUNT(*) FROM accounting.suppliers",
    "mock-stock": "SELECT COUNT(*) FROM stock.goods_received_lines",
}
DATE = r"^\d{4}-\d{2}-\d{2}$"


@app.get("/")
def root() -> dict:
    return {"service": settings.service_name, "phase": 4, "version": settings.image_tag}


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


# ---------------------------------------------------------------- mock accounting
accounting = APIRouter(tags=["mock-accounting"])


def _found(value, what: str):
    if not value:
        raise HTTPException(404, f"{what} not found")
    return value


@accounting.get("/suppliers")
def suppliers(repo: MockRepo = Depends(get_repo)) -> list[dict]:
    return repo.suppliers()


@accounting.get("/suppliers/match")
def match_supplier(name: str = Query(min_length=2, max_length=200), repo: MockRepo = Depends(get_repo)) -> list[dict]:
    return repo.match_name(name.strip())


@accounting.get("/suppliers/by-trn/{trn}")
def supplier_by_trn(trn: str, repo: MockRepo = Depends(get_repo)) -> dict:
    if not (trn.isdigit() and len(trn) == 15):
        raise HTTPException(400, "A TRN is 15 digits")
    return _found(repo.supplier_by_trn(trn), "supplier")


@accounting.get("/suppliers/{supplier_id}")
def supplier(supplier_id: str, repo: MockRepo = Depends(get_repo)) -> dict:
    return _found(repo.supplier(supplier_id), "supplier")


@accounting.get("/suppliers/{supplier_id}/invoices")
def supplier_invoices(supplier_id: str, status: str = Query("open", pattern="^(open|all)$"),
                      repo: MockRepo = Depends(get_repo)) -> list[dict]:
    _found(repo.supplier(supplier_id), "supplier")
    return repo.invoices(supplier_id, only_open=status == "open")


@accounting.get("/suppliers/{supplier_id}/invoices/by-number/{number_norm}")
def invoice_by_number(supplier_id: str, number_norm: str, repo: MockRepo = Depends(get_repo)) -> list[dict]:
    return repo.invoice_by_number(supplier_id, number_norm)


@accounting.get("/suppliers/{supplier_id}/payments")
def supplier_payments(supplier_id: str, repo: MockRepo = Depends(get_repo)) -> list[dict]:
    _found(repo.supplier(supplier_id), "supplier")
    return repo.payments(supplier_id)


# ---------------------------------------------------------------- mock stock
stock = APIRouter(tags=["mock-stock"])


@stock.get("/grns")
def grns(supplier_id: str | None = None, outlet_id: str | None = None,
         date_from: str | None = Query(None, alias="from", pattern=DATE),
         date_to: str | None = Query(None, alias="to", pattern=DATE),
         repo: MockRepo = Depends(get_repo)) -> list[dict]:
    if not (supplier_id or outlet_id):
        raise HTTPException(400, "Give supplier_id or outlet_id")
    return repo.grns(supplier_id, outlet_id, date_from, date_to)


# Each app only serves its own system; "local" (tests, laptops) serves both.
if settings.service_name in ("mock-accounting", "local"):
    app.include_router(accounting)
if settings.service_name in ("mock-stock", "local"):
    app.include_router(stock)
