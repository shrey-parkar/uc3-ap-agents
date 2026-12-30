"""0.9.0: format repairs, the supplier-name guard, calc_many, labels, and the account flows
(first sign-in, forgot password with a code, deactivated accounts, admin-created staff)."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "services" / "worker", ROOT / "services" / "common"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


# ---------------------------------------------------------------- extraction format repairs

def _answer(lines, working=True):
    a = {"extraction": {"amounts": {"subtotal": "1,740.00", "vat": "", "total": "1827.00"}, "lines": lines},
         "suspicious_text": ""}
    if working:
        a["working"] = {"computed_subtotal": "1740.00", "computed_vat": "87.00", "computed_total": "1827.00", "steps": []}
    return a


def test_clean_blanks_units_and_percentages():
    from uc3jobs.invoice.prompts import clean_extract_answer

    out = clean_extract_answer(_answer([
        {"description": "Hammour", "quantity": "9 kg", "unit_price": "", "amount": "1,200.5", "vat_rate": "5%"},
        {"description": "Ice", "quantity": "", "unit_price": "12", "amount": "540", "vat_rate": ""}]))
    ext = out["extraction"]
    assert ext["amounts"]["subtotal"] == "1740.00" and ext["amounts"]["vat"] is None
    l1, l2 = ext["lines"]
    assert l1["quantity"] == "9" and l1["unit"] == "kg" and l1["unit_price"] is None
    assert l1["amount"] == "1200.50" and l1["vat_rate"] == "0.05"
    assert l2["quantity"] is None and l2["vat_rate"] is None
    assert out["suspicious_text"] is None


def test_clean_adds_missing_working_without_inventing_numbers():
    from uc3jobs.invoice.prompts import clean_extract_answer

    out = clean_extract_answer(_answer([], working=False))
    assert out["working"] == {"computed_subtotal": None, "computed_vat": None, "computed_total": None, "steps": []}


def test_cleaned_answer_passes_the_schema():
    jsonschema = pytest.importorskip("jsonschema")
    from uc3jobs.invoice import prompts

    schema = prompts.extract_answer_schema()
    raw = {"extraction": {}, "suspicious_text": None}
    try:
        jsonschema.validate(prompts.clean_extract_answer(raw), schema)
    except jsonschema.ValidationError as exc:  # an empty extraction may still miss required fields
        assert "working" not in str(exc.message)


def test_null_line_rate_uses_standard_vat_in_amount_check():
    from decimal import Decimal

    from uc3jobs.invoice.validate import check_amounts

    ext = {"lines": [{"amount": "100.00", "vat_rate": None}], "amounts": {"subtotal": "100.00", "vat": "5.00",
                                                                           "total": "105.00"}}
    flags, _ = check_amounts(ext, None, Decimal("0.05"), Decimal("0.05"))
    assert not [f for f in flags if f.code.startswith("VAT")]


# ---------------------------------------------------------------- supplier name guard

def test_name_concern():
    from uc3jobs.invoice.match import name_concern

    cands = [{"supplier_id": "CR-0001", "trn_matches": True, "spelling_score": 0.92},
             {"supplier_id": "CR-0002", "trn_matches": True, "spelling_score": 0.2}]
    assert name_concern({"supplier_id": "CR-0001", "same_company": True}, cands) is None
    assert "different business name" in name_concern({"supplier_id": "CR-0001", "same_company": False}, cands)
    assert "far from every known spelling" in name_concern({"supplier_id": "CR-0002", "same_company": None}, cands)
    assert name_concern({"supplier_id": None}, cands) is None


def test_new_flags_are_configured():
    import json

    for path in (ROOT / "services" / "common" / "uc3common" / "flags.json",):
        if not path.exists():
            continue
        flags = json.loads(path.read_text(encoding="utf-8"))
        flags = flags.get("flags", flags)
        names = set(flags) if isinstance(flags, dict) else {f.get("code") for f in flags}
        for code in ("SUPPLIER_NAME_MISMATCH", "NOT_ADDRESSED_TO_COMPANY", "SUPPLIER_REQUESTED"):
            assert code in names, code


# ---------------------------------------------------------------- tools and labels

def test_calc_many():
    from uc3jobs.tools import calc_many

    out = calc_many(["12.5 * 4", "100 + 5"])
    assert [o["result"] for o in out] == [calc_value(o) for o in out]
    with pytest.raises(ValueError):
        calc_many([])
    with pytest.raises(ValueError):
        calc_many(["1"] * 61)


def calc_value(o):
    from uc3jobs.tools import calc
    return calc(o["expression"])


def test_labels():
    from datetime import date

    from uc3common import labels

    assert labels.date_text(date(2026, 12, 23)) == "23-Dec-2026"
    assert labels.date_text("2026-12-23") == "23-Dec-2026"
    assert labels.date_text(None) == ""
    text = labels.humanise("held because of UNKNOWN_SUPPLIER")
    assert "UNKNOWN_SUPPLIER" not in text and text[0].isupper()


def test_email_html_is_escaped():
    from uc3common import mailfmt

    html, text = mailfmt.render("Title", [mailfmt.para("<script>x</script> & co"),
                                          mailfmt.table(["A"], [["<b>"]])])
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "& co" in text


# ---------------------------------------------------------------- account flows (API, in-memory fakes)

pytest.importorskip("fastapi.testclient")
pytest.importorskip("bcrypt")
pytest.importorskip("jwt")
STRONG = "correct horse battery 42"
NEWER = "another horse battery 77"


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.setenv("JWT_SIGNING_KEY", "k" * 64)
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    paths = [ROOT / "services" / "api", ROOT / "tests"]
    for p in paths:
        sys.path.insert(0, str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)
    main = importlib.import_module("app.main")
    from app import db, security, storage
    from fakes import FakeRepo, FakeStore
    from fastapi.testclient import TestClient

    from uc3common import mail

    sent = []
    monkeypatch.setattr(mail, "send", lambda settings, to, subject, text, **kw: sent.append((to, subject, text)) or "id")
    security.signing_key.cache_clear()
    repo = FakeRepo()
    main.app.dependency_overrides[db.get_repo] = lambda: repo
    main.app.dependency_overrides[storage.get_store] = lambda: FakeStore()
    yield TestClient(main.app), repo, security, sent
    main.app.dependency_overrides.clear()
    for p in paths:
        sys.path.remove(str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)


def _login(client, email, pw=STRONG):
    return client.post("/auth/login", json={"email": email, "password": pw})


def _h(r):
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _admin(client, repo, security):
    repo.set_password(5, security.hash_password(STRONG))
    return _h(_login(client, "admin@uc3-demo.test"))


def test_first_sign_in_must_change_password(api):
    client, repo, security, _ = api
    admin = _admin(client, repo, security)
    assert client.post("/admin/users/1/password", headers=admin, json={"password": STRONG}).status_code == 200
    r = _login(client, "staff.outlet01@uc3-demo.test")
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
    h = _h(r)
    assert client.get("/auth/me", headers=h).status_code == 200
    blocked = client.get("/outlets", headers=h)
    assert blocked.status_code == 403 and "set your own password" in blocked.json()["detail"]
    same = client.post("/auth/password", headers=h, json={"current_password": STRONG, "new_password": STRONG})
    assert same.status_code == 400
    ok = client.post("/auth/password", headers=h, json={"current_password": STRONG, "new_password": NEWER})
    assert ok.status_code == 200
    assert repo.users[1]["password_changed_at"] is not None


def test_deactivated_account_gets_its_own_message(api):
    client, repo, security, _ = api
    repo.set_password(1, security.hash_password(STRONG))
    repo.set_active(1, False)
    r = _login(client, "staff.outlet01@uc3-demo.test")
    assert r.status_code == 403 and "deactivated" in r.json()["detail"].lower()
    wrong = _login(client, "staff.outlet01@uc3-demo.test", "not the password at all")
    assert wrong.status_code == 401 and "incorrect" in wrong.json()["detail"]  # nothing leaks without the password
    assert client.post("/auth/forgot", json={"email": "staff.outlet01@uc3-demo.test"}).status_code == 403


def test_forgot_password_code_flow(api, monkeypatch):
    client, repo, security, sent = api
    repo.set_password(3, security.hash_password(STRONG))
    from app import routes

    codes = iter(["123456", "654321"])
    monkeypatch.setattr("secrets.randbelow", lambda n: int(next(codes)))
    r = client.post("/auth/forgot", json={"email": "accountant.a@uc3-demo.test"})
    assert r.status_code == 200 and sent and "123456" in sent[-1][2]
    assert "123456" not in str(repo.events)  # only a keyed hash is stored
    # unknown email: same reply, no email
    n = len(sent)
    assert client.post("/auth/forgot", json={"email": "nobody@uc3-demo.test"}).json()["message"] == routes.SENT_REPLY
    assert len(sent) == n
    bad = client.post("/auth/reset", json={"email": "accountant.a@uc3-demo.test", "code": "000000", "new_password": NEWER})
    assert bad.status_code == 400
    good = client.post("/auth/reset", json={"email": "accountant.a@uc3-demo.test", "code": "123456", "new_password": NEWER})
    assert good.status_code == 200
    assert _login(client, "accountant.a@uc3-demo.test", NEWER).status_code == 200
    again = client.post("/auth/reset", json={"email": "accountant.a@uc3-demo.test", "code": "123456", "new_password": STRONG})
    assert again.status_code == 400  # a code works once


def test_reset_code_locks_after_five_wrong_tries(api, monkeypatch):
    client, repo, security, _ = api
    repo.set_password(3, security.hash_password(STRONG))
    monkeypatch.setattr("secrets.randbelow", lambda n: 111111)
    client.post("/auth/forgot", json={"email": "accountant.a@uc3-demo.test"})
    for _ in range(5):
        assert client.post("/auth/reset", json={"email": "accountant.a@uc3-demo.test", "code": "999999",
                                                "new_password": NEWER}).status_code == 400
    last = client.post("/auth/reset", json={"email": "accountant.a@uc3-demo.test", "code": "111111", "new_password": NEWER})
    assert last.status_code == 429


def test_admin_creates_outlet_staff_only(api):
    client, repo, security, _ = api
    admin = _admin(client, repo, security)
    r = client.post("/admin/users", headers=admin, json={"full_name": "Noura Al Qasimi", "email": "noura@uc3-demo.test",
                                                         "outlet_id": "outlet-02", "password": STRONG})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    assert body["role"] == "staff" and body["must_change_password"] is True
    dup = client.post("/admin/users", headers=admin, json={"full_name": "Someone", "email": "noura@uc3-demo.test",
                                                           "outlet_id": "outlet-02", "password": STRONG})
    assert dup.status_code in (400, 409)
    edit = client.put(f"/admin/users/{body['user_id']}", headers=admin, json={"full_name": "Noura Al Qasimi Jr"})
    assert edit.status_code == 200 and repo.users[body["user_id"]]["full_name"] == "Noura Al Qasimi Jr"
    staff = _h(_login(client, "noura@uc3-demo.test"))
    assert client.post("/admin/users", headers=staff, json={"full_name": "X Y", "email": "x@uc3-demo.test",
                                                            "outlet_id": "outlet-01", "password": STRONG}).status_code == 403


def test_notifications_history_and_audit(api):
    from datetime import date, datetime

    client, repo, security, _ = api
    repo.set_password(4, security.hash_password(STRONG))   # owner
    owner = _h(_login(client, "owner@uc3-demo.test"))
    repo.users[4]["password_changed_at"] = datetime(2026, 12, 1)

    def rows(sql, *params):
        if "FROM workflow.batch_versions v" in sql:
            return [{"batch_version_id": 7, "batch_code": "B-2026-W52", "version_no": 2, "status": "archived",
                     "trigger_kind": "rejection", "run_date": date(2026, 12, 21), "pay_until": date(2026, 12, 28),
                     "total_amount": "1500.00", "supplier_count": 2, "pay_line_count": 3,
                     "created_at": datetime(2026, 12, 21, 9), "submitted_at": None, "downloaded_at": None,
                     "marked_paid_at": datetime(2026, 12, 22, 10), "archived_at": None, "bank_reference": "ENBD-1",
                     "value_date": date(2026, 12, 22), "requested_by_name": None, "paid_by_name": "Owner",
                     "approved_by": "Accountant A, Accountant B", "reject_reason": None}]
        if "FROM audit.audit_events a LEFT JOIN" in sql:
            return [{"event_id": 10, "occurred_at": datetime(2026, 12, 22, 10), "actor_type": "user", "actor_id": "3",
                     "actor_name": "Accountant A", "actor_role": "accountant", "action": "approval.recorded",
                     "entity": "batch_version", "entity_id": "7", "outcome": "ok",
                     "new_json": '{"slot": 1, "bank_file_sha256": "abc"}'}]
        if "FROM agent.agent_runs" in sql:
            return [{"run_id": 1, "agent": "invoice_agent", "status": "succeeded", "started_at": datetime(2026, 12, 22, 9),
                     "finished_at": datetime(2026, 12, 22, 9, 1), "tokens_in": 1000, "tokens_out": 200, "di_pages": 2,
                     "cost_inr": 1.25, "file_code": "F-1", "original_name": "inv.pdf"}]
        return []

    repo.rows = rows
    h = client.get("/batches/history?year=2026&month=12", headers=owner)
    assert h.status_code == 200, h.text
    body = h.json()
    assert body["summary"] == {"runs": 1, "versions": 1, "paid_runs": 1, "paid_total": "1500.00"}
    assert client.get("/batches/history?year=2026&month=13", headers=owner).status_code == 400
    a = client.get("/audit?year=2026&week=52", headers=owner)
    assert a.status_code == 200, a.text
    ev = a.json()["events"][0]
    assert ev["action"] == "Approved a payment run" and "sha256" not in ev["details"] and ev["result"] == "Done"
    assert a.json()["total_cost_inr"] == 1.25 and a.json()["agent_runs"][0]["seconds"] == 60
    assert client.get("/audit?year=2026&week=60", headers=owner).status_code == 400
    x = client.get("/audit/export?year=2026&month=12", headers=owner)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    staff_ok = client.get("/notifications", headers=owner)
    assert staff_ok.status_code == 200


def test_request_changes_only_touches_lines_of_this_run(monkeypatch):
    from uc3common.books import approvals, base

    class Cur:
        description = [("batch_version_id",), ("batch_code",), ("version_no",), ("status",)]

        def execute(self, sql, *p):
            self.sql = sql
            return self

        def fetchone(self):
            return (7, "B-2026-W52", 1, "pending_approval")

        def fetchall(self):
            return [(1, "pay"), (2, "pay"), (3, "deferred"), (4, "excluded")]

    conn = type("C", (), {"cursor": lambda self: Cur()})()
    done = []
    monkeypatch.setattr(approvals, "reject", lambda c, vid, uid, reason: done.append(("reject", vid)))
    monkeypatch.setattr(base, "audit", lambda c, *a, **kw: done.append((a[2], kw["new"])))
    with pytest.raises(base.Refused):
        approvals.request_changes(conn, 7, 3, "Supplier asked us to hold this one", [], [])
    with pytest.raises(base.Refused):
        approvals.request_changes(conn, 7, 3, "Supplier asked us to hold this one", [3], [])   # 3 is not paid
    with pytest.raises(base.Refused):
        approvals.request_changes(conn, 7, 3, "Supplier asked us to hold this one", [], [1])   # 1 is already paid
    out = approvals.request_changes(conn, 7, 3, "Supplier asked us to hold this one", [2], [4])
    assert out == {"batch_code": "B-2026-W52", "drop": [2], "add": [4]}
    assert done[0] == ("reject", 7) and done[1][0] == "batch.changes_requested" and done[1][1]["drop"] == [2]


def test_invoice_pass_asks_the_queue_sdk_for_a_valid_page(monkeypatch):
    """0.9.0 hotfix: the Azure SDK refuses max_messages < messages_per_page (it failed every pass on a laptop)."""
    import azure.storage.queue as aq
    import uc3common.auth as auth
    import uc3jobs.runctx as runctx
    from uc3jobs import invoice

    calls = []

    class FakeQueue:
        def __init__(self, *a, **kw):
            pass

        def receive_messages(self, messages_per_page=None, visibility_timeout=None, max_messages=None, **kw):
            if max_messages is not None and messages_per_page is not None and max_messages < messages_per_page:
                raise ValueError("max_messages must be greater or equal to messages_per_page")
            calls.append((messages_per_page, max_messages))
            return []

    monkeypatch.setattr(aq, "QueueClient", FakeQueue)
    monkeypatch.setattr(auth, "storage_credential", lambda *a: None)
    monkeypatch.setattr(runctx, "BlobStore", lambda s: None)
    monkeypatch.setattr(invoice, "refresh_exports", lambda *a, **kw: 0, raising=False)
    settings = type("S", (), {"storage_account": "x", "queue_url": "https://x", "queue_name": "q"})()
    try:
        invoice.run(settings)
    except Exception as exc:   # anything after the receive (SQL for export refresh) is out of scope here
        assert "max_messages" not in str(exc)
    assert calls and calls[0][1] >= calls[0][0]


def _statement_answer():
    """The shape the model gave for a real 2-page statement of account (Al Fajr Bread, 27 Dec test)."""
    return {
        "extraction": {
            "schema_version": "1.0", "category": "supplier_statement",
            "supplier": {"name_as_printed": "Al Fajr Bread Factory LLC", "trn": "100653088477893",
                         "bank_iban_on_document": "AE479040984376962870320"},
            "document": {"number": "SOA-025-2612", "date": "2026-12-10", "currency": "AED",
                         "statement_period": {"from": "2026-11-01", "to": "2026-12-10"}},
            "amounts": {"subtotal": None, "vat": "", "total": "15,555.63", "opening_balance": "1,274.56",
                        "closing_balance": "AED 15,555.63"},
            "lines": [],
            "statement_lines": [
                {"date": "2026-11-03", "type": "invoice", "reference": "AFB689", "debit": "864.38", "credit": "",
                 "running_balance": "2,138.94"},
                {"date": "2026-11-03", "type": "payment", "reference": "PMT-00028", "debit": None, "credit": "1,274.56",
                 "running_balance": "864.38"},
                {"date": "2026-12-10", "type": "invoice", "reference": "AFB856", "debit": "887.47", "credit": "0",
                 "running_balance": "15,555.63"}],
            "field_confidence": {"amounts.total": 0.97, "amounts.vat": None},
            "evidence": {"amounts.total": {"text": "15,555.63", "page": 2}, "amounts.vat": None}},
        "working": {"computed_subtotal": None, "computed_vat": None, "computed_total": "15555.63", "steps": []},
        "suspicious_text": None}


def test_statement_answer_is_repaired_into_the_schema():
    """Hotfix: statements failed 4 times on null subtotal/VAT, '15,555.63' balances and empty evidence."""
    jsonschema = pytest.importorskip("jsonschema")
    from uc3jobs.invoice import prompts

    out = prompts.clean_extract_answer(_statement_answer())
    jsonschema.validate(out, prompts.extract_answer_schema())
    ext = out["extraction"]
    assert ext["amounts"]["subtotal"] is None and ext["amounts"]["vat"] is None
    assert ext["amounts"]["total"] == "15555.63" and ext["amounts"]["closing_balance"] == "15555.63"
    sl = ext["statement_lines"]
    assert sl[0]["running_balance"] == "2138.94" and sl[0]["credit"] is None
    assert sl[1]["debit"] is None and sl[1]["credit"] == "1274.56" and sl[2]["credit"] == "0.00"
    assert "amounts.vat" not in ext["evidence"] and "amounts.vat" not in ext["field_confidence"]


def test_accounting_negatives_and_currency_text():
    from uc3jobs.invoice.prompts import _num

    assert _num("(1,234.5)", 2)[0] == "-1234.50"
    assert _num("AED 15,555.63", 2)[0] == "15555.63"
    assert _num("n/a", 2)[0] is None


def test_invoice_without_a_total_still_goes_to_review():
    """Allowing null amounts in the answer must not let an unpriced invoice through: node 4 flags it."""
    from datetime import date
    from decimal import Decimal

    from uc3jobs.invoice import validate

    ext = {"category": "supplier_invoice", "supplier": {"name_as_printed": "X"}, "document": {"number": "1",
           "date": "2026-12-01", "currency": "AED"}, "amounts": {"subtotal": None, "vat": None, "total": None}}
    flags = validate.check_fields(ext, "supplier_invoice", {}, Decimal("0.8"), date(2026, 12, 27), 365)
    assert any(f.code == "MISSING_REQUIRED_FIELD" and "amounts.total" in f.reason for f in flags)


def test_working_nested_inside_extraction_is_moved_up():
    """Hotfix 3: the model put `working` and `suspicious_text` inside `extraction` (statement, 27 Dec)."""
    jsonschema = pytest.importorskip("jsonschema")
    from uc3jobs.invoice import prompts

    a = _statement_answer()
    w = a.pop("working")
    a.pop("suspicious_text")
    a["extraction"]["working"] = w
    a["extraction"]["suspicious_text"] = "none"
    out = prompts.clean_extract_answer(a)
    jsonschema.validate(out, prompts.extract_answer_schema())
    assert out["working"]["computed_total"] == "15555.63" and out["suspicious_text"] == "none"
    assert "working" not in out["extraction"]


def test_invented_fields_are_removed_but_real_values_kept(caplog):
    jsonschema = pytest.importorskip("jsonschema")
    from uc3jobs.invoice import prompts

    a = _statement_answer()
    a["extraction"]["notes"] = "model chatter"
    a["extraction"]["supplier"]["phone"] = "04 000 0000"
    a["extraction"]["statement_lines"][0]["description"] = "Invoice"
    a["working"]["steps"] = "one long step"
    with caplog.at_level("WARNING"):
        out = prompts.clean_extract_answer(a)
    jsonschema.validate(out, prompts.extract_answer_schema())
    assert out["extraction"]["supplier"]["trn"] == "100653088477893"
    assert out["extraction"]["statement_lines"][0]["reference"] == "AFB689"
    assert "notes" in caplog.text and "supplier.phone" in caplog.text


def test_common_slips_dates_currency_row_types_numbers_as_text():
    jsonschema = pytest.importorskip("jsonschema")
    from uc3jobs.invoice import prompts

    a = _statement_answer()
    e = a["extraction"]
    e["document"]["date"] = "10-Dec-2026"
    e["document"]["currency"] = "Dhs"
    e["document"]["statement_period"] = {"from": "01/11/2026", "to": "10-Dec-26"}
    e["statement_lines"][0]["date"] = "03-Nov-26"
    e["statement_lines"][1]["type"] = "Payment received"
    e["field_confidence"]["document.date"] = "0.9"
    out = prompts.clean_extract_answer(a)
    jsonschema.validate(out, prompts.extract_answer_schema())
    d = out["extraction"]["document"]
    assert d["date"] == "2026-12-10" and d["currency"] == "AED"
    assert d["statement_period"] == {"from": "2026-11-01", "to": "2026-12-10"}
    assert out["extraction"]["statement_lines"][0]["date"] == "2026-11-03"
    assert out["extraction"]["statement_lines"][1]["type"] == "payment"
    assert out["extraction"]["field_confidence"]["document.date"] == 0.9
    assert prompts._date("31/02/2026") == "31/02/2026"   # impossible date: left for the model to fix


def test_fields_not_printed_are_not_low_confidence():
    """Hotfix 4: a statement was flagged 'not sure about subtotal (0.00), VAT (0.00)' although it prints neither,
    and the open flag held all of that supplier's payments."""
    from datetime import date
    from decimal import Decimal

    from uc3jobs.invoice import validate

    ext = {"category": "supplier_statement", "supplier": {"name_as_printed": "Al Fajr Bread Factory LLC"},
           "document": {"number": "SOA-025-2612", "date": "2026-12-10", "currency": "AED"},
           "amounts": {"subtotal": None, "vat": None, "total": "15555.63"}}
    conf = {"amounts.subtotal": 0.0, "amounts.vat": 0.0, "amounts.total": 0.97}
    flags = validate.check_fields(ext, "supplier_statement", conf, Decimal("0.85"), date(2026, 12, 27), 365)
    assert not [f for f in flags if f.code == "LOW_CONFIDENCE_FIELD"]
    conf["amounts.total"] = 0.5   # a printed figure the model is unsure of is still flagged
    flags = validate.check_fields(ext, "supplier_statement", conf, Decimal("0.85"), date(2026, 12, 27), 365)
    assert [f for f in flags if f.code == "LOW_CONFIDENCE_FIELD"][0].details["fields"] == {"amounts.total": 0.5}


