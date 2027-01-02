"""Export what the system did (live database, read-only) to local/eval/system.json, keyed by
"<outlet_id>|<SHA-256>" so it lines up with data/generated/labels/*.json (the same file can be
uploaded by two outlets: a cross-outlet copy).

  python tools/eval/export.py [--since YYYY-MM-DD]

Each file → its documents (pages, category, status, flags, booked invoice, duplicate link) and the
latest payment run's lines. Nothing is written to the database.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "local" / "eval" / "system.json"

SQL_FILES = (
    "SELECT f.file_id, f.file_code, f.outlet_id, f.original_name, f.sha256, f.gate_status, f.reject_reason,"
    " f.processing_status FROM intake.files f WHERE f.created_at >= ? ORDER BY f.file_id")
SQL_DOCS = (
    "SELECT d.document_id, d.file_id, d.segment_no, d.page_from, d.page_to, d.category, d.status,"
    " d.duplicate_of_document_id, d.min_confidence FROM intake.documents d"
    " JOIN intake.files f ON f.file_id = d.file_id WHERE f.created_at >= ?")
SQL_FLAGS = (
    "SELECT COALESCE(r.document_id, i.document_id) AS document_id, r.flag_code FROM workflow.review_items r"
    " LEFT JOIN accounting.invoices i ON i.invoice_id = r.invoice_id"
    " WHERE COALESCE(r.document_id, i.document_id) IS NOT NULL AND r.created_at >= ?")
SQL_INVOICES = (
    "SELECT i.invoice_id, i.document_id, i.outlet_id, i.supplier_id, i.doc_type, i.invoice_number,"
    " i.invoice_number_norm, i.invoice_date, i.subtotal, i.vat_amount, i.total, i.due_date, i.status"
    " FROM accounting.invoices i WHERE i.booked_at >= ?")
SQL_LATEST_BATCH = (
    "SELECT TOP 1 v.batch_version_id, v.batch_code, v.version_no, v.status, v.run_date, v.pay_until, v.total_amount"
    " FROM workflow.batch_versions v ORDER BY v.created_at DESC")
SQL_BATCH_LINES = (
    "SELECT l.line_type, l.supplier_id, l.invoice_id, l.amount, l.due_date, l.diff_type, l.reason"
    " FROM workflow.batch_lines l WHERE l.batch_version_id = ?")


def _plain(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    return v


def _rows(cur, sql, *p):
    cur.execute(sql, *p)
    cols = [c[0] for c in cur.description]
    return [{k: _plain(v) for k, v in zip(cols, r)} for r in cur.fetchall()]


def file_key(outlet_id: str, sha256: str) -> str:
    return f"{outlet_id}|{sha256}"


def build(files, docs, flags, invoices, batch, lines) -> dict:
    """Pure: database rows → the export shape (tests feed it rows directly)."""
    by_doc_inv = {i["document_id"]: i for i in invoices}
    doc_by_id = {d["document_id"]: d for d in docs}
    file_by_id = {f["file_id"]: f for f in files}
    flags_by_doc: dict[int, set] = {}
    for fl in flags:
        flags_by_doc.setdefault(fl["document_id"], set()).add(fl["flag_code"])
    out: dict = {"files": {}, "payment_run": None}
    first: dict[int, str] = {}
    # One entry per outlet and content; the accepted row (the one with documents) represents it.
    ordered = sorted(files, key=lambda f: (f["gate_status"] not in ("accepted", "cross_outlet_copy"), f["file_id"]))
    for f in ordered:
        key = file_key(f["outlet_id"], f["sha256"])
        entry = out["files"].setdefault(key, {
            "file_code": f["file_code"], "outlet_id": f["outlet_id"], "original_name": f["original_name"],
            "gate_status": f["gate_status"], "reject_reason": f["reject_reason"],
            "processing_status": f["processing_status"], "gates": [], "documents": []})
        entry["gates"].append(f["gate_status"])
        if entry["file_code"] == f["file_code"]:
            first[f["file_id"]] = key
    for d in sorted(docs, key=lambda d: (d["file_id"], d["page_from"] or 0)):
        f = file_by_id.get(d["file_id"])
        if f is None or d["file_id"] not in first:
            continue
        dup = doc_by_id.get(d["duplicate_of_document_id"]) if d["duplicate_of_document_id"] else None
        dup_file = file_by_id.get(dup["file_id"]) if dup else None
        inv = by_doc_inv.get(d["document_id"])
        out["files"][first[d["file_id"]]]["documents"].append({
            "pages": [d["page_from"], d["page_to"]], "category": d["category"], "status": d["status"],
            "flags": sorted(flags_by_doc.get(d["document_id"], ())),
            "duplicate_of": None if not dup else {
                "file": file_key(dup_file["outlet_id"], dup_file["sha256"]) if dup_file else None,
                "pages": [dup["page_from"], dup["page_to"]]},
            "invoice": inv, "invoice_id": inv["invoice_id"] if inv else None})
    if batch:
        out["payment_run"] = {**batch, "lines": lines}
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2000-01-01", help="only files uploaded on or after this day")
    args = ap.parse_args(argv)
    for p in ("services/common",):
        sys.path.insert(0, str(ROOT / p))
    from uc3common.settings import get_settings
    from uc3common.sql import connect

    with connect(get_settings()) as conn:
        cur = conn.cursor()
        since = args.since
        files = _rows(cur, SQL_FILES, since)
        docs = _rows(cur, SQL_DOCS, since)
        flags = _rows(cur, SQL_FLAGS, since)
        invoices = _rows(cur, SQL_INVOICES, since)
        batch = (_rows(cur, SQL_LATEST_BATCH) or [None])[0]
        lines = _rows(cur, SQL_BATCH_LINES, batch["batch_version_id"]) if batch else []
    data = build(files, docs, flags, invoices, batch, lines)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"exported {len(data['files'])} files, {len(docs)} documents, {len(invoices)} invoices → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
