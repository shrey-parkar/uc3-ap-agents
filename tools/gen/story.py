"""The business story behind the synthetic documents.

We first decide WHAT happened (deliveries, invoices, credit notes, petty cash, payments,
statements) and only then draw documents for it. Because every document comes from the
same story, the three views (books, stock, supplier statement) agree everywhere except where
a problem is planted on purpose, and the labels know exactly what is true.

Timeline
  * History: 1 Oct – 30 Nov 2026. Already in the mock accounting and stock systems
    (seed SQL), partly paid by earlier weekly runs. No PDFs.
  * Documents: 1 – 12 Dec 2026. Arrive as files for the Invoice Agent.
  * Statements: dated 10 Dec 2026, covering 1 Nov – 10 Dec.
  * First payment run we demo: Monday 14 Dec 2026.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from catalog import DELIVERIES_DEC, ITEMS, PETTY_CASH_ITEMS, SALES_ITEMS
from terms_truth import expected_due

ROOT = Path(__file__).resolve().parents[2]
MASTER = ROOT / "data" / "master"
CENT = Decimal("0.01")
VAT = Decimal("0.05")
DEC_START, DEC_END = date(2026, 12, 1), date(2026, 12, 12)
HIST_START, HIST_END = date(2026, 10, 1), date(2026, 11, 30)
STATEMENT_DATE = date(2026, 12, 10)
STATEMENT_FROM = date(2026, 11, 1)


def money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def norm_no(no: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", no.upper())


@dataclass
class Line:
    description: str
    unit: str
    qty: Decimal
    price: Decimal
    vat_rate: Decimal = VAT

    @property
    def amount(self) -> Decimal:
        return money(self.qty * self.price)


@dataclass
class Doc:
    """One logical document (becomes one segment)."""
    key: str
    kind: str                     # invoice | credit_note | pc_receipt | pc_credit | statement | sales
    outlet_id: str                # outlet that holds / uploads it
    date: date
    creditor: dict | None = None  # supplier record (None for unknown supplier / merchants / sales)
    merchant: dict | None = None
    unknown: dict | None = None
    number: str | None = None
    lines: list[Line] = field(default_factory=list)
    layout: str = ""
    # what is printed, when it differs from the truth
    printed_name: str | None = None
    printed_name_ar: str | None = None
    printed_iban: str | None = None
    addressed_outlet: str | None = None   # outlet printed on the document (default: outlet_id)
    printed_vat: Decimal | None = None
    printed_total: Decimal | None = None
    references_invoice_no: str | None = None
    credit_reason: str | None = None
    # statement-only
    stmt_lines: list[dict] = field(default_factory=list)
    opening_balance: Decimal | None = None
    # sales-only
    sales: dict | None = None
    # truth for labels
    seeded: list[str] = field(default_factory=list)
    expected_status: str = "extracted"
    expected_flags: list[str] = field(default_factory=list)
    acceptable: list[str] = field(default_factory=list)
    duplicate_of: dict | None = None
    received_date: date | None = None
    completion_date: date | None = None

    @property
    def subtotal(self) -> Decimal:
        return sum((l.amount for l in self.lines), Decimal("0.00"))

    @property
    def vat(self) -> Decimal:
        if self.printed_vat is not None:
            return self.printed_vat
        taxable = sum((l.amount for l in self.lines if l.vat_rate > 0), Decimal("0.00"))
        return money(taxable * VAT)

    @property
    def total(self) -> Decimal:
        return self.printed_total if self.printed_total is not None else self.subtotal + self.vat

    @property
    def true_total(self) -> Decimal:
        """What the supplier really bills (statements and the stock price agree with this)."""
        taxable = sum((l.amount for l in self.lines if l.vat_rate > 0), Decimal("0.00"))
        return self.subtotal + money(taxable * VAT)


@dataclass
class FileSpec:
    """One file a staff member uploads."""
    name: str
    outlet_id: str
    segments: list[Doc]
    render: str = "pdf"        # pdf | scan_pdf | photo_jpg | photo_png | photo_blur_jpg | tiff | heic | copy | bad
    copy_of: str | None = None   # for render == 'copy': name of the file whose bytes are reused
    bad_kind: str | None = None
    intake_result: str = "accepted"
    intake_reason: str | None = None
    seeded: list[str] = field(default_factory=list)
    group: str = ""
    split: str = "build"


@dataclass
class Grn:
    grn_no: str
    outlet_id: str
    creditor_id: str
    received_date: date
    kind: str
    lines: list[Line]
    delivery_note_no: str
    invoice_ref: str | None


@dataclass
class HistInvoice:
    ap_doc_id: int
    outlet_id: str
    creditor_id: str
    number: str
    date: date
    subtotal: Decimal
    vat: Decimal
    total: Decimal
    paid: Decimal = Decimal("0.00")
    supplier_name: str = ""
    trn: str = ""


@dataclass
class HistPayment:
    payment_id: int
    creditor_id: str
    payment_date: date
    amount: Decimal
    iban: str
    allocations: list[tuple[int, Decimal]]


class Story:
    def __init__(self, seed: int = 20261213):
        self.rng = random.Random(seed)
        self.company = json.loads((MASTER / "company.json").read_text(encoding="utf-8"))
        self.outlets = json.loads((MASTER / "outlets.json").read_text(encoding="utf-8"))
        self.suppliers = json.loads((MASTER / "suppliers.json").read_text(encoding="utf-8"))
        self.unknown = json.loads((MASTER / "unknown_suppliers.json").read_text(encoding="utf-8"))
        self.merchants = json.loads((MASTER / "petty_cash_merchants.json").read_text(encoding="utf-8"))
        self.by_id = {s["creditor_id"]: s for s in self.suppliers}
        self.outlet_by_id = {o["outlet_id"]: o for o in self.outlets}
        self.next_no = {s["creditor_id"]: self.rng.randint(180, 7800) for s in self.suppliers}
        self.grn_seq = {o["outlet_id"]: 1000 for o in self.outlets}
        self.grns: list[Grn] = []
        self.history: list[HistInvoice] = []
        self.payments: list[HistPayment] = []
        self.files: list[FileSpec] = []
        self.dec_invoices: list[Doc] = []
        self.credit_notes: list[Doc] = []
        self.problems: list[dict] = []   # problem register (incl. ones with no file)
        self._names_used: dict[str, set[str]] = {o["outlet_id"]: set() for o in self.outlets}
        self._key = 0
        self.plan = self._supplier_plan()

    # ------------------------------------------------------------------ helpers
    def key(self, prefix: str) -> str:
        self._key += 1
        return f"{prefix}{self._key:04d}"

    def number_for(self, creditor: dict) -> str:
        n = self.next_no[creditor["creditor_id"]]
        self.next_no[creditor["creditor_id"]] += self.rng.randint(1, 9)
        p = creditor["invoice_prefix"]
        idx = int(creditor["creditor_id"][3:])
        style = idx % 4
        if style == 0:
            return f"{p}2026-{n:04d}" if p.endswith("-") else f"{p}-2026-{n:04d}"
        if style == 1:
            return f"{p}{n}"
        if style == 2:
            return f"{p}{n:05d}"
        return f"{p}{n:04d}/26"

    def make_lines(self, category: str, n_min=1, n_max=5, scale=1.0) -> list[Line]:
        options = [i for i in ITEMS[category] if i[5] > 0]
        picks = self.rng.sample(options, k=min(len(options), self.rng.randint(n_min, n_max)))
        lines = []
        for desc, unit, pmin, pmax, qmin, qmax in picks:
            price = money(self.rng.uniform(pmin, pmax))
            qty = Decimal(max(1, int(self.rng.randint(qmin, qmax) * scale)))
            lines.append(Line(desc, unit, qty, price))
        return lines

    def new_grn(self, outlet_id: str, creditor_id: str, d: date, lines: list[Line], invoice_ref: str | None,
                kind: str = "delivery") -> Grn:
        self.grn_seq[outlet_id] += 1
        code = self.outlet_by_id[outlet_id]["code"]
        g = Grn(f"GRN-{code}-{self.grn_seq[outlet_id]:05d}", outlet_id, creditor_id, d, kind,
                [Line(l.description, l.unit, l.qty, l.price, l.vat_rate) for l in lines],
                f"DN-{self.rng.randint(10000, 99999)}",
                invoice_ref if self.rng.random() < 0.5 else None)
        self.grns.append(g)
        return g

    def file_name(self, outlet_id: str, doc: Doc | None, render: str) -> str:
        """Realistic, outlet-specific file names (each outlet's staff names files differently)."""
        rng = self.rng
        n = int(outlet_id[-1])
        ext = {"photo_jpg": ".jpg", "photo_blur_jpg": ".jpg", "photo_png": ".png", "tiff": ".tif", "heic": ".heic"}.get(render, ".pdf")
        sup = ""
        if doc and doc.creditor:
            sup = re.sub(r"[^A-Za-z]", "", doc.creditor["aliases"][0])[:14]
        num = re.sub(r"[^A-Za-z0-9-]", "-", doc.number) if doc and doc.number else str(rng.randint(100, 999))
        d = doc.date if doc else DEC_START
        while True:
            if render in ("photo_jpg", "photo_blur_jpg", "heic") and n in (5, 6):
                if n == 5:
                    name = f"IMG_{rng.randint(1000, 9999)}{ext}"
                else:
                    name = f"WhatsApp Image {d.isoformat()} at {rng.randint(8, 21)}.{rng.randint(10, 59)}.{rng.randint(10, 59)}{'.jpeg' if ext == '.jpg' else ext}"
            elif n == 1:
                name = f"{sup or 'doc'}_{num}{ext}"
            elif n == 2:
                name = f"scan_{rng.randint(1, 999):04d}{ext}"
            elif n == 3:
                kind = {"invoice": "Invoice", "credit_note": "Credit note", "pc_receipt": "Receipt",
                        "pc_credit": "Refund", "statement": "Statement", "sales": "Sales"}.get(doc.kind if doc else "", "Doc")
                name = f"{kind} {d.strftime('%d-%m-%Y')} {sup}".strip() + ext
            elif n == 4:
                name = f"doc{d.strftime('%Y%m%d')}_{rng.randint(80000, 195959):06d}{ext}"
            elif n == 5:
                name = f"inv_{sup.lower() or 'doc'}_{num.lower()}{ext}"
            else:
                name = f"{(sup or 'document').lower()}-{d.strftime('%d%m')}-{rng.randint(1, 99)}{ext}"
            if name in self._names_used[outlet_id]:
                stem, dot, ext2 = name.rpartition(".")
                k = 2
                while f"{stem} ({k}).{ext2}" in self._names_used[outlet_id]:
                    k += 1
                name = f"{stem} ({k}).{ext2}"   # what Windows does for a second copy of a name
            self._names_used[outlet_id].add(name)
            return name

    def add_file(self, outlet_id: str, docs: list[Doc], render="pdf", seeded=None, group=None, **kw) -> FileSpec:
        name = kw.pop("name", None) or self.file_name(outlet_id, docs[0] if docs else None, render)
        f = FileSpec(name=name, outlet_id=outlet_id, segments=docs, render=render,
                     seeded=list(seeded or []), group=group or (docs[0].key if docs else name), **kw)
        if render in ("scan_pdf", "photo_jpg", "photo_png", "photo_blur_jpg", "tiff", "heic"):
            for d in docs:
                if "needs_review" not in d.acceptable and d.expected_status == "extracted":
                    d.acceptable.append("needs_review")
        self.files.append(f)
        return f

    # Each supplier always uses the same invoice design (as in real life). L01/L04 are fully
    # bilingual, so only bilingual suppliers get them; L02/L03/L10 print the Arabic name under the
    # English one when the supplier is bilingual.
    LAYOUTS = {
        "CR-001": "L01_bilingual_classic", "CR-002": "L04_arabic_first", "CR-003": "L02_modern_en",
        "CR-004": "L01_bilingual_classic", "CR-005": "L03_vat_per_line", "CR-006": "L10_plain_letter",
        "CR-007": "L04_arabic_first", "CR-008": "L03_vat_per_line", "CR-009": "L04_arabic_first",
        "CR-010": "L01_bilingual_classic", "CR-011": "L02_modern_en", "CR-012": "L10_plain_letter",
        "CR-013": "L03_vat_per_line", "CR-014": "L02_modern_en", "CR-015": "L10_plain_letter",
        "CR-016": "L04_arabic_first", "CR-017": "L03_vat_per_line", "CR-018": "L10_plain_letter",
        "CR-019": "L02_modern_en", "CR-020": "L01_bilingual_classic", "CR-021": "L02_modern_en",
        "CR-022": "L03_vat_per_line", "CR-023": "L10_plain_letter", "CR-024": "L04_arabic_first",
        "CR-025": "L02_modern_en",
    }

    def layout_for(self, creditor: dict) -> str:
        return self.LAYOUTS[creditor["creditor_id"]]

    # ------------------------------------------------------------------ plan
    def _supplier_plan(self) -> dict[str, list[str]]:
        """Which suppliers each outlet buys from."""
        core = ["produce", "bread", "poultry", "dairy", "meat"]
        by_cat = {s["category"]: s["creditor_id"] for s in self.suppliers}
        others = [c for c in by_cat if c not in core]
        plan = {}
        for o in self.outlets:
            extra = self.rng.sample(others, k=10)
            plan[o["outlet_id"]] = [by_cat[c] for c in core + extra]
        # make sure every supplier is used by at least one outlet
        used = {c for v in plan.values() for c in v}
        for cid in by_cat.values():
            if cid not in used:
                plan[self.rng.choice(self.outlets)["outlet_id"]].append(cid)
        return plan

    # ------------------------------------------------------------------ history
    def build_history(self) -> None:
        drafts = []
        for outlet_id, cids in self.plan.items():
            for cid in cids:
                s = self.by_id[cid]
                n = {"produce": 4, "bread": 4, "poultry": 3, "dairy": 3, "meat": 3}.get(s["category"], 2)
                for _ in range(n):
                    d = HIST_START + timedelta(days=self.rng.randint(0, (HIST_END - HIST_START).days))
                    lines = self.make_lines(s["category"], 1, 4)
                    if lines:
                        drafts.append((d, outlet_id, cid, lines))
        drafts.sort(key=lambda x: (x[0], x[1], x[2]))
        for ap_id, (d, outlet_id, cid, lines) in enumerate(drafts, start=1):
            s = self.by_id[cid]
            no = self.number_for(s)          # issued in date order, so numbers increase with time
            sub = sum((l.amount for l in lines), Decimal("0.00"))
            vat = money(sub * VAT)
            self.history.append(HistInvoice(ap_id, outlet_id, cid, no, d, sub, vat, sub + vat,
                                            supplier_name=s["name_en"], trn=s["trn"]))
            kind = "service_done" if s["category"] in ("maintenance", "pest_control", "waste", "laundry") else "delivery"
            self.new_grn(outlet_id, cid, d, lines, no, kind)
        # past weekly runs: every Monday in Oct/Nov pays what is due within 7 days
        pay_id = 0
        monday = date(2026, 10, 5)
        while monday <= date(2026, 11, 30):
            due_by = monday + timedelta(days=7)
            per_creditor: dict[str, list[tuple[HistInvoice, Decimal]]] = {}
            for h in self.history:
                if h.paid >= h.total or h.date > monday:
                    continue
                parts = expected_due(self.by_id[h.creditor_id]["terms_ref"], h.date, h.date, h.date) or \
                    [{"share": "1.00", "due": (h.date + timedelta(days=30)).isoformat()}]
                payable = Decimal("0.00")
                for p in parts:
                    if date.fromisoformat(p["due"]) <= due_by:
                        payable += money(h.total * Decimal(p["share"]))
                payable = min(payable, h.total) - h.paid
                if payable > 0:
                    per_creditor.setdefault(h.creditor_id, []).append((h, payable))
            for cid, items in per_creditor.items():
                pay_id += 1
                amount = sum((a for _, a in items), Decimal("0.00"))
                for h, a in items:
                    h.paid += a
                self.payments.append(HistPayment(pay_id, cid, monday + timedelta(days=1), amount,
                                                 self.by_id[cid]["bank"]["iban"],
                                                 [(h.ap_doc_id, a) for h, a in items]))
            monday += timedelta(days=7)

    # ------------------------------------------------------------------ December documents
    def build_december(self) -> None:
        for outlet_id, cids in self.plan.items():
            for cid in cids:
                s = self.by_id[cid]
                count = DELIVERIES_DEC.get(s["category"], 1)
                for day in sorted(self.rng.sample(range(0, 12), k=count)):
                    lines = self.make_lines(s["category"], 1, 5)
                    if lines:
                        self.dec_invoices.append(Doc(self.key("INV"), "invoice", outlet_id, DEC_START + timedelta(days=day),
                                                     creditor=s, lines=lines, layout=self.layout_for(s)))
        self.dec_invoices.sort(key=lambda x: (x.date, x.outlet_id, x.creditor["creditor_id"]))
        for doc in self.dec_invoices:
            s, outlet_id, d = doc.creditor, doc.outlet_id, doc.date
            cid = s["creditor_id"]
            doc.number = self.number_for(s)
            if s["category"] == "maintenance":
                done = d + timedelta(days=self.rng.randint(4, 8))
                if done <= DEC_END:
                    doc.completion_date = done
                    self.new_grn(outlet_id, cid, done, doc.lines, doc.number, "service_done")
            elif s["category"] == "uniforms":
                got = d + timedelta(days=self.rng.randint(5, 9))
                if got <= DEC_END:
                    doc.received_date = got
                    self.new_grn(outlet_id, cid, got, doc.lines, doc.number)
            else:
                doc.received_date = d
                kind = "service_done" if s["category"] in ("pest_control", "waste", "laundry") else "delivery"
                self.new_grn(outlet_id, cid, d, doc.lines, doc.number, kind)
            if s["terms_ref"] == "AMBIGUOUS_30_EOM":
                doc.seeded.append("ambiguous_terms")
        # ambiguous numeric dates: dd/mm layouts with day <= 12 could be read as mm/dd
        for d in self.dec_invoices:
            if d.layout in ("L01_bilingual_classic", "L04_arabic_first") and d.date.day <= 12:
                d.seeded.append("ambiguous_date")

    @staticmethod
    def plain(doc: "Doc") -> bool:
        return set(doc.seeded) <= {"ambiguous_date", "ambiguous_terms"}

    def pick(self, cid: str, outlet: str | None = None, exclude: set[str] | None = None) -> Doc:
        cands = [d for d in self.dec_invoices if d.creditor["creditor_id"] == cid
                 and (outlet is None or d.outlet_id == outlet)
                 and d.key not in (exclude or set()) and not any(
                     p in d.seeded for p in ("total_mismatch", "vat_mismatch", "bank_details_mismatch",
                                             "cross_outlet_duplicate", "rescanned_duplicate", "wrong_outlet",
                                             "price_difference", "invoiced_not_received", "multi_document_pdf",
                                             "arabic_only_name", "supplier_name_variant"))]
        if not cands:
            cands = [d for d in self.dec_invoices if d.creditor["creditor_id"] == cid]
        return self.rng.choice(cands)

    def plant_problems(self) -> None:
        """Every problem the brief requires appears twice: one in the build split, one in test."""
        reg = self.problems
        taken: set[str] = set()

        # --- total that does not add up (suppliers without statements)
        for cid, split in (("CR-011", "build"), ("CR-016", "test")):
            d = self.pick(cid); taken.add(d.key)
            wrong = d.true_total + money(self.rng.choice([9, 18, 90, 27]))
            d.printed_total = wrong
            d.seeded.append("total_mismatch"); d.expected_status = "needs_review"; d.expected_flags = ["TOTAL_MISMATCH"]
            d.forced_split = split
            reg.append({"problem": "total_mismatch", "doc": d.key, "creditor_id": cid, "split": split,
                        "detail": f"printed total {wrong} but lines + VAT = {d.true_total}"})

        # --- VAT that is not 5% (total consistent with the wrong VAT)
        for cid, split in (("CR-008", "build"), ("CR-019", "test")):
            d = self.pick(cid, exclude=taken); taken.add(d.key)
            d.printed_vat = money(d.subtotal * Decimal("0.04"))
            d.seeded.append("vat_mismatch"); d.expected_status = "needs_review"; d.expected_flags = ["VAT_MISMATCH"]
            d.forced_split = split
            reg.append({"problem": "vat_mismatch", "doc": d.key, "creditor_id": cid, "split": split,
                        "detail": f"VAT printed {d.printed_vat}, 5% would be {money(d.subtotal * VAT)}"})

        # --- bank details on the invoice differ from master data (fraud signal)
        for outlet, split in (("outlet-02", "build"), ("outlet-05", "test")):
            alfa = [d for d in self.dec_invoices if d.creditor["creditor_id"] == "CR-020"]
            d = next((x for x in alfa if x.outlet_id == outlet and x.key not in taken), None) or self.pick("CR-020", exclude=taken)
            taken.add(d.key)
            d.printed_iban = self.unknown[0]["iban"]
            d.layout = "L01_bilingual_classic"
            d.seeded.append("bank_details_mismatch"); d.expected_status = "needs_review"
            d.expected_flags = ["BANK_DETAILS_MISMATCH"]; d.forced_split = split
            reg.append({"problem": "bank_details_mismatch", "doc": d.key, "creditor_id": "CR-020", "split": split,
                        "detail": f"invoice shows IBAN {d.printed_iban}; master has {d.creditor['bank']['iban']}"})

        # --- addressed to a different outlet than the uploader
        for split in ("build", "test"):
            d = self.rng.choice([x for x in self.dec_invoices if x.key not in taken and x.creditor["category"] in ("produce", "dairy", "poultry")])
            taken.add(d.key)
            others = [o["outlet_id"] for o in self.outlets if o["outlet_id"] != d.outlet_id]
            d.addressed_outlet = self.rng.choice(others)
            d.seeded.append("wrong_outlet"); d.expected_status = "needs_review"; d.expected_flags = ["WRONG_OUTLET"]
            d.forced_split = split
            reg.append({"problem": "wrong_outlet", "doc": d.key, "creditor_id": d.creditor["creditor_id"], "split": split,
                        "detail": f"uploaded by {d.outlet_id}, addressed to {d.addressed_outlet}"})

        # --- supplier printed only in Arabic
        for cid, split in (("CR-009", "build"), ("CR-010", "test")):
            d = self.pick(cid, exclude=taken); taken.add(d.key)
            d.printed_name = d.creditor["name_ar"]; d.printed_name_ar = d.creditor["name_ar"]
            d.layout = "L04_arabic_first"
            d.seeded.append("arabic_only_name"); d.forced_split = split
            reg.append({"problem": "arabic_only_name", "doc": d.key, "creditor_id": cid, "split": split,
                        "detail": "only the Arabic name is printed; TRN identifies the supplier"})

        # --- spelling variants: two guaranteed + about 10% of the rest
        for cid, split in (("CR-004", "build"), ("CR-017", "test")):
            d = self.pick(cid, exclude=taken); taken.add(d.key)
            d.printed_name = d.creditor["aliases"][1]
            d.seeded.append("supplier_name_variant"); d.forced_split = split
            reg.append({"problem": "supplier_name_variant", "doc": d.key, "creditor_id": cid, "split": split,
                        "detail": f"printed as '{d.printed_name}'"})
        for d in self.dec_invoices:
            if d.key in taken or d.printed_name:
                continue
            if self.rng.random() < 0.10:
                latin = [a for a in d.creditor["aliases"] if re.search(r"[A-Za-z]", a)]
                d.printed_name = self.rng.choice(latin)
                d.seeded.append("supplier_name_variant")

        # --- invoiced but never received (no GRN): avoid COD/advance suppliers
        for cid, split in (("CR-003", "build"), ("CR-023", "test")):
            d = self.pick(cid, exclude=taken); taken.add(d.key)
            self.grns = [g for g in self.grns if not (g.creditor_id == cid and g.outlet_id == d.outlet_id and g.received_date == d.date)]
            d.received_date = None
            d.seeded.append("invoiced_not_received"); d.forced_split = split
            reg.append({"problem": "invoiced_not_received", "doc": d.key, "creditor_id": cid, "split": split,
                        "expected_difference": "INVOICED_NOT_RECEIVED", "reference": d.number,
                        "detail": "no goods-received record exists"})

        # --- received but never invoiced (GRN only, no file)
        for cid, split in (("CR-017", "build"), ("CR-007", "test")):
            outlet = next(o for o, cids in self.plan.items() if cid in cids)
            lines = self.make_lines(self.by_id[cid]["category"], 2, 3)
            g = self.new_grn(outlet, cid, date(2026, 12, 9), lines, None)
            g.invoice_ref = None
            amount = sum((l.amount for l in lines), Decimal("0.00"))
            reg.append({"problem": "received_not_invoiced", "doc": None, "creditor_id": cid, "split": split,
                        "expected_difference": "RECEIVED_NOT_INVOICED", "reference": g.grn_no,
                        "amount": str(money(amount * Decimal("1.05"))), "detail": f"{g.grn_no} on 2026-12-09, no invoice"})

        self.taken = taken

    # ------------------------------------------------------------------ credit notes
    def build_credit_notes(self) -> None:
        reasons = ["Damaged items returned", "Short delivery", "Price correction", "Expired stock returned"]
        targets = ["CR-006", "CR-024", "CR-001", "CR-002", "CR-005", "CR-021", "CR-015", "CR-012", "CR-022", "CR-025", "CR-017", "CR-003"]
        used_for_unapplied: set[str] = set()
        for i, cid in enumerate(targets):
            if i < 2:
                # these two must fall inside the statement period so the supplier's statement shows them
                prefer = [cid] + [c for c in ("CR-024", "CR-022", "CR-005", "CR-025", "CR-015", "CR-006")
                                  if c != cid and c not in used_for_unapplied]
                for c in prefer:
                    cands = [d for d in self.dec_invoices if d.creditor["creditor_id"] == c and self.plain(d)
                             and d.key not in self.taken and d.date <= STATEMENT_DATE - timedelta(days=4)]
                    if cands:
                        cid = c
                        break
                inv = self.rng.choice(cands)
                used_for_unapplied.add(cid)
            else:
                inv = self.pick(cid, exclude=self.taken)
            self.taken.add(inv.key)
            l0 = self.rng.choice(inv.lines)
            back = Decimal(max(1, int(l0.qty * Decimal(self.rng.choice(["0.2", "0.3", "0.5"])))))
            last = STATEMENT_DATE if i < 2 else DEC_END
            cn_date = min(last, inv.date + timedelta(days=self.rng.randint(1, 4)))
            s = inv.creditor
            cn = Doc(self.key("CN"), "credit_note", inv.outlet_id, cn_date, creditor=s,
                     number=f"CN-{self.rng.randint(100, 999)}", lines=[Line(l0.description, l0.unit, -back, l0.price)],
                     layout="L05_credit_note", references_invoice_no=inv.number,
                     credit_reason=self.rng.choice(reasons))
            if i < 2:   # these two also appear on the supplier's statement as deducted
                cn.seeded.append("unapplied_credit_note")
                cn.forced_split = "build" if i == 0 else "test"
                self.problems.append({"problem": "unapplied_credit_note", "doc": cn.key, "creditor_id": cid,
                                      "split": cn.forced_split, "expected_difference": "UNAPPLIED_CREDIT",
                                      "reference": cn.number, "amount": str(cn.true_total),
                                      "detail": f"credit note {cn.number} for {inv.number}; supplier statement deducts it"})
            self.credit_notes.append(cn)

    # ------------------------------------------------------------------ statements
    STATEMENT_SUPPLIERS = ["CR-001", "CR-002", "CR-003", "CR-004", "CR-005", "CR-006", "CR-021", "CR-022",
                           "CR-024", "CR-025", "CR-015", "CR-012"]

    def build_statements(self) -> list[Doc]:
        docs = []
        # planted on statements
        price_diff = {"CR-002": "build", "CR-021": "test"}
        missing = {"CR-001": "build", "CR-004": "test"}
        for cid in self.STATEMENT_SUPPLIERS:
            s = self.by_id[cid]
            if cid in price_diff:
                cands = [x for x in self.dec_invoices if x.creditor["creditor_id"] == cid and self.plain(x)
                         and x.key not in self.taken and x.date <= STATEMENT_DATE - timedelta(days=1)]
                d = self.rng.choice(cands); self.taken.add(d.key)
                d.agreed_total = d.true_total
                l0 = d.lines[0]
                bump = max(CENT, money(Decimal(self.rng.choice([45, 60, 75, 120])) / l0.qty / Decimal("1.05")))
                l0.price = l0.price + bump      # invoiced above the agreed price; stock keeps the agreed price
                d.seeded.append("price_difference"); d.forced_split = price_diff[cid]
                self.problems.append({"problem": "price_difference", "doc": d.key, "creditor_id": cid,
                                      "split": price_diff[cid], "expected_difference": "PRICE_DIFFERENCE",
                                      "reference": d.number,
                                      "amount": str(d.true_total - d.agreed_total),
                                      "detail": f"{l0.description} invoiced at {l0.price}, agreed {l0.price - bump}; statement shows {d.agreed_total}"})
            if cid in missing:
                outlet = next(o for o, cids in self.plan.items() if cid in cids)
                lines = self.make_lines(s["category"], 1, 3)
                ghost = Doc(self.key("GHOST"), "invoice", outlet, date(2026, 12, 4), creditor=s,
                            number=self.number_for(s), lines=lines)
                ghost.received_date = ghost.date
                self.new_grn(outlet, cid, ghost.date, lines, ghost.number)
                self.ghost_invoices = getattr(self, "ghost_invoices", []) + [ghost]
                self.problems.append({"problem": "missing_invoice", "doc": None, "creditor_id": cid,
                                      "split": missing[cid], "expected_difference": "MISSING_INVOICE",
                                      "reference": ghost.number, "amount": str(ghost.true_total),
                                      "detail": f"{ghost.number} on statement and in stock, never uploaded"})

            # opening balance: what was unpaid on 1 Nov
            hist = [h for h in self.history if h.creditor_id == cid]
            pays = [p for p in self.payments if p.creditor_id == cid]
            opening = sum((h.total for h in hist if h.date < STATEMENT_FROM), Decimal("0.00")) - \
                sum((p.amount for p in pays if p.payment_date < STATEMENT_FROM), Decimal("0.00"))
            rows = []
            for h in hist:
                if STATEMENT_FROM <= h.date <= STATEMENT_DATE:
                    rows.append({"date": h.date, "type": "invoice", "reference": h.number, "debit": h.total, "credit": Decimal("0.00")})
            for p in pays:
                if STATEMENT_FROM <= p.payment_date <= STATEMENT_DATE:
                    rows.append({"date": p.payment_date, "type": "payment", "reference": f"PMT-{p.payment_id:05d}",
                                 "debit": Decimal("0.00"), "credit": p.amount})
            for d in self.dec_invoices + getattr(self, "ghost_invoices", []):
                if d.creditor["creditor_id"] == cid and d.date <= STATEMENT_DATE:
                    rows.append({"date": d.date, "type": "invoice", "reference": d.number,
                                 "debit": getattr(d, "agreed_total", d.true_total),
                                 "credit": Decimal("0.00")})
            for cn in self.credit_notes:
                if cn.creditor["creditor_id"] == cid and cn.date <= STATEMENT_DATE and "unapplied_credit_note" in cn.seeded:
                    rows.append({"date": cn.date, "type": "credit_note", "reference": cn.number,
                                 "debit": Decimal("0.00"), "credit": -cn.true_total})
            rows.sort(key=lambda r: (r["date"], r["type"] != "invoice"))
            bal = opening
            for r in rows:
                bal = bal + r["debit"] - r["credit"]
                r["balance"] = bal
            outlet = self.rng.choice([o for o, cids in self.plan.items() if cid in cids])
            st = Doc(self.key("ST"), "statement", outlet, STATEMENT_DATE, creditor=s,
                     number=f"SOA-{cid[3:]}-{STATEMENT_DATE.strftime('%y%m')}", layout="L08_statement",
                     stmt_lines=rows, opening_balance=opening, expected_status="not_payable")
            docs.append(st)
        return docs

    # ------------------------------------------------------------------ petty cash and sales
    def build_petty_cash(self) -> list[Doc]:
        docs = []
        for o in self.outlets:
            for _ in range(9):
                m = self.rng.choice(self.merchants)
                d = DEC_START + timedelta(days=self.rng.randint(0, 11))
                lines = []
                for desc, lo, hi in self.rng.sample(PETTY_CASH_ITEMS, k=self.rng.randint(1, 3)):
                    rate = VAT if m["has_trn"] else Decimal("0")
                    lines.append(Line(desc, "pc", Decimal(1), money(self.rng.uniform(lo, hi)), rate))
                doc = Doc(self.key("PC"), "pc_receipt", o["outlet_id"], d, merchant=m,
                          number=(f"{self.rng.randint(1, 99):02d}-{self.rng.randint(10000, 99999)}" if self.rng.random() < 0.7 else None),
                          lines=lines, layout="L06_thermal_receipt")
                docs.append(doc)
            for _ in range(self.rng.choice([1, 2])):
                m = self.rng.choice(self.merchants)
                d = DEC_START + timedelta(days=self.rng.randint(2, 11))
                desc, lo, hi = self.rng.choice(PETTY_CASH_ITEMS)
                rate = VAT if m["has_trn"] else Decimal("0")
                doc = Doc(self.key("PCC"), "pc_credit", o["outlet_id"], d, merchant=m,
                          number=f"RF-{self.rng.randint(1000, 9999)}",
                          lines=[Line(f"Refund: {desc}", "pc", Decimal(-1), money(self.rng.uniform(lo, hi)), rate)],
                          layout="L07_refund_slip")
                docs.append(doc)
        return docs

    def build_sales(self) -> list[Doc]:
        docs = []
        for o in self.outlets:
            for day in self.rng.sample(range(0, 12), k=2):
                d = DEC_START + timedelta(days=day)
                parts = {k: money(self.rng.uniform(1500, 9000)) for k in SALES_ITEMS}
                gross = sum(parts.values(), Decimal("0.00"))
                sales = {"covers": self.rng.randint(90, 420), "lines": parts, "net": gross,
                         "vat": money(gross * VAT), "gross": gross + money(gross * VAT),
                         "card": money((gross + money(gross * VAT)) * Decimal("0.72"))}
                sales["cash"] = sales["gross"] - sales["card"]
                docs.append(Doc(self.key("SL"), "sales", o["outlet_id"], d, number=f"Z-{d.strftime('%m%d')}-{o['code']}",
                                layout="L09_sales_report", sales=sales, expected_status="not_payable"))
        return docs

    # ------------------------------------------------------------------ files
    def source_file(self, cid: str, outlet: str | None = None) -> FileSpec:
        """A digital, single-invoice, problem-free file of this supplier (preferring the given outlet)."""
        def ok(f, need_pdf):
            return (len(f.segments) == 1 and f.segments[0].kind == "invoice" and f.segments[0].creditor
                    and f.segments[0].creditor["creditor_id"] == cid and self.plain(f.segments[0])
                    and f.render in (("pdf",) if need_pdf else ("pdf", "scan_pdf", "photo_jpg"))
                    and not getattr(f, "forced_split", None))
        for need_pdf in (True, False):
            for want_outlet in ((outlet, None) if outlet else (None,)):
                cands = [f for f in self.files if ok(f, need_pdf) and (want_outlet is None or f.outlet_id == want_outlet)]
                if cands:
                    f = self.rng.choice(cands)
                    f.render = "pdf"
                    for d in f.segments:
                        d.acceptable = [a for a in d.acceptable if a != "needs_review"]
                    return f
        raise LookupError(f"no clean invoice file for {cid}")

    def build_files(self) -> None:
        self.build_history()
        self.build_december()
        self.plant_problems()
        self.build_credit_notes()
        statements = self.build_statements()
        petty = self.build_petty_cash()
        sales = self.build_sales()
        rng = self.rng

        def visual_for(doc: Doc) -> str:
            r = rng.random()
            if doc.kind in ("pc_receipt", "pc_credit"):
                return "photo_jpg" if r < 0.45 else ("scan_pdf" if r < 0.65 else "pdf")
            if doc.kind in ("statement", "sales"):
                return "pdf"
            return "scan_pdf" if r < 0.15 else ("photo_jpg" if r < 0.20 else "pdf")

        special = {"cross_outlet_duplicate", "rescanned_duplicate", "multi_document_pdf"}
        # ---- unknown supplier (Golden Spoon) x2
        gs = self.unknown[0]
        for outlet, split in (("outlet-03", "build"), ("outlet-06", "test")):
            lines = self.make_lines("general", 2, 4)
            doc = Doc(self.key("UNK"), "invoice", outlet, date(2026, 12, rng.randint(3, 11)), unknown=gs,
                      number=f"GSC-{rng.randint(1000, 9999)}", lines=lines, layout="L02_modern_en",
                      expected_status="needs_review", expected_flags=["UNKNOWN_SUPPLIER"], seeded=["unknown_supplier"])
            doc.forced_split = split
            self.problems.append({"problem": "unknown_supplier", "doc": doc.key, "creditor_id": None, "split": split,
                                  "detail": "Golden Spoon Catering Supplies is not a creditor (close to Golden Crust)"})
            self.add_file(outlet, [doc], "pdf", seeded=doc.seeded)

        # ---- multi-document PDFs with a repeated page (within-PDF duplicate)
        for outlet, split in (("outlet-04", "build"), ("outlet-02", "test")):
            pool = [d for d in self.dec_invoices if d.outlet_id == outlet and d.key not in self.taken and self.plain(d)]
            a, b = rng.sample(pool, 2)
            self.taken |= {a.key, b.key}
            repeat = Doc(self.key("REP"), "invoice", outlet, a.date, creditor=a.creditor, number=a.number,
                         lines=a.lines, layout=a.layout, printed_name=a.printed_name,
                         expected_status="duplicate_blocked", expected_flags=["DUPLICATE_BLOCKED"],
                         duplicate_of={"doc": a.key, "scope": "within_pdf", "kind": "same_content"},
                         seeded=["within_pdf_duplicate"])
            for d in (a, b):
                d.seeded.append("multi_document_pdf")
                d.expected_flags = d.expected_flags + ["MULTI_DOCUMENT_PDF"]
            f = self.add_file(outlet, [a, b, repeat], "pdf", seeded=["multi_document_pdf", "within_pdf_duplicate"])
            f.forced_split = split
            self.problems.append({"problem": "within_pdf_duplicate", "doc": repeat.key, "creditor_id": a.creditor["creditor_id"],
                                  "split": split, "detail": f"{f.name}: page 3 repeats page 1 ({a.number})"})

        # ---- normal December invoices and credit notes (one file each)
        for doc in self.dec_invoices + self.credit_notes:
            if doc.key in {s.key for f in self.files for s in f.segments}:
                continue
            render = "pdf" if set(doc.seeded) & {"total_mismatch", "vat_mismatch", "bank_details_mismatch"} else visual_for(doc)
            f = self.add_file(doc.outlet_id, [doc], render, seeded=doc.seeded)
            if getattr(doc, "forced_split", None):
                f.forced_split = doc.forced_split

        # ---- cross-outlet identical copies (required x2)
        for cid, src_outlet, dst_outlet, split in (("CR-001", "outlet-01", "outlet-03", "build"),
                                                    ("CR-002", "outlet-04", "outlet-06", "test")):
            src_file = self.source_file(cid, src_outlet)
            src_outlet = src_file.outlet_id
            if dst_outlet == src_outlet:
                dst_outlet = next(o['outlet_id'] for o in self.outlets if o['outlet_id'] != src_outlet)
            orig = src_file.segments[0]
            copy_doc = Doc(self.key("DUP"), "invoice", dst_outlet, orig.date, creditor=orig.creditor, number=orig.number,
                           lines=orig.lines, layout=orig.layout, printed_name=orig.printed_name,
                           addressed_outlet=orig.addressed_outlet or src_outlet,
                           expected_status="duplicate_blocked", expected_flags=["DUPLICATE_BLOCKED"],
                           acceptable=[], seeded=["cross_outlet_duplicate"],
                           duplicate_of={"doc": orig.key, "scope": "cross_outlet", "kind": "identical_file"})
            f = self.add_file(dst_outlet, [copy_doc], "copy", copy_of=f"{src_outlet}/{src_file.name}",
                              seeded=["cross_outlet_duplicate"], group=src_file.group,
                              name=src_file.name if src_file.name not in self._names_used[dst_outlet] else None)
            src_file.forced_split = split
            f.forced_split = split
            self.problems.append({"problem": "cross_outlet_duplicate", "doc": copy_doc.key, "creditor_id": cid, "split": split,
                                  "detail": f"same file uploaded by {src_outlet} and {dst_outlet}"})

        # ---- re-scanned / photographed duplicates (required x2)
        plans = (("CR-005", "outlet-02", "scan_pdf", "within_outlet", "rescan", "build"),
                 ("CR-022", None, "photo_jpg", "cross_outlet", "photo", "test"))
        for cid, outlet, render, scope, kind, split in plans:
            src_file = self.source_file(cid, outlet)
            orig = src_file.segments[0]
            dst = src_file.outlet_id if scope == "within_outlet" else rng.choice(
                [o["outlet_id"] for o in self.outlets if o["outlet_id"] != src_file.outlet_id])
            seeded = ["rescanned_duplicate"] + (["cross_outlet_duplicate"] if scope == "cross_outlet" else ["within_outlet_duplicate"])
            dup = Doc(self.key("RSC"), "invoice", dst, orig.date, creditor=orig.creditor, number=orig.number,
                      lines=orig.lines, layout=orig.layout, printed_name=orig.printed_name,
                      addressed_outlet=orig.outlet_id, expected_status="duplicate_blocked",
                      expected_flags=["DUPLICATE_BLOCKED"], seeded=seeded,
                      duplicate_of={"doc": orig.key, "scope": scope, "kind": kind})
            f = self.add_file(dst, [dup], render, seeded=seeded, group=src_file.group)
            dup.acceptable = []   # must be blocked even though it is a scan
            src_file.forced_split = split
            f.forced_split = split
            self.problems.append({"problem": "rescanned_duplicate", "doc": dup.key, "creditor_id": cid, "split": split,
                                  "detail": f"{kind} of {orig.number} ({src_file.outlet_id}) uploaded by {dst}"})

        # ---- same file twice in one outlet (gate duplicate)
        src_file = self.source_file(self.rng.choice(self.plan['outlet-05']), 'outlet-05')
        stem, ext = src_file.name.rsplit(".", 1)
        f = self.add_file("outlet-05", [], "copy", copy_of=f"outlet-05/{src_file.name}", name=f"{stem} (1).{ext}",
                          seeded=["within_outlet_duplicate"], group=src_file.group,
                          intake_result="duplicate", intake_reason="duplicate_in_upload")

        # ---- statements, petty cash, sales
        for doc in statements + sales:
            self.add_file(doc.outlet_id, [doc], "pdf")
        for doc in petty:
            self.add_file(doc.outlet_id, [doc], visual_for(doc))

        # ---- petty-cash duplicates: the same receipt photographed twice
        for outlet, split in (("outlet-01", "build"), ("outlet-04", "test")):
            src_file = next(f for f in self.files if f.outlet_id == outlet and f.segments and f.segments[0].kind == "pc_receipt")
            orig = src_file.segments[0]
            dup = Doc(self.key("PCD"), "pc_receipt", outlet, orig.date, merchant=orig.merchant, number=orig.number,
                      lines=orig.lines, layout=orig.layout, expected_status="duplicate_blocked",
                      expected_flags=["DUPLICATE_BLOCKED"], seeded=["petty_cash_duplicate"],
                      duplicate_of={"doc": orig.key, "scope": "within_outlet", "kind": "photo"})
            f = self.add_file(outlet, [dup], "photo_jpg", seeded=["petty_cash_duplicate"], group=src_file.group)
            dup.acceptable = []
            src_file.forced_split = split; f.forced_split = split
            self.problems.append({"problem": "petty_cash_duplicate", "doc": dup.key, "creditor_id": None, "split": split,
                                  "detail": f"same {orig.merchant['name_en']} receipt, same date and amount, photographed twice"})

        # ---- low-quality photos (may reasonably go to review)
        receipts = [f for f in self.files if f.segments and f.segments[0].kind == "pc_receipt" and f.render == "photo_jpg"
                    and not f.seeded]
        for f, split in zip(rng.sample(receipts, 2), ("build", "test")):
            f.render = "photo_blur_jpg"
            f.seeded.append("low_quality_image"); f.segments[0].seeded.append("low_quality_image")
            f.forced_split = split

        # ---- accepted unusual formats: a TIFF scan and an iPhone HEIC photo
        tif_doc = rng.choice([f for f in self.files if f.render == "scan_pdf" and f.segments and f.segments[0].kind == "invoice"
                              and self.plain(f.segments[0])])
        tif_doc.render = "tiff"; tif_doc.seeded.append("tiff_file")
        stem = tif_doc.name.rsplit(".", 1)[0]
        self._names_used[tif_doc.outlet_id].add(stem + ".tif"); tif_doc.name = stem + ".tif"
        heic = rng.choice([f for f in self.files if f.render == "photo_jpg" and f.segments and f.segments[0].kind == "pc_receipt"
                           and not f.seeded and f.outlet_id == "outlet-05"])
        heic.render = "heic"; heic.seeded.append("heic_photo")
        heic.name = heic.name.rsplit(".", 1)[0] + ".heic"

        # ---- files the intake gate must reject
        bad = [
            ("outlet-01", "Thumbs.db", "junk", "ignored", "junk"),
            ("outlet-03", ".DS_Store", "junk", "ignored", "junk"),
            ("outlet-02", "scan_0000.pdf", "empty", "rejected", "empty_or_too_small"),
            ("outlet-03", "Invoice 07-12-2026 BigScan.pdf", "oversized", "rejected", "too_large"),
            ("outlet-05", "inv_statement_locked.pdf", "password", "rejected", "password_protected"),
            ("outlet-01", "Gulf_old_invoice.pdf", "corrupted", "rejected", "damaged"),
            ("outlet-05", "payment_receipt.pdf", "fake_type", "rejected", "type_mismatch"),
            ("outlet-04", "doc20261209_101500.pdf", "blank", "rejected", "blank"),
            ("outlet-06", "supplier-catalogue-2027.pdf", "too_many_pages", "rejected", "page_count"),
            ("outlet-06", "WhatsApp Image 2026-12-06 at 9.15.02.png", "tiny_image", "rejected", "resolution"),
            ("outlet-02", "scan_0999.pdf", "active_content", "rejected", "active_content"),
            ("outlet-04", "menu_specials.docx", "unsupported", "rejected", "unsupported_type"),
        ]
        problem_of = {"junk": "junk_file", "empty": "empty_file", "oversized": "oversized_file",
                      "password": "password_protected", "corrupted": "corrupted_file", "fake_type": "fake_type",
                      "blank": "blank_page", "too_many_pages": "too_many_pages", "tiny_image": "tiny_image",
                      "active_content": None, "unsupported": None}
        for i, (outlet, name, kind, result, reason) in enumerate(bad):
            seeded = [problem_of[kind]] if problem_of[kind] else []
            f = self.add_file(outlet, [], "bad", name=name, bad_kind=kind, intake_result=result,
                              intake_reason=reason, seeded=seeded)
            f.forced_split = "test" if i % 3 == 2 else "build"

        self._assign_split()

    def _assign_split(self) -> None:
        """80/20 split by group (a file and its duplicates always land together)."""
        groups: dict[str, list[FileSpec]] = {}
        for f in self.files:
            groups.setdefault(f.group, []).append(f)
        forced = {}
        for g, fs in groups.items():
            for f in fs:
                if getattr(f, "forced_split", None):
                    forced[g] = f.forced_split
                for s in f.segments:
                    if getattr(s, "forced_split", None) and g not in forced:
                        forced[g] = s.forced_split
        free = sorted(g for g in groups if g not in forced)
        self.rng.shuffle(free)
        total = len(self.files)
        test_now = sum(len(groups[g]) for g, s in forced.items() if s == "test")
        target = round(total * 0.20)
        for g in free:
            forced[g] = "test" if test_now < target else "build"
            if forced[g] == "test":
                test_now += len(groups[g])
        for g, fs in groups.items():
            for f in fs:
                f.split = forced[g]
        doc_split = {s.key: f.split for f in self.files for s in f.segments}
        for p in self.problems:
            if p.get("doc") in doc_split:
                p["split"] = doc_split[p["doc"]]
