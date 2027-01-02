"""Owner's master data and the accounting exports (0.8.0).

- Suppliers (the creditor list): everyone who reviews can see it; only the owner adds, changes or deactivates.
  Changes take effect at once (both agents read the table for every file and run).
- Payment settings: cash limit, how far ahead a run pays, and the payment cycle (weekly on a weekday, or monthly
  on a day such as the 25th). Owner only.
- Exports: the Invoice Agent's Excel imports (one per outlet per month) and the petty-cash workbook (one tab per
  outlet), listed and downloadable for accountants and the owner.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from uc3common.books import base, masterdata
from uc3common.books.base import Refused

from .db import Repo, get_repo
from .security import CurrentUser, require
from .storage import get_store

router = APIRouter(tags=["master data"])
VIEWERS = ("accountant", "owner")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EXPORT_PATH = re.compile(r"^(?:(?P<outlet>outlet-[0-9]{2})/(?P<ym>[0-9]{4}-[0-9]{2})/AP_IMPORT_(?P=outlet)_(?P=ym)\.xlsx"
                         r"|petty-cash/PETTY_CASH_(?P<pym>[0-9]{4}-[0-9]{2})\.xlsx)$")


class SupplierIn(BaseModel):
    name_en: str | None = Field(default=None, max_length=200)
    name_ar: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=30)
    trn: str | None = Field(default=None, max_length=20)
    terms_text: str | None = Field(default=None, max_length=200)
    invoice_prefix: str | None = Field(default=None, max_length=10)
    bank_name: str | None = Field(default=None, max_length=120)
    account_name: str | None = Field(default=None, max_length=200)
    iban: str | None = Field(default=None, max_length=40)
    bic: str | None = Field(default=None, max_length=11)


class ActiveIn(BaseModel):
    active: bool


class SettingsIn(BaseModel):
    cash_limit_aed: str | None = Field(default=None, max_length=20)
    payment_pay_until_days: str | None = Field(default=None, max_length=3)
    payment_cycle: str | None = Field(default=None, max_length=10)
    payment_weekday: str | None = Field(default=None, max_length=1)
    payment_month_day: str | None = Field(default=None, max_length=2)


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


def _out(s: dict, owner: bool) -> dict:
    r = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in s.items()}
    r["is_active"] = bool(s.get("is_active"))
    r["open_invoices"] = int(s.get("open_invoices") or 0)
    if not owner and r.get("iban"):
        r["iban"] = "…" + r["iban"][-4:]
    r["bank_confirmed"] = bool(s.get("bank_verified_on")) and str(s.get("bank_verified_on")) >= str(s.get("bank_effective_from"))
    r.pop("terms_reading", None)
    return r


EDITORS = ("admin", "owner")   # 0.9: the admin registers and edits suppliers; the owner can too and confirms bank changes


@router.get("/master/suppliers")
def list_suppliers(user: CurrentUser = Depends(require(*VIEWERS, "admin")), repo: Repo = Depends(get_repo)) -> dict:
    full = user.role in EDITORS
    return {"suppliers": [_out(s, full) for s in masterdata.list_suppliers(repo.conn)],
            "categories": list(masterdata.CATEGORIES), "can_edit": full, "can_confirm_bank": user.role == "owner"}


@router.post("/master/suppliers", status_code=201)
def add_supplier(body: SupplierIn, user: CurrentUser = Depends(require(*EDITORS)), repo: Repo = Depends(get_repo)) -> dict:
    try:
        with base.transaction(repo.conn):
            sid = masterdata.add_supplier(repo.conn, user.user_id, body.model_dump())
    except Refused as exc:
        raise _conflict(exc) from exc
    return {"supplier_id": sid}


@router.put("/master/suppliers/{supplier_id}")
def change_supplier(supplier_id: str, body: SupplierIn, user: CurrentUser = Depends(require(*EDITORS)),
                    repo: Repo = Depends(get_repo)) -> dict:
    try:
        with base.transaction(repo.conn):
            out = masterdata.update_supplier(repo.conn, user.user_id, supplier_id, body.model_dump(exclude_none=True))
    except Refused as exc:
        raise _conflict(exc) from exc
    if out.get("bank_changed") and user.role != "owner":
        _tell_owner_bank_changed(repo, user, supplier_id)
    return out


def _tell_owner_bank_changed(repo: Repo, user: CurrentUser, supplier_id: str) -> None:
    """Separation of duties: when the admin changes a supplier's bank account, the owner is told at once (bell and
    email). Payments to that supplier stay on hold until the owner confirms the new details."""
    try:
        from uc3common import mail, mailfmt
        from uc3common.settings import get_settings

        owners = [u["email"] for u in repo.list_users() if u["role"] == "owner" and u["is_active"]]
        name = next((s["name_en"] for s in masterdata.list_suppliers(repo.conn) if s["supplier_id"] == supplier_id),
                    supplier_id)
        settings = get_settings()
        html, text = mailfmt.render(f"Bank details changed for {name}", [
            mailfmt.para(f"{user.full_name} changed the bank details of {name} ({supplier_id})."),
            mailfmt.para("Payments to this supplier are on hold until you confirm the new details through a separate "
                         "channel, for example a call to a known contact at the supplier."),
            mailfmt.button("Review the supplier", f"{settings.web_url}/suppliers")])
        to = [e for e in owners if e.lower() in settings.email_allow_list]
        if to:
            mail.send(settings, to, f"Action needed: bank details changed for {name}", text, html=html)
    except Exception:  # noqa: BLE001 - the bell still shows it
        pass


@router.post("/master/suppliers/{supplier_id}/active")
def supplier_active(supplier_id: str, body: ActiveIn, user: CurrentUser = Depends(require(*EDITORS)),
                    repo: Repo = Depends(get_repo)) -> dict:
    try:
        with base.transaction(repo.conn):
            masterdata.set_active(repo.conn, user.user_id, supplier_id, body.active)
    except Refused as exc:
        raise _conflict(exc) from exc
    return {"ok": True}


class ConfirmBankIn(BaseModel):
    note: str = Field(min_length=10, max_length=300)


@router.post("/master/suppliers/{supplier_id}/confirm-bank")
def confirm_bank(supplier_id: str, body: ConfirmBankIn, user: CurrentUser = Depends(require("owner")),
                 repo: Repo = Depends(get_repo)) -> dict:
    try:
        with base.transaction(repo.conn):
            n = masterdata.confirm_bank(repo.conn, user.user_id, supplier_id, body.note)
    except Refused as exc:
        raise _conflict(exc) from exc
    return {"ok": True, "items_closed": n}


@router.get("/master/payment-settings")
def get_settings(user: CurrentUser = Depends(require(*VIEWERS)), repo: Repo = Depends(get_repo)) -> dict:
    return {**masterdata.payment_settings(repo.conn), "can_edit": user.role == "owner"}


@router.put("/master/payment-settings")
def put_settings(body: SettingsIn, user: CurrentUser = Depends(require("owner")), repo: Repo = Depends(get_repo)) -> dict:
    try:
        with base.transaction(repo.conn):
            changed = masterdata.save_payment_settings(repo.conn, user.user_id, body.model_dump(exclude_none=True))
    except Refused as exc:
        raise _conflict(exc) from exc
    return {"changed": changed, **masterdata.payment_settings(repo.conn)}


@router.get("/exports")
def exports(user: CurrentUser = Depends(require(*VIEWERS)), store=Depends(get_store)) -> list[dict]:
    """The Excel imports the Invoice Agent keeps up to date, newest month first."""
    out = []
    for b in store.list_outputs():
        m = EXPORT_PATH.match(b["name"])
        if not m:
            continue
        petty = m.group("pym") is not None
        out.append({"path": b["name"], "kind": "petty_cash" if petty else "ap_import",
                    "outlet_id": None if petty else m.group("outlet"), "month": m.group("pym") or m.group("ym"),
                    "size_bytes": b.get("size"), "updated_at": b.get("last_modified"),
                    "file_name": b["name"].rsplit("/", 1)[-1]})
    return sorted(out, key=lambda e: (e["month"], e["kind"] == "ap_import", e["outlet_id"] or ""), reverse=True)


@router.get("/exports/file")
def export_file(path: str, user: CurrentUser = Depends(require(*VIEWERS)), store=Depends(get_store)) -> Response:
    if not EXPORT_PATH.match(path):
        raise HTTPException(404, "No such export")
    data = store.read("outputs", path)
    if data is None:
        raise HTTPException(404, "No such export")
    return Response(data, media_type=XLSX, headers={
        "Content-Disposition": f'attachment; filename="{path.rsplit("/", 1)[-1]}"', "Cache-Control": "private, no-store"})
