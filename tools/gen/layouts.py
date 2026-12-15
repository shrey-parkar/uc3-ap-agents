"""PDF designs for the synthetic documents (reportlab).

Every render function returns (pdf_bytes, printed) where `printed` records exactly what was put
on the page (names, numbers, dates, amounts, IBAN, terms). Labels are built from `printed`, so
they always describe the document as it really looks.

Layouts
  L01_bilingual_classic  bordered bilingual tax invoice, dd/mm/yyyy dates, bank details
  L02_modern_en          coloured header band, English, "08 Dec 2026"
  L03_vat_per_line       compact serif, VAT column per line, ISO dates, no bank details
  L04_arabic_first       Arabic-dominant header and labels, Arabic-Indic digits beside Latin ones
  L05_credit_note        bilingual credit note referencing an invoice
  L06_thermal_receipt    80 mm shop receipt (petty cash)
  L07_refund_slip        small refund slip (petty-cash credit)
  L08_statement          supplier statement of account, multi-page
  L09_sales_report       outlet daily sales (Z) report, not a bill
  L10_plain_letter       letter-style invoice, no table borders, amount in words
"""
from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import arabic_reshaper
from reportlab.lib.colors import HexColor, black, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

try:
    from bidi import get_display
except ImportError:  # python-bidi < 0.5
    from bidi.algorithm import get_display

FONTS = Path(__file__).resolve().parent / "fonts"
A4 = (595.27, 841.89)
_registered = False


def register_fonts() -> None:
    global _registered
    if _registered:
        return
    for name, file in [("DV", "DejaVuSans.ttf"), ("DVB", "DejaVuSans-Bold.ttf"),
                       ("LS", "LiberationSans-Regular.ttf"), ("LSB", "LiberationSans-Bold.ttf"),
                       ("LR", "LiberationSerif-Regular.ttf"), ("LRB", "LiberationSerif-Bold.ttf"),
                       ("LM", "LiberationMono-Regular.ttf")]:
        pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))
    _registered = True


