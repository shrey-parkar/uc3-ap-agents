"""The evaluation scorers: a system that matches the labels scores 100 %; planted mistakes are counted."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "eval"))

import export  # noqa: E402
import report  # noqa: E402
import score_invoice  # noqa: E402
import score_payment  # noqa: E402

LABELS = score_invoice.load_labels("build")


def perfect_system(labels):
    """What a flawless system would export, built from the labels themselves."""
    files, docs, flags, invoices = [], [], [], []
    sha_to_id, seg_to_doc = {}, {}
    did = iid = 0
    for i, lab in enumerate(labels, 1):
        gate = lab["intake_expected"]["result"]
        files.append({"file_id": i, "file_code": f"F-{i}", "outlet_id": lab["outlet_id"], "original_name": lab["file_name"],
                      "sha256": lab["sha256"], "gate_status": gate, "reject_reason": None, "processing_status": "done"})
        sha_to_id[lab["sha256"]] = i
        if gate != "accepted":
            continue
        for seg in lab["segments"]:
            did += 1
            seg_to_doc[(lab["file_name"], seg["segment_no"])] = did
            docs.append({"document_id": did, "file_id": i, "segment_no": seg["segment_no"], "page_from": seg["pages"][0],
                         "page_to": seg["pages"][-1], "category": seg["category"], "status": seg["expected_status"],
                         "duplicate_of_document_id": None, "min_confidence": 0.99})
            flags += [{"document_id": did, "flag_code": f} for f in seg["expected_flags"]]
            if seg["category"] in score_invoice.BOOKABLE and seg["expected_status"] in ("extracted", "needs_review"):
                iid += 1
                f = seg["fields"]
                due = seg.get("expected_due") or []
                invoices.append({"invoice_id": iid, "document_id": did, "outlet_id": lab["outlet_id"],
                                 "supplier_id": seg.get("creditor_id"), "doc_type": "invoice",
                                 "invoice_number": f["document"]["number"], "invoice_number_norm": None,
                                 "invoice_date": f["document"]["date"], "subtotal": f["amounts"]["subtotal"],
                                 "vat_amount": f["amounts"]["vat"], "total": f["amounts"]["total"],
                                 "due_date": min(x["due"] for x in due) if due else None, "status": "open"})
    return files, docs, flags, invoices


def test_perfect_system_scores_100():
    sysdata = export.build(*perfect_system(LABELS), None, [])
    m, rows = score_invoice.score(LABELS, sysdata)
    assert rows == [] and m["files_missing"] == 0
    for k in ("segments_found", "category_accuracy", "status_accuracy", "flag_recall", "field_accuracy",
              "due_date_accuracy", "intake_accuracy"):
        assert m[k] in (100.0, None), (k, m[k])
    assert m["flag_precision"] == 100.0


def test_planted_mistakes_are_counted():
    files, docs, flags, invoices = perfect_system(LABELS)
    docs = copy.deepcopy(docs)
    docs[0]["category"] = "sales_document"
    invoices = copy.deepcopy(invoices)
    invoices[0]["total"] = "1.00"
    flags = flags + [{"document_id": docs[1]["document_id"], "flag_code": "TRN_MISMATCH"}]
    m, rows = score_invoice.score(LABELS, export.build(files, docs, flags, invoices, None, []))
    checks = {r["check"] for r in rows}
    assert {"category", "field total", "flags"} <= checks
    assert m["category_accuracy"] < 100 and m["field_accuracy"] < 100 and m["flag_precision"] < 100


def test_payment_scorer():
    files, docs, flags, invoices = perfect_system(LABELS)
    payable = [i for i in invoices if i["due_date"]]
    lines = [{"line_type": "pay", "supplier_id": i["supplier_id"], "invoice_id": i["invoice_id"], "amount": i["total"],
              "due_date": i["due_date"], "diff_type": None, "reason": "due"} for i in payable]
    until = max(i["due_date"] for i in payable)
    batch = {"batch_version_id": 1, "batch_code": "B-2026-W52", "version_no": 1, "status": "pending_approval",
             "run_date": "2026-12-21", "pay_until": until, "total_amount": "0"}
    m, rows = score_payment.score(LABELS, export.build(files, docs, flags, invoices, batch, lines))
    wrong = [r for r in rows if r["check"] == "must not be paid"]
    # the perfect export only books invoices the labels allow; any 'must not pay' hit is a needs_review one
    assert m["due_date_accuracy"] == 100.0 and m["missed_payable"] == 0 and m["amount_ok"] == 100.0
    assert m["wrongly_paid"] == len(wrong)
    lines[0]["amount"] = "999999.00"
    m2, _ = score_payment.score(LABELS, export.build(files, docs, flags, invoices, batch, lines[1:] + [lines[0]]))
    assert m2["amount_ok"] < 100
    m3, _ = score_payment.score(LABELS, export.build(files, docs, flags, invoices, batch, lines[1:]))
    assert m3["missed_payable"] >= 1


def test_report_renders():
    text = report.render({"split": "build", "status_accuracy": 97.5, "mismatches": 3}, {"wrongly_paid": 0})
    assert "Invoice Agent (build split)" in text and "97.5 %" in text and "Payment Agent" in text
    json.dumps(text)
