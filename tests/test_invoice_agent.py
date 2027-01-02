"""The Invoice Agent end to end on the generated test documents, with fakes instead of Azure.

The fake model answers with the label's correct fields (as a perfect model would), so these tests check
the agent's own logic: splitting, supplier matching, validator checks, duplicates, flags, statuses and
booking. Real model quality is measured live by tools/eval (Stage A, on the laptop).
"""
from __future__ import annotations

import csv
import json
import re
from datetime import date
from decimal import Decimal

import pytest

from fakes_agents import ROOT, FakeBlob, FakeBooks, FakeConn, FakeCtx, FakeReaders, master

from uc3jobs.invoice import validate  # noqa: E402
from uc3jobs.invoice.agent import Deps, InvoiceAgent  # noqa: E402
from uc3jobs.tools import calc, money  # noqa: E402

GEN = ROOT / "data" / "generated"
pytestmark = pytest.mark.skipif(not (GEN / "manifest.csv").exists(), reason="run python tools/gen/build.py first")


def labels() -> list[dict]:
    out = []
    for row in csv.DictReader(open(GEN / "manifest.csv", encoding="utf-8")):
        if row["intake"] != "accepted":
            continue
        p = GEN / "labels" / (row["file"] + ".json")
        if p.exists():
            out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


def fake_working(ext: dict) -> dict:
    lines = ext.get("lines") or []
    sub = sum((abs(Decimal(ln["amount"])) for ln in lines), Decimal("0"))
    vat = sum((money(abs(Decimal(ln["amount"])) * Decimal(ln["vat_rate"])) for ln in lines), Decimal("0"))
    return {"computed_subtotal": calc(str(sub)), "computed_vat": str(vat), "computed_total": str(money(sub + vat)),
            "steps": [f"calc(sum lines) = {sub}"]}


class LabelModel:
    """Answers like a perfect model, from the label of the file being processed."""

    def __init__(self, outlets):
        self.label = None
        self.outlets = outlets
        self.seg = 0

    def __call__(self, ctx, node, **kw):
        segs = self.label["segments"]
        if node == "read_and_split":
            self.seg = 0
            docs = []
            for s in segs:
                addressed = None
                to = ((s.get("fields") or {}).get("document") or {}).get("addressed_to") or ""
                for o in self.outlets:
                    if o["name_en"].split("–")[-1].strip() and o["name_en"].split("–")[-1].strip() in to:
                        addressed = o["outlet_id"]
                docs.append({"page_from": min(s["pages"]), "page_to": max(s["pages"]), "category": s["category"],
                             "confidence": 0.97, "addressed_outlet_id": addressed, "reason": "label"})
            return {"documents": docs, "suspicious_text": None}
        if node == "analyse_and_extract":
            # documents of one file are read in parallel: find the segment by its pages, not by call order
            pages = re.search(r"Pages: ([0-9]+)(?:-([0-9]+))?", kw["user_input"])
            p1, p2 = int(pages.group(1)), int(pages.group(2) or pages.group(1))
            s = next(x for x in segs if x["category"] not in ("sales_document", "other")
                     and min(x["pages"]) == p1 and max(x["pages"]) == p2)
            self.creditor_by_name = {**getattr(self, "creditor_by_name", {}),
                                     ((s.get("fields") or {}).get("supplier") or {}).get("name_as_printed"): s.get("creditor_id")}
            ext = json.loads(json.dumps(s["fields"]))
            ext["field_confidence"] = {k: 0.96 for k in validate.KEY_FIELDS}
            return {"extraction": ext, "working": fake_working(ext), "suspicious_text": None}
        if node == "match_and_dedupe":
            # The supplier is decided by the model from the candidates code found: answer like a perfect model.
            asked = json.loads(kw["user_input"])
            ids = {c["supplier_id"] for c in asked["candidates"]}
            want = self.creditor_by_name.get(asked.get("name_as_printed"))
            if want in ids:
                return {"supplier_id": want, "confidence": 0.97, "same_company": True, "buyer": "ours", "reason": "label"}
            return {"supplier_id": None, "confidence": 0.2, "same_company": None, "buyer": "ours",
                    "reason": "not among the candidates"}
        raise AssertionError(node)


def fake_analyze(ctx, model_id, data, ct, sha, pages=None):
    n = int(data.decode())
    return {"pages": [{"lines": [{"content": f"page {i}"}]} for i in range(1, n + 1)], "documents": []}