def shape_ar(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def fmt(x: Decimal) -> str:
    return f"{abs(x):,.2f}"


def qty_fmt(q: Decimal) -> str:
    q = abs(q)
    return f"{q:.0f}" if q == q.to_integral() else f"{q:.3f}".rstrip("0")


ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" and " + words(n % 100) if n % 100 else "")
    for unit, name in ((1_000_000, "million"), (1000, "thousand")):
        if n >= unit:
            return words(n // unit) + f" {name}" + ((" " if n % unit >= 100 else " and ") + words(n % unit) if n % unit else "")
    return str(n)


def amount_in_words(x: Decimal) -> str:
    x = abs(x)
    dirhams = int(x)
    fils = int((x - dirhams) * 100)
    s = words(dirhams).capitalize() + " dirhams"
    if fils:
        s += f" and {words(fils)} fils"
    return s + " only"


ADDR_BUILDINGS = ["Warehouse 14", "Plot 22", "Unit B-7", "Office 305", "Shed 9", "Block C", "Warehouse 41", "Building 6"]
ADDR_AREAS = [("Al Quoz Industrial 3", "Dubai"), ("Ras Al Khor", "Dubai"), ("Mussafah M-12", "Abu Dhabi"),
              ("Al Qusais Industrial 2", "Dubai"), ("Industrial Area 6", "Sharjah"), ("Jebel Ali Ind. 1", "Dubai"),
              ("Al Awir", "Dubai"), ("Dubai Investments Park", "Dubai")]
PALETTE = ["#1F6F50", "#8C2F39", "#1D4E89", "#7A5C1E", "#4B3F72", "#0F6E78", "#A4502B", "#2F4858"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def supplier_address(key: int) -> str:
    b = ADDR_BUILDINGS[key % len(ADDR_BUILDINGS)]
    area, emirate = ADDR_AREAS[(key * 3) % len(ADDR_AREAS)]
    return f"{b}, {area}, {emirate}, UAE"


class Page:
    """Small drawing helper around a reportlab canvas."""

    def __init__(self, size=A4):
        register_fonts()
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=size, invariant=1)
        self.w, self.h = size

    def t(self, x, y, s, font="LS", size=9, color=black, align="left"):
        self.c.setFillColor(color)
        self.c.setFont(font, size)
        {"left": self.c.drawString, "right": self.c.drawRightString, "center": self.c.drawCentredString}[align](x, y, str(s))

    def ar(self, x, y, s, size=10, bold=False, color=black, align="right"):
        self.t(x, y, shape_ar(s), "DVB" if bold else "DV", size, color, align)

    def line(self, x1, y1, x2, y2, width=0.6, color=black):
        self.c.setStrokeColor(color)
        self.c.setLineWidth(width)
        self.c.line(x1, y1, x2, y2)

    def rect(self, x, y, w, h, fill=None, stroke=black, width=0.6):
        self.c.setLineWidth(width)
        if stroke is not None:
            self.c.setStrokeColor(stroke)
        if fill is not None:
            self.c.setFillColor(fill)
        self.c.rect(x, y, w, h, fill=1 if fill is not None else 0, stroke=1 if stroke is not None else 0)

    def new_page(self):
        self.c.showPage()

    def done(self) -> bytes:
        self.c.save()
        return self.buf.getvalue()


# ---------------------------------------------------------------- shared pieces
def parties(doc, company, outlets):
    """Who the document is from and to, as it will be printed."""
    if doc.unknown:
        name_en, name_ar, trn, iban, bilingual, key = doc.unknown["name_en"], None, doc.unknown["trn"], doc.unknown["iban"], False, 99
    else:
        s = doc.creditor
        bilingual = s["bilingual"]
        name_en = doc.printed_name or s["name_en"]
        name_ar = doc.printed_name_ar or (s["name_ar"] if bilingual else None)
        trn, iban, key = s["trn"], doc.printed_iban or s["bank"]["iban"], int(s["creditor_id"][3:])
    outlet = outlets[doc.addressed_outlet or doc.outlet_id]
    return {
        "name_en": name_en, "name_ar": name_ar, "trn": trn, "iban": iban, "bilingual": bilingual,
        "address": supplier_address(key), "color": HexColor(PALETTE[key % len(PALETTE)]),
        "bill_to": f"{company['legal_name_en']} – {outlet['name_en'].split('– ')[-1]}",
        "bill_to_ar": f"{company['legal_name_ar']} – {outlet['name_ar'].split('– ')[-1]}",
        "company_trn": company["trn"], "outlet_name": outlet["name_en"],
    }


def printed_base(doc, p, date_text, iban_printed, terms_printed, extra=None):
    out = {
        "name_as_printed": p["name_en"], "name_ar_as_printed": p["name_ar"], "trn": p["trn"],
        "address": p["address"], "bank_iban_on_document": p["iban"] if iban_printed else None,
        "number": doc.number, "date_text": date_text, "addressed_to": p["bill_to"],
        "payment_terms_as_printed": terms_printed,
    }
    out.update(extra or {})
    return out


def terms_text(doc):
    return doc.creditor["terms_text"] if doc.creditor else "Net 30"


# ---------------------------------------------------------------- L01
def L01_bilingual_classic(doc, company, outlets):
    p = parties(doc, company, outlets)
    pg = Page()
    W, H = pg.w, pg.h
    pg.rect(30, 30, W - 60, H - 60, width=1.2)
    pg.t(45, H - 70, p["name_en"], "LSB", 15, p["color"])
    if p["name_ar"]:
        pg.ar(W - 45, H - 70, p["name_ar"], 14, True, p["color"])
    pg.t(45, H - 86, p["address"], "LS", 8.5)
    pg.t(45, H - 98, f"TRN: {p['trn']}", "LS", 8.5)
    pg.ar(W - 45, H - 98, f"الرقم الضريبي: {p['trn']}", 8.5)
    pg.line(30, H - 110, W - 30, H - 110, 1)
    pg.t(W / 2, H - 132, "TAX INVOICE", "LSB", 14, align="center")
    pg.ar(W / 2 + 60, H - 150, "فاتورة ضريبية", 12, True, align="center")
    d = doc.date.strftime("%d/%m/%Y")
    rows = [("Invoice No.", doc.number, "رقم الفاتورة"), ("Invoice Date", d, "تاريخ الفاتورة"),
            ("Payment Terms", terms_text(doc), "شروط الدفع")]
    y = H - 180
    for en, val, arl in rows:
        pg.t(45, y, en, "LSB", 9); pg.t(140, y, val, "LS", 9); pg.ar(W - 45, y, arl, 9)
        y -= 15
    pg.rect(45, y - 52, W - 90, 52, fill=HexColor("#F4F4F4"), stroke=None)
    pg.t(52, y - 14, "Bill To:", "LSB", 9); pg.ar(W - 52, y - 14, "إلى:", 9, True)
    pg.t(52, y - 28, p["bill_to"], "LS", 9)
    pg.ar(W - 52, y - 28, p["bill_to_ar"], 9)
    pg.t(52, y - 42, f"Customer TRN: {p['company_trn']}", "LS", 8.5)
    y -= 75
    cols = [(45, "#", "م"), (70, "Description", "الوصف"), (300, "Qty", "الكمية"), (350, "Unit", "الوحدة"),
            (400, "Unit Price", "سعر الوحدة"), (480, "Amount", "المبلغ")]
    pg.rect(45, y - 24, W - 90, 30, fill=p["color"], stroke=None)
    for x, en, arl in cols:
        pg.t(x + 3, y - 3, en, "LSB", 8.5, white)
        pg.ar(x + 3, y - 17, arl, 7.5, color=white, align="left")
    y -= 40
    for i, l in enumerate(doc.lines, 1):
        pg.t(48, y, str(i)); pg.t(73, y, l.description); pg.t(303, y, qty_fmt(l.qty)); pg.t(353, y, l.unit)
        pg.t(470, y, fmt(l.price), align="right"); pg.t(W - 50, y, fmt(l.amount), align="right")
        pg.line(45, y - 6, W - 45, y - 6, 0.3)
        y -= 20
    y -= 10
    for en, arl, v, bold in (("Subtotal", "المجموع الفرعي", doc.subtotal, False), ("VAT 5%", "ضريبة القيمة المضافة ٥٪", doc.vat, False),
                             ("Total (AED)", "الإجمالي بالدرهم", doc.total, True)):
        pg.t(280, y, en, "LSB" if bold else "LS", 10 if bold else 9)
        pg.ar(470, y, arl, 8.5, bold)
        pg.t(W - 50, y, fmt(v), "LSB" if bold else "LS", 10 if bold else 9, align="right")
        y -= 17
    pg.line(45, 120, W - 45, 120, 0.5)
    pg.t(45, 104, "Bank details", "LSB", 8.5)
    pg.ar(W - 45, 104, "تفاصيل البنك", 8.5, True)
    bank = doc.creditor["bank"] if doc.creditor else {"bank_name": "Falcon National Bank (fictional)", "bic": "FNBKAEAD"}
    pg.t(45, 91, f"{bank['bank_name']}  ·  IBAN: {p['iban']}  ·  SWIFT: {bank['bic']}", "LS", 8.5)
    pg.t(45, 70, "This is a computer generated invoice. Goods once sold are subject to our return policy.", "LS", 7.5)
    return pg.done(), printed_base(doc, p, d, True, terms_text(doc))


# ---------------------------------------------------------------- L02
def L02_modern_en(doc, company, outlets):
    p = parties(doc, company, outlets)
    pg = Page()
    W, H = pg.w, pg.h
    pg.rect(0, H - 110, W, 110, fill=p["color"], stroke=None)
    pg.t(40, H - 55, p["name_en"].upper(), "LSB", 17, white)
    if p["name_ar"]:
        pg.ar(W - 40, H - 80, p["name_ar"], 11, color=white)
    pg.t(40, H - 75, p["address"], "LS", 8.5, white)
    pg.t(40, H - 90, f"Tax Registration Number {p['trn']}", "LS", 8.5, white)
    pg.t(W - 40, H - 55, "INVOICE", "LSB", 22, white, "right")
    d = f"{doc.date.day:02d} {doc.date.strftime('%b')} {doc.date.year}"
    y = H - 150
    for label, val in (("Invoice #", doc.number), ("Date issued", d), ("Terms", terms_text(doc))):
        pg.t(W - 220, y, label, "LS", 9, HexColor("#666666")); pg.t(W - 40, y, val, "LSB", 9, align="right")
        y -= 15
    pg.t(40, H - 150, "BILLED TO", "LSB", 8.5, HexColor("#666666"))
    pg.t(40, H - 165, p["bill_to"], "LSB", 10)
    pg.t(40, H - 180, f"TRN {p['company_trn']}", "LS", 9)
    y = H - 240
    pg.t(40, y, "ITEM", "LSB", 8.5); pg.t(330, y, "QTY", "LSB", 8.5, align="right")
    pg.t(430, y, "RATE", "LSB", 8.5, align="right"); pg.t(W - 40, y, "AMOUNT", "LSB", 8.5, align="right")
    pg.line(40, y - 6, W - 40, y - 6, 1, p["color"])
    y -= 24
    for i, l in enumerate(doc.lines):
        if i % 2 == 0:
            pg.rect(40, y - 6, W - 80, 20, fill=HexColor("#F2F5F8"), stroke=None)
        pg.t(45, y, f"{l.description} ({l.unit})"); pg.t(330, y, qty_fmt(l.qty), align="right")
        pg.t(430, y, fmt(l.price), align="right"); pg.t(W - 45, y, fmt(l.amount), align="right")
        y -= 20
    y -= 15
    pg.rect(W - 230, y - 62, 190, 72, fill=HexColor("#F2F5F8"), stroke=None)
    for label, v, bold in (("Subtotal", doc.subtotal, False), ("VAT (5%)", doc.vat, False), ("Total due AED", doc.total, True)):
        pg.t(W - 220, y, label, "LSB" if bold else "LS", 10 if bold else 9)
        pg.t(W - 50, y, fmt(v), "LSB" if bold else "LS", 11 if bold else 9, align="right")
        y -= 22
    pg.t(40, 110, "Please transfer to", "LSB", 9)
    bank = doc.creditor["bank"] if doc.creditor else {"bank_name": "Falcon National Bank (fictional)"}
    pg.t(40, 96, f"{bank['bank_name']} – IBAN {p['iban']}", "LS", 9)
    pg.t(40, 70, "Thank you for your business.", "LS", 9, HexColor("#666666"))
    return pg.done(), printed_base(doc, p, d, True, terms_text(doc))


# ---------------------------------------------------------------- L03
def L03_vat_per_line(doc, company, outlets):
    p = parties(doc, company, outlets)
    pg = Page()
    W, H = pg.w, pg.h
    pg.t(40, H - 60, p["name_en"], "LRB", 16)
    y0 = H - 76
    if p["name_ar"]:
        pg.ar(W - 40, H - 60, p["name_ar"], 11)
    pg.t(40, y0, p["address"], "LR", 9)
    pg.t(40, y0 - 12, f"VAT Reg. No. {p['trn']}", "LR", 9)
    pg.t(W - 40, y0, "TAX INVOICE", "LRB", 13, align="right")
    d = doc.date.isoformat()
    pg.t(W - 40, y0 - 16, f"No. {doc.number}", "LR", 9.5, align="right")
    pg.t(W - 40, y0 - 30, f"Date {d}", "LR", 9.5, align="right")
    pg.line(40, y0 - 42, W - 40, y0 - 42, 0.8)
    pg.t(40, y0 - 60, f"Customer: {p['bill_to']}", "LR", 9.5)
    pg.t(40, y0 - 73, f"Customer VAT No. {p['company_trn']}", "LR", 9)
    y = y0 - 110
    heads = [(40, "Description"), (250, "Qty"), (290, "Unit"), (345, "Price"), (405, "Net"), (455, "VAT 5%"), (W - 40, "Total")]
    for x, h in heads:
        pg.t(x, y, h, "LRB", 9, align="right" if x > 240 else "left")
    pg.line(40, y - 5, W - 40, y - 5, 0.8)
    y -= 20
    for l in doc.lines:
        lv = (l.amount * Decimal("0.05")).quantize(Decimal("0.01"))
        pg.t(40, y, l.description, "LR", 9)
        for x, v in ((250, qty_fmt(l.qty)), (290, l.unit), (345, fmt(l.price)), (405, fmt(l.amount)),
                     (455, fmt(lv)), (W - 40, fmt(l.amount + lv))):
            pg.t(x, y, v, "LR", 9, align="right")
        y -= 16
    pg.line(40, y + 6, W - 40, y + 6, 0.4)
    y -= 12
    for label, v in (("Total excl. VAT", doc.subtotal), ("VAT", doc.vat), ("TOTAL AED", doc.total)):
        pg.t(405, y, label, "LRB" if label.startswith("TOTAL") else "LR", 9.5, align="right")
        pg.t(W - 40, y, fmt(v), "LRB" if label.startswith("TOTAL") else "LR", 9.5, align="right")
        y -= 15
    pg.t(40, 80, "E&OE. Claims must be made within 48 hours of delivery.", "LR", 8)
    return pg.done(), printed_base(doc, p, d, False, None)


# ---------------------------------------------------------------- L04
def L04_arabic_first(doc, company, outlets):
    p = parties(doc, company, outlets)
    pg = Page()
    W, H = pg.w, pg.h
    arabic_only = doc.printed_name and doc.printed_name == p["name_ar"]
    pg.ar(W - 40, H - 62, p["name_ar"] or p["name_en"], 17, True, p["color"])
    if not arabic_only:
        pg.t(40, H - 62, p["name_en"], "LSB", 11, p["color"])
    pg.ar(W - 40, H - 82, f"الرقم الضريبي {p['trn'].translate(AR_DIGITS)}", 9)
    pg.t(40, H - 82, f"TRN {p['trn']}", "LS", 8.5)
    pg.t(40, H - 94, p["address"], "LS", 8)
    pg.line(40, H - 104, W - 40, H - 104, 1.5, p["color"])
    pg.ar(W - 40, H - 132, "فاتورة ضريبية", 18, True)
    pg.t(40, H - 132, "Tax Invoice", "LS", 11)
    d = doc.date.strftime("%d/%m/%Y")
    y = H - 160
    for arl, val, en in (("رقم الفاتورة", doc.number, "Invoice No"), ("التاريخ", d, "Date")):
        pg.ar(W - 40, y, arl, 10, True)
        # digits are drawn left-to-right without the bidi pass, as they appear in real Arabic print
        shown = val.translate(AR_DIGITS) if en == "Date" else val
        pg.t(W - 130, y, shown, "DV", 10, align="right")
        pg.t(40, y, f"{en}: {val}", "LS", 9)
        y -= 18
    pg.ar(W - 40, y - 10, "العميل", 10, True)
    pg.ar(W - 40, y - 26, p["bill_to_ar"], 9.5)
    pg.t(40, y - 26, p["bill_to"], "LS", 8.5)
    y -= 70
    pg.rect(40, y - 8, W - 80, 24, fill=HexColor("#EEEEEE"), stroke=None)
    for x, arl, en, al in ((45, "الوصف", "Description", "left"), (330, "الكمية", "Qty", "right"),
                           (440, "السعر", "Price", "right"), (W - 45, "المبلغ", "Amount", "right")):
        pg.ar(x, y + 4, arl, 9, True, align=al)
        pg.t(x, y - 6, en, "LS", 7, HexColor("#555555"), al)
    y -= 26
    for l in doc.lines:
        pg.t(45, y, l.description, "LS", 9); pg.t(330, y, f"{qty_fmt(l.qty)} {l.unit}", "LS", 9, align="right")
        pg.t(440, y, fmt(l.price), "LS", 9, align="right"); pg.t(W - 45, y, fmt(l.amount), "LS", 9, align="right")
        y -= 18
    y -= 10
    for arl, en, v in (("المجموع", "Subtotal", doc.subtotal), ("ضريبة القيمة المضافة ٥٪", "VAT 5%", doc.vat),
                       ("الإجمالي المستحق", "Total AED", doc.total)):
        pg.ar(W - 45, y, arl, 10, arl.startswith("الإجمالي"))
        pg.t(300, y, en, "LS", 9)
        pg.t(400, y, fmt(v), "LSB" if en.startswith("Total") else "LS", 10, align="right")
        y -= 18
    pg.ar(W - 40, 110, "الحساب البنكي", 9, True)
    pg.t(40, 110, f"IBAN {p['iban']}", "LS", 9)
    pg.ar(W - 40, 90, f"شروط الدفع: {terms_text(doc)}", 8.5)
    pg.t(40, 90, f"Terms: {terms_text(doc)}", "LS", 8.5)
    return pg.done(), printed_base(doc, p, d, True, terms_text(doc))


# ---------------------------------------------------------------- L05
def L05_credit_note(doc, company, outlets):
    p = parties(doc, company, outlets)
    pg = Page()
    W, H = pg.w, pg.h
    pg.t(40, H - 60, p["name_en"], "LSB", 14)
    if p["name_ar"]:
        pg.ar(W - 40, H - 60, p["name_ar"], 12, True)
    pg.t(40, H - 75, f"{p['address']}  ·  TRN {p['trn']}", "LS", 8.5)
    pg.rect(40, H - 125, W - 80, 34, fill=HexColor("#FBE9E7"), stroke=None)
    pg.t(50, H - 113, "CREDIT NOTE", "LSB", 16, HexColor("#B3261E"))
    pg.ar(W - 50, H - 113, "إشعار دائن", 14, True, HexColor("#B3261E"))
    d = f"{doc.date.day:02d}-{doc.date.strftime('%b')}-{doc.date.year}"
    y = H - 150
    for label, val in (("Credit Note No.", doc.number), ("Date", d), ("Against Invoice", doc.references_invoice_no),
                       ("Reason", doc.credit_reason)):
        pg.t(40, y, label, "LSB", 9); pg.t(150, y, val, "LS", 9)
        y -= 14
    pg.t(40, y - 8, f"Customer: {p['bill_to']}  (TRN {p['company_trn']})", "LS", 9)
    y -= 45
    pg.t(40, y, "Description", "LSB", 9); pg.t(330, y, "Qty", "LSB", 9, align="right")
    pg.t(430, y, "Unit Price", "LSB", 9, align="right"); pg.t(W - 40, y, "Credit Amount", "LSB", 9, align="right")
    pg.line(40, y - 5, W - 40, y - 5)
    y -= 20
    for l in doc.lines:
        pg.t(40, y, l.description); pg.t(330, y, qty_fmt(l.qty), align="right")
        pg.t(430, y, fmt(l.price), align="right"); pg.t(W - 40, y, fmt(l.amount), align="right")
        y -= 16
    y -= 10
    for label, v in (("Subtotal", doc.subtotal), ("VAT 5%", doc.vat), ("Total credit AED", doc.total)):
        pg.t(430, y, label, "LSB" if "Total" in label else "LS", 9.5, align="right")
        pg.t(W - 40, y, fmt(v), "LSB" if "Total" in label else "LS", 9.5, align="right")
        y -= 15
    pg.t(40, 90, "This amount will be adjusted against your outstanding balance.", "LS", 8.5)
    return pg.done(), printed_base(doc, p, d, False, None)


# ---------------------------------------------------------------- L06 / L07 receipts
def _receipt(doc, refund: bool):
    m = doc.merchant
    n = len(doc.lines)
    size = (227, 300 + 16 * n)
    pg = Page(size)
    W, H = size
    y = H - 28
    pg.t(W / 2, y, m["name_en"].upper()[:30], "LM", 9, align="center"); y -= 13
    pg.ar(W / 2 + 40, y, m["name_ar"], 8.5, align="center"); y -= 13
    if m["trn"]:
        pg.t(W / 2, y, f"TRN {m['trn']}", "LM", 7.5, align="center"); y -= 12
    pg.t(W / 2, y, "REFUND" if refund else ("TAX INVOICE" if m["trn"] else "CASH RECEIPT"), "LM", 9, align="center"); y -= 16
    hh = 9 + (int(doc.key[-2:]) % 11)
    d = f"{doc.date.day:02d}-{doc.date.strftime('%b').upper()}-{doc.date.strftime('%y')} {hh:02d}:{int(doc.key[-3:]) % 60:02d}"
    pg.t(12, y, d, "LM", 7.5)
    if doc.number:
        pg.t(W - 12, y, f"No {doc.number}", "LM", 7.5, align="right")
    y -= 10
    pg.t(12, y, "-" * 40, "LM", 7.5); y -= 12
    for l in doc.lines:
        pg.t(12, y, l.description[:24], "LM", 7.5); pg.t(W - 12, y, fmt(l.amount), "LM", 7.5, align="right"); y -= 13
    pg.t(12, y, "-" * 40, "LM", 7.5); y -= 13
    if m["trn"]:
        pg.t(12, y, "SUBTOTAL", "LM", 7.5); pg.t(W - 12, y, fmt(doc.subtotal), "LM", 7.5, align="right"); y -= 12
        pg.t(12, y, "VAT 5%", "LM", 7.5); pg.t(W - 12, y, fmt(doc.vat), "LM", 7.5, align="right"); y -= 12
    pg.t(12, y, "REFUND AED" if refund else "TOTAL AED", "LM", 9); pg.t(W - 12, y, fmt(doc.total), "LM", 9, align="right"); y -= 14
    pg.t(12, y, "PAID CASH" if not refund else "RETURNED IN CASH", "LM", 7.5); y -= 18
    pg.t(W / 2, y, "THANK YOU", "LM", 7.5, align="center")
    printed = {"name_as_printed": m["name_en"], "name_ar_as_printed": m["name_ar"], "trn": m["trn"], "address": None,
               "bank_iban_on_document": None, "number": doc.number, "date_text": d, "addressed_to": None,
               "payment_terms_as_printed": None}
    return pg.done(), printed


def L06_thermal_receipt(doc, company, outlets):
    return _receipt(doc, refund=False)


def L07_refund_slip(doc, company, outlets):
    return _receipt(doc, refund=True)


# ---------------------------------------------------------------- L08 statement
def L08_statement(doc, company, outlets):
    s = doc.creditor
    p = parties(doc, company, outlets)
    pg = Page()
    W, H = pg.w, pg.h
    rows = doc.stmt_lines
    per_page = 30
    pages = max(1, (len(rows) + per_page - 1) // per_page)
    d = f"{doc.date.day:02d}-{doc.date.strftime('%b')}-{doc.date.year}"
    labels = {"invoice": "Invoice", "payment": "Payment received", "credit_note": "Credit note"}
    for pi in range(pages):
        pg.t(40, H - 55, s["name_en"], "LSB", 14, p["color"])
        if s["bilingual"]:
            pg.ar(W - 40, H - 55, s["name_ar"], 12, True, p["color"])
        pg.t(40, H - 70, f"{p['address']}  ·  TRN {s['trn']}", "LS", 8.5)
        pg.t(40, H - 100, "STATEMENT OF ACCOUNT", "LSB", 14)
        if s["bilingual"]:
            pg.ar(W - 40, H - 100, "كشف حساب", 13, True)
        pg.t(40, H - 120, f"Customer: {company['legal_name_en']} (all outlets)", "LS", 9)
        pg.t(40, H - 133, f"Statement No. {doc.number}    Statement date {d}    Period 01-Nov-2026 to {d}", "LS", 9)
        pg.t(W - 40, H - 120, f"Page {pi + 1} of {pages}", "LS", 8.5, align="right")
        y = H - 165
        for x, h, al in ((40, "Date", "left"), (110, "Description", "left"), (230, "Reference", "left"),
                         (400, "Debit", "right"), (470, "Credit", "right"), (W - 40, "Balance", "right")):
            pg.t(x, y, h, "LSB", 8.5, align=al)
        pg.line(40, y - 5, W - 40, y - 5)
        y -= 18
        if pi == 0:
            pg.t(110, y, "Opening balance", "LS", 8.5)
            pg.t(W - 40, y, f"{doc.opening_balance:,.2f}", "LS", 8.5, align="right")
            y -= 14
        for r in rows[pi * per_page:(pi + 1) * per_page]:
            rd = r["date"]
            pg.t(40, y, f"{rd.day:02d}-{rd.strftime('%b')}-{rd.strftime('%y')}", "LS", 8.5)
            pg.t(110, y, labels[r["type"]], "LS", 8.5)
            pg.t(230, y, r["reference"], "LS", 8.5)
            if r["debit"]:
                pg.t(400, y, fmt(r["debit"]), "LS", 8.5, align="right")
            if r["credit"]:
                pg.t(470, y, fmt(r["credit"]), "LS", 8.5, align="right")
            pg.t(W - 40, y, f"{r['balance']:,.2f}", "LS", 8.5, align="right")
            y -= 14
        if pi == pages - 1:
            closing = rows[-1]["balance"] if rows else doc.opening_balance
            pg.line(40, y + 4, W - 40, y + 4)
            pg.t(110, y - 10, "Closing balance due AED", "LSB", 9.5)
            pg.t(W - 40, y - 10, f"{closing:,.2f}", "LSB", 9.5, align="right")
            pg.t(40, 80, "Please notify us of any discrepancy within 7 days.", "LS", 8.5)
            pg.t(40, 66, f"Bank: {s['bank']['bank_name']}  IBAN {s['bank']['iban']}", "LS", 8.5)
        else:
            pg.t(W - 40, 60, "continued ...", "LS", 8.5, align="right")
            pg.new_page()
    closing = rows[-1]["balance"] if rows else doc.opening_balance
    printed = printed_base(doc, p, d, True, None, {"name_as_printed": s["name_en"], "name_ar_as_printed": s["name_ar"] if s["bilingual"] else None,
                                                   "addressed_to": f"{company['legal_name_en']} (all outlets)",
                                                   "closing_balance": closing, "pages": pages})
    return pg.done(), printed


# ---------------------------------------------------------------- L09 sales report
def L09_sales_report(doc, company, outlets):
    o = outlets[doc.outlet_id]
    sale = doc.sales
    pg = Page()
    W, H = pg.w, pg.h
    pg.t(40, H - 60, o["name_en"], "LSB", 15)
    pg.ar(W - 40, H - 60, o["name_ar"], 12)
    pg.t(40, H - 80, "DAILY SALES REPORT (Z-REPORT)", "LSB", 12)
    d = doc.date.strftime("%a %d %b %Y")
    pg.t(40, H - 96, f"Business date: {d}    Report {doc.number}    POS terminal 01", "LS", 9)
    y = H - 135
    pg.t(40, y, f"Covers: {sale['covers']}", "LS", 10); y -= 25
    for k, v in sale["lines"].items():
        pg.t(60, y, k, "LS", 10); pg.t(400, y, fmt(v), "LS", 10, align="right"); y -= 16
    pg.line(60, y + 6, 400, y + 6)
    for k in ("net", "vat", "gross"):
        label = {"net": "Net sales", "vat": "Output VAT 5%", "gross": "Gross sales AED"}[k]
        pg.t(60, y - 6, label, "LSB" if k == "gross" else "LS", 10)
        pg.t(400, y - 6, fmt(sale[k]), "LSB" if k == "gross" else "LS", 10, align="right")
        y -= 16
    y -= 20
    pg.t(60, y, f"Card {fmt(sale['card'])}    Cash {fmt(sale['cash'])}", "LS", 10)
    pg.t(40, 80, "Internal document – not a supplier bill.", "LS", 8.5)
    printed = {"name_as_printed": o["name_en"], "name_ar_as_printed": o["name_ar"], "trn": None, "address": None,
               "bank_iban_on_document": None, "number": doc.number, "date_text": d, "addressed_to": None,
               "payment_terms_as_printed": None}
    return pg.done(), printed


# ---------------------------------------------------------------- L10
def L10_plain_letter(doc, company, outlets):
    p = parties(doc, company, outlets)
    pg = Page()
    W, H = pg.w, pg.h
    pg.t(W / 2, H - 60, p["name_en"], "LRB", 15, align="center")
    if p["name_ar"]:
        pg.ar(W / 2 + 60, H - 78, p["name_ar"], 11, align="center")
    pg.t(W / 2, H - 94, p["address"], "LR", 9, align="center")
    pg.t(W / 2, H - 106, f"TRN {p['trn']}", "LR", 9, align="center")
    d = f"{doc.date.day} {MONTHS[doc.date.month - 1]} {doc.date.year}"
    pg.t(W - 60, H - 145, d, "LR", 10, align="right")
    pg.t(60, H - 145, "To,", "LR", 10)
    pg.t(60, H - 159, "The Accounts Department", "LR", 10)
    pg.t(60, H - 173, p["bill_to"], "LR", 10)
    pg.t(60, H - 187, f"TRN {p['company_trn']}", "LR", 10)
    pg.t(60, H - 220, f"Invoice Ref: {doc.number}", "LRB", 11)
    pg.t(60, H - 242, "Dear Sir / Madam,", "LR", 10)
    pg.t(60, H - 258, "Please find below our charges for the goods / services supplied:", "LR", 10)
    y = H - 285
    for l in doc.lines:
        pg.t(75, y, f"- {l.description}: {qty_fmt(l.qty)} {l.unit} @ AED {fmt(l.price)}", "LR", 10)
        pg.t(W - 60, y, fmt(l.amount), "LR", 10, align="right")
        y -= 16
    y -= 8
    for label, v in (("Amount before VAT", doc.subtotal), ("VAT at 5%", doc.vat), ("Total payable (AED)", doc.total)):
        pg.t(320, y, label, "LRB" if label.startswith("Total") else "LR", 10)
        pg.t(W - 60, y, fmt(v), "LRB" if label.startswith("Total") else "LR", 10, align="right")
        y -= 16
    pg.t(60, y - 10, f"Amount in words: {amount_in_words(doc.total)}.", "LR", 9.5)
    pg.t(60, y - 40, f"Payment terms: {terms_text(doc)}. Kindly remit to IBAN {p['iban']}.", "LR", 9.5)
    pg.t(60, y - 80, "Yours faithfully,", "LR", 10)
    pg.t(60, y - 110, "Accounts Department", "LRB", 10)
    return pg.done(), printed_base(doc, p, d, True, terms_text(doc))


RENDERERS = {f.__name__: f for f in [L01_bilingual_classic, L02_modern_en, L03_vat_per_line, L04_arabic_first,
                                     L05_credit_note, L06_thermal_receipt, L07_refund_slip, L08_statement,
                                     L09_sales_report, L10_plain_letter]}


def render(doc, company, outlets) -> tuple[bytes, dict]:
    return RENDERERS[doc.layout](doc, company, outlets)
