"""Due dates and amounts: worked out by the model, per invoice, with the date and calc tools.

For every open invoice of a supplier the model reads the terms that apply to THAT invoice (printed on the invoice
if any, else the supplier's terms on file; an accountant's earlier decision on ambiguous wording is given as
guidance), decides the base date (invoice date, or the goods-received / completion date from the stock system),
applies the steps with the tools and gives each due part with its amount.

Code here only VALIDATES (it never decides a date): it replays every step the model wrote (exact date
arithmetic), checks the base dates against the facts and that the parts add up to the invoice. Anything that
does not hold goes back to the model once (ai.run_checked) and then to a person.

Part format: {"share": "0.50", "base": "invoice_date|received_date|completion_date", "base_date": "YYYY-MM-DD"|null,
              "steps": ["eom", "+30"], "due_date": "YYYY-MM-DD"|null, "amount": "332.43"}
Steps run left to right: "+N" adds N days, "eom" moves to the last day of that month. base_date null means the
event has not happened yet (e.g. not delivered), so that part is not due.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from ..tools import money

BASES = ("invoice_date", "received_date", "completion_date")

PART = {"type": "object", "additionalProperties": False,
        "required": ["share", "base", "base_date", "steps", "due_date", "amount"],
        "properties": {"share": {"type": "string"}, "base": {"enum": list(BASES)},
                       "base_date": {"type": ["string", "null"]},
                       "steps": {"type": "array", "items": {"type": "string", "pattern": "^(eom|\\+[0-9]{1,3})$"}},
                       "due_date": {"type": ["string", "null"]}, "amount": {"type": "string"}}}

INVOICE_ANSWER = {
    "type": "object", "additionalProperties": False,
    "required": ["invoice_id", "terms_used", "terms_source", "ambiguous", "readings", "parts", "explanation"],
    "properties": {
        "invoice_id": {"type": "integer"},
        "terms_used": {"type": "string"},
        "terms_source": {"enum": ["invoice", "supplier", "accountant"]},
        "ambiguous": {"type": "boolean"},
        "readings": {"type": ["array", "null"], "items": {"type": "string"}},
        "parts": {"type": "array", "items": PART},
        "confidence": {"type": ["number", "null"], "minimum": 0, "maximum": 1},   # information only
        "explanation": {"type": "string"}}}

TERMS_HELP = """DUE DATES (one answer per open invoice in `invoices`):
- Terms: use the terms printed on that invoice (printed_terms) if there are any, else the supplier's terms on file
  (terms_source "supplier"). If accountant_reading is given and the wording is the same, follow it
  (terms_source "accountant").
- Base date: invoice_date; received_date (goods received, from `grns`) or completion_date (service completed, a grn
  of kind service_done). If the base event
  has not happened, base_date and due_date are null for that part. The GRN of an invoice is the one you
  matched to it in grn_matches.
- Steps, left to right: "+N" add N days (add_days tool), "eom" last day of that month (end_of_month tool).
  Examples: "Net 30" one part, steps ["+30"]; "30 days from end of month" ["eom","+30"]; "End of following month"
  ["eom","+1","eom"]; "Cash on delivery" base received_date, steps []; "Immediate" invoice_date, steps [];
  "50% advance, balance 30 days after completion" two parts: 0.50 invoice_date [] and 0.50 completion_date ["+30"].
- Amount of each part = share × invoice total, rounded with round_money; the parts must add up to the total
  exactly (put any rounding cent on the last part). Use the calc tool for every sum.
- Weekends and holidays do not move due dates.
- If the wording can honestly be read in two ways that give different dates, set ambiguous true, give both
  readings in plain words, and parts []. Never guess."""


def _d(v) -> date | None:
    if v in (None, ""):
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _eom(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def apply_steps(base: date, steps: list[str]) -> date:
    """Validator only: replay the model's steps exactly."""
    d = base
    for s in steps:
        if s == "eom":
            d = _eom(d)
        elif s.startswith("+"):
            d = d + timedelta(days=int(s[1:]))
        else:
            raise ValueError(f"unknown step {s}")
    return d