def _sparkle(amounts_from="total"):
    """Sparkle Clean SC-2026-5051 (27 Dec test): Net and VAT-inclusive Total columns; printed VAT 57.03 is wrong."""
    rows = [("19", "32.16", "611.04", "641.59"), ("8", "66.54", "532.32", "558.94"), ("3", "94.12", "282.36", "296.48")]
    lines = [{"line_no": i + 1, "description": "x", "quantity": q, "unit_price": p,
              "amount": (t if amounts_from == "total" else n), "vat_rate": "0.05"} for i, (q, p, n, t) in enumerate(rows)]
    return {"lines": lines, "amounts": {"subtotal": "1425.72", "vat": "57.03", "total": "1482.75"}}


@pytest.mark.parametrize("source", ["total", "net"])
def test_vat_inclusive_line_column_is_recognised(source):
    """Hotfix 6: the line amounts were read from the Total (incl. VAT) column, so the agent said 'lines add to
    1497.01' and 'VAT should be 74.85'. The real problem on this invoice is only the VAT: 71.29, not 57.03."""
    from decimal import Decimal

    from uc3jobs.invoice import validate

    ext = _sparkle(source)
    working = ({"computed_subtotal": "1497.01", "computed_vat": "74.85", "computed_total": "1571.86"}
               if source == "total" else {"computed_subtotal": "1425.72", "computed_vat": "71.29",
                                          "computed_total": "1497.01"})
    flags, checks = validate.check_amounts(ext, working, Decimal("0.01"), Decimal("0.05"))
    codes = [f.code for f in flags]
    assert codes == ["VAT_MISMATCH"], [f.reason for f in flags]
    assert "71.29" in flags[0].reason and "57.03" in flags[0].reason
    assert [ln["amount"] for ln in ext["lines"]] == ["611.04", "532.32", "282.36"]
    assert ("line_amounts" in checks) == (source == "total")


