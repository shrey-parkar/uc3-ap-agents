"""Three-way reconciliation per supplier: our books vs goods received (stock system) vs the supplier's statement.

The MODEL does the reconciliation: it matches GRNs to invoices, finds every difference, puts it in one of the
brief's 4 categories and explains it. Two more findings that are not reconciliation differences are reported
separately: invoices with no goods received yet (paid only once received) and statement payments we have no
record of.

Code here only VALIDATES: it independently works out what must be found (like the invoice validator recomputes
totals) and checks the model's answer against it: right category, right amount, nothing missed, nothing invented.

Categories: MISSING_INVOICE (on the statement, not in our books), UNAPPLIED_CREDIT (a credit note not used yet,
or on the statement but not in our books), PRICE_DIFFERENCE (invoice differs from the delivered goods at agreed
prices, or from the statement), RECEIVED_NOT_INVOICED (goods received 2-21 days ago, no invoice yet).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..tools import money

CATEGORIES = ("MISSING_INVOICE", "UNAPPLIED_CREDIT", "PRICE_DIFFERENCE", "RECEIVED_NOT_INVOICED")
HOLDS = ("PRICE_DIFFERENCE",)   # an invoice with a price difference is not paid in this run

DIFF_ANSWER = {
    "type": "object", "additionalProperties": False,
    "required": ["category", "invoice_id", "reference", "amount", "hold_payment", "explanation"],
    "properties": {"category": {"enum": list(CATEGORIES)}, "invoice_id": {"type": ["integer", "null"]},
                   "reference": {"type": "string"}, "amount": {"type": "string"},
                   "hold_payment": {"type": "boolean"}, "explanation": {"type": "string"}}}

RECON_HELP = """RECONCILIATION (books vs goods received vs the supplier's statement):
- Match each invoice to its GRN: the GRN whose invoice_ref is the invoice number; otherwise a GRN of the same
  outlet received from 2 days before to 10 days after the invoice date (closest first). One GRN per invoice.
  Match ONLY invoices that are in our records (`invoices` or `books`). An invoice that appears only on the
  statement is never matched: it is a MISSING_INVOICE, and a GRN left without one of our invoices is a
  RECEIVED_NOT_INVOICED (if its date qualifies).
- A GRN's value = sum(quantity × agreed_unit_price) × (1 + vat_rate), rounded to 2 decimals (calc tool).
- Report EVERY difference in exactly one of these 4 categories, with the amount and a short explanation
  (what happened, why it matters, what to do; max 50 words):
  MISSING_INVOICE: a statement invoice that is not in our books (amount = statement amount; reference = its ref).
  UNAPPLIED_CREDIT: an open credit note of ours with money left (amount = what is left; reference = its number;
    invoice_id = the credit note's id), or a statement credit not in our books (amount = statement amount).
  PRICE_DIFFERENCE: an invoice total above its GRN value by more than the tolerance (amount = total - GRN value),
    or an invoice whose statement amount differs from our books (amount = books - statement). hold_payment true.
  RECEIVED_NOT_INVOICED: a GRN (not a return) received 2 to 21 days before the run date that no invoice matches
    (amount = GRN value; reference = GRN number). Nothing is paid; it is an expected cost.
- not_received: ids of open invoices with no GRN at all (they are paid only once the goods are received).
- unknown_payments: statement payments with no recorded payment of the same amount (within the tolerance)."""


def norm(n: str | None) -> str:
    return re.sub(r"[^0-9A-Z]", "", (n or "").upper())


@dataclass
class Difference:
    diff_type: str
    supplier_id: str
    amount: Decimal | None
    facts: str
    invoice_id: int | None = None
    refs: dict = field(default_factory=dict)
    explanation: str | None = None

    @property
    def holds_invoice(self) -> bool:
        return self.diff_type in HOLDS and self.invoice_id is not None


def grn_value(grn: dict, vat_rate: Decimal) -> Decimal:
    net = sum((Decimal(str(ln.get("net_amount") if ln.get("net_amount") is not None else
                             Decimal(str(ln["quantity"])) * Decimal(str(ln.get("agreed_unit_price") or 0))))
               for ln in grn.get("lines", [])), Decimal("0"))
    return money(net * (1 + vat_rate))


def expected(invoices: list[dict], books: list[dict], credits: list[dict], grns: list[dict], statement: list[dict],
             payments: list[dict], grn_match: dict[str, str], run_date: date, vat_rate: Decimal,
             tolerance: Decimal) -> dict:
    """Validator: what an honest reconciliation must contain, given the GRN matching the model chose (itself
    checked in terms.check_grn_matches). invoices: open ones; books: recent ones incl. paid.
    Returns {"must": {(category, key): amount}, "not_received": ids, "unknown_payments": refs}."""
    must: dict[tuple[str, str], Decimal] = {}
    by_no = {g["grn_number"]: g for g in grns}
    for inv in invoices:
        g = by_no.get(grn_match.get(norm(inv["invoice_number"])) or "")
        if g is not None:
            diff = Decimal(str(inv["total"])) - grn_value(g, vat_rate)
            if diff > tolerance:
                must[("PRICE_DIFFERENCE", norm(inv["invoice_number"]))] = money(diff)
    matched = set(grn_match.values())
    for g in grns:
        gd = date.fromisoformat(str(g["received_date"])[:10])
        if g["grn_number"] in matched or g.get("kind") == "return":
            continue
        if run_date - timedelta(days=21) <= gd <= run_date - timedelta(days=2):
            must[("RECEIVED_NOT_INVOICED", norm(g["grn_number"]))] = grn_value(g, vat_rate)
    books_by_no = {norm(i["invoice_number"]): i for i in list(books) + list(invoices) if i.get("doc_type", "invoice") == "invoice"}
    our_credits = {norm(c["invoice_number"]) for c in credits}
    for s in statement:
        ref = norm(s.get("ref_number"))
        amt = Decimal(str(s["amount"]))
        if s["line_type"] == "invoice":
            b = books_by_no.get(ref)
            if b is None:
                must[("MISSING_INVOICE", ref)] = amt
            elif abs(Decimal(str(b["total"])) - amt) > tolerance and ("PRICE_DIFFERENCE", ref) not in must:
                must[("PRICE_DIFFERENCE", ref)] = money(Decimal(str(b["total"])) - amt)
        elif s["line_type"] == "credit_note" and ref not in our_credits and ref not in {
                norm(b["invoice_number"]) for b in books if b.get("doc_type") == "credit_note"}:
            must[("UNAPPLIED_CREDIT", ref)] = amt
    for c in credits:
        left = Decimal(str(c["total"])) - Decimal(str(c.get("amount_settled") or 0))
        if left > 0:
            must[("UNAPPLIED_CREDIT", norm(c["invoice_number"]))] = money(left)
    not_received = {int(i["invoice_id"]) for i in invoices if norm(i["invoice_number"]) not in grn_match}
    unknown = {norm(s.get("ref_number")) or str(s["amount"]) for s in statement if s["line_type"] == "payment"
               and not any(abs(Decimal(str(p["amount"])) - Decimal(str(s["amount"]))) <= tolerance for p in payments)}
    return {"must": must, "not_received": not_received, "unknown_payments": unknown}


def check_differences(answer: dict, exp: dict, tolerance: Decimal) -> list[str]:
    """Problems with the model's reconciliation (empty = all hold)."""
    problems: list[str] = []
    got: dict[tuple[str, str], dict] = {}
    for dfr in answer.get("differences", []):
        key = (dfr["category"], norm(dfr["reference"]))
        if key in got:
            problems.append(f"{dfr['category']} {dfr['reference']} reported twice")
        got[key] = dfr
    for key, amount in exp["must"].items():
        d = got.get(key)
        if d is None:
            problems.append(f"missing difference: {key[0]} for {key[1]} ({amount})")
            continue
        try:
            if abs(Decimal(d["amount"]) - amount) > tolerance:
                problems.append(f"{key[0]} {key[1]}: amount should be {amount}, not {d['amount']}")
        except Exception:
            problems.append(f"{key[0]} {key[1]}: amount is not a number")
        if key[0] in HOLDS and not d.get("hold_payment"):
            problems.append(f"{key[0]} {key[1]}: the invoice must be held (hold_payment true)")
    for key in got:
        if key not in exp["must"]:
            problems.append(f"{key[0]} {key[1]} is not a difference in the facts given")
    if set(int(x) for x in answer.get("not_received", [])) != exp["not_received"]:
        problems.append(f"not_received should be invoice ids {sorted(exp['not_received'])}")
    got_unknown = {norm(u.get("reference")) or str(u.get("amount")) for u in answer.get("unknown_payments", [])}
    if got_unknown != exp["unknown_payments"]:
        problems.append(f"unknown_payments should be {sorted(exp['unknown_payments']) or 'empty'}")
    return problems


def to_differences(answer: dict, supplier_id: str, invoices: list[dict], credits: list[dict]) -> list[Difference]:
    """Validated model answer → Difference rows for the batch (difference lines) and review items."""
    ids = {norm(i["invoice_number"]): int(i["invoice_id"]) for i in invoices}
    cr = {norm(c["invoice_number"]): int(c["invoice_id"]) for c in credits}
    out = []
    for d in answer.get("differences", []):
        ref = norm(d["reference"])
        inv_id = d.get("invoice_id") or ids.get(ref) or cr.get(ref)
        out.append(Difference(d["category"], supplier_id, money(d["amount"]), d["explanation"], inv_id,
                              {"reference": d["reference"]}, d["explanation"]))
    return out
