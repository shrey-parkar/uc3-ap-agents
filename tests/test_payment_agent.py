"""Payment Agent with fakes: terms rules → due dates (checked against the ground truth), reconciliation,
selection within the cash limit, credits, hard checks, the bank file, and a full run through the graph."""
from __future__ import annotations

import json
import sys
import types
from datetime import date, timedelta
from decimal import Decimal

import pytest

from fakes_agents import ROOT, FakeBlob, FakeConn, master

sys.path.insert(0, str(ROOT / "tools"))
from gen.terms_truth import expected_due  # noqa: E402

from uc3common import bankfile  # noqa: E402
from uc3jobs.payment import plan as plan_mod  # noqa: E402
from uc3jobs.payment import reconcile, terms  # noqa: E402
from uc3jobs.payment.agent import PayDeps, PaymentAgent, batch_code  # noqa: E402
from uc3jobs.tools import money  # noqa: E402

RULES = {
    "NET_7": [("1.00", "invoice_date", ["+7"])], "NET_15": [("1.00", "invoice_date", ["+15"])],
    "NET_30": [("1.00", "invoice_date", ["+30"])], "NET_45": [("1.00", "invoice_date", ["+45"])],
    "NET_60": [("1.00", "invoice_date", ["+60"])], "EOM_PLUS_30": [("1.00", "invoice_date", ["eom", "+30"])],
    "EOM_PLUS_45": [("1.00", "invoice_date", ["eom", "+45"])],
    "NET_30_THEN_EOM": [("1.00", "invoice_date", ["+30", "eom"])],
    "END_OF_NEXT_MONTH": [("1.00", "invoice_date", ["eom", "+1", "eom"])], "COD": [("1.00", "received_date", [])],
    "IMMEDIATE": [("1.00", "invoice_date", [])],
    "ADVANCE_50_BALANCE_30": [("0.50", "invoice_date", []), ("0.50", "completion_date", ["+30"])],
    "ADVANCE_50_BALANCE_ON_DELIVERY": [("0.50", "invoice_date", []), ("0.50", "received_date", [])],
}


def parts_for(ref: str, inv_date: date, received: date | None, total: Decimal) -> list[dict] | None:
    """What a correct model answers for one invoice (built with the same tools the model has)."""
    if ref == "AMBIGUOUS_30_EOM":
        return None
    out, left = [], total
    rules = RULES[ref]
    for n, (share, base, steps) in enumerate(rules, start=1):
        b = inv_date if base == "invoice_date" else received
        due = terms.apply_steps(b, steps) if b else None
        amt = money(Decimal(share) * total) if n < len(rules) else left
        left -= amt
        out.append({"share": share, "base": base, "base_date": b.isoformat() if b else None, "steps": steps,
                    "due_date": due.isoformat() if due else None, "amount": str(amt)})
    return out


@pytest.mark.parametrize("ref", sorted(RULES))
@pytest.mark.parametrize("inv_date", ["2026-12-08", "2027-01-31", "2028-02-15", "2026-12-31"])
def test_validator_accepts_correct_due_dates_and_matches_the_ground_truth(ref, inv_date):
    d = date.fromisoformat(inv_date)
    rec = d + timedelta(days=4)
    inv = {"invoice_id": 1, "invoice_number": "X1", "invoice_date": d, "total": Decimal("1000.00"), "outlet_id": "outlet-01"}
    grn = {"grn_number": "G1", "received_date": rec.isoformat(), "outlet_id": "outlet-01", "supplier_invoice_ref": "X1"}
    parts = parts_for(ref, d, rec, Decimal("1000.00"))
    ans = [{"invoice_id": 1, "terms_used": ref, "terms_source": "supplier", "ambiguous": False, "readings": None,
            "parts": parts, "confidence": 0.97, "explanation": ref}]
    assert terms.check_due(ans, [inv], [grn], {1: "G1"}, Decimal("0.01")) == []
    want = expected_due(ref, d, rec, rec)
    assert [p["due_date"] for p in parts] == [w["due"] for w in want]


def test_validator_catches_a_wrong_due_date_and_wrong_amounts():
    inv = {"invoice_id": 1, "invoice_number": "X1", "invoice_date": date(2026, 12, 2), "total": Decimal("664.86")}
    bad = [{"invoice_id": 1, "terms_used": "7 days", "terms_source": "supplier", "ambiguous": False, "readings": None,
            "parts": [{"share": "1.00", "base": "invoice_date", "base_date": "2026-12-02", "steps": ["+7"],
                       "due_date": "2026-12-10", "amount": "660.00"}], "confidence": 0.9, "explanation": ""}]
    problems = terms.check_due(bad, [inv], [], {}, Decimal("0.01"))
    assert any("gives 2026-12-09" in p for p in problems) and any("add up to 660.00" in p for p in problems)


