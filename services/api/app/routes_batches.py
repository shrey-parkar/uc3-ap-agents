"""Payment run routes (docs/CONTRACT.md §4): two accountants approve or reject; only the owner starts a run,
downloads the bank file and marks the run paid. Writes only through uc3common.books (db_review.Books)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from uc3common import bankfile
from uc3common.books.base import InvalidMove, Refused

from .db import Repo, get_repo
from .db_review import Books, get_books
from .security import CurrentUser, require
from .storage import get_store

router = APIRouter(tags=["batches"])
VIEWERS = ("accountant", "owner")
FILE_KINDS = {"approval_pack_pdf": ("approval_pack_path", "application/pdf"),
              "approval_pack_xlsx": ("approval_pack_path", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
              "recon": ("recon_report_path", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}


class ApproveIn(BaseModel):
    bank_file_sha256: str = Field(min_length=64, max_length=64, pattern="^[0-9a-f]{64}$")


class RejectIn(BaseModel):
    reason: str = Field(min_length=15, max_length=1000)


class LineResult(BaseModel):
    batch_line_id: int
    result: str = Field(pattern="^(succeeded|failed)$")
    failure_reason: str | None = Field(default=None, max_length=400)


class MarkPaidIn(BaseModel):
    bank_reference: str = Field(min_length=3, max_length=60)
    value_date: date
    lines: list[LineResult]


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


def _with_files(v: dict | None) -> dict | None:
    if v is None:
        return None
    files = []
    if v.get("approval_pack_path"):
        files += [{"name": "Approval pack (PDF)", "kind": "approval_pack_pdf"},
                  {"name": "Approval pack (Excel)", "kind": "approval_pack_xlsx"}]
    if v.get("recon_report_path"):
        files.append({"name": "Reconciliation (Excel)", "kind": "recon"})
    if v.get("soa_folder_path"):
        for sid in sorted({ln["supplier_id"] for ln in v.get("lines", [])}):
            files.append({"name": f"Statement of account {sid}", "kind": f"soa:{sid}"})
    return {**v, "files": files}


@router.get("/batches/current")
def current(user: CurrentUser = Depends(require(*VIEWERS)), books: Books = Depends(get_books)) -> dict | None:
    return _with_files(books.current_batch())


@router.get("/batches/{vid}")
def get_batch(vid: int, user: CurrentUser = Depends(require(*VIEWERS)), books: Books = Depends(get_books)) -> dict:
    v = books.batch(vid)
    if v is None:
        raise HTTPException(404, "Payment run not found")
    return _with_files(v)


def _blob_path(stored: str) -> tuple[str, str]:
    container, _, path = stored.partition("/")
    return container, path


@router.get("/batches/{vid}/files/{kind}")
def batch_file(vid: int, kind: str, user: CurrentUser = Depends(require(*VIEWERS)), books: Books = Depends(get_books),
               store=Depends(get_store)) -> Response:
    v = books.batch(vid)
    if v is None:
        raise HTTPException(404, "Payment run not found")
    if kind.startswith("soa:"):
        sid = kind[4:]
        if not v.get("soa_folder_path") or not sid.replace("-", "").isalnum():
            raise HTTPException(404, "No such file")
        container, folder = _blob_path(v["soa_folder_path"])
        path, ctype, name = f"{folder}{sid}.pdf", "application/pdf", f"SOA_{sid}.pdf"
    elif kind in FILE_KINDS:
        col, ctype = FILE_KINDS[kind]
        if not v.get(col):
            raise HTTPException(404, "No such file")
        container, path = _blob_path(v[col])
        if kind == "approval_pack_xlsx":
            path = path[:-4] + ".xlsx"
        name = path.rsplit("/", 1)[-1]
    else:
        raise HTTPException(404, "No such file")
    data = store.read(container, path)
    if data is None:
        raise HTTPException(404, "The file was not found")
    return Response(data, media_type=ctype, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                     "Cache-Control": "private, no-store"})


@router.post("/batches/{vid}/approve")
def approve(vid: int, body: ApproveIn, user: CurrentUser = Depends(require("accountant")),
            books: Books = Depends(get_books)) -> dict:
    try:
        new_status = books.approve(vid, user.user_id, body.bank_file_sha256)
    except (Refused, InvalidMove) as exc:
        raise _conflict(exc) from exc
    return {"status": new_status}


@router.post("/batches/{vid}/reject")
def reject(vid: int, body: RejectIn, user: CurrentUser = Depends(require("accountant")),
           books: Books = Depends(get_books), store=Depends(get_store)) -> dict:
    try:
        books.reject(vid, user.user_id, body.reason)
    except (Refused, InvalidMove) as exc:
        raise _conflict(exc) from exc
    try:   # start the next version now instead of waiting for the follow-up job (it would ask within 15 min)
        store.send_payment_run({"trigger": "rejection", "requested_by": user.user_id})
    except Exception:  # noqa: BLE001 - the follow-up job still asks for it
        pass
    return {"status": "rejected", "next": "The Payment Agent is preparing a new version."}


@router.get("/batches/{vid}/bank-file")
def bank_file(vid: int, user: CurrentUser = Depends(require("owner")), books: Books = Depends(get_books),
              store=Depends(get_store)) -> Response:
    """Owner only, approved runs only. The stored file is validated and its hash recomputed first."""
    v = books.batch(vid)
    if v is None or not v.get("bank_file_path"):
        raise HTTPException(404, "Payment run not found")
    container, path = _blob_path(v["bank_file_path"])
    data = store.read(container, path)
    if data is None:
        raise HTTPException(404, "The bank file was not found")
    text = data.decode("utf-8")
    recomputed = bankfile.content_hash(text) if not bankfile.validate(text) else "invalid"
    try:
        books.record_download(vid, user.user_id, recomputed)
    except (Refused, InvalidMove) as exc:
        raise _conflict(exc) from exc
    return Response(data, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{path.rsplit("/", 1)[-1]}"',
                             "Cache-Control": "private, no-store", "X-Bank-File-SHA256": recomputed})


@router.post("/batches/{vid}/mark-paid")
def mark_paid(vid: int, body: MarkPaidIn, user: CurrentUser = Depends(require("owner")),
              books: Books = Depends(get_books)) -> dict:
    try:
        books.mark_paid(vid, user.user_id, body.bank_reference, body.value_date, [ln.model_dump() for ln in body.lines])
    except (Refused, InvalidMove) as exc:
        raise _conflict(exc) from exc
    return {"status": "marked_paid", "next": "The follow-up job posts the payments and archives the run."}


@router.post("/batches/run-now")
def run_now(user: CurrentUser = Depends(require("owner")), books: Books = Depends(get_books),
            store=Depends(get_store), repo: Repo = Depends(get_repo)) -> dict:
    live = books.live_batch()
    if live and live["status"] != "needs_attention":
        raise HTTPException(409, f"Run {live['batch_code']} v{live['version_no']} is still {live['status']}")
    store.send_payment_run({"trigger": "run_now", "requested_by": user.user_id})
    repo.audit("user", str(user.user_id), "batch.run_now", "ok", "batch_version", None)
    return {"ok": True, "message": "The Payment Agent will start within a minute."}
