"""0.9 routes: notifications (the bell), payment history, request changes on a payment run, audit trail.
No new tables: notifications and their read marker come from audit.audit_events; history from batch_versions."""
from __future__ import annotations

import io
import json
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from uc3common.books.base import InvalidMove, Refused

from .db import Repo, get_repo, iso
from .db_review import Books, get_books
from .security import CurrentUser, current_user, require
from .storage import get_store

router = APIRouter(tags=["more"])

# ---------------------------------------------------------------- notifications (the bell)

NOTE_ACTIONS = {
    "accountant": ("batch.prepared", "approval.recorded", "batch.rejected", "batch.changes_requested",
                   "batch.nothing_to_pay", "batch.needs_attention", "batch.archived", "supplier.added"),
    "owner": ("batch.prepared", "approval.recorded", "batch.rejected", "batch.archived", "supplier.bank_changed",
              "supplier.added", "batch.nothing_to_pay"),
    "admin": ("supplier.requested", "supplier.bank_changed"),
    "staff": (),
}
NOTES_SQL_TEMPLATE = (
    "SELECT TOP 40 a.event_id, a.occurred_at, a.actor_type, a.actor_id, a.action, a.entity, a.entity_id, a.new_json,"
    " u.full_name AS actor_name, v.batch_code, v.version_no, s.name_en AS supplier_name"
    " FROM audit.audit_events a"
    " LEFT JOIN core.users u ON a.actor_type = 'user' AND CAST(u.user_id AS VARCHAR(50)) = a.actor_id"
    " LEFT JOIN workflow.batch_versions v ON a.entity = 'batch_version' AND CAST(v.batch_version_id AS VARCHAR(60)) = a.entity_id"
    " LEFT JOIN accounting.suppliers s ON a.entity = 'supplier' AND s.supplier_id = a.entity_id"
    " WHERE a.outcome = 'ok' AND a.occurred_at > DATEADD(day, -14, SYSUTCDATETIME()) AND a.action IN ({marks})"
    " ORDER BY a.event_id DESC")
SQL_LAST_READ = ("SELECT MAX(CAST(JSON_VALUE(a.new_json, '$.last_event_id') AS BIGINT)) FROM audit.audit_events a"
                 " WHERE a.action = 'notifications.read' AND a.actor_id = ?")


def _note_text(r: dict, me: CurrentUser) -> tuple[str, str] | None:
    """(title, link) for one audit row, written for this reader; None when it is not for them."""
    new = json.loads(r["new_json"]) if r.get("new_json") else {}
    run = f"{r['batch_code']} (version {r['version_no']})" if r.get("batch_code") else "the payment run"
    who = r.get("actor_name") or "Someone"
    mine = r["actor_type"] == "user" and r["actor_id"] == str(me.user_id)
    a = r["action"]
    if mine:
        return None
    if a == "batch.prepared":
        return (f"Payment run {run} is ready for approval." if me.role == "accountant"
                else f"Payment run {run} was prepared and is waiting for approval."), "/payments"
    if a == "approval.recorded":
        if new.get("slot") == 1:
            return (f"{who} approved payment run {run}. It is waiting for your approval." if me.role == "accountant"
                    else f"{who} gave the first approval for payment run {run}."), "/payments"
        return (f"Payment run {run} is fully approved. The bank file is ready to download." if me.role == "owner"
                else f"{who} gave the second approval for payment run {run}."), "/payments"
    if a == "batch.rejected":
        return f"{who} rejected payment run {run}. A new version is being prepared.", "/payments"
    if a == "batch.changes_requested":
        return f"{who} requested changes to payment run {r['entity_id']}. A new version is being prepared.", "/payments"
    if a == "batch.nothing_to_pay":
        return f"Payment run {r['entity_id']}: no invoices could be paid this time. Details were emailed.", "/payments"
    if a == "batch.needs_attention":
        return f"Payment run {run} needs attention before it can be approved.", "/payments"
    if a == "batch.archived":
        return f"Payment run {run} has been paid and closed.", "/payment-history"
    if a == "supplier.added":
        return f"New supplier registered: {r.get('supplier_name') or r['entity_id']}.", "/suppliers"
    if a == "supplier.bank_changed":
        return (f"{who} changed the bank details of {r.get('supplier_name') or r['entity_id']}. Please confirm them "
                "before the next payment." if me.role == "owner"
                else f"Bank details changed for {r.get('supplier_name') or r['entity_id']}."), "/suppliers"
    if a == "supplier.requested":
        name = new.get("printed_name") or "a supplier"
        trn = f" (TRN {new['trn']})" if new.get("trn") else ""
        return f"{who} asked you to register {name}{trn}.", "/suppliers"
    return None