def test_vat_inclusive_lines_without_quantities_use_the_subtotal():
    from decimal import Decimal

    from uc3jobs.invoice import validate

    ext = _sparkle("total")
    for ln in ext["lines"]:
        ln.pop("quantity"), ln.pop("unit_price")
    flags, _ = validate.check_amounts(ext, None, Decimal("0.01"), Decimal("0.05"))
    assert [f.code for f in flags] == ["VAT_MISMATCH"]
    assert sum(Decimal(ln["amount"]) for ln in ext["lines"]) == Decimal("1425.72")


def test_a_real_line_total_error_is_still_flagged():
    from decimal import Decimal

    from uc3jobs.invoice import validate

    ext = _sparkle("net")
    ext["lines"][0]["amount"] = "650.00"          # neither net nor net + VAT: a genuine error
    flags, _ = validate.check_amounts(ext, None, Decimal("0.01"), Decimal("0.05"))
    assert "TOTAL_MISMATCH" in [f.code for f in flags]


# ------------------------------------------------------------- hotfix 8: payment answers (28 Dec terminal log)

def test_payment_answer_format_repairs():
    """'confidence' missing (8 suppliers) and 'share or amount is not a number' (6 suppliers) in the real run."""
    jsonschema = pytest.importorskip("jsonschema")
    from uc3jobs.payment import agent, terms

    ans = {"invoices": [{"invoice_id": 7, "terms_used": "Net 30", "terms_source": "invoice", "ambiguous": False,
                         "readings": None, "explanation": "Net 30 from the invoice date",
                         "parts": [{"share": "100%", "base": "invoice_date", "base_date": "2026-12-01",
                                    "steps": ["+30"], "due_date": "2026-12-31", "amount": "AED 1,051.74"}]},
                        {"invoice_id": 8, "terms_used": "50/50", "terms_source": "invoice", "ambiguous": False,
                         "readings": None, "explanation": "x", "confidence": "0.9",
                         "parts": [{"share": 0.5, "base": "invoice_date", "base_date": "2026-12-01", "steps": [],
                                    "due_date": "2026-12-01", "amount": 500}]}],
           "grn_matches": [], "differences": [{"category": "MISSING_INVOICE", "reference": "A1", "amount": "1,036.59",
                                               "explanation": "x", "hold_payment": False}],
           "not_received": [], "unknown_payments": []}
    out = terms.clean_supplier_answer(ans)
    p = out["invoices"][0]["parts"][0]
    assert p["share"] == "1" and p["amount"] == "1051.74" and out["invoices"][0]["confidence"] is None
    q = out["invoices"][1]
    assert q["parts"][0]["share"] == "0.5" and q["parts"][0]["amount"] == "500.00" and q["confidence"] == 0.9
    assert out["differences"][0]["amount"] == "1036.59"
    inv_schema = {**agent.SUPPLIER_SCHEMA["properties"]["invoices"]["items"]}
    for a in out["invoices"]:
        jsonschema.validate(a, inv_schema)


