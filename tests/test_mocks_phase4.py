"""Mock accounting and mock stock (Phase 4): routes, exact money, GRN grouping. No database needed."""
from __future__ import annotations

import importlib
import sys
from decimal import Decimal
from pathlib import Path

import pytest

pytest.importorskip("fastapi.testclient")
ROOT = Path(__file__).resolve().parents[1]


class FakeCursor:
    def __init__(self, rows, cols):
        self._rows, self.description = rows, [(c,) for c in cols]

    def execute(self, sql, *params):
        self.sql, self.params = sql, params

    def fetchall(self):
        return self._rows


@pytest.fixture()
def mock_app(monkeypatch):
    monkeypatch.setenv("SERVICE_NAME", "local")
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    for p in (ROOT / "services" / "mock", ROOT / "services" / "common"):
        sys.path.insert(0, str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)
    main = importlib.import_module("app.main")
    from app import repo as repo_mod
    from fastapi.testclient import TestClient

    class Fake:
        def suppliers(self):
            return [{"supplier_id": "CR-001", "name_en": "Fresh Farms Vegetables LLC"}]

        def supplier(self, sid):
            return {"supplier_id": sid, "aliases": ["Fresh Farms"]} if sid == "CR-001" else None

        def supplier_by_trn(self, trn):
            return self.supplier("CR-001") if trn == "100089615131033" else None

        def match_name(self, name):
            return [{"supplier_id": "CR-001"}] if name.lower() == "fresh farms" else []

        def invoices(self, sid, only_open):
            return [{"invoice_id": 1, "total": "105.00", "status": "open"}] if only_open else []

        def invoice_by_number(self, sid, n):
            return []

        def payments(self, sid):
            return []

        def grns(self, *a):
            return [{"grn_number": "GRN-MAR-00001", "lines": []}]

    main.app.dependency_overrides[repo_mod.get_repo] = lambda: Fake()
    yield TestClient(main.app), repo_mod
    main.app.dependency_overrides.clear()
    for p in (ROOT / "services" / "mock", ROOT / "services" / "common"):
        sys.path.remove(str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)


def test_accounting_routes(mock_app):
    client, _ = mock_app
    assert client.get("/suppliers").json()[0]["supplier_id"] == "CR-001"
    assert client.get("/suppliers/CR-001").json()["aliases"] == ["Fresh Farms"]
    assert client.get("/suppliers/CR-999").status_code == 404
    assert client.get("/suppliers/match?name=FRESH FARMS").json() == [{"supplier_id": "CR-001"}]
    assert client.get("/suppliers/by-trn/12").status_code == 400
    assert client.get("/suppliers/by-trn/100089615131033").json()["supplier_id"] == "CR-001"
    assert client.get("/suppliers/CR-001/invoices").json()[0]["total"] == "105.00"
    assert client.get("/suppliers/CR-001/invoices?status=nope").status_code == 422


def test_stock_routes(mock_app):
    client, _ = mock_app
    assert client.get("/grns").status_code == 400
    assert client.get("/grns?supplier_id=CR-001&from=2026-12-01").status_code == 200
    assert client.get("/grns?supplier_id=CR-001&from=01-12-2026").status_code == 422


def test_money_stays_exact_and_grns_group(mock_app):
    _, repo_mod = mock_app
    repo = repo_mod.MockRepo(type("C", (), {"cursor": lambda self: FakeCursor(
        [("GRN-MAR-00001", 1, Decimal("12.5000")), ("GRN-MAR-00001", 2, Decimal("3.1000"))],
        ["grn_number", "line_no", "agreed_unit_price"])})())
    rows = repo.rows("SELECT 1")
    assert rows[0]["agreed_unit_price"] == "12.5000"
    lines = [{"grn_number": "G1", "outlet_id": "outlet-01", "supplier_id": "CR-001", "received_date": "2026-12-01",
              "kind": "delivery", "delivery_note_no": None, "supplier_invoice_ref": None, "received_by": "x",
              "line_no": n, "item_description": "Tomatoes", "quantity": "5.000"} for n in (1, 2)]
    grouped = repo_mod.group_grns(lines)
    assert len(grouped) == 1 and [l["line_no"] for l in grouped[0]["lines"]] == [1, 2]


def test_each_app_serves_only_its_system(monkeypatch):
    monkeypatch.setenv("SERVICE_NAME", "mock-stock")
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    for p in (ROOT / "services" / "mock", ROOT / "services" / "common"):
        sys.path.insert(0, str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.") or m.startswith("uc3common")]:
        sys.modules.pop(m)
    try:
        main = importlib.import_module("app.main")
        paths = set(main.app.openapi()["paths"])
        assert "/grns" in paths and "/suppliers" not in paths
    finally:
        for p in (ROOT / "services" / "mock", ROOT / "services" / "common"):
            sys.path.remove(str(p))
        for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
            sys.modules.pop(m)