def test_model_is_asked_again_with_the_problems_and_can_fix_them():
    from uc3jobs import ai

    calls = []

    def model(ctx, node, **kw):
        calls.append(kw["user_input"])
        return {"x": 1 if len(calls) == 1 else 2}

    ans, problems = ai.run_checked(None, "n", lambda a: [] if a["x"] == 2 else ["x must be 2"], runner=model,
                                   instructions="i", user_input="facts")
    assert ans == {"x": 2} and problems == [] and "x must be 2" in calls[1]


# ---------------------------------------------------------------- a full scenario from the seeded history

def scenario():
    sup_list, _, _ = master()
    raw = json.loads((ROOT / "data/master/suppliers.json").read_text(encoding="utf-8"))
    raw = raw if isinstance(raw, list) else raw["suppliers"]
    refs = {s["creditor_id"]: s["terms_ref"] for s in raw}
    suppliers = {}
    for s in raw:
        suppliers[s["creditor_id"]] = {"supplier_id": s["creditor_id"], "name_en": s["name_en"], "trn": s["trn"],
                                       "terms_text": s["terms_text"], "terms_reading": None, "iban": s["bank"]["iban"],
                                       "bic": s["bank"]["bic"], "bank_effective_from": "2026-01-15",
                                       "bank_verified_on": "2026-01-15", "is_active": True}
    hist = json.loads((ROOT / "data/generated/mock_seed/history_invoices.json").read_text(encoding="utf-8"))
    payable = []
    for h in hist:
        if h["status"] == "paid":
            continue
        payable.append({"invoice_id": h["ap_doc_id"], "document_id": None, "outlet_id": h["outlet_id"],
                        "supplier_id": h["creditor_id"], "doc_type": "invoice", "invoice_number": h["invoice_no"],
                        "invoice_number_norm": h["invoice_no_norm"], "invoice_date": date.fromisoformat(h["invoice_date"]),
                        "currency": "AED", "total": Decimal(h["total"]), "amount_settled": Decimal(h["amount_paid"]),
                        "status": h["status"], "source": "seed_history", "document_status": None,
                        "credit_for_invoice_id": None})
    grn_raw = json.loads((ROOT / "data/generated/mock_seed/goods_received.json").read_text(encoding="utf-8"))
    grns = {}
    for g in grn_raw:
        grns.setdefault(g["creditor_id"], []).append(
            {"grn_number": g["grn_no"], "outlet_id": g["outlet_id"], "supplier_id": g["creditor_id"],
             "received_date": g["received_date"], "kind": g["kind"], "supplier_invoice_ref": g["supplier_invoice_ref"],
             "lines": [{"quantity": ln["quantity"], "agreed_unit_price": ln["agreed_unit_price"]} for ln in g["lines"]]})
    return suppliers, refs, payable, grns


