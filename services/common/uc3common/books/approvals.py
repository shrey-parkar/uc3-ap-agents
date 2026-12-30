"""workflow.approvals, bank-file download, mark paid. The database enforces the same rules again
(foreign keys on user + role and version + bank-file hash, CHECKs, triggers in V008)."""
from __future__ import annotations

from decimal import Decimal

from . import base
from .batches import VER, release_invoices

SQL_VERSION = ("SELECT v.batch_version_id, v.batch_code, v.version_no, v.status, v.bank_file_sha256,"
               " v.downloaded_at FROM workflow.batch_versions v WITH (UPDLOCK, ROWLOCK) WHERE v.batch_version_id = ?")
SQL_USER = "SELECT u.user_id, u.role, u.is_active FROM core.users u WHERE u.user_id = ?"
SQL_DECISIONS = ("SELECT a.user_id, a.decision, a.approval_slot FROM workflow.approvals a"
                 " WHERE a.batch_version_id = ?")
SQL_INSERT = (
    "INSERT INTO workflow.approvals (batch_version_id, bank_file_sha256, user_id, user_role, decision, approval_slot,"
    " reason) VALUES (?, ?, ?, 'accountant', ?, ?, ?)")
SQL_DOWNLOAD = ("UPDATE workflow.batch_versions SET downloaded_by = ?, downloaded_at = SYSUTCDATETIME()"
                " WHERE batch_version_id = ?")
SQL_PAY_LINES = ("SELECT l.batch_line_id FROM workflow.batch_lines l WHERE l.batch_version_id = ?"
                 " AND l.line_type = 'pay'")
SQL_LINE_RESULT = ("UPDATE workflow.batch_lines SET bank_result = ?, failure_reason = ?"
                   " WHERE batch_line_id = ? AND batch_version_id = ? AND line_type = 'pay'")
SQL_PAID_EXTRA = (", marked_paid_by = ?, paid_by_role = 'owner', marked_paid_at = SYSUTCDATETIME(),"
                  " bank_reference = ?, value_date = ?")


def _version(conn, batch_version_id: int) -> dict:
    cur = conn.cursor()
    row = cur.execute(SQL_VERSION, batch_version_id).fetchone()
    if row is None:
        raise base.Refused("payment run not found")
    return dict(zip([c[0] for c in cur.description], row))


def _user(conn, user_id: int, role: str) -> None:
    row = conn.cursor().execute(SQL_USER, user_id).fetchone()
    if row is None or row[1] != role or not row[2]:
        raise base.Refused(f"only an active {role} can do this")


def approve(conn, batch_version_id: int, user_id: int, bank_file_sha256: str) -> str:
    """Record an approval in slot 1 or 2; after the second (different accountant) the version becomes
    'approved'. Returns the version status after the call."""
    v = _version(conn, batch_version_id)
    _user(conn, user_id, "accountant")
    if v["status"] != "pending_approval":
        raise base.Refused(f"this run is {v['status']}, not waiting for approval")
    if (bank_file_sha256 or "").lower() != (v["bank_file_sha256"] or ""):
        raise base.Refused("the bank file changed since you opened it; reload the page and check again")
    decisions = conn.cursor().execute(SQL_DECISIONS, batch_version_id).fetchall()
    if any(d[0] == user_id for d in decisions):
        raise base.Refused("you have already decided on this version")
    approvals = [d for d in decisions if d[1] == "approve"]
    slot = len(approvals) + 1
    conn.cursor().execute(SQL_INSERT, batch_version_id, v["bank_file_sha256"], user_id, "approve", slot, None)
    base.audit(conn, "user", str(user_id), "approval.recorded", entity="batch_version", entity_id=str(batch_version_id),
               new={"slot": slot, "sha256": v["bank_file_sha256"]})
    if slot == 2:
        base.move_status(conn, "workflow.batch_versions", "batch_version_id", batch_version_id, VER, "approved")
        return "approved"
    return "pending_approval"


def reject(conn, batch_version_id: int, user_id: int, reason: str) -> None:
    """Record a rejection (reason ≥ 15 characters); version → rejected; invoices back; allocations cancelled.
    The Payment Agent then builds a new version (trigger_kind 'rejection')."""
    reason = (reason or "").strip()
    if len(reason) < 15:
        raise base.Refused("give a reason of at least 15 characters")
    v = _version(conn, batch_version_id)
    _user(conn, user_id, "accountant")
    if v["status"] != "pending_approval":
        raise base.Refused(f"this run is {v['status']}, not waiting for approval")
    if any(d[0] == user_id for d in conn.cursor().execute(SQL_DECISIONS, batch_version_id).fetchall()):
        raise base.Refused("you have already decided on this version")
    conn.cursor().execute(SQL_INSERT, batch_version_id, v["bank_file_sha256"], user_id, "reject", None, reason[:1000])
    release_invoices(conn, batch_version_id)
    base.move_status(conn, "workflow.batch_versions", "batch_version_id", batch_version_id, VER, "rejected")
    base.audit(conn, "user", str(user_id), "batch.rejected", entity="batch_version", entity_id=str(batch_version_id),
               new={"reason": reason})