@router.get("/notifications")
def notifications(user: CurrentUser = Depends(current_user), repo: Repo = Depends(get_repo)) -> dict:
    actions = NOTE_ACTIONS.get(user.role, ())
    if not actions:
        return {"unread": 0, "items": []}
    rows = repo.rows(NOTES_SQL_TEMPLATE.format(marks=", ".join("?" for _ in actions)), *actions)
    last = (repo.rows(SQL_LAST_READ, str(user.user_id)) or [{}])[0]
    last_id = next(iter(last.values()), None) or 0
    items = []
    for r in rows:
        t = _note_text(r, user)
        if t:
            items.append({"id": int(r["event_id"]), "at": iso(r["occurred_at"]), "text": t[0], "link": t[1],
                          "unread": int(r["event_id"]) > int(last_id)})
    return {"unread": sum(1 for i in items if i["unread"]), "items": items[:25]}


class ReadIn(BaseModel):
    last_event_id: int


@router.post("/notifications/read")
def notifications_read(body: ReadIn, user: CurrentUser = Depends(current_user), repo: Repo = Depends(get_repo)) -> dict:
    repo.audit("user", user.user_id, "notifications.read", "ok", "user", user.user_id,
               new={"last_event_id": body.last_event_id})
    return {"ok": True}


# ---------------------------------------------------------------- payment history

SQL_HISTORY = (
    "SELECT v.batch_version_id, v.batch_code, v.version_no, v.status, v.trigger_kind, v.run_date, v.pay_until,"
    " v.total_amount, v.supplier_count, v.pay_line_count, v.created_at, v.submitted_at, v.downloaded_at,"
    " v.marked_paid_at, v.archived_at, v.bank_reference, v.value_date, rq.full_name AS requested_by_name,"
    " pd.full_name AS paid_by_name,"
    " (SELECT STRING_AGG(u.full_name, ', ') WITHIN GROUP (ORDER BY a.approval_slot) FROM workflow.approvals a"
    "  JOIN core.users u ON u.user_id = a.user_id WHERE a.batch_version_id = v.batch_version_id"
    "  AND a.decision = 'approve') AS approved_by,"
    " (SELECT TOP 1 a.reason FROM workflow.approvals a WHERE a.batch_version_id = v.batch_version_id"
    "  AND a.decision = 'reject') AS reject_reason"
    " FROM workflow.batch_versions v"
    " LEFT JOIN core.users rq ON rq.user_id = v.requested_by"
    " LEFT JOIN core.users pd ON pd.user_id = v.marked_paid_by"
    " WHERE v.run_date >= ? AND v.run_date < ? ORDER BY v.run_date DESC, v.batch_code DESC, v.version_no DESC")


def _month_range(year: int, month: int | None) -> tuple[date, date]:
    if not (2020 <= year <= 2100) or (month is not None and not 1 <= month <= 12):
        raise HTTPException(400, "Choose a valid year and month.")
    if month is None:
        return date(year, 1, 1), date(year + 1, 1, 1)
    start = date(year, month, 1)
    return start, (date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1))