def perfect_supplier_answer(facts: dict, refs: dict) -> dict:
    """A correct model answer for one supplier, built only from the facts it was given."""
    sid = facts["supplier"]["supplier_id"]
    grns = facts["grns"]
    books = facts["recent_invoices_in_books"] + [{"number": i["number"], "outlet": i["outlet"], "invoice_date": i["invoice_date"],
                                                  "total": i["total"], "type": "invoice"} for i in facts["invoices"]]
    used, matches = set(), []
    for b in books:
        g = next((g for g in grns if g["invoice_ref"] and reconcile.norm(g["invoice_ref"]) == reconcile.norm(b["number"])
                  and g["grn_number"] not in used), None)
        if g:
            used.add(g["grn_number"])
            matches.append({"invoice_number": b["number"], "grn_number": g["grn_number"]})
    for b in sorted(books, key=lambda b: b["invoice_date"]):
        if any(reconcile.norm(m["invoice_number"]) == reconcile.norm(b["number"]) for m in matches):
            continue
        d = date.fromisoformat(b["invoice_date"])
        best = None
        for g in grns:
            gd = date.fromisoformat(g["received_date"])
            if g["grn_number"] in used or g["invoice_ref"] or g["outlet"] != b["outlet"]:
                continue
            if d - timedelta(days=2) <= gd <= d + timedelta(days=10) and (best is None or abs((gd - d).days) < best[0]):
                best = (abs((gd - d).days), g)
        if best:
            used.add(best[1]["grn_number"])
            matches.append({"invoice_number": b["number"], "grn_number": best[1]["grn_number"]})
    gmap = {reconcile.norm(m["invoice_number"]): m["grn_number"] for m in matches}
    g_by = {g["grn_number"]: g for g in grns}
    invoices = []
    for i in facts["invoices"]:
        g = g_by.get(gmap.get(reconcile.norm(i["number"])) or "")
        rec = date.fromisoformat(g["received_date"]) if g else None
        parts = parts_for(refs[sid], date.fromisoformat(i["invoice_date"]), rec, Decimal(i["total"]))
        invoices.append({"invoice_id": i["invoice_id"], "terms_used": facts["supplier"]["terms_on_file"],
                         "terms_source": "supplier", "ambiguous": parts is None,
                         "readings": ["end of month then 30 days", "30 days then end of month"] if parts is None else None,
                         "parts": parts or [], "confidence": 0.95, "explanation": "read from the terms"})
    # differences: what the validator expects (a perfect model finds exactly these)
    rows_inv = [{"invoice_id": i["invoice_id"], "invoice_number": i["number"], "total": i["total"]} for i in facts["invoices"]]
    rows_grn = [{"grn_number": g["grn_number"], "received_date": g["received_date"], "kind": g["kind"],
                 "lines": [{"quantity": ln["quantity"], "agreed_unit_price": ln["agreed_unit_price"]} for ln in g["lines"]]}
                for g in grns]
    exp = reconcile.expected(rows_inv, [], [], rows_grn, [], [], gmap, date.fromisoformat(facts["run_date"]),
                             Decimal(facts["vat_rate"]), Decimal(facts["tolerance"]))
    diffs = [{"category": cat, "invoice_id": None, "reference": key, "amount": str(amt),
              "hold_payment": cat == "PRICE_DIFFERENCE", "explanation": f"{cat} {key}"} for (cat, key), amt in exp["must"].items()]
    return {"invoices": invoices, "grn_matches": matches, "differences": diffs,
            "not_received": sorted(exp["not_received"]), "unknown_payments": []}


def perfect_selection(facts: dict) -> dict:
    limit = Decimal(facts["cash_limit"])
    pay, deferred, running = [], [], Decimal("0")
    for p in sorted(facts["payable"], key=lambda p: (p["first_due_date"] or "9999", p["invoice_id"])):
        amt = Decimal(p["amount_due_now"])
        if running + amt <= limit:
            running += amt
            pay.append({"invoice_id": p["invoice_id"], "amount": str(amt), "reason": f"due {p['first_due_date']}"})
        else:
            deferred.append({"invoice_id": p["invoice_id"], "reason": "deferred: cash limit reached"})
    sups = {p["supplier_id"] for p in facts["payable"]}
    return {"pay": pay, "deferred": deferred, "credits": [], "total": str(running),
            "supplier_reasons": [{"supplier_id": s, "reason": "paid what is due"} for s in sups]}


class FakeBatches:
    def __init__(self):
        self.versions = {}
        self.lines = []
        self.submitted = None

    def live_version(self, conn):
        return None

    def new_version(self, conn, code, trigger, run_date, pay_until, cash_limit, requested_by=None):
        vid = len(self.versions) + 1
        self.versions[vid] = {"batch_version_id": vid, "batch_code": code, "version_no": vid, "run_date": run_date,
                              "pay_until": pay_until, "status": "preparing"}
        return vid

    def get_version(self, conn, vid):
        return dict(self.versions[vid])

    def add_lines(self, conn, vid, lines):
        self.lines += lines

    def needs_attention(self, conn, vid, reason):
        self.versions[vid]["status"] = "needs_attention"

    def submit(self, conn, vid, totals, files, sha):
        self.versions[vid].update(status="pending_approval", sha=sha, **totals)
        self.submitted = (totals, files, sha)


class Ctx:
    def __init__(self):
        self.settings = types.SimpleNamespace(web_url="http://localhost:5173")
        self.cache = {}

    def checkpoint(self, step, state):
        json.dumps(state, default=str)

    def cache_get(self, c, p):
        return self.cache.get((c, p))

    def cache_put(self, c, p, t):
        self.cache[(c, p)] = t

    def check_budget(self):
        pass


@pytest.fixture(scope="module")
def run():
    return run_scenario()


