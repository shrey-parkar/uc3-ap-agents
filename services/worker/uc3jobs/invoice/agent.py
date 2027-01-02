"""The Invoice Agent: one uploaded file → documents, extractions, checks, flags, booked invoices, Excel.

Five LangGraph nodes, state checkpointed after each (agent.agent_runs.checkpoint_json):
  1 read_and_split        Document Intelligence Read → the model classifies and splits pages into documents
  2 analyse_and_extract   specialist DI model per document → the model extracts fields with confidence
  3 match_and_dedupe      supplier decided by the model from code-found candidates (TRN, spellings, Arabic,
                          aliases), checked by code · TRN · bank · duplicates (3 levels) · outlet
  4 validate_and_decide   validator code recomputes every figure · required fields · dates · flags · status
  5 book_and_export       books.* writes (one transaction) · review items · Excel for the outlet-month

Tools only read or calculate; only code writes, through uc3common.books. Every model task is a separate
model call. Node 5 is safe to run twice (booking checks first; the database allows one booking per document).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Callable, TypedDict

from .. import ai
from ..tools import CALC_TOOLS, money
from . import di_map, match, prompts, validate

log = logging.getLogger(__name__)

DI_MODEL = {"supplier_invoice": "prebuilt-invoice", "credit_note": "prebuilt-invoice",
            "petty_cash_receipt": "prebuilt-receipt", "petty_cash_credit": "prebuilt-receipt",
            "supplier_statement": "prebuilt-layout"}
DOC_TYPE = {"supplier_invoice": "invoice", "credit_note": "credit_note", "petty_cash_receipt": "petty_cash",
            "petty_cash_credit": "petty_refund"}
NOT_PAYABLE = ("supplier_statement", "sales_document", "other")
CONTENT_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                 ".tif": "image/tiff", ".tiff": "image/tiff"}


STEPS = ("read_and_split", "analyse_and_extract", "match_and_dedupe", "validate_and_decide", "book_and_export")


class AgentState(TypedDict, total=False):
    resume_at: str
    file: dict
    event: dict
    content_type: str
    pages: list
    segments: list
    suspicious: list
    outcome: str
    reason: str


@dataclass
class Deps:
    """What the agent uses; tests pass fakes."""
    conn: Any
    blob: Any
    systems: Any
    books: Any                      # namespace with documents, invoices, reviews, base
    readers: Any
    model: Callable = ai.run_model
    analyze: Callable = ai.analyze
    today: date = field(default_factory=date.today)
    db_settings: dict = field(default_factory=dict)
    suppliers: list = field(default_factory=list)
    aliases: list = field(default_factory=list)
    outlets: list = field(default_factory=list)
    excel: Callable | None = None   # excel.rebuild(deps, ctx, outlet_id, months, petty_months)
    serial_lock: Any = None         # when several files run at once: nodes 3-5 (duplicates, booking) one file at a time

    def setting(self, key: str, default):
        v = self.db_settings.get(key, default)
        return type(default)(v) if not isinstance(default, Decimal) else Decimal(str(v))


def _content_type(blob_path: str, mime: str | None) -> str:
    if mime:
        return mime
    for ext, ct in CONTENT_TYPES.items():
        if blob_path.lower().endswith(ext):
            return ct
    return "application/pdf"


def _segments_from_model(answer: dict, n_pages: int) -> tuple[list[dict], bool]:
    """Check the model's page split: consecutive, complete, no overlap. Returns (segments, ok)."""
    docs = sorted(answer.get("documents", []), key=lambda d: d["page_from"])
    expected = 1
    ok = True
    for d in docs:
        if d["page_from"] != expected or d["page_to"] < d["page_from"] or d["page_to"] > n_pages:
            ok = False
            break
        expected = d["page_to"] + 1
    if expected != n_pages + 1:
        ok = False
    if not ok:
        best = max(answer.get("documents", []) or [{"category": "other", "confidence": 0.0}],
                   key=lambda d: d.get("confidence", 0))
        return [{"segment_no": 1, "page_from": 1, "page_to": n_pages, "category": best.get("category", "other"),
                 "class_confidence": min(float(best.get("confidence", 0)), 0.5),
                 "addressed_outlet_id": best.get("addressed_outlet_id"), "flags": []}], False
    return [{"segment_no": i, "page_from": d["page_from"], "page_to": d["page_to"], "category": d["category"],
             "class_confidence": float(d["confidence"]), "addressed_outlet_id": d.get("addressed_outlet_id"),
             "class_reason": d.get("reason"), "flags": []} for i, d in enumerate(docs, start=1)], True


