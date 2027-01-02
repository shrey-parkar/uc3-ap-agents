"""The four files of a payment run version (docs/phase1/07_file_formats.md), in outputs/batches/<batch>/v<n>/:
  BANK_<batch>_v<n>.csv        bank bulk file UC3-BULK-1 (validated before it is stored)
  APPROVAL_<batch>_v<n>.pdf/.xlsx   approval pack: totals, per supplier what is paid and why, deferred and
                               excluded with reasons, differences, version history
  SOA/<supplier>.pdf           statement of account per supplier in the run
  RECON_<batch>_v<n>.xlsx      every reconciliation difference with its explanation and action
"""
from __future__ import annotations

import io
from decimal import Decimal

from uc3common import bankfile

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ACTIONS = {"MISSING_INVOICE": "Request a copy of the invoice; not paid in this run.",
           "UNAPPLIED_CREDIT": "Credit applied in this run.",
           "PRICE_DIFFERENCE": "Payment held; agree the price with the supplier.",
           "RECEIVED_NOT_INVOICED": "Nothing to pay yet; expect the supplier's invoice.",
           "INVOICED_NOT_RECEIVED": "Payment held until delivery is confirmed.",
           "STATEMENT_UNKNOWN_PAYMENT": "Accountant to check the payment with the supplier.",
           "NOT_ON_STATEMENT": "Paid if received; inform the supplier."}


def bank_file(version: dict, company: dict, plan, suppliers: dict) -> tuple[bytes, str]:
    by_sup: dict[str, list] = {}
    for ln in plan.pay_lines:
        by_sup.setdefault(ln["supplier_id"], []).append(ln)
    payments = []
    for sid, lines in sorted(by_sup.items()):
        for ln in lines:
            payments.append({"name": suppliers[sid]["name_en"], "iban": ln["iban"], "bic": ln["bic"], "amount": ln["amount"],
                             "reference": f"{version['batch_code']} {ln['invoice_number']}"})
    text, digest = bankfile.write(version["batch_code"], version["version_no"], company["company_iban"],
                                  str(version["run_date"]), payments)
    problems = bankfile.validate(text, allowed_ibans={s["iban"] for s in suppliers.values()})
    if problems:
        raise ValueError("bank file failed validation: " + "; ".join(p.message for p in problems[:5]))
    return text.encode("utf-8"), digest


BRAND = "#3F2A9E"
LINE = "#D1D5DB"
SOFT = "#F3F0FF"
TYPE_NAMES = {"invoice": "Invoice", "credit_note": "Credit note", "petty_cash": "Receipt", "petty_refund": "Refund"}


def _d(v) -> str:
    from uc3common.labels import date_text

    return date_text(v)


def _aed(v) -> str:
    try:
        return f"{Decimal(str(v)):,.2f}"
    except Exception:
        return "" if v is None else str(v)