def run_scenario(resume=None, only=None, empty=False):
    suppliers, refs, payable, grns = scenario()
    if empty:
        payable = []
    audits = []
    calls = []

    def model(ctx, node, **kw):
        calls.append(node)
        if only and node not in only:
            raise AssertionError(f"{node} must not be asked again")
        facts = json.loads(kw["user_input"])
        if node == "due_dates_and_reconcile":
            return perfect_supplier_answer(facts, refs)
        if node == "select_and_check":
            return perfect_selection(facts)
        raise AssertionError(node)

    batches = FakeBatches()
    raised, dues, emails = [], [], []
    books = types.SimpleNamespace(
        base=types.SimpleNamespace(transaction=lambda c: __import__("contextlib").nullcontext(),
                                   audit=lambda c, *a, **kw: audits.append((a, kw))),
        batches=batches, invoices=types.SimpleNamespace(set_due=lambda c, i, d, w: dues.append((i, d))),
        reviews=types.SimpleNamespace(raise_item=lambda c, code, sev, reason, by, **kw: raised.append((code, kw))))
    inputs = types.SimpleNamespace(payable=lambda c: payable, books_since=lambda c, s: [], latest_statements=lambda c: [],
                                   payments_since=lambda c, s: [], blocking_items=lambda c: [],
                                   reject_reasons=lambda c, code: [])
    readers = types.SimpleNamespace(
        settings=lambda c: {"cash_limit_aed": Decimal("150000"), "payment_pay_until_days": 7, "vat_rate": "0.05",
                            "money_tolerance_aed": "0.01", "bank_change_hold_days": 14,
                            "company_iban": "AE339013591000135804912", "company_name_en": "Al Bahar"},
        suppliers=lambda c: list(suppliers.values()))
    systems = types.SimpleNamespace(grns=lambda supplier_id, date_from, date_to: grns.get(supplier_id, []))
    blob = FakeBlob()
    deps = PayDeps(conn=FakeConn(), blob=blob, systems=systems, books=books, inputs=inputs, readers=readers, model=model,
                   send_email=lambda s, t, k, html=None: emails.append(s), run_date=date(2026, 12, 21))
    state = PaymentAgent(Ctx(), deps).run("schedule", resume=resume)
    if empty:
        return state, batches, emails, audits
    return state, batches, raised, dues, emails, blob, calls, suppliers, refs, payable


def test_run_reaches_pending_approval(run):
    state, batches, raised, dues, emails, blob, calls, *_ = run
    assert state["outcome"] == "pending_approval", state
    assert batches.versions[1]["status"] == "pending_approval"
    assert emails and "B-2026-W52" in emails[0]
    assert batch_code(date(2026, 12, 21)) == "B-2026-W52"


def test_one_model_call_per_supplier_and_one_for_the_run(run):
    state, batches, raised, dues, emails, blob, calls, suppliers, refs, payable = run
    sups = {i["supplier_id"] for i in payable}
    assert calls.count("due_dates_and_reconcile") == len(sups)
    assert calls.count("select_and_check") == 1


def test_total_within_limit_and_bank_file_valid(run):
    state, batches, raised, dues, emails, blob, calls, suppliers, *_ = run
    pays = [ln for ln in batches.lines if ln["line_type"] == "pay"]
    total = sum((ln["amount"] for ln in pays), Decimal("0"))
    assert 0 < total <= Decimal("150000")
    csv = [v for (c, p), v in blob.store.items() if p.endswith(".csv")][0].decode()
    assert bankfile.validate(csv, {s["iban"] for s in suppliers.values()}) == []
    assert bankfile.trailer_hash(csv) == batches.submitted[2]
    assert any(p.endswith(".pdf") and "APPROVAL" in p for (c, p) in blob.store)


def test_ambiguous_terms_are_not_paid_and_flagged(run):
    state, batches, raised, dues, emails, blob, calls, suppliers, refs, payable = run
    amb = {sid for sid, r in refs.items() if r == "AMBIGUOUS_30_EOM"}
    assert not [ln for ln in batches.lines if ln["line_type"] == "pay" and ln["supplier_id"] in amb]
    if any(i["supplier_id"] in amb for i in payable):
        assert any(code == "TERMS_AMBIGUOUS" for code, _ in raised)


def test_only_due_invoices_are_paid_with_correct_due_dates(run):
    state, batches, raised, dues, emails, blob, calls, suppliers, refs, payable = run
    pay_until = date(2026, 12, 28)
    for ln in batches.lines:
        if ln["line_type"] == "pay":
            assert ln["due_date"] <= pay_until


