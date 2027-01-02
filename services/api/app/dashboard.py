"""GET /dashboard: the Overview page's numbers, one set per role (read-only).

Every number comes from the live tables; nothing is stored for the dashboard. Dates are counted in UAE time
(UTC+4). Open payables = supplier invoices (doc_type 'invoice') in open / partially_paid / in_batch, at their
unpaid balance (total - amount_settled).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends

from .db import Repo, get_repo
from .security import CurrentUser, current_user

router = APIRouter(tags=["dashboard"])
UAE = timezone(timedelta(hours=4))
OPEN = "('open', 'partially_paid', 'in_batch')"
AGENT_NAMES = {"invoice_agent": "Invoice Agent", "payment_agent": "Payment Agent", "followup": "Follow-up job"}
ROLE_LABELS = {"staff": "Outlet staff", "accountant": "Accountants", "owner": "Owner", "admin": "Admin"}

# ---------------------------------------------------------------- SQL (checked against the migrations by tests)
SQL_OUTLET_NAME = "SELECT o.name_en FROM core.outlets o WHERE o.outlet_id = ?"
SQL_STAFF_FILES = (
    "SELECT f.file_code, f.original_name, f.gate_status, f.processing_status, f.created_at FROM intake.files f"
    " WHERE f.outlet_id = ? AND f.created_at >= ? ORDER BY f.file_id DESC")
SQL_STAFF_RECENT = (
    "SELECT TOP 6 f.file_code, f.original_name, f.gate_status, f.processing_status, f.created_at FROM intake.files f"
    " WHERE f.outlet_id = ? ORDER BY f.file_id DESC")
SQL_OPEN_ITEMS = (
    "SELECT r.flag_code, r.blocks_payment, COUNT(*) AS n FROM workflow.review_items r WHERE r.status = 'open'"
    " GROUP BY r.flag_code, r.blocks_payment")
SQL_BOOKED_SINCE = (
    "SELECT COUNT(*) AS n, ISNULL(SUM(i.total), 0) AS amount FROM accounting.invoices i"
    " WHERE i.doc_type = 'invoice' AND i.booked_at >= ? AND i.status NOT IN ('duplicate', 'void')")
SQL_OPEN_PAYABLES = (
    "SELECT i.invoice_id, i.supplier_id, s.name_en, i.due_date, i.total - i.amount_settled AS open_amount"
    " FROM accounting.invoices i LEFT JOIN accounting.suppliers s ON s.supplier_id = i.supplier_id"
    f" WHERE i.doc_type = 'invoice' AND i.status IN {OPEN}")
SQL_DOCS_SINCE = "SELECT d.status, d.created_at FROM intake.documents d WHERE d.created_at >= ?"
SQL_LATEST_RUN = (
    "SELECT TOP 1 v.batch_version_id, v.batch_code, v.version_no, v.status, v.total_amount, v.supplier_count,"
    " v.pay_line_count, v.downloaded_at FROM workflow.batch_versions v ORDER BY v.created_at DESC, v.batch_version_id DESC")
SQL_RUN_APPROVERS = (
    "SELECT a.user_id FROM workflow.approvals a WHERE a.batch_version_id = ? AND a.decision = 'approve'")
SQL_RUN_MIX = (
    "SELECT l.line_type, COUNT(*) AS n, ISNULL(SUM(ABS(l.amount)), 0) AS amount FROM workflow.batch_lines l"
    " WHERE l.batch_version_id = ? GROUP BY l.line_type")
SQL_RUN_BY_SUPPLIER = (
    "SELECT TOP 12 s.name_en, l.line_type, COUNT(*) AS n, ISNULL(SUM(ABS(l.amount)), 0) AS amount"
    " FROM workflow.batch_lines l JOIN accounting.suppliers s ON s.supplier_id = l.supplier_id"
    " WHERE l.batch_version_id = ? AND l.line_type IN ('pay', 'deferred', 'excluded')"
    " GROUP BY s.name_en, l.line_type ORDER BY SUM(ABS(l.amount)) DESC")
SQL_SETTINGS = (
    "SELECT s.setting_key, s.value FROM core.settings s"
    " WHERE s.setting_key IN ('cash_limit_aed', 'payment_pay_until_days')")
SQL_PAID_SINCE = (
    "SELECT COUNT(*) AS n, ISNULL(SUM(p.amount), 0) AS amount FROM accounting.payments p"
    " WHERE p.status = 'posted' AND p.payment_date >= ?")
SQL_BOOKED_BY_OUTLET = (
    "SELECT i.outlet_id, o.name_en, ISNULL(SUM(i.total), 0) AS amount FROM accounting.invoices i"
    " JOIN core.outlets o ON o.outlet_id = i.outlet_id"
    " WHERE i.doc_type = 'invoice' AND i.booked_at >= ? AND i.status NOT IN ('duplicate', 'void')"
    " GROUP BY i.outlet_id, o.name_en ORDER BY amount DESC")
SQL_RUNS_SINCE = (
    "SELECT r.agent, r.status, r.cost_inr, r.started_at FROM agent.agent_runs r WHERE r.started_at >= ?")
SQL_LAST_RUNS = (
    "SELECT TOP 6 r.run_id, r.agent, r.status, r.cost_inr, r.started_at, r.error_text, f.file_code, v.batch_code,"
    " v.version_no FROM agent.agent_runs r LEFT JOIN intake.files f ON f.file_id = r.file_id"
    " LEFT JOIN workflow.batch_versions v ON v.batch_version_id = r.batch_version_id ORDER BY r.run_id DESC")
SQL_USERS = (
    "SELECT u.role, u.is_active, CASE WHEN u.password_hash IS NULL THEN 0 ELSE 1 END AS has_password,"
    " CASE WHEN u.locked_until > SYSUTCDATETIME() THEN 1 ELSE 0 END AS locked FROM core.users u")


def _rows(conn, sql, *params) -> list[dict]:
    cur = conn.cursor()
    cur.execute(sql, *params)
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _uae_day(ts) -> date:
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts.astimezone(UAE).date()
    return ts


def _label(d: date, with_month: bool) -> str:
    return f"{d.day} {d.strftime('%b')}" if with_month else str(d.day)   # not strftime("%-d"): Windows lacks it


def _num(v) -> float:
    return float(v or 0)


def _utc_start_of(day: date) -> datetime:
    """Midnight UAE of `day`, as a naive UTC datetime (the tables store UTC)."""
    return datetime(day.year, day.month, day.day, tzinfo=UAE).astimezone(timezone.utc).replace(tzinfo=None)


class Ctx:
    def __init__(self, conn, now: datetime | None = None):
        self.conn = conn
        self.now = (now or datetime.now(timezone.utc)).astimezone(UAE)
        self.today = self.now.date()

    def since(self, days: int) -> datetime:
        return _utc_start_of(self.today - timedelta(days=days - 1))

    def settings(self) -> dict:
        return {r["setting_key"]: r["value"] for r in _rows(self.conn, SQL_SETTINGS)}


def run_summary(c: Ctx, user_id: int) -> dict | None:
    rows = _rows(c.conn, SQL_LATEST_RUN)
    if not rows:
        return None
    r = rows[0]
    approvers = [a["user_id"] for a in _rows(c.conn, SQL_RUN_APPROVERS, r["batch_version_id"])]
    mix = {m["line_type"]: {"count": int(m["n"]), "amount": str(m["amount"])} for m in _rows(c.conn, SQL_RUN_MIX, r["batch_version_id"])}
    by_sup: dict[str, dict] = {}
    for b in _rows(c.conn, SQL_RUN_BY_SUPPLIER, r["batch_version_id"]):
        e = by_sup.setdefault(b["name_en"], {"supplier": b["name_en"], "pay": 0.0, "deferred": 0.0, "excluded": 0.0})
        e[b["line_type"]] = _num(b["amount"])
    by_supplier = sorted(by_sup.values(), key=lambda e: -(e["pay"] + e["deferred"] + e["excluded"]))[:10]
    return {"batch_code": r["batch_code"], "version_no": r["version_no"], "status": r["status"],
            "by_supplier": by_supplier,
            "total_amount": str(r["total_amount"] or 0), "supplier_count": r["supplier_count"] or 0,
            "pay_line_count": r["pay_line_count"] or 0, "approval_count": len(approvers),
            "i_approved": user_id in approvers, "mix": mix,
            "downloaded_at": r["downloaded_at"].isoformat() if r["downloaded_at"] else None}


def open_items(c: Ctx) -> tuple[int, int, list[dict]]:
    by_flag: dict[str, int] = {}
    total = blocking = 0
    for r in _rows(c.conn, SQL_OPEN_ITEMS):
        n = int(r["n"])
        total += n
        blocking += n if r["blocks_payment"] else 0
        by_flag[r["flag_code"]] = by_flag.get(r["flag_code"], 0) + n
    return total, blocking, [{"flag": k, "count": v} for k, v in sorted(by_flag.items(), key=lambda kv: -kv[1])[:8]]


# ---------------------------------------------------------------- per role
def staff(c: Ctx, user: CurrentUser) -> dict:
    outlet = user.outlet_id
    name = (_rows(c.conn, SQL_OUTLET_NAME, outlet) or [{"name_en": outlet}])[0]["name_en"]
    files = _rows(c.conn, SQL_STAFF_FILES, outlet, c.since(7))
    accepted = [f for f in files if f["gate_status"] in ("accepted", "cross_outlet_copy")]
    done = sum(1 for f in accepted if f["processing_status"] == "done")
    processing = sum(1 for f in accepted if f["processing_status"] == "processing")
    waiting = sum(1 for f in accepted if f["processing_status"] in ("receiving", "queued"))
    rejected = sum(1 for f in files if f["gate_status"] == "rejected")
    days = [c.today - timedelta(days=i) for i in range(6, -1, -1)]
    per_day = {d: 0 for d in days}
    for f in accepted:
        d = _uae_day(f["created_at"])
        if d in per_day:
            per_day[d] += 1
    recent = _rows(c.conn, SQL_STAFF_RECENT, outlet)
    for f in recent:
        f["created_at"] = f["created_at"].isoformat() if f["created_at"] else None
    return {"outlet": {"id": outlet, "name": name},
            "week": {"uploaded": len(accepted), "done": done, "in_progress": processing + waiting, "rejected": rejected},
            "per_day": [{"day": d.strftime("%a"), "count": n} for d, n in per_day.items()],
            "status": {"done": done, "processing": processing, "queued": waiting, "rejected": rejected},
            "recent": recent}


def payables(c: Ctx) -> list[dict]:
    return _rows(c.conn, SQL_OPEN_PAYABLES)


def accountant(c: Ctx, user: CurrentUser) -> dict:
    total, blocking, by_flag = open_items(c)
    booked = _rows(c.conn, SQL_BOOKED_SINCE, c.since(7))[0]
    open_inv = payables(c)
    soon = [p for p in open_inv if p["due_date"] and p["due_date"] <= c.today + timedelta(days=7)]
    buckets = [("Not due yet", None, -1), ("1–30 days overdue", 1, 30), ("31–60 days overdue", 31, 60), ("Over 60 days", 61, 10**6)]
    ageing = []
    for label, lo, hi in buckets:
        sel = []
        for p in open_inv:
            late = (c.today - p["due_date"]).days if p["due_date"] else -1
            if (lo is None and late <= 0) or (lo is not None and lo <= late <= hi):
                sel.append(p)
        ageing.append({"bucket": label, "amount": str(sum(Decimal(str(p["open_amount"] or 0)) for p in sel)), "count": len(sel)})
    docs = _rows(c.conn, SQL_DOCS_SINCE, c.since(14))
    days = [c.today - timedelta(days=i) for i in range(13, -1, -1)]
    per = {d: {"clean": 0, "flagged": 0} for d in days}
    week_docs = week_clean = 0
    for d in docs:
        day = _uae_day(d["created_at"])
        if day not in per or d["status"] in ("processing", "error"):
            continue
        clean = d["status"] in ("extracted", "not_payable")
        per[day]["clean" if clean else "flagged"] += 1
        if day > c.today - timedelta(days=7):
            week_docs += 1
            week_clean += clean
    return {"open_items": total, "blocking": blocking, "items_by_flag": by_flag,
            "booked_week_count": int(booked["n"]), "booked_week_amount": str(booked["amount"]),
            "due_7d_amount": str(sum(Decimal(str(p["open_amount"] or 0)) for p in soon)), "due_7d_count": len(soon),
            "clean_rate": round(100 * week_clean / week_docs) if week_docs else 0,
            "processed_per_day": [{"day": _label(d, i in (0, 13)), **v}
                                  for i, (d, v) in enumerate(per.items())],
            "ageing": ageing, "run": run_summary(c, user.user_id)}


def owner(c: Ctx, user: CurrentUser) -> dict:
    st = c.settings()
    until = c.today + timedelta(days=int(st.get("payment_pay_until_days", 7)))
    open_inv = payables(c)
    amt = lambda rows: sum(Decimal(str(p["open_amount"] or 0)) for p in rows)  # noqa: E731
    due_now = [p for p in open_inv if p["due_date"] and p["due_date"] <= until]
    overdue = [p for p in open_inv if p["due_date"] and p["due_date"] < c.today]
    month_start = c.today.replace(day=1)
    paid = _rows(c.conn, SQL_PAID_SINCE, month_start)[0]
    total, blocking, by_flag = open_items(c)
    spent = sum(Decimal(str(r["cost_inr"] or 0)) for r in _rows(c.conn, SQL_RUNS_SINCE, c.since(1)))
    monday = c.today - timedelta(days=c.today.weekday())
    weeks = []
    for k in range(6):
        start, end = monday + timedelta(weeks=k), monday + timedelta(weeks=k, days=6)
        rows = [p for p in open_inv if p["due_date"] and (start <= p["due_date"] <= end or (k == 0 and p["due_date"] < start))]
        weeks.append({"week": f"W{start.isocalendar()[1]}", "amount": float(amt(rows))})
    by_sup: dict[str, dict] = {}
    for p in open_inv:
        e = by_sup.setdefault(p["supplier_id"] or "?", {"supplier_id": p["supplier_id"], "name": p["name_en"] or p["supplier_id"], "amount": Decimal("0")})
        e["amount"] += Decimal(str(p["open_amount"] or 0))
    top = sorted(by_sup.values(), key=lambda e: -e["amount"])[:5]
    outlets = _rows(c.conn, SQL_BOOKED_BY_OUTLET, _utc_start_of(month_start))
    return {"payable_week": str(amt(due_now)), "cash_limit": str(st.get("cash_limit_aed", "0")),
            "overdue_amount": str(amt(overdue)), "overdue_count": len(overdue),
            "paid_month": str(paid["amount"]), "paid_month_count": int(paid["n"]),
            "open_payables": str(amt(open_inv)), "open_suppliers": len(by_sup),
            "ai_cost_today_inr": float(spent),
            "blocking": blocking, "open_items": total, "items_by_flag": by_flag, "run": run_summary(c, user.user_id),
            "due_by_week": weeks, "top_suppliers": [{**t, "amount": str(t["amount"])} for t in top],
            "by_outlet": [{"outlet_id": o["outlet_id"], "name": o["name_en"], "amount": str(o["amount"])} for o in outlets]}


def admin(c: Ctx, user: CurrentUser) -> dict:
    users = _rows(c.conn, SQL_USERS)
    runs = _rows(c.conn, SQL_RUNS_SINCE, c.since(14))
    days = [c.today - timedelta(days=i) for i in range(13, -1, -1)]
    per = {d: {"ok": 0, "failed": 0} for d in days}
    for r in runs:
        d = _uae_day(r["started_at"])
        if d in per and r["status"] != "running":
            per[d]["failed" if r["status"] == "failed" else "ok"] += 1
    today = [r for r in runs if _uae_day(r["started_at"]) == c.today]
    by_role: dict[str, int] = {}
    for u in users:
        if u["is_active"]:
            by_role[u["role"]] = by_role.get(u["role"], 0) + 1
    last = []
    for r in _rows(c.conn, SQL_LAST_RUNS):
        what = r["file_code"] or (f"{r['batch_code']} v{r['version_no']}" if r["batch_code"] else "")
        note = " · ".join(x for x in (what, (r["error_text"] or "")[:80] if r["status"] == "failed" else r["status"]) if x)
        last.append({"run_id": r["run_id"], "agent": AGENT_NAMES.get(r["agent"], r["agent"]), "status": r["status"],
                     "note": note, "cost_inr": _num(r["cost_inr"]),
                     "started_at": r["started_at"].isoformat() if r["started_at"] else None})
    return {"users_active": sum(1 for u in users if u["is_active"]),
            "users_no_password": sum(1 for u in users if not u["has_password"]),
            "users_locked": sum(1 for u in users if u["locked"]),
            "runs_today": len(today), "errors_today": sum(1 for r in today if r["status"] == "failed"),
            "cost_today_inr": round(sum(_num(r["cost_inr"]) for r in today), 2),
            "cost_14d_inr": round(sum(_num(r["cost_inr"]) for r in runs), 2),
            "runs_per_day": [{"day": _label(d, i in (0, 13)), **v}
                             for i, (d, v) in enumerate(per.items())],
            "users_by_role": [{"label": ROLE_LABELS.get(k, k), "count": n} for k, n in sorted(by_role.items(), key=lambda kv: -kv[1])],
            "last_runs": last}


BUILDERS = {"staff": staff, "accountant": accountant, "owner": owner, "admin": admin}


@router.get("/dashboard")
def dashboard(user: CurrentUser = Depends(current_user), repo: Repo = Depends(get_repo)) -> dict:
    return BUILDERS[user.role](Ctx(repo.conn), user)
