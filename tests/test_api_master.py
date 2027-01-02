"""Owner's master data (suppliers, payment settings) and the Excel exports (0.8.0)."""
from __future__ import annotations

import importlib
import sys
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("fastapi.testclient")
pytest.importorskip("jwt")
pytest.importorskip("bcrypt")

ROOT = Path(__file__).resolve().parents[1]
STRONG = "correct horse battery 42"
PATHS = (ROOT / "services" / "api", ROOT / "services" / "common", ROOT / "tests", ROOT / "tools")


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.setenv("JWT_SIGNING_KEY", "k" * 64)
    for p in PATHS:
        sys.path.insert(0, str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)
    main = importlib.import_module("app.main")
    from app import db, security, storage
    from fakes import FakeRepo, FakeStore
    from fastapi.testclient import TestClient
    from uc3common.books import masterdata

    calls = []
    monkeypatch.setattr(masterdata, "list_suppliers", lambda conn: [
        {"supplier_id": "CR-001", "name_en": "Fresh Farms", "iban": "AE070331234567890123456", "is_active": True,
         "bank_effective_from": date(2026, 1, 15), "bank_verified_on": date(2026, 1, 15), "open_invoices": 2}])
    monkeypatch.setattr(masterdata, "add_supplier", lambda conn, uid, d: calls.append(("add", uid, d["name_en"])) or "CR-026")
    monkeypatch.setattr(masterdata, "update_supplier", lambda conn, uid, sid, d: calls.append(("update", sid, d)) or
                        {"changed": sorted(d), "bank_changed": "iban" in d})
    monkeypatch.setattr(masterdata, "set_active", lambda conn, uid, sid, a: calls.append(("active", sid, a)))
    monkeypatch.setattr(masterdata, "payment_settings", lambda conn: {"cash_limit_aed": "150000", "payment_cycle": "weekly"})
    monkeypatch.setattr(masterdata, "save_payment_settings", lambda conn, uid, v: calls.append(("settings", v)) or v)
    security.signing_key.cache_clear()
    repo, store = FakeRepo(), FakeStore()
    store.outputs["outlet-01/2026-12/AP_IMPORT_outlet-01_2026-12.xlsx"] = b"x" * 10
    store.outputs["petty-cash/PETTY_CASH_2026-12.xlsx"] = b"y" * 5
    store.outputs["batches/B-2026-W52/v1/BANK_B-2026-W52_v1.csv"] = b"z"
    main.app.dependency_overrides[db.get_repo] = lambda: repo
    main.app.dependency_overrides[storage.get_store] = lambda: store
    client = TestClient(main.app)
    tokens = {}
    for uid, email in ((1, "staff.outlet01@uc3-demo.test"), (3, "accountant.a@uc3-demo.test"), (4, "owner@uc3-demo.test")):
        repo.set_password(uid, security.hash_password(STRONG))
        r = client.post("/auth/login", json={"email": email, "password": STRONG})
        tokens[email.split("@")[0].split(".")[0]] = {"Authorization": f"Bearer {r.json()['token']}"}
    yield client, calls, tokens
    main.app.dependency_overrides.clear()
    for p in PATHS:
        sys.path.remove(str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)


def test_suppliers_owner_edits_others_read(api):
    client, calls, t = api
    assert client.get("/master/suppliers", headers=t["staff"]).status_code == 403
    acc = client.get("/master/suppliers", headers=t["accountant"]).json()
    assert acc["can_edit"] is False and acc["suppliers"][0]["iban"] == "…3456" and acc["suppliers"][0]["bank_confirmed"]
    assert client.get("/master/suppliers", headers=t["owner"]).json()["suppliers"][0]["iban"].startswith("AE07")
    body = {"name_en": "New Co", "name_ar": "شركة", "category": "dairy", "trn": "100000000000003", "terms_text": "Net 30",
            "bank_name": "B", "account_name": "New Co", "iban": "AE070331234567890123456", "bic": "EBILAEAD"}
    assert client.post("/master/suppliers", headers=t["accountant"], json=body).status_code == 403
    assert client.post("/master/suppliers", headers=t["owner"], json=body).json() == {"supplier_id": "CR-026"}
    r = client.put("/master/suppliers/CR-001", headers=t["owner"], json={"iban": "AE070331234567890123456"})
    assert r.json()["bank_changed"] is True
    assert client.post("/master/suppliers/CR-001/active", headers=t["owner"], json={"active": False}).status_code == 200
    assert ("active", "CR-001", False) in calls