@router.get("/batches/history")
def payment_history(year: int, month: int | None = None, user: CurrentUser = Depends(require("accountant", "owner")),
                    repo: Repo = Depends(get_repo)) -> dict:
    start, end = _month_range(year, month)
    rows = repo.rows(SQL_HISTORY, start, end)
    out = [{k: (iso(v) if isinstance(v, datetime) else (v.isoformat() if isinstance(v, date) else
                                                        (str(v) if v is not None and k == "total_amount" else v)))
            for k, v in r.items()} for r in rows]
    paid = [r for r in out if r["status"] in ("marked_paid", "archived")]
    return {"from": start.isoformat(), "to": (end - timedelta(days=1)).isoformat(), "runs": out,
            "summary": {"runs": len({r["batch_code"] for r in out}), "versions": len(out), "paid_runs": len(paid),
                        "paid_total": f"{sum(float(r['total_amount'] or 0) for r in paid):.2f}"}}


# ---------------------------------------------------------------- request changes on a payment run

class ChangesIn(BaseModel):
    reason: str = Field(min_length=15, max_length=1000)
    drop_invoice_ids: list[int] = Field(default_factory=list, max_length=200)
    add_invoice_ids: list[int] = Field(default_factory=list, max_length=200)


@router.post("/batches/{vid}/request-changes")
def request_changes(vid: int, body: ChangesIn, user: CurrentUser = Depends(require("accountant")),
                    books: Books = Depends(get_books), store=Depends(get_store)) -> dict:
    from uc3common.books import approvals, base

    try:
        with base.transaction(books.conn):
            out = approvals.request_changes(books.conn, vid, user.user_id, body.reason, body.drop_invoice_ids,
                                            body.add_invoice_ids)
    except (Refused, InvalidMove) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    store.send_payment_run({"trigger": "rejection", "requested_by": user.user_id})
    return {"ok": True, **out, "message": "The Payment Agent is preparing a new version with your changes."}


# ---------------------------------------------------------------- audit trail (admin, owner)

ACTION_NAMES = {
    "login.ok": "Signed in", "login.failed": "Sign-in failed", "login.locked": "Sign-in blocked (locked)",
    "logout": "Signed out", "password.change": "Changed password", "password.reset": "Reset password with a code",
    "password.reset_code": "Requested a reset code", "password.reset_failed": "Wrong reset code",
    "user.created": "Created a user", "user.changed": "Edited a user", "user.password_set": "Set a user's password",
    "user.activated": "Activated a user", "user.deactivated": "Deactivated a user", "user.unlocked": "Unlocked a user",
    "upload.batch": "Uploaded files", "review.resolved": "Resolved a review item",
    "review.document_rejected": "Rejected a document", "invoice.fixed": "Corrected invoice fields",
    "invoice.hold": "Put an invoice on hold", "invoice.released": "Released an invoice",
    "invoice.supplier_set": "Linked an invoice to a supplier", "supplier.added": "Added a supplier",
    "supplier.changed": "Edited a supplier", "supplier.bank_changed": "Changed supplier bank details",
    "supplier.activated": "Activated a supplier", "supplier.deactivated": "Deactivated a supplier",
    "supplier.requested": "Asked the admin to add a supplier", "supplier.terms_decided": "Decided payment terms",
    "settings.changed": "Changed payment settings", "batch.run_now": "Started a payment run",
    "batch.prepared": "Prepared a payment run", "batch.nothing_to_pay": "Payment run had nothing to pay",
    "batch.needs_attention": "Payment run needs attention", "batch.invalidated": "Replaced a payment run",
    "approval.recorded": "Approved a payment run", "batch.rejected": "Rejected a payment run",
    "batch.changes_requested": "Requested changes to a payment run",
    "bank_file.downloaded": "Downloaded the bank file", "batch.marked_paid": "Marked a payment run as paid",
    "batch.archived": "Closed a payment run", "email.sent": "Sent an email", "email.failed": "Email failed",
    "export.rebuilt": "Rebuilt Excel exports", "followup.asked": "Requested a payment run",
}
HIDDEN = ("notifications.read",)
SQL_AUDIT = (
    "SELECT TOP 5000 a.event_id, a.occurred_at, a.actor_type, a.actor_id, u.full_name AS actor_name, u.role AS actor_role,"
    " a.action, a.entity, a.entity_id, a.outcome, a.new_json"
    " FROM audit.audit_events a LEFT JOIN core.users u ON a.actor_type = 'user' AND CAST(u.user_id AS VARCHAR(50)) = a.actor_id"
    " WHERE a.occurred_at >= ? AND a.occurred_at < ? AND a.action NOT IN ('notifications.read')"
    " ORDER BY a.event_id DESC")