def check_due(answers: list[dict], invoices: list[dict], grns: list[dict], grn_for: dict[int, str | None],
              tolerance: Decimal) -> list[str]:
    """Problems with the model's due dates (empty = all hold). grn_for: invoice_id → GRN number the model matched."""
    problems: list[str] = []
    by_id = {int(i["invoice_id"]): i for i in invoices}
    grn_by_no = {g["grn_number"]: g for g in grns}
    seen: set[int] = set()
    for a in answers:
        iid = int(a["invoice_id"])
        inv = by_id.get(iid)
        if inv is None:
            problems.append(f"invoice_id {iid} is not one of the open invoices")
            continue
        if iid in seen:
            problems.append(f"invoice {inv['invoice_number']} answered twice")
        seen.add(iid)
        g = grn_by_no.get(grn_for.get(iid) or "")
        if a.get("ambiguous"):
            if not a.get("readings") or len(a["readings"]) < 2:
                problems.append(f"{inv['invoice_number']}: ambiguous terms need both readings")
            continue
        parts = a.get("parts") or []
        if not parts:
            problems.append(f"{inv['invoice_number']}: no due parts and not marked ambiguous")
            continue
        total = Decimal(str(inv["total"]))
        try:
            shares = sum((Decimal(p["share"]) for p in parts), Decimal("0"))
            amounts = sum((Decimal(p["amount"]) for p in parts), Decimal("0"))
        except (InvalidOperation, KeyError):
            problems.append(f"{inv['invoice_number']}: share or amount is not a number")
            continue
        if abs(shares - 1) > Decimal("0.0001"):
            problems.append(f"{inv['invoice_number']}: shares add up to {shares}, not 1.00")
        if abs(amounts - total) > tolerance:
            problems.append(f"{inv['invoice_number']}: part amounts add up to {amounts}, invoice total is {total}")
        for n, p in enumerate(parts, start=1):
            label = f"{inv['invoice_number']} part {n}"
            try:
                share = Decimal(p["share"])
                if abs(Decimal(p["amount"]) - money(share * total)) > tolerance * len(parts):
                    problems.append(f"{label}: amount {p['amount']} is not {share} × {total}")
            except InvalidOperation:
                pass
            want_base = _d(inv["invoice_date"]) if p["base"] == "invoice_date" else (_d(g["received_date"]) if g else None)
            got_base = _d(p.get("base_date"))
            if got_base != want_base:
                problems.append(f"{label}: base {p['base']} should be {want_base or 'not happened yet (null)'}, "
                                f"not {got_base}")
                continue
            if got_base is None:
                if p.get("due_date"):
                    problems.append(f"{label}: base event has not happened, so due_date must be null")
                continue
            try:
                want_due = apply_steps(got_base, p["steps"])
            except ValueError as exc:
                problems.append(f"{label}: {exc}")
                continue
            if _d(p.get("due_date")) != want_due:
                problems.append(f"{label}: {got_base} with steps {p['steps']} gives {want_due}, not {p.get('due_date')}")
    for iid, inv in by_id.items():
        if iid not in seen:
            problems.append(f"invoice {inv['invoice_number']} (id {iid}) has no due-date answer")
    return problems


GRN_MATCH = {"type": "object", "additionalProperties": False, "required": ["invoice_number", "grn_number"],
             "properties": {"invoice_number": {"type": "string"}, "grn_number": {"type": "string"}}}


def check_grn_matches(matches: list[dict], books: list[dict], grns: list[dict]) -> tuple[dict[str, str], list[str]]:
    """Validator for the model's GRN matching. Returns ({invoice number norm: grn number}, problems)."""
    from .reconcile import norm

    problems: list[str] = []
    inv = {norm(b["invoice_number"]): b for b in books if b.get("doc_type", "invoice") == "invoice"}
    grn = {g["grn_number"]: g for g in grns}
    out: dict[str, str] = {}
    used: set[str] = set()
    for m in matches:
        n, gno = norm(m["invoice_number"]), m["grn_number"]
        b, g = inv.get(n), grn.get(gno)
        if b is None or g is None:
            problems.append(f"match {m['invoice_number']} ↔ {gno}: unknown invoice or GRN")
            continue
        if gno in used or n in out:
            problems.append(f"GRN {gno} or invoice {m['invoice_number']} matched twice")
            continue
        if g.get("supplier_invoice_ref"):
            if norm(g["supplier_invoice_ref"]) != n:
                problems.append(f"GRN {gno} names invoice {g['supplier_invoice_ref']}, not {m['invoice_number']}")
                continue
        else:
            idate, gdate = _d(b["invoice_date"]), _d(g["received_date"])
            if g["outlet_id"] != b["outlet_id"] or not (idate - timedelta(days=2) <= gdate <= idate + timedelta(days=10)):
                problems.append(f"GRN {gno} ({g['outlet_id']}, {gdate}) cannot belong to {m['invoice_number']} "
                                f"({b['outlet_id']}, {idate})")
                continue
        out[n] = gno
        used.add(gno)
    # A GRN that names one of our invoices belongs to it: that is a fact in the data, not a judgement, so the code
    # applies it when the model left it out (and neither side is already matched to something else).
    for g in grns:
        ref = norm(g.get("supplier_invoice_ref"))
        if ref and ref in inv and ref not in out and g["grn_number"] not in used:
            out[ref] = g["grn_number"]
            used.add(g["grn_number"])
    for g in grns:
        ref = norm(g.get("supplier_invoice_ref"))
        if ref and ref in inv and out.get(ref) != g["grn_number"]:
            problems.append(f"GRN {g['grn_number']} names invoice {g['supplier_invoice_ref']} but is not matched to it")
    return out, problems


