"""Review routes (docs/CONTRACT.md §2): accountants fix or accept what the agents flagged; the owner sees.
Writes only through uc3common.books (via db_review.Books)."""
from __future__ import annotations

import mimetypes

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from uc3common.books.base import InvalidMove, Refused

from .db_review import Books, get_books
from .security import CurrentUser, current_user, require
from .storage import file_message, get_store

router = APIRouter(tags=["review"])
REVIEWERS = ("accountant", "owner")


class ResolveIn(BaseModel):
    action: str = Field(min_length=3, max_length=30)
    note: str | None = Field(default=None, max_length=1000)
    fields: dict | None = None
    supplier_id: str | None = Field(default=None, max_length=10)


class HoldIn(BaseModel):
    reason: str = Field(min_length=5, max_length=400)


def _refused(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.get("/review/items")
def review_items(limit: int = 200, user: CurrentUser = Depends(require(*REVIEWERS)),
                 books: Books = Depends(get_books)) -> list[dict]:
    return books.open_items(max(1, min(limit, 500)))


class DocumentDecisionIn(BaseModel):
    decision: str = Field(min_length=3, max_length=30)
    note: str | None = Field(default=None, max_length=1000)
    fields: dict | None = None
    supplier_id: str | None = Field(default=None, max_length=10)
    confirmed: list[int] | None = None


@router.get("/review/documents")
def review_documents(limit: int = 500, user: CurrentUser = Depends(require(*REVIEWERS)),
                     books: Books = Depends(get_books)) -> list[dict]:
    """The Review list: one row per document, with all its open issues."""
    return books.grouped(max(1, min(limit, 500)))


@router.post("/review/documents/{document_id}/resolve")
def resolve_document(document_id: int, body: DocumentDecisionIn, user: CurrentUser = Depends(require(*REVIEWERS)),
                     books: Books = Depends(get_books), store=Depends(get_store)) -> dict:
    """One Save for a whole document: every change is applied together, or none (one transaction)."""
    if user.role == "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Accountants resolve review items.")
    try:
        out = books.resolve_document(document_id, user.user_id, user.role, body.decision, body.note, body.fields,
                                     body.supplier_id, body.confirmed)
    except (Refused, InvalidMove) as exc:
        raise _refused(exc) from exc
    if out.get("requeue_file_id"):
        f = books.requeue(out["requeue_file_id"])
        if f and f.get("blob_path"):
            store.send(file_message("uc3.FileReceived", store.blob_url(f["blob_path"]), f))
    return {"resolved": out["resolved"], "still_open": out["still_open"]}


@router.get("/review/items/{review_id}")
def review_item(review_id: int, user: CurrentUser = Depends(require(*REVIEWERS)),
                books: Books = Depends(get_books)) -> dict:
    item = books.item(review_id)
    if item is None:
        raise HTTPException(404, "Review item not found")
    return item


@router.post("/review/items/{review_id}/resolve")
def resolve(review_id: int, body: ResolveIn, user: CurrentUser = Depends(require(*REVIEWERS)),
            books: Books = Depends(get_books), store=Depends(get_store)) -> dict:
    # Bank details are confirmed only by the owner (through a separate channel); everything else by accountants.
    if (body.action == "confirm_bank_details") != (user.role == "owner"):
        who = "the owner" if body.action == "confirm_bank_details" else "an accountant"
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Only {who} can do this.")
    try:
        out = books.resolve(review_id, user.user_id, body.action, body.note, body.fields, body.supplier_id)
    except (Refused, InvalidMove) as exc:
        raise _refused(exc) from exc
    if out.get("requeue_file_id"):
        f = books.requeue(out["requeue_file_id"])
        if f and f.get("blob_path"):
            store.send(file_message("uc3.FileReceived", store.blob_url(f["blob_path"]), f))
    return out["item"]


@router.get("/documents/{document_code}")
def document(document_code: str, user: CurrentUser = Depends(require(*REVIEWERS)),
             books: Books = Depends(get_books)) -> dict:
    d = books.document_detail(document_code)
    if d is None:
        raise HTTPException(404, "Document not found")
    return d


@router.get("/files/{file_code}/content")
def file_content(file_code: str, user: CurrentUser = Depends(current_user), books: Books = Depends(get_books),
                 store=Depends(get_store)) -> Response:
    """The stored original, streamed by the API (no public blob links). Staff only for their outlet."""
    f = books.file_by_code(file_code)
    if f is None:
        raise HTTPException(404, "File not found")
    if user.role == "staff" and f["outlet_id"] != user.outlet_id:
        raise HTTPException(403, "This file belongs to another outlet")
    if not f.get("blob_path") and f.get("copy_of_file_id"):
        raise HTTPException(404, "This was a copy of another outlet's file; open the original")
    data = store.read("documents", f["blob_path"]) if f.get("blob_path") else None
    if data is None:
        raise HTTPException(404, "The stored file was not found")
    ctype = f.get("mime_type") or mimetypes.guess_type(f["blob_path"])[0] or "application/octet-stream"
    return Response(data, media_type=ctype, headers={"Content-Disposition": f'inline; filename="{file_code}"',
                                                     "Cache-Control": "private, no-store"})


@router.get("/suppliers")
def suppliers(user: CurrentUser = Depends(require(*REVIEWERS)), books: Books = Depends(get_books)) -> list[dict]:
    """For choosing a supplier on the Review screen (no bank details)."""
    return books.suppliers()


@router.post("/invoices/{invoice_id}/hold")
def hold(invoice_id: int, body: HoldIn, user: CurrentUser = Depends(require("accountant")),
         books: Books = Depends(get_books)) -> dict:
    try:
        books.hold(invoice_id, user.user_id, body.reason)
    except (Refused, InvalidMove) as exc:
        raise _refused(exc) from exc
    return {"ok": True}


@router.post("/invoices/{invoice_id}/release")
def release(invoice_id: int, user: CurrentUser = Depends(require("accountant")),
            books: Books = Depends(get_books)) -> dict:
    try:
        books.release(invoice_id, user.user_id)
    except (Refused, InvalidMove) as exc:
        raise _refused(exc) from exc
    return {"ok": True}
