"""The payment cycle's clock (every follow-up run):
- scheduled run on the owner's payment cycle (core.settings payment_cycle = weekly on payment_weekday, or monthly
  on payment_month_day; default weekly on Monday), after 05:00 UTC (09:00 UAE), if that period has no run yet
- after a rejection or an invalidation with no newer version → ask for the next version
- after mark-paid → close-out (books.payments.post_version)
- reminders: approvers after 1 day, owner to download after 1 day, owner to mark paid after 2 days;
  never twice a day (audit dedupe_key)
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

log = logging.getLogger(__name__)

SQL_LATEST = (
    "SELECT TOP 1 v.batch_version_id, v.batch_code, v.version_no, v.status, v.submitted_at, v.downloaded_at,"
    " v.created_at FROM workflow.batch_versions v ORDER BY v.created_at DESC")
SQL_THIS_WEEK = "SELECT COUNT(*) FROM workflow.batch_versions v WHERE v.batch_code = ?"
SQL_ASKED = ("SELECT COUNT(*) FROM audit.audit_events a WHERE a.dedupe_key = ?")
SQL_APPROVAL_COUNT = ("SELECT COUNT(*) FROM workflow.approvals a WHERE a.batch_version_id = ? AND a.decision = 'approve'")
SQL_HOURS_SINCE = "SELECT DATEDIFF(HOUR, ?, SYSUTCDATETIME())"
SQL_APPROVED_AT = ("SELECT MAX(a.decided_at) FROM workflow.approvals a WHERE a.batch_version_id = ?"
                   " AND a.decision = 'approve'")
SQL_MARKED_PAID = ("SELECT v.batch_version_id FROM workflow.batch_versions v WHERE v.status = 'marked_paid'")


def batch_code_for(now: datetime) -> str:
    y, w, _ = now.date().isocalendar()
    return f"B-{y}-W{w:02d}"


def is_run_day(now: datetime, cycle: dict | None) -> bool:
    """Is today a scheduled payment day? cycle: core.settings values (strings)."""
    cycle = cycle or {}
    if now.hour < 5:
        return False
    if str(cycle.get("payment_cycle", "weekly")) == "monthly":
        return now.day == min(28, max(1, int(cycle.get("payment_month_day", 25))))
    return now.weekday() == int(cycle.get("payment_weekday", 0))


def _row(cur, sql, *p):
    r = cur.execute(sql, *p).fetchone()
    return None if r is None else dict(zip([c[0] for c in cur.description], r))


def _ask_once(conn, key: str, action) -> bool:
    """Run `action` once for this key (the audit dedupe_key index makes it once, even with two jobs)."""
    from .. import audit

    if conn.cursor().execute(SQL_ASKED, key).fetchone()[0]:
        return False
    try:
        audit.event(conn, "followup", "followup.asked", entity="key", entity_id=key[:60], actor_type="system",
                    dedupe_key=key[:120])
    except Exception:
        conn.rollback()
        return False
    action()
    return True


def _mail(send_email, subject: str, title: str, blocks: list, key: str) -> None:
    from uc3common import mailfmt

    html, text = mailfmt.render(title, blocks)
    send_email(subject, text, key, html=html)


def run(settings, conn, payment_send, send_email, now: datetime | None = None, cycle: dict | None = None) -> dict:
    """payment_send(dict) asks for a payment run; send_email(subject, text, dedupe_key, html=...)."""
    from uc3common import mailfmt as mf
    from uc3common.books import base, payments

    now = now or datetime.now(timezone.utc)
    cur = conn.cursor()
    out = {"closed": 0, "asked": [], "reminders": 0}

    for (vid,) in cur.execute(SQL_MARKED_PAID).fetchall():
        with base.transaction(conn):
            res = payments.post_version(conn, vid)
        out["closed"] += 1
        v = _row(cur, "SELECT v.batch_code, v.version_no, v.total_amount, v.bank_reference FROM workflow.batch_versions v"
                      " WHERE v.batch_version_id = ?", vid) or {}
        run_name = f"{v.get('batch_code', '')} (version {v.get('version_no', '')})"
        _mail(send_email, f"Payment run {v.get('batch_code', '')} paid and closed", f"Payment run {run_name} is closed", [
            mf.para("The payments were recorded in the books and the payment run is closed."),
            mf.facts([("Amount paid", f"AED {mf.aed(v.get('total_amount') or 0)}"),
                      ("Bank reference", v.get("bank_reference") or ""),
                      ("Supplier payments recorded", str(len(res.get("payments") or []) if isinstance(res.get("payments"), list) else res.get("payments", ""))),
                      ("Invoices paid", str(len(res.get("invoices_paid") or []) if isinstance(res.get("invoices_paid"), list) else res.get("invoices_paid", ""))),
                      ("Payments returned by the bank", str(len(res.get("failed_lines") or []) if isinstance(res.get("failed_lines"), list) else res.get("failed_lines", "0")))]),
            mf.para("Invoices whose payment was returned by the bank are open again and appear in Review.", muted=True),
            mf.button("Open payment history", f"{settings.web_url}/payment-history")], f"closed:{vid}")

    code = batch_code_for(now)
    if is_run_day(now, cycle) and cur.execute(SQL_THIS_WEEK, code).fetchone()[0] == 0:
        if _ask_once(conn, f"run:schedule:{code}", lambda: payment_send({"trigger": "schedule", "requested_by": None})):
            out["asked"].append("schedule")

    latest = _row(cur, SQL_LATEST)
    if latest and latest["status"] in ("rejected", "invalidated"):
        trig = "rejection" if latest["status"] == "rejected" else "invalidation"
        if _ask_once(conn, f"run:{trig}:{latest['batch_version_id']}",
                     lambda: payment_send({"trigger": trig, "requested_by": None})):
            out["asked"].append(trig)

    if latest:
        day = now.date().isoformat()
        tag = f"{latest['batch_code']}:v{latest['version_no']}:{day}"
        link = f"{settings.web_url}/payments"
        if latest["status"] == "pending_approval" and latest["submitted_at"]:
            hours = cur.execute(SQL_HOURS_SINCE, latest["submitted_at"]).fetchone()[0]
            n = cur.execute(SQL_APPROVAL_COUNT, latest["batch_version_id"]).fetchone()[0]
            if hours >= 24:
                _mail(send_email, f"Reminder: payment run {latest['batch_code']} is waiting for approval",
                      f"Payment run {latest['batch_code']} is waiting for approval", [
                          mf.para("Waiting for the first approval." if n == 0 else "Waiting for the second approval."),
                          mf.para("Two different accountants must approve the run before the owner can pay it."),
                          mf.button("Open the payment run", link)], f"reminder:approvers:{tag}")
                out["reminders"] += 1
            if hours >= 72:
                _mail(send_email, f"Payment run {latest['batch_code']} has not been approved for 3 days",
                      f"Payment run {latest['batch_code']} has not been approved for 3 days", [
                          mf.para("The run is still waiting for " + ("both approvals." if n == 0 else "the second approval.")),
                          mf.button("Open the payment run", link)], f"reminder:owner:{tag}")
                out["reminders"] += 1
        if latest["status"] == "approved" and not latest["downloaded_at"]:
            approved_at = cur.execute(SQL_APPROVED_AT, latest["batch_version_id"]).fetchone()[0]
            if approved_at and cur.execute(SQL_HOURS_SINCE, approved_at).fetchone()[0] >= 24:
                _mail(send_email, f"Reminder: bank file ready for {latest['batch_code']}",
                      f"The bank file for {latest['batch_code']} is ready", [
                          mf.para("The payment run is approved. Please download the bank file and submit it in the bank portal."),
                          mf.button("Open the payment run", link)], f"reminder:download:{tag}")
                out["reminders"] += 1
        if latest["status"] == "approved" and latest["downloaded_at"]:
            hours = cur.execute(SQL_HOURS_SINCE, latest["downloaded_at"]).fetchone()[0]
            if hours >= 48:
                _mail(send_email, f"Reminder: confirm payment of {latest['batch_code']}",
                      f"Please confirm the payment of {latest['batch_code']}", [
                          mf.para("The bank file was downloaded two days ago. Please mark the run as paid and record "
                                  "any payment the bank returned."),
                          mf.button("Open the payment run", link)], f"reminder:mark_paid:{tag}")
                out["reminders"] += 1
    return out
