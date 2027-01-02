"""Excel outputs, rebuilt after each document (docs/phase1/07_file_formats.md):
  outputs/<outlet>/<yyyy-mm>/AP_IMPORT_<outlet>_<yyyy-mm>.xlsx   accounting import, one per outlet per month
  outputs/petty-cash/PETTY_CASH_<yyyy-mm>.xlsx                   petty cash, one tab per outlet + Summary
"Month" is the document date's month (decided 15 Dec). Amber rows = awaiting review; grey = duplicate.
Styling (header colour, borders, units, DD-MMM-YYYY dates): uc3common.xlstyle."""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import date
from decimal import Decimal

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
INVOICE_COLUMNS = ["Document Code", "Document Type", "Supplier Code", "Supplier Name", "Supplier TRN", "Invoice No.",
                   "Invoice Date", "Line No.", "Description", "Quantity", "Unit", "Unit Price (AED)", "Line Amount (AED)",
                   "VAT Rate (%)", "VAT (AED)", "Line Total (AED)", "Document Total (AED)", "Status", "Review Reason",
                   "Source File"]
PETTY_COLUMNS = ["Document Code", "Date", "Merchant", "Merchant TRN", "Receipt No.", "Description", "Subtotal (AED)",
                 "VAT (AED)", "Total (AED)", "Balance (AED)", "Status", "Review Reason"]
DOC_TYPES = {"invoice": "Invoice", "credit_note": "Credit note", "petty_cash": "Receipt", "petty_refund": "Refund"}


def month_range(ym: str) -> tuple[date, date]:
    y, m = (int(x) for x in ym.split("-"))
    start = date(y, m, 1)
    end = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return start, end


def _month_name(ym: str) -> str:
    y, m = (int(x) for x in ym.split("-"))
    return date(y, m, 1).strftime("%B %Y")


def _num(v):
    return None if v is None else float(Decimal(str(v)))


def _status(r: dict) -> str:
    return r.get("document_status") or r.get("invoice_status") or ""


def _reason(r: dict, status: str) -> str | None:
    from uc3common.labels import humanise

    if status in ("extracted", "reviewer_fixed", "not_payable"):
        return None
    return humanise(r.get("status_reason")) or None


def _fill(status: str):
    from uc3common import xlstyle

    return xlstyle.REVIEW if status == "needs_review" else xlstyle.DUPLICATE if status == "duplicate_blocked" else (
        xlstyle.FAILED if status in ("rejected", "error") else None)