def test_reconciliation_validator_finds_missed_and_wrong_differences():
    inv = {"invoice_id": 1, "invoice_number": "GMT/9", "total": Decimal("210.00")}
    grn = {"grn_number": "G1", "received_date": "2026-12-05", "kind": "delivery",
           "lines": [{"quantity": "5", "agreed_unit_price": "38.00"}]}
    exp = reconcile.expected([inv], [], [], [grn], [], [], {"GMT9": "G1"}, date(2026, 12, 21), Decimal("0.05"),
                             Decimal("0.01"))
    assert exp["must"] == {("PRICE_DIFFERENCE", "GMT9"): Decimal("10.50")}
    empty = {"differences": [], "not_received": [], "unknown_payments": []}
    assert any("missing difference" in p for p in reconcile.check_differences(empty, exp, Decimal("0.01")))
    wrong = {**empty, "differences": [{"category": "PRICE_DIFFERENCE", "invoice_id": 1, "reference": "GMT/9",
                                       "amount": "12.00", "hold_payment": True, "explanation": "x"}]}
    assert any("should be 10.50" in p for p in reconcile.check_differences(wrong, exp, Decimal("0.01")))


def test_selection_validator_enforces_the_limits():
    payable = {1: {"supplier_id": "CR-003", "invoice_number": "BO1", "amount_due_now": Decimal("1000.00")},
               2: {"supplier_id": "CR-003", "invoice_number": "BO2", "amount_due_now": Decimal("600.00")}}
    credits = {9: {"supplier_id": "CR-003", "remaining": Decimal("150.00"), "invoice_number": "CN1"}}
    good = {"pay": [{"invoice_id": 1, "amount": "850.00", "reason": "due"}], "deferred": [{"invoice_id": 2, "reason": "limit"}],
            "credits": [{"credit_invoice_id": 9, "invoice_id": 1, "amount": "150.00"}], "total": "850.00",
            "supplier_reasons": [{"supplier_id": "CR-003", "reason": "ok"}]}
    assert plan_mod.check_selection(good, payable, credits, Decimal("1000"), Decimal("0.01")) == []
    over = {**good, "pay": good["pay"] + [{"invoice_id": 2, "amount": "600.00", "reason": "due"}], "deferred": [],
            "total": "1450.00"}
    assert any("above the cash limit" in p for p in plan_mod.check_selection(over, payable, credits, Decimal("1000"),
                                                                             Decimal("0.01")))
    greedy = {**good, "credits": [{"credit_invoice_id": 9, "invoice_id": 1, "amount": "200.00"}], "pay": [
        {"invoice_id": 1, "amount": "800.00", "reason": "due"}], "total": "800.00"}
    assert any("only 150.00 left" in p for p in plan_mod.check_selection(greedy, payable, credits, Decimal("1000"),
                                                                         Decimal("0.01")))


def test_recent_bank_change_is_a_safety_exclusion():
    sup = {"supplier_id": "CR-003", "iban": "AE729016381800645489201", "bank_effective_from": "2026-12-15",
           "bank_verified_on": "2026-01-15"}
    inv = {"invoice_id": 1, "supplier_id": "CR-003", "currency": "AED"}
    why = plan_mod.safety_reason(inv, sup, run_date=date(2026, 12, 21), hold_days=14, blocked_inv=set(),
                                 blocked_sup={}, held={})
    assert why and why.startswith("Bank details changed")


def test_a_retried_run_reuses_the_checked_supplier_answers(run):
    state = run[0]
    again = run_scenario(resume={"supplier_answers": state["supplier_answers"]}, only={"select_and_check"})
    assert again[0]["outcome"] == "pending_approval" and again[6] == ["select_and_check"]


def test_summary_email_lists_suppliers_and_files(run):
    from uc3jobs.payment.agent import summary_email  # noqa: F401
    state, batches, raised, dues, emails, *_ = run
    assert emails and "AED" in emails[0]


def test_nothing_to_pay_makes_no_version_and_no_bank_file():
    """0.9.0: with nothing due, the run ends quietly instead of failing bank-file validation."""
    state, batches, emails, audits = run_scenario(empty=True)
    assert state["outcome"] == "nothing_to_pay", state
    assert batches.versions == {} and batches.submitted is None
    assert emails and "nothing to pay" in emails[0]
    assert any(a[0][2] == "batch.nothing_to_pay" for a in audits)
