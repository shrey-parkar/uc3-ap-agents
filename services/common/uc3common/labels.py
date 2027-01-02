"""Plain-English names for codes, used in emails, spreadsheets and PDFs (the website has the same list in
web/app/src/labels.js). Codes stay in the database; people only ever see these names."""
from __future__ import annotations

import re

FLAG_TITLES = {
    "TOTAL_MISMATCH": "Totals do not reconcile",
    "VAT_MISMATCH": "VAT amount does not reconcile",
    "VALIDATOR_DISAGREES": "Calculation check failed",
    "UNKNOWN_SUPPLIER": "Supplier not on file",
    "AMBIGUOUS_SUPPLIER": "Supplier match uncertain",
    "SUPPLIER_AMBIGUOUS": "Supplier match uncertain",
    "SUPPLIER_NAME_MISMATCH": "Supplier name does not match the TRN",
    "SUPPLIER_REQUESTED": "Supplier awaiting registration",
    "TRN_MISMATCH": "TRN does not match the supplier record",
    "DUPLICATE_BLOCKED": "Possible duplicate",
    "MISSING_REQUIRED_FIELD": "Required field missing",
    "FUTURE_OR_STALE_DATE": "Invoice date out of range",
    "NON_AED_CURRENCY": "Foreign currency",
    "LOW_CONFIDENCE_FIELD": "Field not clearly legible",
    "LOW_CONFIDENCE_CLASS": "Document type uncertain",
    "NOT_AP_DOCUMENT": "Not a payable document",
    "MULTI_DOCUMENT_PDF": "Multiple documents in one file",
    "WRONG_OUTLET": "Addressed to another outlet",
    "NOT_ADDRESSED_TO_COMPANY": "Not addressed to Al Bahar",
    "BANK_DETAILS_MISMATCH": "Bank details differ from the record",
    "TERMS_AMBIGUOUS": "Payment terms unclear",
    "TERMS_CONFIRM": "Payment terms to be confirmed",
    "MANUAL_HOLD": "On hold",
    "PAYMENT_FAILED": "Payment returned by the bank",
    "ERROR_RETRIES_EXHAUSTED": "Document could not be processed",
    "ERROR_UNREADABLE": "Document unreadable",
    "INVOICED_NOT_RECEIVED": "Goods not yet received",
    "PRICE_DIFFERENCE": "Price differs from the delivery",
    "STATEMENT_UNKNOWN_PAYMENT": "Unrecognised payment on statement",
    "BANK_RECENTLY_CHANGED": "Bank account recently changed",
    "PAYMENT_CHECK_FAILED": "Payment calculation not verified",
}

CATEGORY_NAMES = {
    "MISSING_INVOICE": "Invoice missing from our records",
    "UNAPPLIED_CREDIT": "Credit note not yet applied",
    "PRICE_DIFFERENCE": "Price difference",
    "RECEIVED_NOT_INVOICED": "Delivered, not yet invoiced",
}

STATUS_NAMES = {
    "draft": "Awaiting review", "open": "Payable", "on_hold": "On hold", "in_batch": "In payment run",
    "partly_paid": "Partly paid", "paid": "Paid", "void": "Rejected", "duplicate": "Duplicate",
    "needs_review": "Awaiting review", "extracted": "Booked", "reviewer_fixed": "Reviewed",
    "duplicate_blocked": "Duplicate", "not_payable": "Not payable", "rejected": "Rejected", "error": "Error",
    "pending_approval": "Waiting for approval", "approved": "Approved", "marked_paid": "Paid", "archived": "Closed",
    "needs_attention": "Needs attention", "invalidated": "Replaced", "preparing": "Being prepared",
}

_CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")


def flag_title(code: str) -> str:
    return FLAG_TITLES.get(code) or CATEGORY_NAMES.get(code) or code.replace("_", " ").capitalize()


def status_name(code: str | None) -> str:
    return STATUS_NAMES.get(code or "", (code or "").replace("_", " ").capitalize())


def humanise(text: str | None) -> str:
    """Replaces any CODE_LIKE_THIS inside a sentence with its English name, and tidies the first letter."""
    if not text:
        return ""
    out = _CODE.sub(lambda m: flag_title(m.group(0)).lower() if m.group(0) in FLAG_TITLES or m.group(0) in CATEGORY_NAMES
                    else m.group(0), str(text).strip())
    return out[:1].upper() + out[1:]


def date_text(d) -> str:
    """One date format everywhere in files: 23-Dec-2026."""
    from datetime import date, datetime
    if d is None or d == "":
        return ""
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except ValueError:
            return d
    if isinstance(d, datetime):
        d = d.date()
    return d.strftime("%d-%b-%Y")
