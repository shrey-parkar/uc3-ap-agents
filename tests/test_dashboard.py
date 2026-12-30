"""GET /dashboard builders: each role's numbers from sample rows (the SQL is checked in test_books_sql.py)."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for p in ("services/common", "services/api"):
    sys.path.insert(0, str(ROOT / p))

from app import dashboard as D  # noqa: E402

NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)          # Monday 10:00 UAE
TODAY = date(2026, 12, 21)


class Cur:
    def __init__(self, answers):
        self.answers, self.rows, self.description = answers, [], None

    def execute(self, sql, *params):
        cols, rows = self.answers.get(sql, ([], []))
        self.description = [(c,) for c in cols]
        self.rows = rows
        return self

    def fetchall(self):
        return self.rows


class Conn:
    def __init__(self, answers):
        self.answers = answers

    def cursor(self):
        return Cur(self.answers)


def t(day, hour=6):
    return datetime(2026, 12, day, hour, 0)


PAY_COLS = ["invoice_id", "supplier_id", "name_en", "due_date", "open_amount"]
PAYABLES = [(1, "CR-001", "Fresh Farms", date(2026, 12, 10), Decimal("1000.00")),   # 11 days late
            (2, "CR-001", "Fresh Farms", date(2026, 12, 24), Decimal("500.00")),
            (3, "CR-002", "Gulf Meat", date(2026, 10, 1), Decimal("200.00")),       # 81 days late
            (4, "CR-002", "Gulf Meat", date(2027, 1, 20), Decimal("300.00"))]
RUN = (["batch_version_id", "batch_code", "version_no", "status", "total_amount", "supplier_count", "pay_line_count", "downloaded_at"],
       [(7, "B-2026-W52", 1, "pending_approval", Decimal("1500.00"), 1, 2, None)])
COMMON = {
    D.SQL_OPEN_PAYABLES: (PAY_COLS, PAYABLES),
    D.SQL_OPEN_ITEMS: (["flag_code", "blocks_payment", "n"], [("TOTAL_MISMATCH", True, 3), ("LOW_CONFIDENCE_FIELD", False, 2)]),
    D.SQL_LATEST_RUN: RUN,
    D.SQL_RUN_APPROVERS: (["user_id"], [(3,)]),
    D.SQL_RUN_MIX: (["line_type", "n", "amount"], [("pay", 2, Decimal("1500.00")), ("deferred", 1, Decimal("840.00"))]),
    D.SQL_SETTINGS: (["setting_key", "value"], [("cash_limit_aed", "150000.00"), ("payment_pay_until_days", "7"), ("unused", "400")]),
}


def ctx(extra):
    return D.Ctx(Conn({**COMMON, **extra}), now=NOW)


def user(role, uid=3, outlet=None):
    return SimpleNamespace(role=role, user_id=uid, outlet_id=outlet)


def test_staff():
    files = [("F-1", "a.pdf", "accepted", "done", t(21)), ("F-2", "b.pdf", "accepted", "queued", t(20)),
             ("F-3", "c.txt", "rejected", None, t(19)), ("F-4", "d.pdf", "cross_outlet_copy", "processing", t(15))]
    cols = ["file_code", "original_name", "gate_status", "processing_status", "created_at"]
    out = D.staff(ctx({D.SQL_OUTLET_NAME: (["name_en"], [("Marina",)]), D.SQL_STAFF_FILES: (cols, files),
                       D.SQL_STAFF_RECENT: (cols, files[:2])}), user("staff", 1, "outlet-01"))
    assert out["outlet"]["name"] == "Marina"
    assert out["week"] == {"uploaded": 3, "done": 1, "in_progress": 2, "rejected": 1}
    assert [d["day"] for d in out["per_day"]][-1] == "Mon" and sum(d["count"] for d in out["per_day"]) == 3
    json.dumps(out)


def test_accountant():
    docs = [("extracted", t(21)), ("needs_review", t(21)), ("extracted", t(18)), ("processing", t(21))]
    out = D.accountant(ctx({D.SQL_BOOKED_SINCE: (["n", "amount"], [(4, Decimal("2000"))]),
                            D.SQL_DOCS_SINCE: (["status", "created_at"], docs)}), user("accountant"))
    assert out["open_items"] == 5 and out["blocking"] == 3 and out["items_by_flag"][0] == {"flag": "TOTAL_MISMATCH", "count": 3}
    assert out["due_7d_count"] == 3 and Decimal(out["due_7d_amount"]) == Decimal("1700.00")
    ages = {a["bucket"]: a for a in out["ageing"]}
    assert ages["Not due yet"]["count"] == 2 and ages["1–30 days overdue"]["count"] == 1 and ages["Over 60 days"]["count"] == 1
    assert out["clean_rate"] == 67 and out["processed_per_day"][-1] == {"day": "21 Dec", "clean": 1, "flagged": 1}
    assert out["run"]["i_approved"] is True and out["run"]["approval_count"] == 1
    json.dumps(out)


def test_owner():
    out = D.owner(ctx({D.SQL_PAID_SINCE: (["n", "amount"], [(5, Decimal("9000"))]),
                       D.SQL_RUNS_SINCE: (["agent", "status", "cost_inr", "started_at"], [("invoice_agent", "succeeded", Decimal("4.5"), t(21))]),
                       D.SQL_BOOKED_BY_OUTLET: (["outlet_id", "name_en", "amount"], [("outlet-01", "Marina", Decimal("700"))])}),
                user("owner", 4))
    assert Decimal(out["payable_week"]) == Decimal("1700.00")           # overdue + due within 7 days
    assert Decimal(out["overdue_amount"]) == Decimal("1200.00") and out["overdue_count"] == 2
    assert out["cash_limit"] == "150000.00" and "ai_cap_inr" not in out and out["ai_cost_today_inr"] == 4.5
    assert out["due_by_week"][0]["week"] == "W52" and out["due_by_week"][0]["amount"] == 1700.0
    assert out["top_suppliers"][0]["supplier_id"] == "CR-001" and out["open_suppliers"] == 2
    assert out["items_by_flag"][0] == {"flag": "TOTAL_MISMATCH", "count": 3}
    assert out["run"]["mix"]["deferred"] == {"count": 1, "amount": "840.00"}
    json.dumps(out)


def test_admin():
    users = [("staff", True, 1, 0), ("staff", True, 0, 0), ("accountant", True, 1, 1), ("owner", False, 1, 0)]
    runs = [("invoice_agent", "succeeded", Decimal("2"), t(21)), ("invoice_agent", "failed", Decimal("0.4"), t(21)),
            ("payment_agent", "succeeded", Decimal("10"), t(17))]
    last = [(9, "invoice_agent", "failed", Decimal("0.4"), t(21), "model busy", "F-9", None, None)]
    out = D.admin(ctx({D.SQL_USERS: (["role", "is_active", "has_password", "locked"], users),
                       D.SQL_RUNS_SINCE: (["agent", "status", "cost_inr", "started_at"], runs),
                       D.SQL_LAST_RUNS: (["run_id", "agent", "status", "cost_inr", "started_at", "error_text", "file_code", "batch_code", "version_no"], last)}),
                user("admin", 5))
    assert out["users_active"] == 3 and out["users_no_password"] == 1 and out["users_locked"] == 1
    assert out["runs_today"] == 2 and out["errors_today"] == 1 and out["cost_today_inr"] == 2.4
    assert out["last_runs"][0]["agent"] == "Invoice Agent" and "model busy" in out["last_runs"][0]["note"]
    assert out["users_by_role"][0] == {"label": "Outlet staff", "count": 2}
    json.dumps(out)