def _pdf(story_fn, title: str = "", company: dict | None = None) -> bytes:
    """A4 with a brand bar, the company name in the header and page numbers in the footer."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate

    company = company or {}

    def frame(canvas, doc):
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(colors.HexColor(BRAND))
        canvas.rect(0, h - 10, w, 10, stroke=0, fill=1)
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.setFillColor(colors.HexColor(BRAND))
        canvas.drawString(40, h - 28, (company.get("company_name_en") or "Al Bahar Restaurants Group LLC"))
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#6B7280"))
        if company.get("company_trn"):
            canvas.drawRightString(w - 40, h - 28, f"TRN {company['company_trn']}")
        canvas.setStrokeColor(colors.HexColor(LINE))
        canvas.line(40, 36, w - 40, 36)
        canvas.drawString(40, 24, title)
        canvas.drawRightString(w - 40, 24, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=50, bottomMargin=50,
                            title=title, author=(company.get("company_name_en") or "Al Bahar"))
    doc.build(story_fn(), onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()


def _styles():
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    s = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=s["Title"], fontName="Helvetica-Bold", fontSize=17, leading=21, alignment=0,
                           textColor=colors.HexColor("#111827"), spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=s["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14,
                        textColor=colors.HexColor(BRAND), spaceBefore=10, spaceAfter=5, keepWithNext=1)
    body = ParagraphStyle("b", parent=s["BodyText"], fontName="Helvetica", fontSize=8.5, leading=11,
                          textColor=colors.HexColor("#1F2937"))
    return title, h2, body


def _table(rows, widths=None, numeric: set[int] | None = None, total: bool = False, shade: list | None = None):
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    numeric = numeric or set()
    t = Table(rows, colWidths=widths, repeatRows=1)
    style = [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
             ("FONTSIZE", (0, 0), (-1, -1), 8), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
             ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(BRAND)),
             ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(LINE)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    for c in numeric:
        style.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    for r in range(2, len(rows), 2):
        style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#FAFAFF")))
    for r, color in enumerate(shade or [], start=1):
        if color:
            style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor(color)))
    if total:
        style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(SOFT))]
    t.setStyle(TableStyle(style))
    return t


def _facts(pairs, body):
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    rows = [[Paragraph(f"<font color='#6B7280'>{a}</font>", body), Paragraph(f"<b>{b}</b>", body)] for a, b in pairs]
    t = Table(rows, colWidths=[130, 385])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(SOFT)),
                           ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor(LINE)),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def _names(plan) -> dict:
    return {sid: sm.get("name", sid) for sid, sm in plan.suppliers.items()}


def approval_pack_pdf(version: dict, company: dict, plan, history: list[dict], cash_limit: Decimal) -> bytes:
    from reportlab.platypus import Paragraph, Spacer

    from uc3common.labels import flag_title, humanise

    title, h2, body = _styles()
    names = _names(plan)
    run = f"{version['batch_code']} (version {version['version_no']})"

    def story():
        s = [Paragraph(f"Payment Run Approval Sheet: {run}", title),
             _facts([("Company", company.get("company_name_en", "")), ("Run date", _d(version["run_date"])),
                     ("Pays invoices due by", _d(version["pay_until"])), ("Cash limit", f"AED {cash_limit:,.2f}"),
                     ("Total to pay", f"AED {plan.total:,.2f}"),
                     ("Suppliers / invoices", f"{len({ln['supplier_id'] for ln in plan.pay_lines})} / {len(plan.pay_lines)}"),
                     ("Bank file fingerprint (SHA-256)", f"<font size=6.5>{version.get('sha', '')}</font>")], body),
             Paragraph("Payments by supplier", h2)]
        rows = [["Supplier", "Invoices paid", "Amount (AED)", "Reason"]]
        tot = Decimal("0")
        for sid, sm in sorted(plan.suppliers.items(), key=lambda kv: kv[1].get("name", "")):
            if not sm.get("paid"):
                continue
            tot += sm.get("amount", 0)
            rows.append([Paragraph(sm.get("name", sid), body), Paragraph(", ".join(sm.get("paid", [])), body),
                         _aed(sm.get("amount", 0)), Paragraph(humanise(sm.get("reason")), body)])
        rows.append(["Total", "", _aed(tot), ""])
        s.append(_table(rows, [120, 120, 70, 205], numeric={2}, total=True))
        for kind, label, shade in (("deferred", "Deferred to a later run", "#FEF9C3"),
                                   ("excluded", "Excluded payments (action needed)", "#FEE2E2")):
            lines = [ln for ln in plan.lines if ln["line_type"] == kind]
            if lines:
                s += [Paragraph(label, h2)]
                s.append(_table([["Supplier", "Invoice", "Amount (AED)", "Reason"]] +
                                [[Paragraph(names.get(ln["supplier_id"], ln["supplier_id"]), body), ln.get("invoice_number", ""),
                                  _aed(ln["amount"]), Paragraph(humanise(ln["reason"]), body)] for ln in lines],
                                [120, 90, 70, 235], numeric={2}))
        credits = [ln for ln in plan.lines if ln["line_type"] == "credit_applied"]
        if credits:
            s += [Paragraph("Credit notes applied", h2)]
            s.append(_table([["Supplier", "Against invoice", "Credit note", "Amount (AED)"]] +
                            [[Paragraph(names.get(ln["supplier_id"], ln["supplier_id"]), body), ln.get("invoice_number", ""),
                              (ln.get("refs") or {}).get("credit_note", ""), _aed(ln["amount"])] for ln in credits],
                            [160, 120, 120, 115], numeric={3}))
        diffs = [ln for ln in plan.lines if ln["line_type"] == "difference"]
        if diffs:
            s += [Paragraph("Reconciliation differences", h2)]
            s.append(_table([["Supplier", "Type", "Amount (AED)", "Explanation"]] +
                            [[Paragraph(names.get(ln["supplier_id"], ln["supplier_id"]), body),
                              Paragraph(flag_title(ln["diff_type"]), body),
                              "" if ln["amount"] is None else _aed(ln["amount"]),
                              Paragraph(humanise(ln.get("explanation") or ln["reason"]), body)] for ln in diffs],
                            [110, 95, 65, 245], numeric={2}))
        if history:
            s += [Paragraph("Earlier versions of this run", h2)]
            s.append(_table([["Version", "Status", "Reason for rejection"]] +
                            [[f"Version {h['version_no']}", h["status"].replace("_", " ").capitalize(),
                              Paragraph(h.get("reject_reason") or "", body)] for h in history], [70, 80, 365]))
        s += [Spacer(1, 14), Paragraph("Approval: two different accountants must approve this version. Approving "
                                       "confirms exactly the bank file identified by the fingerprint above.", body)]
        return s

    return _pdf(story, f"Payment run {run}", company)


def approval_pack_xlsx(version: dict, plan) -> bytes:
    from openpyxl import Workbook

    from uc3common import xlstyle
    from uc3common.labels import flag_title, humanise

    names = _names(plan)
    kinds = {"pay": "Payment", "deferred": "Deferred", "excluded": "Excluded", "credit_applied": "Credit applied",
             "difference": "Reconciliation difference"}
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    xlstyle.title_block(ws, f"Payment Run {version['batch_code']} (Version {version['version_no']})", [
        ("Run date", _d(version.get("run_date"))), ("Pays invoices due by", _d(version.get("pay_until"))),
        ("Total to pay (AED)", f"{plan.total:,.2f}"), ("Invoices paid", str(len(plan.pay_lines)))], 4)
    rows = []
    for sid, sm in sorted(plan.suppliers.items(), key=lambda kv: kv[1].get("name", "")):
        rows.append([sm.get("name", sid), len(sm.get("paid", [])), float(sm.get("amount", 0)), humanise(sm.get("reason"))])
    xlstyle.table(ws, ["Supplier", "Invoices Paid", "Amount (AED)", "Reason"], rows, numeric={1}, money={2},
                  bold_cols={2}, widths=[36, 14, 16, 80],
                  total_row=["Total", sum(r[1] for r in rows), sum(r[2] for r in rows), ""])
    ws2 = wb.create_sheet("All Lines")
    xlstyle.title_block(ws2, "All Lines of the Payment Run", [("Run", f"{version['batch_code']} v{version['version_no']}")], 7)
    fills = {"pay": None, "deferred": xlstyle.REVIEW, "excluded": xlstyle.FAILED, "credit_applied": xlstyle.GOOD,
             "difference": xlstyle.DUPLICATE}
    data = [[kinds.get(ln["line_type"], ln["line_type"]), names.get(ln["supplier_id"], ln["supplier_id"]),
             ln.get("invoice_number"), None if ln.get("amount") is None else float(ln["amount"]),
             _d(ln.get("due_date")), humanise(ln.get("explanation") or ln["reason"]),
             flag_title(ln["diff_type"]) if ln.get("diff_type") else None] for ln in plan.lines]
    xlstyle.table(ws2, ["Line Type", "Supplier", "Invoice No.", "Amount (AED)", "Due Date", "Reason", "Difference Type"],
                  data, money={3}, widths=[24, 34, 16, 15, 14, 80, 28], fills=[fills.get(ln["line_type"]) for ln in plan.lines])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def soa_pdf(version: dict, supplier: dict, invoices: list[dict], payments: list[dict], plan,
            company: dict | None = None) -> bytes:
    from reportlab.platypus import Paragraph, Spacer

    from uc3common.labels import flag_title, humanise

    title, h2, body = _styles()
    company = company or {}
    sid = supplier["supplier_id"]

    def story():
        s = [Paragraph("Statement of Account", title),
             _facts([("To", f"{supplier['name_en']} ({sid})"), ("Supplier TRN", supplier.get("trn") or "-"),
                     ("From", company.get("company_name_en", "Al Bahar Restaurants Group LLC")),
                     ("Statement date", _d(version["run_date"])),
                     ("Payment run", f"{version['batch_code']} (version {version['version_no']})"), ("Currency", "AED")], body),
             Spacer(1, 6), Paragraph("Dear Sir or Madam, please find below the open items on your account with us as at "
                                     "the statement date, and the payment we are making in this payment run.", body),
             Paragraph("Open items", h2)]
        rows = [["Date", "Document No.", "Type", "Amount (AED)", "Settled (AED)", "Open (AED)"]]
        open_total = Decimal("0")
        for i in sorted(invoices, key=lambda x: str(x["invoice_date"])):
            settled = Decimal(str(i.get("amount_settled") or 0))
            total = Decimal(str(i["total"]))
            sign = -1 if i["doc_type"] == "credit_note" else 1
            open_total += sign * (total - settled)
            rows.append([_d(i["invoice_date"]), i["invoice_number"], TYPE_NAMES.get(i["doc_type"], i["doc_type"]),
                         _aed(sign * total), _aed(settled), _aed(sign * (total - settled))])
        rows.append(["", "", "Total open", "", "", _aed(open_total)])
        s.append(_table(rows, [70, 110, 75, 85, 85, 90], numeric={3, 4, 5}, total=True))
        this_run = sum((ln["amount"] for ln in plan.pay_lines if ln["supplier_id"] == sid), Decimal("0"))
        paid_now = [ln for ln in plan.pay_lines if ln["supplier_id"] == sid]
        s += [Paragraph("Payment in this run", h2)]
        if paid_now:
            s.append(_table([["Invoice No.", "Due date", "Amount paid (AED)"]] +
                            [[ln.get("invoice_number", ""), _d(ln.get("due_date")), _aed(ln["amount"])] for ln in paid_now] +
                            [["Total", "", _aed(this_run)]], [190, 150, 175], numeric={2}, total=True))
        else:
            s.append(Paragraph("No payment to your account is included in this run.", body))
        s += [Spacer(1, 6), _facts([("Open balance before this run", f"AED {open_total:,.2f}"),
                                    ("Paid in this run", f"AED {this_run:,.2f}"),
                                    ("Open balance after this run", f"AED {open_total - this_run:,.2f}")], body)]
        diffs = [ln for ln in plan.lines if ln["line_type"] == "difference" and ln["supplier_id"] == sid]
        if diffs:
            s += [Paragraph("Items to agree with you", h2)]
            s.append(_table([["Type", "Amount (AED)", "Details"]] +
                            [[Paragraph(flag_title(d["diff_type"]), body), "" if d["amount"] is None else _aed(d["amount"]),
                              Paragraph(humanise(d.get("explanation") or d["reason"]), body)] for d in diffs],
                            [120, 80, 315], numeric={1}))
        s += [Spacer(1, 12), Paragraph("Please let us know within 14 days if your records differ. Payments are made only "
                                       "to the bank account we hold on file for you.", body),
              Spacer(1, 18), Paragraph("Accounts Payable<br/>" + (company.get("company_name_en") or "Al Bahar Restaurants Group LLC"), body)]
        return s

    return _pdf(story, f"Statement of account · {supplier['name_en']}", company)


def recon_xlsx(plan) -> bytes:
    from openpyxl import Workbook

    from uc3common import xlstyle
    from uc3common.labels import flag_title, humanise

    names = _names(plan)
    wb = Workbook()
    ws = wb.active
    ws.title = "Differences"
    diffs = [ln for ln in plan.lines if ln["line_type"] == "difference"]
    xlstyle.title_block(ws, "Reconciliation Report", [("Differences found", str(len(diffs))),
                                                     ("Compared", "Our books, goods received notes and supplier statements")], 6)
    data, fills = [], []
    for ln in diffs:
        refs = ln.get("refs") or {}
        data.append([names.get(ln["supplier_id"], ln["supplier_id"]), flag_title(ln["diff_type"]),
                     None if ln["amount"] is None else float(ln["amount"]),
                     refs.get("reference") or refs.get("invoice") or refs.get("credit_note") or refs.get("grn"),
                     humanise(ln.get("explanation") or ln["reason"]), ACTIONS.get(ln["diff_type"])])
        fills.append(xlstyle.FAILED if ln["diff_type"] in ("PRICE_DIFFERENCE", "INVOICED_NOT_RECEIVED") else None)
    xlstyle.table(ws, ["Supplier", "Category", "Amount (AED)", "Reference", "Explanation", "Action"], data,
                  money={2}, fills=fills, widths=[34, 28, 15, 20, 80, 36])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