def build_ap_import(rows: list[dict], outlet_id: str, ym: str, outlet_name: str | None = None) -> bytes:
    from openpyxl import Workbook

    from uc3common import xlstyle
    from uc3common.labels import status_name

    wb = Workbook()
    ws = wb.active
    ws.title = "Invoices"
    docs = {r["document_code"] for r in rows}
    review = {r["document_code"] for r in rows if _status(r) == "needs_review"}
    xlstyle.title_block(ws, "Accounts Payable Import", [
        ("Outlet", f"{outlet_name} ({outlet_id})" if outlet_name else outlet_id), ("Month", _month_name(ym)),
        ("Documents", f"{len(docs)} ({len(review)} awaiting review)"), ("Currency", "AED")], len(INVOICE_COLUMNS))
    summary: dict = defaultdict(lambda: {"count": 0, "total": Decimal("0")})
    seen_docs = set()
    data, fills = [], []
    for r in rows:
        status = _status(r)
        sign = -1 if r["doc_type"] == "credit_note" else 1
        rate = _num(r.get("vat_rate"))
        data.append([r["document_code"], DOC_TYPES.get(r["doc_type"], r["doc_type"]), r.get("supplier_id"),
                     r.get("supplier_name") or r.get("supplier_name_raw"), r.get("trn") or r.get("trn_raw"),
                     r["invoice_number"], r["invoice_date"], r.get("line_no"), r.get("description"),
                     _num(r.get("quantity")), r.get("unit"), _num(r.get("unit_price")),
                     _num(r.get("net_amount")) and sign * _num(r.get("net_amount")),
                     None if rate is None else round(rate * 100, 2),
                     _num(r.get("line_vat")) and sign * _num(r.get("line_vat")),
                     _num(r.get("line_total")) and sign * _num(r.get("line_total")), sign * _num(r["total"]),
                     status_name(status), _reason(r, status), r.get("original_name")])
        fills.append(_fill(status))
        if r["document_code"] not in seen_docs:
            seen_docs.add(r["document_code"])
            key = (status_name(status), r.get("supplier_name") or r.get("supplier_name_raw") or "Unknown supplier")
            summary[key]["count"] += 1
            summary[key]["total"] += sign * Decimal(str(r["total"]))
    end = xlstyle.table(ws, INVOICE_COLUMNS, data, fills=fills, dates={6}, numeric={7, 9, 13}, money={11, 12, 14, 15, 16},
                        bold_cols={5, 16}, widths=[14, 12, 11, 30, 17, 15, 13, 8, 34, 10, 8, 13, 14, 10, 12, 14, 15, 15, 40, 28])
    xlstyle.legend(ws, end, [(xlstyle.REVIEW, "Awaiting review: do not import until resolved"),
                             (xlstyle.DUPLICATE, "Duplicate: do not import")])
    s2 = wb.create_sheet("Summary")
    xlstyle.title_block(s2, "Summary by Supplier", [("Outlet", outlet_name or outlet_id), ("Month", _month_name(ym))], 4)
    srows = [[status, supplier, v["count"], float(v["total"])] for (status, supplier), v in sorted(summary.items())]
    xlstyle.table(s2, ["Status", "Supplier", "Documents", "Total (AED)"], srows, numeric={2}, money={3},
                  widths=[18, 36, 12, 16],
                  fills=[xlstyle.REVIEW if r[0] == "Awaiting review" else None for r in srows],
                  total_row=["Total", "", sum(r[2] for r in srows), sum(r[3] for r in srows)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_petty_cash(rows: list[dict], outlets: list[dict], ym: str) -> bytes:
    from openpyxl import Workbook

    from uc3common import xlstyle
    from uc3common.labels import status_name

    wb = Workbook()
    summary_ws = wb.active
    summary_ws.title = "Summary"
    xlstyle.title_block(summary_ws, "Petty Cash Summary", [("Month", _month_name(ym)), ("Currency", "AED")], 5)
    by_outlet = defaultdict(list)
    for r in rows:
        by_outlet[r["outlet_id"]].append(r)
    sums = []
    for o in outlets:
        ws = wb.create_sheet(o["outlet_code"])
        float_amt = Decimal(str(o.get("petty_cash_float") or 0))
        place = ", ".join(x for x in (o.get("area"), o.get("emirate")) if x)
        xlstyle.title_block(ws, f"Petty Cash: {o.get('name_en') or o['outlet_code']}", [
            ("Outlet", f"{o.get('name_en') or ''} ({o['outlet_id']})"), ("Location", place or "-"),
            ("Month", _month_name(ym)), ("Opening float (AED)", f"{float_amt:,.2f}")], len(PETTY_COLUMNS))
        balance = float_amt
        spent = refunds = Decimal("0")
        data, fills = [], []
        for r in by_outlet.get(o["outlet_id"], []):
            status = _status(r)
            total = Decimal(str(r["total"]))
            signed = -total if r["doc_type"] == "petty_refund" else total
            if status not in ("duplicate_blocked", "rejected"):
                balance -= signed
                if signed >= 0:
                    spent += signed
                else:
                    refunds += -signed
            data.append([r["document_code"], r["invoice_date"], r.get("supplier_name_raw"), r.get("trn_raw"),
                         r["invoice_number"], r.get("description"), _num(r["subtotal"]), _num(r["vat_amount"]),
                         float(signed), float(balance), status_name(status), _reason(r, status)])
            fills.append(_fill(status))
        end = xlstyle.table(ws, PETTY_COLUMNS, data, fills=fills, dates={1}, money={6, 7, 8, 9}, bold_cols={9},
                            widths=[14, 13, 30, 17, 14, 30, 14, 11, 13, 14, 16, 40],
                            total_row=["Total", "", "", "", "", "", None, None, float(spent - refunds), float(balance), "", ""])
        xlstyle.legend(ws, end, [(xlstyle.REVIEW, "Awaiting review"), (xlstyle.DUPLICATE, "Duplicate: not counted")])
        sums.append([o.get("name_en") or o["outlet_code"], float(float_amt), float(spent), float(refunds), float(balance)])
    xlstyle.table(summary_ws, ["Outlet", "Opening Float (AED)", "Spent (AED)", "Refunds (AED)", "Closing Balance (AED)"],
                  sums, money={1, 2, 3, 4}, bold_cols={4}, widths=[34, 18, 16, 16, 20],
                  fills=[xlstyle.FAILED if r[4] < 0 else None for r in sums],
                  total_row=["Total", sum(r[1] for r in sums), sum(r[2] for r in sums), sum(r[3] for r in sums),
                             sum(r[4] for r in sums)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def rebuild(deps, ctx, outlet_id: str, months: list[str], petty_months: list[str]) -> list[str]:
    """Rebuild the outlet-month accounting imports and the petty-cash workbooks touched by this file."""
    written = []
    names = {o["outlet_id"]: o.get("name_en") for o in deps.outlets}
    for ym in months:
        start, end = month_range(ym)
        data = build_ap_import(deps.readers.month_invoices(deps.conn, outlet_id, start, end), outlet_id, ym,
                               names.get(outlet_id))
        written.append(deps.blob.put("outputs", f"{outlet_id}/{ym}/AP_IMPORT_{outlet_id}_{ym}.xlsx", data, XLSX))
    for ym in petty_months:
        start, end = month_range(ym)
        data = build_petty_cash(deps.readers.month_petty(deps.conn, start, end), deps.outlets, ym)
        written.append(deps.blob.put("outputs", f"petty-cash/PETTY_CASH_{ym}.xlsx", data, XLSX))
    return written
