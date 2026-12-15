"""Generate the synthetic document set.

Usage:  python tools/gen/build.py [--out data/generated] [--seed 20261213]

Writes
  <out>/uploads/<outlet>/<file>           the flat folders staff will upload (one per outlet)
  <out>/labels/<outlet>/<file>.json       ground truth per file (schemas/label.schema.json)
  <out>/manifest.csv                      one row per file
  <out>/problems.csv                      every planted problem, incl. ones with no file
  <out>/mock_seed/*.json                  history for the mock accounting and stock systems
  <out>/di_comparison_sample.txt          15 files for the Document Intelligence model comparison
  <out>/generation_report.json            counts
  db/seed/S002__history.sql               the same history as SQL for Azure SQL
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from degrade import bad_file, heic_bytes, photo_bytes, scanned_pdf, tiff_bytes  # noqa: E402
from layouts import render  # noqa: E402
from story import STATEMENT_DATE, STATEMENT_FROM, Doc, FileSpec, Story, norm_no  # noqa: E402
from terms_truth import expected_due  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CATEGORY = {"invoice": "supplier_invoice", "credit_note": "credit_note", "pc_receipt": "petty_cash_receipt",
            "pc_credit": "petty_cash_credit", "statement": "supplier_statement", "sales": "sales_document"}
VISUAL = {"pdf": "digital", "copy": "digital", "scan_pdf": "scanned", "tiff": "scanned", "photo_jpg": "phone_photo",
          "photo_png": "phone_photo", "photo_blur_jpg": "phone_photo", "heic": "phone_photo", "bad": "none"}
LABEL_PROBLEMS = set(json.loads((ROOT / "schemas" / "label.schema.json").read_text(encoding="utf-8"))
                     ["properties"]["seeded_problems"]["items"]["enum"])


def m(x: Decimal) -> str:
    return f"{x:.2f}"


def qty(q: Decimal) -> str:
    return f"{q:.3f}".rstrip("0").rstrip(".") if q != q.to_integral() else f"{q:.0f}"


def extraction(doc: Doc, printed: dict) -> dict | None:
    """The correct extraction of this document as printed (extraction.schema.json)."""
    if doc.kind == "sales":
        return None
    out = {
        "schema_version": "1.0",
        "category": CATEGORY[doc.kind],
        "supplier": {
            "name_as_printed": printed["name_as_printed"],
            "name_ar_as_printed": printed["name_ar_as_printed"],
            "trn": printed["trn"],
            "address": printed["address"],
            "bank_iban_on_document": printed["bank_iban_on_document"],
        },
        "document": {
            "number": doc.number,
            "number_normalised": norm_no(doc.number) if doc.number else None,
            "date": doc.date.isoformat(),
            "currency": "AED",
            "addressed_to": printed["addressed_to"],
            "references_invoice_no": doc.references_invoice_no,
            "payment_terms_as_printed": printed["payment_terms_as_printed"],
            "statement_period": None,
        },
        "amounts": {"subtotal": m(doc.subtotal), "vat": m(doc.vat), "total": m(doc.total),
                    "opening_balance": None, "closing_balance": None},
        "lines": [{"line_no": i, "description": l.description, "quantity": qty(l.qty), "unit": l.unit if doc.kind not in ("pc_receipt", "pc_credit") else None,
                   "unit_price": f"{l.price:.2f}", "amount": m(l.amount), "vat_rate": f"{l.vat_rate:.2f}"}
                  for i, l in enumerate(doc.lines, 1)],
        "field_confidence": {},
    }
    if doc.kind == "statement":
        closing = printed["closing_balance"]
        out["document"]["statement_period"] = {"from": STATEMENT_FROM.isoformat(), "to": STATEMENT_DATE.isoformat()}
        out["amounts"] = {"subtotal": m(closing), "vat": "0.00", "total": m(closing),
                          "opening_balance": m(doc.opening_balance), "closing_balance": m(closing)}
        out["lines"] = []
        out["statement_lines"] = [{"date": r["date"].isoformat(), "type": r["type"], "reference": r["reference"],
                                   "debit": m(r["debit"]), "credit": m(r["credit"]), "running_balance": m(r["balance"])}
                                  for r in doc.stmt_lines]
    return out


def creditor_of(doc: Doc) -> str | None:
    return doc.creditor["creditor_id"] if doc.creditor else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "generated"))
    ap.add_argument("--seed", type=int, default=20261213)
    ap.add_argument("--sql-out", default=str(ROOT / "db" / "seed" / "S002__history.sql"))
    args = ap.parse_args()
    out = Path(args.out)
    story = Story(args.seed)
    story.build_files()
    outlets = {o["outlet_id"]: o for o in story.outlets}

    # where each logical document ended up: doc key -> (file path, segment number)
    where: dict[str, tuple[str, int]] = {}
    for f in story.files:
        for i, d in enumerate(f.segments, 1):
            where.setdefault(d.key, (f"{f.outlet_id}/{f.name}", i))

    for sub in ("uploads", "labels", "mock_seed"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    produced: dict[str, bytes] = {}
    manifest, labels = [], []
    sample_pdf, _ = render(story.dec_invoices[0], story.company, outlets)

    # copies must be produced after their source, so handle them last
    ordered = [f for f in story.files if f.render != "copy"] + [f for f in story.files if f.render == "copy"]
    for f in ordered:
        rel = f"{f.outlet_id}/{f.name}"
        seed = int(hashlib.sha256(rel.encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        printed_by_doc = {}
        if f.render == "bad":
            data = bad_file(f.bad_kind, rng, sample_pdf)
        elif f.render == "copy":
            data = produced[f.copy_of]
            src = next(x for x in story.files if f"{x.outlet_id}/{x.name}" == f.copy_of)
            for d, sd in zip(f.segments, src.segments):
                printed_by_doc[d.key] = src.printed[sd.key]
        else:
            parts = []
            for d in f.segments:
                pdf, printed = render(d, story.company, outlets)
                parts.append(pdf)
                printed_by_doc[d.key] = printed
            if len(parts) == 1:
                pdf = parts[0]
            else:
                import pymupdf
                merged = pymupdf.open()
                for p in parts:
                    merged.insert_pdf(pymupdf.open(stream=p, filetype="pdf"))
                pdf = merged.tobytes(garbage=3, deflate=True, no_new_id=True)
            data = {"pdf": lambda: pdf,
                    "scan_pdf": lambda: scanned_pdf(pdf, rng),
                    "photo_jpg": lambda: photo_bytes(pdf, rng, ".jpg"),
                    "photo_png": lambda: photo_bytes(pdf, rng, ".png"),
                    "photo_blur_jpg": lambda: photo_bytes(pdf, rng, ".jpg", blur=True),
                    "tiff": lambda: tiff_bytes(pdf, rng),
                    "heic": lambda: heic_bytes(pdf, rng)}[f.render]()
        f.printed = printed_by_doc
        produced[rel] = data
        path = out / "uploads" / f.outlet_id / f.name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        sha = hashlib.sha256(data).hexdigest()

        segments = []
        page = 1
        for i, d in enumerate(f.segments, 1):
            pages = printed_by_doc[d.key].get("pages", 1) if d.key in printed_by_doc else 1
            seg = {"segment_no": i, "pages": list(range(page, page + pages)), "category": CATEGORY[d.kind],
                   "expected_status": d.expected_status, "expected_flags": d.expected_flags,
                   "creditor_id": creditor_of(d), "duplicate_of": None, "expected_due": None}
            if d.acceptable:
                seg["acceptable_statuses"] = d.acceptable
            page += pages
            fields = extraction(d, printed_by_doc[d.key])
            if fields:
                seg["fields"] = fields
            if d.duplicate_of:
                src_file, src_seg = where[d.duplicate_of["doc"]]
                seg["duplicate_of"] = {"file_name": src_file, "segment_no": src_seg,
                                       "scope": d.duplicate_of["scope"], "kind": d.duplicate_of["kind"]}
            if d.kind == "invoice" and d.creditor and d.expected_status != "duplicate_blocked":
                seg["expected_due"] = expected_due(d.creditor["terms_ref"], d.date, d.received_date, d.completion_date)
            segments.append(seg)
        seeded = sorted({p for p in f.seeded + [p for d in f.segments for p in d.seeded] if p in LABEL_PROBLEMS})
        label = {"file_name": rel, "sha256": sha, "outlet_id": f.outlet_id, "split": f.split,
                 "layout": f.segments[0].layout if f.segments else None, "visual": VISUAL[f.render],
                 "intake_expected": {"result": f.intake_result, "reason_code": f.intake_reason},
                 "segments": segments, "seeded_problems": seeded,
                 "notes": f"identical bytes to {f.copy_of}" if f.render == "copy" else None}
        lp = out / "labels" / f.outlet_id / (f.name + ".json")
        lp.parent.mkdir(parents=True, exist_ok=True)
        lp.write_text(json.dumps(label, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        labels.append(label)
        manifest.append({"file": rel, "outlet": f.outlet_id, "split": f.split, "visual": VISUAL[f.render],
                         "render": f.render, "layout": label["layout"] or "",
                         "categories": "|".join(s["category"] for s in segments),
                         "expected_statuses": "|".join(s["expected_status"] for s in segments),
                         "intake": f.intake_result, "intake_reason": f.intake_reason or "",
                         "seeded_problems": "|".join(seeded), "bytes": len(data), "sha256": sha})

    manifest.sort(key=lambda r: r["file"])
    with (out / "manifest.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(manifest[0]))
        w.writeheader(); w.writerows(manifest)

    with (out / "problems.csv").open("w", newline="", encoding="utf-8") as fh:
        cols = ["problem", "split", "creditor_id", "file", "segment_no", "expected_difference", "reference", "amount", "detail"]
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for p in sorted(story.problems, key=lambda x: (x["problem"], x["split"])):
            file, seg = where.get(p.get("doc") or "", ("", ""))
            w.writerow({"problem": p["problem"], "split": p["split"], "creditor_id": p.get("creditor_id") or "",
                        "file": file, "segment_no": seg, "expected_difference": p.get("expected_difference", ""),
                        "reference": p.get("reference", ""), "amount": p.get("amount", ""), "detail": p["detail"]})

    write_mock_seed(story, out)
    write_history_sql(story, Path(args.sql_out))

    # 15 build-split files that cover every layout and every visual quality, for the DI comparison
    sample, seen = [], set()
    for r in sorted(manifest, key=lambda r: r["sha256"]):   # stable but spread across outlets
        k = (r["layout"], r["visual"])
        if r["split"] == "build" and r["intake"] == "accepted" and r["layout"] and k not in seen and len(sample) < 15:
            seen.add(k); sample.append(r["file"])
    (out / "di_comparison_sample.txt").write_text("\n".join(sample) + "\n", encoding="utf-8")

    report = {
        "seed": args.seed, "files": len(manifest),
        "split": {s: sum(r["split"] == s for r in manifest) for s in ("build", "test")},
        "by_visual": {v: sum(r["visual"] == v for r in manifest) for v in sorted({r["visual"] for r in manifest})},
        "by_layout": {l: sum(r["layout"] == l for r in manifest) for l in sorted({r["layout"] for r in manifest if r["layout"]})},
        "segments": sum(len(l["segments"]) for l in labels),
        "problems": {p: sum(x["problem"] == p for x in story.problems) for p in sorted({x["problem"] for x in story.problems})},
        "history_invoices": len(story.history), "history_payments": len(story.payments), "grns": len(story.grns),
        "total_bytes": sum(r["bytes"] for r in manifest),
    }
    (out / "generation_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


def write_mock_seed(story: Story, out: Path) -> None:
    hist = [{"ap_doc_id": h.ap_doc_id, "outlet_id": h.outlet_id, "creditor_id": h.creditor_id, "invoice_no": h.number,
             "invoice_no_norm": norm_no(h.number), "invoice_date": h.date.isoformat(), "subtotal": m(h.subtotal),
             "vat": m(h.vat), "total": m(h.total), "amount_paid": m(h.paid),
             "status": "paid" if h.paid >= h.total else ("partially_paid" if h.paid > 0 else "open"),
             "supplier_name": h.supplier_name, "trn": h.trn} for h in story.history]
    pays = [{"payment_id": p.payment_id, "creditor_id": p.creditor_id, "payment_date": p.payment_date.isoformat(),
             "amount": m(p.amount), "iban": p.iban, "allocations": [{"ap_doc_id": a, "amount": m(v)} for a, v in p.allocations]}
            for p in story.payments]
    grns = [{"grn_no": g.grn_no, "outlet_id": g.outlet_id, "creditor_id": g.creditor_id, "received_date": g.received_date.isoformat(),
             "kind": g.kind, "delivery_note_no": g.delivery_note_no, "supplier_invoice_ref": g.invoice_ref,
             "lines": [{"description": l.description, "quantity": qty(l.qty), "unit": l.unit, "agreed_unit_price": f"{l.price:.2f}"}
                       for l in g.lines]} for g in sorted(story.grns, key=lambda g: (g.received_date, g.grn_no))]
    for name, data in (("history_invoices.json", hist), ("history_payments.json", pays), ("goods_received.json", grns)):
        (out / "mock_seed" / name).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _q(v) -> str:
    return "NULL" if v is None else "N'" + str(v).replace("'", "''") + "'"


def _chunks(rows, n=500):
    for i in range(0, len(rows), n):
        yield rows[i:i + n]


def bank_ref(p) -> str:
    return "BNK-" + p.payment_date.strftime("%y%m%d") + f"-{p.payment_id:04d}"


def write_history_sql(story: Story, path: Path) -> None:
    """Mock accounting + stock history for the 20-table design: accounting.invoices (doc_type 'invoice'),
    accounting.payments (no batch), accounting.allocations (payment -> invoice, applied) and
    stock.goods_received_lines (GRN header repeated on each line)."""
    out = ["-- GENERATED by tools/gen/build.py. Mock accounting + stock history (Oct-Dec 2026). Do not edit by hand.",
           "-- 20-table design (release 0.4.0).",
           "SET XACT_ABORT ON;", "BEGIN TRANSACTION;", ""]
    rows = []
    for h in story.history:
        status = "paid" if h.paid >= h.total else ("partially_paid" if h.paid > 0 else "open")
        rows.append(f"({h.ap_doc_id}, NULL, {_q(h.outlet_id)}, {_q(h.creditor_id)}, {_q(h.supplier_name)}, {_q(h.trn)}, 'invoice', "
                    f"{_q(h.number)}, {_q(norm_no(h.number))}, '{h.date.isoformat()}', 'AED', {m(h.subtotal)}, {m(h.vat)}, "
                    f"{m(h.total)}, {m(h.paid)}, '{status}', 'seed_history')")
    out.append("SET IDENTITY_INSERT accounting.invoices ON;")
    for chunk in _chunks(rows):
        out.append("INSERT INTO accounting.invoices (invoice_id, document_id, outlet_id, supplier_id, supplier_name_raw, trn_raw, doc_type, "
                   "invoice_number, invoice_number_norm, invoice_date, currency, subtotal, vat_amount, total, amount_settled, status, source) VALUES")
        out.append(",\n".join(chunk) + ";")
    out.append("SET IDENTITY_INSERT accounting.invoices OFF;")
    out.append("")
    out.append("SET IDENTITY_INSERT accounting.payments ON;")
    prow = [f"({p.payment_id}, {_q(p.creditor_id)}, NULL, '{p.payment_date.isoformat()}', {m(p.amount)}, {_q(p.iban)}, "
            f"{_q(bank_ref(p))}, 'posted', N'seed_history')" for p in story.payments]
    for chunk in _chunks(prow):
        out.append("INSERT INTO accounting.payments (payment_id, supplier_id, batch_version_id, payment_date, amount, iban_used, "
                   "bank_reference, status, recorded_by) VALUES")
        out.append(",\n".join(chunk) + ";")
    out.append("SET IDENTITY_INSERT accounting.payments OFF;")
    arow = [f"('payment', {p.payment_id}, {a}, {m(v)}, 'applied')" for p in story.payments for a, v in p.allocations]
    for chunk in _chunks(arow):
        out.append("INSERT INTO accounting.allocations (source_type, payment_id, invoice_id, amount, status) VALUES")
        out.append(",\n".join(chunk) + ";")
    out.append("")
    grns = sorted(story.grns, key=lambda g: (g.received_date, g.grn_no))
    lrow = []
    for g in grns:
        for ln, l in enumerate(g.lines, 1):
            lrow.append(f"({_q(g.grn_no)}, {ln}, {_q(g.outlet_id)}, {_q(g.creditor_id)}, '{g.received_date.isoformat()}', '{g.kind}', "
                        f"{_q(g.delivery_note_no)}, {_q(g.invoice_ref)}, N'Outlet store keeper', {_q(l.description)}, {qty(l.qty)}, "
                        f"{_q(l.unit)}, {l.price:.2f})")
    for chunk in _chunks(lrow):
        out.append("INSERT INTO stock.goods_received_lines (grn_number, line_no, outlet_id, supplier_id, received_date, kind, "
                   "delivery_note_no, supplier_invoice_ref, received_by, item_description, quantity, unit, agreed_unit_price) VALUES")
        out.append(",\n".join(chunk) + ";")
    out.append("")
    out.append("COMMIT TRANSACTION;")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
