"""Ground-truth due dates for generated invoices (data generation and evaluation ONLY).

Agent code must never import this module: the Payment Agent's LLM reads the terms text and
uses generic date tools. These rules mirror data/master/payment_terms.json and are checked by
tests/test_payment_terms.py.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta


def eom(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def expected_due(terms_ref: str, invoice_date: date, received_date: date | None,
                 completion_date: date | None) -> list[dict] | None:
    """Return [{'share': '1.00', 'due': 'YYYY-MM-DD'}, ...] or None when terms are ambiguous
    or a needed event (delivery/completion) has not happened."""
    def one(d: date) -> list[dict]:
        return [{"share": "1.00", "due": d.isoformat()}]

    if terms_ref.startswith("NET_") and terms_ref[4:].isdigit():
        return one(invoice_date + timedelta(days=int(terms_ref[4:])))
    if terms_ref == "NET_30_THEN_EOM":
        return one(eom(invoice_date + timedelta(days=30)))
    if terms_ref.startswith("EOM_PLUS_"):
        return one(eom(invoice_date) + timedelta(days=int(terms_ref.rsplit("_", 1)[1])))
    if terms_ref == "END_OF_NEXT_MONTH":
        return one(eom(eom(invoice_date) + timedelta(days=1)))
    if terms_ref == "COD":
        return one(received_date or invoice_date)
    if terms_ref == "IMMEDIATE":
        return one(invoice_date)
    if terms_ref == "ADVANCE_50_BALANCE_30":
        parts = [{"share": "0.50", "due": invoice_date.isoformat()}]
        if completion_date:
            parts.append({"share": "0.50", "due": (completion_date + timedelta(days=30)).isoformat()})
        return parts
    if terms_ref == "ADVANCE_50_BALANCE_ON_DELIVERY":
        parts = [{"share": "0.50", "due": invoice_date.isoformat()}]
        if received_date:
            parts.append({"share": "0.50", "due": received_date.isoformat()})
        return parts
    if terms_ref == "AMBIGUOUS_30_EOM":
        return None
    raise ValueError(f"unknown terms_ref {terms_ref}")