class InvoiceAgent:
    def __init__(self, ctx, deps: Deps) -> None:
        self.ctx = ctx
        self.d = deps
        self.threshold = deps.setting("confidence_threshold", Decimal("0.85"))
        self.tolerance = deps.setting("money_tolerance_aed", Decimal("0.01"))
        self.vat_rate = deps.setting("vat_rate", Decimal("0.05"))
        self.stale_days = deps.setting("stale_document_days", 365)
        self.index = match.build_index(deps.suppliers, deps.aliases)
        self.by_id = {s["supplier_id"]: s for s in deps.suppliers}

    # ------------------------------------------------------------------ graph
    def graph(self):
        from langgraph.graph import END, START, StateGraph

        g = StateGraph(AgentState)
        steps = [("read_and_split", self.read_and_split), ("analyse_and_extract", self.analyse_and_extract),
                 ("match_and_dedupe", self.match_and_dedupe), ("validate_and_decide", self.validate_and_decide),
                 ("book_and_export", self.book_and_export)]
        for name, fn in steps:
            g.add_node(name, self._checkpointed(name, fn))
        g.add_conditional_edges(START, lambda s: s.get("resume_at") or "read_and_split", list(STEPS))
        g.add_conditional_edges("read_and_split", lambda s: END if s.get("outcome") else "analyse_and_extract")
        g.add_edge("analyse_and_extract", "match_and_dedupe")
        g.add_edge("match_and_dedupe", "validate_and_decide")
        g.add_edge("validate_and_decide", "book_and_export")
        g.add_edge("book_and_export", END)
        return g.compile()

    def _checkpointed(self, name: str, fn):
        def run(state: AgentState) -> AgentState:
            new = fn(state)
            # The whole state (minus the raw page texts, which the documents' own text already holds) so a retry
            # can resume after this node instead of calling Document Intelligence and the model again.
            self.ctx.checkpoint(name, {k: v for k, v in new.items() if k not in ("pages", "resume_at")})
            return new
        return run

    def run(self, file: dict, event: dict, resume: dict | None = None) -> AgentState:
        """resume: {"step": last node that finished, "state": its saved state} from a failed earlier run."""
        start: AgentState = {"file": file, "event": event, "segments": [], "suspicious": []}
        if resume and resume.get("step") in STEPS[:-1] and isinstance(resume.get("state"), dict) \
                and resume["state"].get("segments") and not resume["state"].get("outcome"):
            saved = resume["state"]
            start = {**start, **{k: v for k, v in saved.items() if k in ("segments", "suspicious", "content_type")},
                     "resume_at": STEPS[STEPS.index(resume["step"]) + 1]}
            log.info("resuming %s at %s", file.get("file_code"), start["resume_at"])
        return self.graph().invoke(start)

    # ------------------------------------------------------------------ 1
    def read_and_split(self, state: AgentState) -> AgentState:
        f = state["file"]
        data = self.d.blob.get("documents", f["blob_path"])
        if data is None:
            return {**state, "outcome": "error", "reason": "The stored file was not found in Blob storage."}
        ct = _content_type(f["blob_path"], f.get("mime_type"))
        state = {**state, "content_type": ct}
        self._data = data
        try:
            result = self.d.analyze(self.ctx, "prebuilt-read", data, ct, f["sha256"])
        except ai.ModelError as exc:
            return self._unreadable(state, f"Document Intelligence could not read the file: {exc}")
        pages = di_map.page_texts(result)
        if not pages or not any(p.strip() for p in pages):
            return self._unreadable(state, "No readable text was found on any page.")
        outlets = "\n".join(f"- {o['outlet_id']}: {o['name_en']} ({o.get('area', '')})" for o in self.d.outlets)
        text = "\n\n".join(f"=== PAGE {i} ===\n{p}" for i, p in enumerate(pages, start=1))
        answer = self.d.model(self.ctx, "read_and_split", instructions=prompts.CLASSIFY_INSTRUCTIONS + "\nOutlets:\n" + outlets,
                              user_input=f"The file has {len(pages)} page(s).\n\n{text}",
                              schema=prompts.CLASSIFY_SCHEMA, schema_name="split")
        segments, ok = _segments_from_model(answer, len(pages))
        if not ok:
            segments[0]["flags"].append(validate.Flag("LOW_CONFIDENCE_CLASS", "The pages could not be split into "
                                                      "documents reliably; treated as one document.").as_dict())
        if len(segments) > 1:
            for seg in segments:
                seg["flags"].append(validate.Flag("MULTI_DOCUMENT_PDF", f"This file holds {len(segments)} documents; "
                                                  f"this is number {seg['segment_no']}.").as_dict())
        suspicious = [answer["suspicious_text"]] if answer.get("suspicious_text") else []
        for s in segments:
            s["text"] = "\n\n".join(f"=== PAGE {p} ===\n{pages[p - 1]}" for p in range(s["page_from"], s["page_to"] + 1))
            if s["class_confidence"] <= float(self.threshold) and not any(x["code"] == "LOW_CONFIDENCE_CLASS" for x in s["flags"]):
                s["flags"].append(validate.Flag("LOW_CONFIDENCE_CLASS", f"Not sure this is a {s['category']} "
                                                f"({s['class_confidence']:.2f}).").as_dict())
        return {**state, "pages": pages, "segments": segments, "suspicious": suspicious}

    def _unreadable(self, state: AgentState, reason: str) -> AgentState:
        seg = {"segment_no": 1, "page_from": 1, "page_to": max(1, int(state["file"].get("page_count") or 1)),
               "category": "other", "class_confidence": 0.0, "flags": [
                   validate.Flag("ERROR_UNREADABLE", reason).as_dict()], "status": "error"}
        with self.d.books.base.transaction(self.d.conn):
            seg["document_id"] = self.d.books.documents.add_document(
                self.d.conn, state["file"]["file_id"], self.ctx.run_id, 1, seg["page_from"], seg["page_to"], "other")
            self.d.books.documents.set_document_status(self.d.conn, seg["document_id"], "error", reason)
            self.d.books.reviews.raise_item(self.d.conn, "ERROR_UNREADABLE", None, reason, "invoice-agent",
                                            document_id=seg["document_id"])
        return {**state, "segments": [seg], "outcome": "error", "reason": reason}

    # ------------------------------------------------------------------ 2
    def analyse_and_extract(self, state: AgentState) -> AgentState:
        f = state["file"]
        if getattr(self, "_data", None) is None:     # resumed after node 1: fetch the file again (cheap)
            self._data = self.d.blob.get("documents", f["blob_path"])
        from concurrent.futures import ThreadPoolExecutor

        from ..runctx import Buffered

        content_type = state.get("content_type", "application/pdf")
        todo = [dict(s) for s in state["segments"]]
        work = [s for s in todo if s["category"] not in ("sales_document", "other")]
        if len(work) <= 1:
            for s in work:
                self._extract_one(self.ctx, s, f, content_type)
        else:
            # The documents of one file are read side by side (each waits on Azure, not on this laptop). Each
            # thread logs into a Buffered stand-in; the calls are written to SQL here, in document order.
            bufs = [Buffered(self.ctx) for _ in work]
            with ThreadPoolExecutor(max_workers=min(4, len(work))) as pool:
                results = list(pool.map(lambda pair: self._safe_extract(*pair, f, content_type), zip(bufs, work)))
            for buf in bufs:
                buf.replay(self.ctx)
            for exc in results:
                if exc is not None:
                    raise exc
        suspicious = [s.pop("_suspicious") for s in work if s.get("_suspicious")]
        if suspicious:
            state.setdefault("suspicious", []).extend(suspicious)
        segments = todo
        return {**state, "segments": segments}

    def _safe_extract(self, ctx, s: dict, f: dict, content_type: str):
        try:
            self._extract_one(ctx, s, f, content_type)
            return None
        except Exception as exc:  # noqa: BLE001 - re-raised on the main thread after the logs are written
            return exc

    def _extract_one(self, ctx, s: dict, f: dict, content_type: str) -> None:
        """Node 2 for one document: Document Intelligence (specialist model), then the model with tools."""
        cat = s["category"]
        pages = f"{s['page_from']}-{s['page_to']}" if s["page_from"] != s["page_to"] else str(s["page_from"])
        model_id = DI_MODEL[cat]
        di_fields, di_conf, tables = {}, {}, []
        try:
            result = self.d.analyze(ctx, model_id, self._data, content_type, f["sha256"], pages=pages)
            di_fields = di_map.fields_summary(result)
            di_conf = di_map.di_confidences(di_fields, di_map.RECEIPT_FIELDS if "petty" in cat else di_map.INVOICE_FIELDS)
            tables = di_map.tables_text(result) if cat == "supplier_statement" else []
        except ai.ModelError as exc:
            s["flags"] = list(s["flags"]) + [validate.Flag("LOW_CONFIDENCE_FIELD", f"Document Intelligence {model_id} "
                                                           f"failed ({exc}); fields read from text only.").as_dict()]
        user = (f"Category: {cat}\nPages: {pages}\n\nDocument Intelligence fields (value, confidence):\n"
                f"{json.dumps(di_fields, ensure_ascii=False, default=str)[:6000]}\n\n"
                + (f"Tables:\n{json.dumps(tables, ensure_ascii=False)[:6000]}\n\n" if tables else "")
                + f"Page text:\n{s['text']}\n\nDates on UAE documents are day/month/year unless the document "
                  "clearly shows otherwise.")
        answer = self.d.model(ctx, "analyse_and_extract", instructions=prompts.EXTRACT_INSTRUCTIONS,
                              user_input=user, tools=CALC_TOOLS, schema=prompts.extract_answer_schema(),
                              schema_name="extraction", fill_if_missing=prompts.EXTRACT_FILL_IF_MISSING,
                              clean=prompts.clean_extract_answer)
        ext = answer["extraction"]
        ext["category"] = cat if cat in DI_MODEL else ext.get("category")
        conf = {k: float(v) for k, v in (ext.get("field_confidence") or {}).items() if v is not None}
        for k in validate.KEY_FIELDS:            # the lower of the model's and DI's confidence
            if k in di_conf:
                conf[k] = min(conf.get(k, di_conf[k]), di_conf[k])
        s.update(model_id=model_id, extraction=ext, working=answer.get("working") or {}, field_confidence=conf,
                 di_fields={k: v.get("value") for k, v in di_fields.items() if not isinstance(v.get("value"), list)})
        if answer.get("suspicious_text"):
            s["_suspicious"] = answer["suspicious_text"]

    # ------------------------------------------------------------------ 3
    def _match_supplier(self, s: dict) -> dict:
        """Code finds the candidates; the model decides; code checks the decision (one self-correction)."""
        ext = s["extraction"]
        name = validate.get(ext, "supplier.name_as_printed")
        name_ar = validate.get(ext, "supplier.name_ar_as_printed")
        trn = validate.get(ext, "supplier.trn")
        cands = match.find_candidates(name, name_ar, trn, self.d.suppliers, self.index)
        if not cands:
            return {"supplier_id": None, "confidence": 0.0, "method": "no_candidates", "candidates": [],
                    "buyer": None, "reason": "No supplier on the creditor list has this TRN or a similar name."}
        try:
            ans, problems = ai.run_checked(
                self.ctx, "match_and_dedupe", lambda a: match.check_choice(a, cands), runner=self.d.model,
                instructions=prompts.MATCH_INSTRUCTIONS,
                user_input=json.dumps({"name_as_printed": name, "name_ar_as_printed": name_ar, "trn": trn,
                                       "addressed_to": validate.get(ext, "document.addressed_to"),
                                       "our_company": self._our_company(), "candidates": cands}, ensure_ascii=False),
                schema=prompts.MATCH_SCHEMA, schema_name="supplier")
        except ai.ModelError as exc:
            return {"supplier_id": None, "confidence": 0.0, "method": "model_failed", "candidates": cands,
                    "reason": str(exc)[:300]}
        sid = ans.get("supplier_id")
        buyer = ans.get("buyer") if not problems else None
        if problems or sid not in self.by_id:
            return {"supplier_id": None, "confidence": 0.0, "method": "model_no_match" if not problems else "checks_failed",
                    "candidates": cands, "buyer": buyer,
                    "reason": ans.get("reason") if not problems else "; ".join(problems)}
        return {"supplier_id": sid, "confidence": float(ans["confidence"]), "method": "model", "candidates": cands,
                "buyer": buyer, "name_concern": match.name_concern(ans, cands), "reason": ans.get("reason")}

    def _our_company(self) -> dict:
        db = self.d.db_settings
        return {"names": [n for n in (db.get("company_name_en"), db.get("company_name_ar")) if n],
                "outlets": [o.get("name_en") for o in self.d.outlets if o.get("name_en")]}

    def match_and_dedupe(self, state: AgentState) -> AgentState:
        # Several files may be read at the same time (nodes 1-2). Looking for duplicates and booking (nodes 3-5)
        # happen one file at a time, so two copies of the same invoice can never both be booked.
        if self.d.serial_lock is not None and not getattr(self, "_locked", False):
            self.d.serial_lock.acquire()
            self._locked = True
        f = state["file"]
        segments = []
        seen_in_file: list[dict] = []
        for s in state["segments"]:
            s = dict(s)
            flags = list(s["flags"])
            if "extraction" not in s:
                segments.append(s)
                continue
            ext = s["extraction"]
            cat = s["category"]
            if cat in ("supplier_invoice", "credit_note", "supplier_statement"):
                m = self._match_supplier(s)
                s["supplier_match"] = m
                s["supplier_id"] = m["supplier_id"] if m["confidence"] > float(self.threshold) else None
                if m["supplier_id"] is None:
                    if m["method"] in ("checks_failed", "model_failed") or (
                            m["method"] == "model_no_match" and any(c["spelling_score"] >= 0.8 or c["trn_matches"]
                                                                    for c in m["candidates"])):
                        flags.append(validate.Flag("SUPPLIER_AMBIGUOUS", "Could not decide between: " + ", ".join(
                            f"{c['supplier_id']} {c.get('name_en', '')}" for c in m["candidates"][:3])
                            + (f" ({m.get('reason')})" if m.get("reason") else ""),
                            {"candidates": m["candidates"]}).as_dict())
                    else:
                        flags.append(validate.Flag("UNKNOWN_SUPPLIER", f"'{validate.get(ext, 'supplier.name_as_printed')}' "
                                                   "is not a known supplier.").as_dict())
                elif s["supplier_id"] is None:
                    flags.append(validate.Flag("SUPPLIER_AMBIGUOUS", f"Probably {m['supplier_id']} but only "
                                               f"{m['confidence']:.2f} sure: {m.get('reason') or ''}",
                                               {"candidates": m["candidates"]}).as_dict())
                sup = self.by_id.get(s.get("supplier_id") or m.get("supplier_id") or "")
                if sup and m.get("name_concern"):
                    printed = validate.get(ext, "supplier.name_as_printed") or validate.get(ext, "supplier.name_ar_as_printed")
                    flags.append(validate.Flag("SUPPLIER_NAME_MISMATCH", f"The document is issued by '{printed}', but its "
                                               f"TRN belongs to {sup['name_en']} ({sup['supplier_id']}): "
                                               f"{m['name_concern']}.", {"printed_name": printed,
                                                                          "supplier_id": sup["supplier_id"]}).as_dict())
                if m.get("buyer") == "other":
                    to = validate.get(ext, "document.addressed_to") or "another company"
                    flags.append(validate.Flag("NOT_ADDRESSED_TO_COMPANY", f"The document is addressed to '{to}', "
                                               "not to Al Bahar or one of its outlets.", {"addressed_to": to}).as_dict())
                if sup:
                    trn = match.digits(validate.get(ext, "supplier.trn"))
                    if trn and trn != sup["trn"]:
                        flags.append(validate.Flag("TRN_MISMATCH", f"TRN on the document {trn} differs from "
                                                   f"{sup['supplier_id']}'s TRN.", {"document_trn": trn}).as_dict())
                    iban = (validate.get(ext, "supplier.bank_iban_on_document") or "").replace(" ", "").upper()
                    if iban and iban != (sup.get("iban") or "").upper():
                        flags.append(validate.Flag("BANK_DETAILS_MISMATCH", "The bank account printed on the document is "
                                                   "not the supplier's account on file. Payment will only ever go to "
                                                   "the account on file.", {"iban_last4": iban[-4:]}).as_dict())
            # outlet
            addressed = s.get("addressed_outlet_id")
            if addressed and addressed != f["outlet_id"] and any(o["outlet_id"] == addressed for o in self.d.outlets):
                flags.append(validate.Flag("WRONG_OUTLET", f"Addressed to {addressed} but uploaded by {f['outlet_id']}.",
                                           {"addressed_to": addressed}).as_dict())
            # duplicates
            if cat in DOC_TYPE:
                dup = self._find_duplicate(s, seen_in_file)
                if dup:
                    s["duplicate"] = dup
                    flags.append(validate.Flag("DUPLICATE_BLOCKED", dup["reason"], dup).as_dict())
                seen_in_file.append(s)
            s["flags"] = flags
            segments.append(s)
        return {**state, "segments": segments}

    def _find_duplicate(self, s: dict, earlier: list[dict]) -> dict | None:
        ext = s["extraction"]
        number = (validate.get(ext, "document.number_normalised") or
                  self.d.books.invoices.normalise_number(validate.get(ext, "document.number")))
        d = validate.get(ext, "document.date")
        total = validate.get(ext, "amounts.total")
        try:
            total_d = abs(Decimal(str(total))).quantize(Decimal("0.01")) if total not in (None, "") else None
        except Exception:
            total_d = None
        for e in earlier:
            ee = e["extraction"]
            n2 = validate.get(ee, "document.number_normalised") or self.d.books.invoices.normalise_number(
                validate.get(ee, "document.number"))
            if e["category"] == s["category"] and number and n2 == number and e.get("supplier_id") == s.get("supplier_id"):
                return {"scope": "within_pdf", "duplicate_of_segment": e["segment_no"],
                        "reason": f"Same document as segment {e['segment_no']} of this file ({number})."}
        if not d or total_d is None:
            return None
        doc_type = DOC_TYPE[s["category"]]
        if s.get("supplier_id"):
            rows = self.d.readers.same_invoice(self.d.conn, s["supplier_id"], doc_type, -1, number or "", d, total_d)
        elif doc_type in ("petty_cash", "petty_refund"):
            merchant = (validate.get(ext, "supplier.name_as_printed") or "")[:200]
            rows = self.d.readers.same_petty(self.d.conn, doc_type, -1, d, total_d, number or "", merchant)
        else:
            rows = []
        rows = [r for r in rows if r.get("document_id") not in self._own_docs]
        if not rows:
            return None
        r = rows[0]
        scope = "within_outlet" if r["outlet_id"] == self.current_outlet else "cross_outlet"
        return {"scope": scope, "duplicate_of_document_id": r["document_id"], "duplicate_of_invoice_id": r["invoice_id"],
                "reason": f"Already booked as {r.get('document_code') or r['invoice_id']} "
                          f"({r['invoice_number']}, {r['invoice_date']}, {r['total']}) at {r['outlet_id']}."}

    # ------------------------------------------------------------------ 4
    def validate_and_decide(self, state: AgentState) -> AgentState:
        segments = []
        for s in state["segments"]:
            s = dict(s)
            flags = list(s["flags"])
            checks = {}
            cat = s["category"]
            if "extraction" in s:
                ext = s["extraction"]
                if cat != "supplier_statement":
                    amount_flags, checks = validate.check_amounts(ext, s.get("working"), self.tolerance, self.vat_rate)
                    flags += [f.as_dict() for f in amount_flags]
                flags += [f.as_dict() for f in validate.check_fields(ext, cat, s.get("field_confidence", {}),
                                                                     self.threshold, self.d.today, self.stale_days)]
            if state.get("suspicious"):
                checks["suspicious_text"] = state["suspicious"][:3]
            codes = {x["code"] for x in flags}
            blocking = [c for c in codes if self.d.books.reviews.flags().get(c, {}).get("blocks_payment", True)]
            if s.get("status") == "error":
                status = "error"
            elif "DUPLICATE_BLOCKED" in codes and (s.get("duplicate") or {}).get("scope") in ("within_pdf",
                                                                                            "within_outlet", "cross_outlet"):
                status = "duplicate_blocked" if (s["duplicate"].get("duplicate_of_document_id")
                                                 or s["duplicate"].get("duplicate_of_segment")) else "needs_review"
            elif cat in NOT_PAYABLE:
                status = "not_payable" if not (codes - {"MULTI_DOCUMENT_PDF", "NOT_AP_DOCUMENT", "WRONG_OUTLET",
                                                        "UNKNOWN_SUPPLIER", "SUPPLIER_AMBIGUOUS"}) else "needs_review"
                if cat == "supplier_statement" and not s.get("supplier_id"):
                    status = "needs_review"
                if cat == "other":
                    flags.append(validate.Flag("NOT_AP_DOCUMENT", "This does not look like a supplier document.").as_dict())
            elif blocking:
                status = "needs_review"
            else:
                status = "extracted"
            s.update(flags=flags, checks=checks, status=status)
            segments.append(s)
        return {**state, "segments": segments}

    # ------------------------------------------------------------------ 5
    def _header(self, s: dict) -> dict:
        ext = s["extraction"]
        a = ext.get("amounts") or {}
        refs = validate.get(ext, "document.references_invoice_no")
        credit_for = None
        if s["category"] == "credit_note" and refs and s.get("supplier_id"):
            credit_for = self.d.readers.invoice_id_by_number(self.d.conn, s["supplier_id"],
                                                             self.d.books.invoices.normalise_number(refs))
        return {"supplier_name_raw": validate.get(ext, "supplier.name_as_printed"),
                "trn_raw": match.digits(validate.get(ext, "supplier.trn")) or None,
                "doc_type": DOC_TYPE[s["category"]], "invoice_number": validate.get(ext, "document.number"),
                "invoice_date": validate.get(ext, "document.date") or self.d.today.isoformat(),
                "credit_for_invoice_id": credit_for, "currency": validate.get(ext, "document.currency") or "AED",
                "subtotal": a.get("subtotal") or "0", "vat_amount": a.get("vat") or "0", "total": a.get("total") or "0"}

    def _lines(self, s: dict) -> list[dict]:
        out = []
        for ln in s["extraction"].get("lines") or []:
            amt = abs(Decimal(str(ln.get("amount") or 0)))
            r = ln.get("vat_rate")      # not printed -> the standard rate, as node 4 assumed
            rate = Decimal(str(r)) if r not in (None, "") else self.vat_rate
            vat = money(amt * rate)
            out.append({"line_no": ln.get("line_no"), "description": ln.get("description"), "quantity": ln.get("quantity"),
                        "unit": ln.get("unit"), "unit_price": ln.get("unit_price"), "net_amount": amt,
                        "vat_rate": rate, "vat_amount": vat, "line_total": amt + vat})
        return out

    def book_and_export(self, state: AgentState) -> AgentState:
        b = self.d.books
        conn = self.d.conn
        f = state["file"]
        segments = []
        months: set[str] = set()
        petty_months: set[str] = set()
        doc_ids: dict[int, int] = {}
        with b.base.transaction(conn):
            for s in state["segments"]:
                s = dict(s)
                s["document_id"] = b.documents.add_document(conn, f["file_id"], self.ctx.run_id, s["segment_no"],
                                                            s["page_from"], s["page_to"], s["category"])
                doc_ids[s["segment_no"]] = s["document_id"]
                if "extraction" in s:
                    b.documents.save_extraction(conn, s["document_id"], s["extraction"], s.get("field_confidence", {}),
                                                validate.min_confidence(s.get("field_confidence", {})),
                                                {**s.get("checks", {}), "working": s.get("working"),
                                                 "supplier_match": s.get("supplier_match")}, s["category"])
                dup = s.get("duplicate") or {}
                dup_doc = dup.get("duplicate_of_document_id") or doc_ids.get(dup.get("duplicate_of_segment"))
                reason = "; ".join(x["reason"] for x in s["flags"])[:1000] or "All checks passed."
                if s["category"] in DOC_TYPE and "extraction" in s:
                    s["invoice_id"] = b.invoices.book(conn, s["document_id"], f["outlet_id"], s.get("supplier_id"),
                                                      self._header(s), self._lines(s))
                    d = str(validate.get(s["extraction"], "document.date") or "")[:7]
                    (petty_months if "petty" in s["category"] else months).add(d)
                if s["category"] == "supplier_statement" and s.get("supplier_id") and "extraction" in s:
                    self._save_statement(s, f)
                current = (b.documents.get_document(conn, s["document_id"]) or {}).get("status", "processing")
                if current == "processing":
                    b.documents.set_document_status(conn, s["document_id"], s["status"], reason,
                                                    dup_doc if s["status"] == "duplicate_blocked" else None)
                for flag in s["flags"]:
                    details = dict(flag.get("details") or {})
                    if flag["code"] == "DUPLICATE_BLOCKED" and dup_doc:
                        details["duplicate_of_document_id"] = dup_doc
                    b.reviews.raise_item(conn, flag["code"], None, flag["reason"], "invoice-agent",
                                         document_id=s["document_id"], invoice_id=s.get("invoice_id"),
                                         supplier_id=s.get("supplier_id"), details=details or None)
                if s.get("invoice_id"):
                    if s["status"] == "duplicate_blocked":
                        inv = b.invoices.get_invoice(conn, s["invoice_id"])
                        if inv and inv["status"] == "draft":
                            b.invoices.mark_duplicate(conn, s["invoice_id"])
                    elif s["status"] == "extracted":
                        try:
                            b.invoices.open_invoice(conn, s["invoice_id"])
                        except b.base.Refused as exc:
                            b.reviews.raise_item(conn, "DUPLICATE_BLOCKED", None, f"Could not open the invoice: {exc}",
                                                 "invoice-agent", document_id=s["document_id"], invoice_id=s["invoice_id"])
                segments.append(s)
        if self.d.excel is not None:
            try:
                self.d.excel(self.d, self.ctx, f["outlet_id"], sorted(m for m in months if m),
                             sorted(m for m in petty_months if m))
            except Exception as exc:  # outputs can be rebuilt; never lose the booking for them
                log.warning("Excel rebuild failed: %s", type(exc).__name__)
        return {**state, "segments": segments, "outcome": "done"}

    def _save_statement(self, s: dict, f: dict) -> None:
        ext = s["extraction"]
        lines = []
        a = ext.get("amounts") or {}
        if a.get("opening_balance") not in (None, ""):
            lines.append({"line_type": "opening_balance", "amount": a["opening_balance"], "ref_number": None, "doc_date": None})
        kinds = {"invoice": "invoice", "credit_note": "credit_note", "payment": "payment"}
        for ln in ext.get("statement_lines") or []:
            kind = kinds.get(ln.get("type"))
            if not kind:
                continue
            amt = Decimal(str(ln.get("debit") or "0")) or Decimal(str(ln.get("credit") or "0"))
            lines.append({"line_type": kind, "amount": abs(amt), "ref_number": ln.get("reference"), "doc_date": ln.get("date")})
        if a.get("closing_balance") not in (None, ""):
            lines.append({"line_type": "closing_balance", "amount": a["closing_balance"], "ref_number": None, "doc_date": None})
        ref = validate.get(ext, "document.number") or f"{s['supplier_id']}-{validate.get(ext, 'document.date')}"
        self.d.books.invoices.save_statement(self.d.conn, s["document_id"], s["supplier_id"], ref,
                                             validate.get(ext, "document.date"), f["outlet_id"], lines)

    @property
    def current_outlet(self) -> str:
        return self._outlet

    def process(self, file: dict, event: dict, resume: dict | None = None) -> AgentState:
        self._outlet = file["outlet_id"]
        self._data = None
        self._own_docs = {d["document_id"] for d in self.d.readers.documents_of_file(self.d.conn, file["file_id"])}
        self._locked = False
        try:
            return self.run(file, event, resume)
        finally:
            if self._locked:
                self.d.serial_lock.release()
                self._locked = False