def test_grn_that_names_our_invoice_is_matched_by_code():
    """'GRN GRN-SHJ-01008 names invoice GMT/03103 but is not matched to it' (Gulf Meat, 28 Dec)."""
    from uc3jobs.payment import terms

    books = [{"invoice_number": "GMT/03103", "invoice_date": "2026-12-01", "outlet_id": "outlet-03"},
             {"invoice_number": "GMT/03110", "invoice_date": "2026-12-05", "outlet_id": "outlet-03"}]
    grns = [{"grn_number": "GRN-SHJ-01008", "supplier_invoice_ref": "GMT/03103", "received_date": "2026-12-01",
             "outlet_id": "outlet-03"},
            {"grn_number": "GRN-SHJ-01012", "supplier_invoice_ref": None, "received_date": "2026-12-06",
             "outlet_id": "outlet-03"}]
    match, problems = terms.check_grn_matches([{"invoice_number": "GMT/03110", "grn_number": "GRN-SHJ-01012"}],
                                              books, grns)
    assert problems == [] and match == {"GMT03110": "GRN-SHJ-01012", "GMT03103": "GRN-SHJ-01008"}
    # but a model match that contradicts the GRN's own reference is still a problem
    _, problems = terms.check_grn_matches([{"invoice_number": "GMT/03110", "grn_number": "GRN-SHJ-01008"}], books, grns)
    assert any("names invoice GMT/03103" in p for p in problems)