SQL_RUNS = (
    "SELECT r.run_id, r.agent, r.status, r.started_at, r.finished_at, r.tokens_in, r.tokens_out, r.di_pages, r.cost_inr,"
    " f.file_code, f.original_name"
    " FROM agent.agent_runs r LEFT JOIN intake.files f ON f.file_id = r.file_id"
    " WHERE r.started_at >= ? AND r.started_at < ? ORDER BY r.run_id DESC")
AGENT_NAMES = {"invoice_agent": "Invoice Agent", "payment_agent": "Payment Agent", "followup": "Follow-up job",
               "invoice-agent": "Invoice Agent", "payment-agent": "Payment Agent", "system": "System"}
NEVER_SHOWN = ("hash", "password", "iban", "sha256")


def _period(day: date | None, date_from: date | None, date_to: date | None, year: int | None, month: int | None,
            week: int | None) -> tuple[date, date]:
    if day:
        return day, day + timedelta(days=1)
    if year and week:
        try:
            start = date.fromisocalendar(year, week, 1)
        except ValueError:
            raise HTTPException(400, "Choose a valid week.") from None
        return start, start + timedelta(days=7)
    if year:
        return _month_range(year, month)
    start = date_from or (date.today() - timedelta(days=6))
    end = (date_to or date.today()) + timedelta(days=1)
    if end <= start or (end - start).days > 400:
        raise HTTPException(400, "Choose a period of at most 400 days.")
    return start, end


def _details(r: dict) -> str:
    new = json.loads(r["new_json"]) if r.get("new_json") else {}
    parts = [f"{k.replace('_', ' ')}: {v}" for k, v in new.items()
             if v not in (None, "", [], {}) and not any(x in k.lower() for x in NEVER_SHOWN)]
    return "; ".join(parts)[:300]


def _audit_rows(repo: Repo, start: date, end: date, kind: str) -> tuple[list[dict], list[dict]]:
    events = []
    for r in repo.rows(SQL_AUDIT, start, end):
        if kind == "people" and r["actor_type"] != "user":
            continue
        if kind == "agents" and r["actor_type"] == "user":
            continue
        who = (r.get("actor_name") or "Unknown user") if r["actor_type"] == "user" else AGENT_NAMES.get(r["actor_id"], r["actor_id"])
        events.append({"id": int(r["event_id"]), "at": iso(r["occurred_at"]), "who": who,
                       "role": (r.get("actor_role") or r["actor_type"]).capitalize(),
                       "action": ACTION_NAMES.get(r["action"], r["action"].replace(".", " ").replace("_", " ").capitalize()),
                       "item": f"{(r['entity'] or '').replace('_', ' ')} {r['entity_id'] or ''}".strip(),
                       "result": {"ok": "Done", "denied": "Refused", "error": "Failed"}.get(r["outcome"], r["outcome"]),
                       "details": _details(r)})
    runs = [] if kind == "people" else [
        {"id": int(r["run_id"]), "agent": AGENT_NAMES.get(r["agent"], r["agent"]), "status": (r["status"] or "").capitalize(),
         "started": iso(r["started_at"]), "finished": iso(r["finished_at"]),
         "seconds": round((r["finished_at"] - r["started_at"]).total_seconds()) if r.get("finished_at") and r.get("started_at") else None,
         "file": r.get("original_name") or r.get("file_code") or "", "tokens_in": r["tokens_in"] or 0,
         "tokens_out": r["tokens_out"] or 0, "di_pages": r["di_pages"] or 0, "cost_inr": float(r["cost_inr"] or 0)}
        for r in repo.rows(SQL_RUNS, start, end)]
    return events, runs


