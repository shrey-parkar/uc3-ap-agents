"""In-memory fakes for testing the agents without Azure: books, readers, blob, model, Document Intelligence.

FakeBooks mirrors the books functions the agents call and enforces the same status machines
(uc3common/books/status_machines.json), so an illegal status move fails the test.
"""
from __future__ import annotations

import json
import re
import sys
import types
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("services/common", "services/worker", "services/api"):
    if str(ROOT / p) not in sys.path:
        sys.path.insert(0, str(ROOT / p))

from uc3common.books import base as real_base  # noqa: E402
from uc3common.books import reviews as real_reviews  # noqa: E402


class FakeConn:
    def commit(self):
        pass

    def rollback(self):
        pass

    def cursor(self):  # agents must not run SQL directly in these tests
        raise AssertionError("unexpected direct SQL")


class FakeBooks:
    def __init__(self, suppliers: list[dict]):
        self.files: dict[int, dict] = {}
        self.docs: dict[int, dict] = {}
        self.invoices: dict[int, dict] = {}
        self.items: list[dict] = []
        self.statements: list[dict] = []
        self.suppliers = {s["supplier_id"]: s for s in suppliers}
        self.base = types.SimpleNamespace(transaction=self._tx, Refused=real_base.Refused)
        self.documents = types.SimpleNamespace(
            add_document=self.add_document, save_extraction=self.save_extraction,
            set_document_status=self.set_document_status, get_document=lambda c, i: self.docs.get(i),
            get_file=lambda c, i: self.files.get(i), documents_for_file=self.documents_for_file,
            start_processing=self.start_processing, finish_file=self.finish_file)
        self.invoices_ns = types.SimpleNamespace(
            book=self.book, open_invoice=self.open_invoice, mark_duplicate=self.mark_duplicate,
            get_invoice=lambda c, i: self.invoices.get(i), normalise_number=_norm, save_statement=self.save_statement)
        self.reviews = types.SimpleNamespace(raise_item=self.raise_item, flags=real_reviews.flags)

    # namespace used by the agent: books.invoices
    def __getattr__(self, name):
        if name == "invoices_module":
            return self.invoices_ns
        raise AttributeError(name)

    @contextmanager
    def _tx(self, conn):
        yield conn

    def _move(self, machine: str, old: str, new: str):
        real_base.check_move(machine, old, new)

    def start_processing(self, conn, file_id, run_id):
        f = self.files[file_id]
        self._move("intake.files.processing_status", f["processing_status"], "processing")
        f["processing_status"] = "processing"
        f["attempts"] = f.get("attempts", 0) + 1

    def finish_file(self, conn, file_id, outcome, reason=None):
        f = self.files[file_id]
        self._move("intake.files.processing_status", f["processing_status"], outcome)
        f["processing_status"] = outcome

    def documents_for_file(self, conn, file_id):
        return [d for d in self.docs.values() if d["file_id"] == file_id]

    def add_document(self, conn, file_id, run_id, segment_no, page_from, page_to, category):
        for d in self.docs.values():
            if d["file_id"] == file_id and d["segment_no"] == segment_no:
                return d["document_id"]
        i = len(self.docs) + 1
        self.docs[i] = {"document_id": i, "document_code": f"D-{i:06d}", "file_id": file_id, "segment_no": segment_no,
                        "page_from": page_from, "page_to": page_to, "category": category, "status": "processing"}
        return i

    def save_extraction(self, conn, document_id, extraction, confidences, min_confidence, checks, category=None):
        self.docs[document_id].update(extraction=extraction, confidences=confidences, checks=checks)

    def set_document_status(self, conn, document_id, new_status, reason, duplicate_of_document_id=None):
        d = self.docs[document_id]
        self._move("intake.documents.status", d["status"], new_status)
        if new_status == "duplicate_blocked":
            assert duplicate_of_document_id, "duplicate_blocked needs the original"
        d.update(status=new_status, reason=reason, duplicate_of=duplicate_of_document_id)
        return d["status"]

    def book(self, conn, document_id, outlet_id, supplier_id, header, lines):
        for inv in self.invoices.values():
            if inv["document_id"] == document_id:
                return inv["invoice_id"]
        i = len(self.invoices) + 1
        self.invoices[i] = {"invoice_id": i, "document_id": document_id, "outlet_id": outlet_id,
                            "supplier_id": supplier_id, "status": "draft", "lines": lines, **header,
                            "invoice_number_norm": _norm(header.get("invoice_number"))}
        return i

    def open_invoice(self, conn, invoice_id):
        inv = self.invoices[invoice_id]
        self._move("accounting.invoices.status", inv["status"], "open")
        inv["status"] = "open"

    def mark_duplicate(self, conn, invoice_id):
        inv = self.invoices[invoice_id]
        self._move("accounting.invoices.status", inv["status"], "duplicate")
        inv["status"] = "duplicate"

    def save_statement(self, conn, document_id, supplier_id, ref, statement_date, outlet_id, lines):
        self.statements.append({"document_id": document_id, "supplier_id": supplier_id, "lines": lines})
        return len(lines)

    def raise_item(self, conn, flag_code, severity, reason_text, created_by, **kw):
        self.items.append({"flag_code": flag_code, "reason": reason_text, **kw})
        return len(self.items)

    def namespace(self):
        return types.SimpleNamespace(base=self.base, documents=self.documents, invoices=self.invoices_ns,
                                     reviews=self.reviews)