def record_download(conn, batch_version_id: int, owner_user_id: int, recomputed_sha256: str) -> None:
    """Owner downloaded the bank file of an approved version; the file's hash was recomputed by the caller."""
    v = _version(conn, batch_version_id)
    _user(conn, owner_user_id, "owner")
    if v["status"] != "approved":
        raise base.Refused("the bank file can only be downloaded after two approvals")
    if (recomputed_sha256 or "").lower() != v["bank_file_sha256"]:
        base.audit(conn, "user", str(owner_user_id), "bank_file.downloaded", outcome="denied", entity="batch_version",
                   entity_id=str(batch_version_id), new={"reason": "hash mismatch"})
        raise base.Refused("the stored bank file does not match the approved one; download refused")
    conn.cursor().execute(SQL_DOWNLOAD, owner_user_id, batch_version_id)
    base.audit(conn, "user", str(owner_user_id), "bank_file.downloaded", entity="batch_version",
               entity_id=str(batch_version_id), new={"sha256": v["bank_file_sha256"]})


def mark_paid(conn, batch_version_id: int, owner_user_id: int, bank_reference: str, value_date,
              line_results: list[dict]) -> None:
    """approved → marked_paid with a result per pay line (succeeded / failed + reason)."""
    v = _version(conn, batch_version_id)
    _user(conn, owner_user_id, "owner")
    if v["status"] != "approved":
        raise base.Refused("only an approved run can be marked paid")
    if v["downloaded_at"] is None:
        raise base.Refused("download the bank file first")
    if not (bank_reference or "").strip():
        raise base.Refused("give the bank's reference")
    cur = conn.cursor()
    pay_ids = {int(r[0]) for r in cur.execute(SQL_PAY_LINES, batch_version_id).fetchall()}
    given = {int(r["batch_line_id"]): r for r in line_results}
    if set(given) != pay_ids:
        raise base.Refused("give a result (succeeded or failed) for every payment line")
    for line_id, r in given.items():
        result = r.get("result")
        if result not in ("succeeded", "failed"):
            raise base.Refused("each result must be succeeded or failed")
        reason = (r.get("failure_reason") or "").strip() or None
        if result == "failed" and not reason:
            raise base.Refused("give the bank's reason for each failed line")
        cur.execute(SQL_LINE_RESULT, result, reason, line_id, batch_version_id)
    base.move_status(conn, "workflow.batch_versions", "batch_version_id", batch_version_id, VER, "marked_paid",
                     SQL_PAID_EXTRA, (owner_user_id, bank_reference.strip()[:60], value_date))
    failed = sum(1 for r in given.values() if r["result"] == "failed")
    base.audit(conn, "user", str(owner_user_id), "batch.marked_paid", entity="batch_version",
               entity_id=str(batch_version_id),
               new={"bank_reference": bank_reference, "lines": len(given), "failed": failed,
                    "value_date": str(value_date)})


def total(lines: list[dict]) -> Decimal:
    return sum((Decimal(str(x["amount"])) for x in lines if x.get("amount") is not None), Decimal("0"))


def request_changes(conn, batch_version_id: int, user_id: int, reason: str, drop_invoice_ids: list[int],
                    add_invoice_ids: list[int]) -> dict:
    """An accountant disagrees with part of the run: the version is rejected (files are never edited) and the
    requested changes are recorded for the Payment Agent, which builds the next version with them. Lines to
    drop are always left out; lines to add still pass every safety check before they are paid."""
    drop = sorted({int(x) for x in drop_invoice_ids or []})
    add = sorted({int(x) for x in add_invoice_ids or []})
    if not drop and not add:
        raise base.Refused("choose at least one line to leave out or to add")
    v = _version(conn, batch_version_id)
    lines = conn.cursor().execute("SELECT l.invoice_id, l.line_type FROM workflow.batch_lines l WHERE "
                                  "l.batch_version_id = ? AND l.invoice_id IS NOT NULL", batch_version_id).fetchall()
    paid = {int(r[0]) for r in lines if r[1] == "pay"}
    other = {int(r[0]) for r in lines if r[1] in ("deferred", "excluded")}
    bad_drop = [i for i in drop if i not in paid]
    bad_add = [i for i in add if i not in other]
    if bad_drop or bad_add:
        raise base.Refused("only lines of this run can be changed: leave out a payment, or add a deferred or "
                           "excluded invoice")
    reject(conn, batch_version_id, user_id, reason)
    base.audit(conn, "user", str(user_id), "batch.changes_requested", entity="batch", entity_id=v["batch_code"],
               new={"version_no": v["version_no"], "batch_version_id": batch_version_id, "reason": reason.strip(),
                    "drop": drop, "add": add})
    return {"batch_code": v["batch_code"], "drop": drop, "add": add}