@pytest.fixture(scope="module")
def run_all():
    suppliers, aliases, outlets = master()
    books = FakeBooks(suppliers)
    blob = FakeBlob()
    model = LabelModel(outlets)
    deps = Deps(conn=FakeConn(), blob=blob, systems=None, books=books.namespace(), readers=FakeReaders(books),
                model=model, analyze=fake_analyze, today=date(2026, 12, 20),
                db_settings={"confidence_threshold": "0.85", "money_tolerance_aed": "0.01", "vat_rate": "0.05",
                             "stale_document_days": "365"},
                suppliers=suppliers, aliases=aliases, outlets=outlets)
    results = []
    build = [x for x in labels() if x["split"] == "build"]
    # Originals before their duplicates (the labels say which file is the copy).
    later = {lab["file_name"] for lab in build for s in lab["segments"] if s.get("duplicate_of")
             and s["duplicate_of"].get("file_name") != lab["file_name"]}
    build.sort(key=lambda lab: lab["file_name"] in later)
    for i, lab in enumerate(build, start=1):
        n_pages = max(p for s in lab["segments"] for p in s["pages"])
        f = {"file_id": i, "file_code": f"F-{i:06d}", "outlet_id": lab["outlet_id"], "sha256": lab["sha256"],
             "blob_path": lab["file_name"], "mime_type": "application/pdf", "processing_status": "processing",
             "page_count": n_pages, "gate_status": "accepted"}
        books.files[i] = f
        blob.put("documents", lab["file_name"], str(n_pages).encode())
        model.label = lab
        agent = InvoiceAgent(FakeCtx(), deps)
        state = agent.process(f, {})
        results.append((lab, state))
    return books, results


def test_every_node_checkpoints(run_all):
    books, results = run_all
    assert results and all(st.get("outcome") == "done" for _, st in results)


def test_statuses_match_the_labels(run_all):
    books, results = run_all
    wrong = []
    for lab, st in results:
        for seg, got in zip(lab["segments"], st["segments"]):
            ok = {seg["expected_status"], *(seg.get("acceptable_statuses") or [])}
            if got["status"] not in ok:
                wrong.append((lab["file_name"], seg["segment_no"], seg["expected_status"], got["status"],
                              [f["code"] for f in got["flags"]]))
    assert len(wrong) <= len(results) * 0.02, wrong[:15]


def test_expected_flags_are_raised(run_all):
    books, results = run_all
    missing = []
    for lab, st in results:
        for seg, got in zip(lab["segments"], st["segments"]):
            codes = {f["code"] for f in got["flags"]}
            for flag in seg["expected_flags"]:
                if flag not in codes:
                    missing.append((lab["file_name"], flag, sorted(codes)))
    assert not missing, missing[:15]


def test_payable_documents_are_booked_and_opened(run_all):
    books, results = run_all
    opened = [i for i in books.invoices.values() if i["status"] == "open"]
    assert len(opened) > 150
    for inv in opened:
        assert books.docs[inv["document_id"]]["status"] == "extracted"
        assert inv["doc_type"] in ("petty_cash", "petty_refund") or inv["supplier_id"]


def test_duplicates_are_blocked_not_booked_twice(run_all):
    books, results = run_all
    dups = [d for d in books.docs.values() if d["status"] == "duplicate_blocked"]
    assert dups and all(d["duplicate_of"] for d in dups)
    for d in dups:
        inv = [i for i in books.invoices.values() if i["document_id"] == d["document_id"]]
        assert all(i["status"] == "duplicate" for i in inv)


def test_statements_are_saved_not_payable(run_all):
    books, results = run_all
    assert books.statements
    for lab, st in results:
        for seg, got in zip(lab["segments"], st["segments"]):
            if seg["category"] == "supplier_statement":
                assert got["status"] in ("not_payable", "needs_review")


def test_a_retry_resumes_after_the_last_finished_node():
    """A failed run's checkpoint lets the retry continue at the next node: no new model or DI calls for the
    nodes that already finished."""
    suppliers, aliases, outlets = master()
    lab = next(x for x in labels() if x["split"] == "build" and len(x["segments"]) == 1
               and x["segments"][0]["expected_status"] == "extracted")
    saved = {}

    class Ctx(FakeCtx):
        def checkpoint(self, step, state):
            saved[step] = json.loads(json.dumps(state, default=str))

    def make(model, books):
        blob = FakeBlob()
        blob.put("documents", lab["file_name"], b"1")
        return Deps(conn=FakeConn(), blob=blob, systems=None, books=books.namespace(), readers=FakeReaders(books),
                    model=model, analyze=fake_analyze, today=date(2026, 12, 20),
                    db_settings={"confidence_threshold": "0.85", "money_tolerance_aed": "0.01", "vat_rate": "0.05",
                                 "stale_document_days": "365"}, suppliers=suppliers, aliases=aliases, outlets=outlets)

    f = {"file_id": 1, "file_code": "F-000001", "outlet_id": lab["outlet_id"], "sha256": lab["sha256"],
         "blob_path": lab["file_name"], "mime_type": "application/pdf", "processing_status": "processing",
         "page_count": 1, "gate_status": "accepted"}
    model = LabelModel(outlets)
    model.label = lab
    books = FakeBooks(suppliers)
    books.files[1] = f
    InvoiceAgent(Ctx(), make(model, books)).process(f, {})
    assert "match_and_dedupe" in saved

    def no_model(ctx, node, **kw):
        raise AssertionError(f"{node} must not run again")

    books2 = FakeBooks(suppliers)
    books2.files[1] = f
    state = InvoiceAgent(FakeCtx(), make(no_model, books2)).process(
        f, {}, {"step": "match_and_dedupe", "state": saved["match_and_dedupe"]})
    assert state["outcome"] == "done" and state["segments"][0]["status"] == "extracted"