def _norm(n):
    return re.sub(r"[^0-9A-Z]", "", (n or "").upper())


class FakeReaders:
    def __init__(self, books: FakeBooks):
        self.b = books

    def same_invoice(self, conn, supplier_id, doc_type, invoice_id, number_norm, invoice_date, total):
        out = []
        for inv in self.b.invoices.values():
            if inv["supplier_id"] == supplier_id and inv["doc_type"] == doc_type and inv["status"] not in ("void", "duplicate") \
                    and (inv["invoice_number_norm"] == number_norm or (str(inv["invoice_date"]) == str(invoice_date)
                                                                     and Decimal(str(inv["total"])) == total)):
                doc = self.b.docs[inv["document_id"]]
                out.append({"invoice_id": inv["invoice_id"], "document_id": inv["document_id"], "outlet_id": inv["outlet_id"],
                            "invoice_number": inv["invoice_number"], "invoice_date": inv["invoice_date"],
                            "total": inv["total"], "document_code": doc["document_code"]})
        return out

    def same_petty(self, conn, doc_type, invoice_id, invoice_date, total, number_norm, merchant):
        out = []
        for inv in self.b.invoices.values():
            if inv["doc_type"] == doc_type and inv["status"] not in ("void", "duplicate") \
                    and str(inv["invoice_date"]) == str(invoice_date) and Decimal(str(inv["total"])) == total \
                    and (inv["invoice_number_norm"] == number_norm or inv["supplier_name_raw"] == merchant):
                doc = self.b.docs[inv["document_id"]]
                out.append({"invoice_id": inv["invoice_id"], "document_id": inv["document_id"], "outlet_id": inv["outlet_id"],
                            "invoice_number": inv["invoice_number"], "invoice_date": inv["invoice_date"],
                            "total": inv["total"], "document_code": doc["document_code"]})
        return out

    def invoice_id_by_number(self, conn, supplier_id, number_norm):
        for inv in self.b.invoices.values():
            if inv["supplier_id"] == supplier_id and inv["invoice_number_norm"] == number_norm:
                return inv["invoice_id"]
        return None

    def documents_of_file(self, conn, file_id):
        return self.b.documents_for_file(conn, file_id)


class FakeBlob:
    def __init__(self):
        self.store: dict[tuple[str, str], bytes] = {}

    def get(self, container, path):
        return self.store.get((container, path))

    def put(self, container, path, data, content_type="application/octet-stream", overwrite=True):
        self.store[(container, path)] = data
        return f"{container}/{path}"

    def list(self, container, prefix):
        return [p for (c, p) in self.store if c == container and p.startswith(prefix)]


class FakeCtx:
    def __init__(self, settings=None):
        self.run_id = 1
        self.settings = settings
        self.checkpoints = []
        self.client_id = None

    def checkpoint(self, step, state):
        json.dumps(state, default=str)  # must be JSON-serialisable
        self.checkpoints.append(step)

    def check_budget(self):
        pass


def master():
    suppliers = json.loads((ROOT / "data/master/suppliers.json").read_text(encoding="utf-8"))
    suppliers = suppliers if isinstance(suppliers, list) else suppliers["suppliers"]
    sup = [{"supplier_id": s["creditor_id"], "name_en": s["name_en"], "name_ar": s["name_ar"], "trn": s["trn"],
            "iban": s["bank"]["iban"] if isinstance(s.get("bank"), dict) else s.get("iban"), "is_active": True,
            "terms_text": s["terms_text"]} for s in suppliers]
    aliases = [{"supplier_id": s["creditor_id"], "alias": a} for s in suppliers for a in s.get("aliases", [])]
    outlets = json.loads((ROOT / "data/master/outlets.json").read_text(encoding="utf-8"))
    outlets = outlets if isinstance(outlets, list) else outlets["outlets"]
    out = [{"outlet_id": o["outlet_id"], "outlet_code": o["code"], "name_en": o["name_en"], "area": o.get("area"),
            "petty_cash_float": o.get("petty_cash_float_aed", "2000")} for o in outlets]
    return sup, aliases, out