def test_payment_settings_owner_only(api):
    client, calls, t = api
    assert client.get("/master/payment-settings", headers=t["accountant"]).json()["can_edit"] is False
    assert client.put("/master/payment-settings", headers=t["accountant"], json={"payment_cycle": "monthly"}).status_code == 403
    r = client.put("/master/payment-settings", headers=t["owner"], json={"payment_cycle": "monthly", "payment_month_day": "25"})
    assert r.status_code == 200 and ("settings", {"payment_cycle": "monthly", "payment_month_day": "25"}) in calls


def test_exports_list_and_download(api):
    client, _, t = api
    assert client.get("/exports", headers=t["staff"]).status_code == 403
    rows = client.get("/exports", headers=t["accountant"]).json()
    assert {r["kind"] for r in rows} == {"ap_import", "petty_cash"} and all(r["month"] == "2026-12" for r in rows)
    ok = client.get("/exports/file", params={"path": "petty-cash/PETTY_CASH_2026-12.xlsx"}, headers=t["owner"])
    assert ok.status_code == 200 and ok.content == b"y" * 5
    for bad in ("batches/B-2026-W52/v1/BANK_B-2026-W52_v1.csv", "../documents/x.pdf", "outlet-01/2026-12/AP_IMPORT_outlet-02_2026-12.xlsx"):
        assert client.get("/exports/file", params={"path": bad}, headers=t["owner"]).status_code == 404


class _Cur:
    def __init__(self, rows):
        self.rows = rows
        self.description = [("setting_key",), ("value",)]
        self.sql = []

    def execute(self, sql, *p):
        self.sql.append((sql, p))
        return self

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return (0,)


class _Conn:
    def __init__(self, rows=()):
        self.cur = _Cur(list(rows))

    def cursor(self):
        return self.cur


def test_masterdata_validation_and_settings():
    sys.path.insert(0, str(ROOT / "services" / "common"))
    from uc3common.books import masterdata
    from uc3common.books.base import Refused

    with pytest.raises(Refused, match="15 digits"):
        masterdata._validate({"trn": "123"}, _Conn(), "CR-001")
    with pytest.raises(Refused, match="IBAN"):
        masterdata._validate({"iban": "AE000000000000000000000"}, _Conn(), "CR-001")
    masterdata._validate({"iban": "AE070331234567890123456", "bic": "EBILAEAD"}, _Conn(), "CR-001")
    conn = _Conn([("cash_limit_aed", "150000"), ("payment_cycle", "weekly")])
    with pytest.raises(Refused):
        masterdata.save_payment_settings(conn, 4, {"payment_cycle": "daily"})
    changed = masterdata.save_payment_settings(conn, 4, {"payment_cycle": "monthly", "payment_month_day": "20"})
    assert changed == {"payment_cycle": "monthly", "payment_month_day": "20"}
    assert any("MERGE core.settings" in sql for sql, _ in conn.cur.sql)


def test_payment_cycle_days():
    sys.path.insert(0, str(ROOT / "services" / "worker"))
    from datetime import datetime, timezone

    from uc3jobs.followup.reminders import is_run_day

    mon = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
    assert is_run_day(mon, {}) and not is_run_day(mon.replace(hour=4), {})
    assert not is_run_day(mon, {"payment_cycle": "monthly", "payment_month_day": "25"})
    assert is_run_day(mon.replace(day=25), {"payment_cycle": "monthly", "payment_month_day": "25"})
    assert is_run_day(mon.replace(day=24), {"payment_weekday": "3"})