@router.get("/audit")
def audit_trail(day: date | None = None, date_from: date | None = None, date_to: date | None = None,
                year: int | None = None, month: int | None = None, week: int | None = None, kind: str = "all",
                user: CurrentUser = Depends(require("admin", "owner")), repo: Repo = Depends(get_repo)) -> dict:
    start, end = _period(day, date_from, date_to, year, month, week)
    events, runs = _audit_rows(repo, start, end, kind)
    cost: dict[str, dict] = {}
    for r in runs:
        c = cost.setdefault(r["agent"], {"agent": r["agent"], "runs": 0, "cost_inr": 0.0, "di_pages": 0, "tokens": 0})
        c["runs"] += 1
        c["cost_inr"] = round(c["cost_inr"] + r["cost_inr"], 2)
        c["di_pages"] += r["di_pages"]
        c["tokens"] += r["tokens_in"] + r["tokens_out"]
    return {"from": start.isoformat(), "to": (end - timedelta(days=1)).isoformat(), "events": events[:1000],
            "agent_runs": runs[:500], "cost_by_agent": sorted(cost.values(), key=lambda c: -c["cost_inr"]),
            "total_cost_inr": round(sum(r["cost_inr"] for r in runs), 2)}


@router.get("/audit/export")
def audit_export(day: date | None = None, date_from: date | None = None, date_to: date | None = None,
                 year: int | None = None, month: int | None = None, week: int | None = None, kind: str = "all",
                 user: CurrentUser = Depends(require("admin", "owner")), repo: Repo = Depends(get_repo)) -> Response:
    from openpyxl import Workbook

    from uc3common import xlstyle

    start, end = _period(day, date_from, date_to, year, month, week)
    events, runs = _audit_rows(repo, start, end, kind)
    wb = Workbook()
    ws = wb.active
    ws.title = "Activity"
    period = f"{start.strftime('%d-%b-%Y')} to {(end - timedelta(days=1)).strftime('%d-%b-%Y')}"
    xlstyle.title_block(ws, "Audit trail: activity", [("Period", period), ("Exported by", user.full_name)], 7)
    xlstyle.table(ws, ["Date and time (UTC)", "Who", "Role", "Action", "Item", "Result", "Details"],
                  [[e["at"].replace("T", " ")[:19] if e["at"] else "", e["who"], e["role"], e["action"], e["item"],
                    e["result"], e["details"]] for e in events], widths=[20, 22, 12, 32, 22, 10, 60])
    ws2 = wb.create_sheet("Agent runs and cost")
    xlstyle.title_block(ws2, "Audit trail: agent runs and cost", [("Period", period),
                                                                  ("Total cost (INR)", f"{sum(r['cost_inr'] for r in runs):,.2f}")], 9)
    xlstyle.table(ws2, ["Started (UTC)", "Agent", "Status", "Duration (s)", "File", "Tokens in", "Tokens out",
                        "DI pages", "Cost (INR)"],
                  [[(r["started"] or "").replace("T", " ")[:19], r["agent"], r["status"], r["seconds"], r["file"],
                    r["tokens_in"], r["tokens_out"], r["di_pages"], r["cost_inr"]] for r in runs],
                  widths=[20, 16, 12, 12, 34, 12, 12, 10, 12], numeric={3, 5, 6, 7, 8}, money={8})
    buf = io.BytesIO()
    wb.save(buf)
    name = f"Audit_trail_{start.isoformat()}_to_{(end - timedelta(days=1)).isoformat()}.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