def due_summary(a: dict, inv: dict, pay_until: date) -> dict:
    """Facts for the selection step, taken from a validated answer (no arithmetic beyond adding the parts that
    the validator has already checked)."""
    settled = Decimal(str(inv.get("amount_settled") or 0))
    parts = a.get("parts") or []
    due_parts = [p for p in parts if p.get("due_date") and _d(p["due_date"]) <= pay_until]
    due_by_now = sum((Decimal(p["amount"]) for p in due_parts), Decimal("0"))
    first = min((_d(p["due_date"]) for p in parts if p.get("due_date")), default=None)
    working = "; ".join(f"{p['share']} × total: {p['base'].replace('_', ' ')} {p.get('base_date') or '(not yet)'}"
                        + "".join(f" → {s}" for s in p["steps"]) + f" = {p.get('due_date') or 'not due yet'}"
                        + f" ({p['amount']})" for p in parts)
    return {"amount_due_now": max(Decimal("0"), money(due_by_now - settled)), "first_due": first,
            "working": f"Terms '{a.get('terms_used')}' ({a.get('terms_source')}): {working}", "parts": parts}


def _plain_number(v, places: int | None = None):
    """'1,234.50' / 'AED 1234.5' / '50%' / 0.5 -> plain decimal text; anything unreadable is returned unchanged."""
    if isinstance(v, bool) or v is None:
        return v
    t = str(v).strip().replace(",", "")
    t = re.sub(r"^(AED|Dhs?\.?)\s*", "", t, flags=re.I)
    t = re.sub(r"\s*(AED|Dhs?\.?)$", "", t, flags=re.I)
    pct = t.endswith("%")
    if pct:
        t = t[:-1].strip()
    try:
        d = Decimal(t)
    except InvalidOperation:
        return v
    if pct:
        d = d / 100
    return str(d.quantize(Decimal(1).scaleb(-places)) if places is not None else d.normalize())


def clean_supplier_answer(answer):
    """Format repairs only, before the schema check (same rules as the Invoice Agent's): numbers written with
    commas, AED or %, a missing information-only confidence. Values are never invented or changed."""
    if not isinstance(answer, dict):
        return answer
    for a in answer.get("invoices") or []:
        if not isinstance(a, dict):
            continue
        a.setdefault("confidence", None)
        if isinstance(a.get("confidence"), str):
            c = _plain_number(a["confidence"])
            try:
                a["confidence"] = float(c)
            except (TypeError, ValueError):
                a["confidence"] = None
        if a.get("readings") == "":
            a["readings"] = None
        for p in a.get("parts") or []:
            if not isinstance(p, dict):
                continue
            if isinstance(p.get("share"), (int, float, str)):
                p["share"] = _plain_number(p["share"])
            if isinstance(p.get("amount"), (int, float, str)):
                p["amount"] = _plain_number(p["amount"], 2)
            for k in ("base_date", "due_date"):
                if p.get(k) == "":
                    p[k] = None
    for d in answer.get("differences") or []:
        if isinstance(d, dict) and isinstance(d.get("amount"), (int, float, str)):
            d["amount"] = _plain_number(d["amount"], 2)
    for u in answer.get("unknown_payments") or []:
        if isinstance(u, dict) and isinstance(u.get("amount"), (int, float, str)):
            u["amount"] = _plain_number(u["amount"], 2)
    return answer
