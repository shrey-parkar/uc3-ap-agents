"""Score the Invoice Agent against the labels.

  python tools/eval/score_invoice.py [--split build|test|all] [--system local/eval/system.json]

Per label segment (matched by file SHA-256, then by first page):
  found        the system made a document for this segment
  category     category equals the label
  status       expected_status, or one of acceptable_statuses
  flags        every expected flag raised (recall) / raised flags that were expected (precision)
  fields       number, date, subtotal, VAT, total, supplier (only for booked supplier invoices / credit notes)
  due          due date equals the label's (single-share terms only)
  duplicate    a labelled duplicate was blocked
Writes local/eval/invoice_scores.json and local/eval/invoice_mismatches.csv.
Tune on `build`; run `test` once at the end.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "data" / "generated" / "labels"
OUT = ROOT / "local" / "eval"
BOOKABLE = {"supplier_invoice", "credit_note", "petty_cash_receipt", "petty_cash_credit"}
# label intake result → gate statuses the system may record for it
GATES = {"accepted": {"accepted", "cross_outlet_copy"}, "rejected": {"rejected"}, "ignored": {"rejected", "ignored"},
         "duplicate": {"already_uploaded", "accepted"}}
FLAG_EXTRAS = {"LOW_CONFIDENCE_FIELD", "LOW_CONFIDENCE_CLASS"}  # allowed extras: never count as wrong


def load_labels(split: str) -> list[dict]:
    out = []
    for p in sorted(LABELS.glob("*/*.json")):
        lab = json.loads(p.read_text(encoding="utf-8"))
        if split == "all" or lab.get("split") == split:
            out.append(lab)
    return out


def _money(v) -> Decimal | None:
    try:
        return None if v in (None, "") else Decimal(str(v)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _norm(s) -> str:
    return "".join(ch for ch in str(s or "").upper() if ch.isalnum())


def score(labels: list[dict], system: dict) -> tuple[dict, list[dict]]:
    """Pure: labels + export → (metrics, mismatch rows)."""
    files = system.get("files", {})
    n = {k: 0 for k in ("segments", "found", "category", "status", "flag_tp", "flag_fn", "flag_fp",
                        "field_checks", "field_ok", "due_checks", "due_ok", "dups", "dups_blocked",
                        "files_missing", "intake_checks", "intake_ok")}
    by_field = {}
    rows: list[dict] = []

    def miss(lab, seg, what, expected, got):
        rows.append({"file": lab["file_name"], "segment": seg.get("segment_no"), "check": what,
                     "expected": json.dumps(expected, ensure_ascii=False, default=str),
                     "got": json.dumps(got, ensure_ascii=False, default=str)})

    for lab in labels:
        f = files.get(f"{lab['outlet_id']}|{lab['sha256']}")
        intake = (lab.get("intake_expected") or {}).get("result")
        if f is None:
            n["files_missing"] += 1
            miss(lab, {}, "file uploaded", "present", None)
            continue
        if intake:
            n["intake_checks"] += 1
            if set(f.get("gates", [f["gate_status"]])) & GATES.get(intake, {intake}):
                n["intake_ok"] += 1
            else:
                miss(lab, {}, "intake", intake, f["gate_status"])
        if intake and intake != "accepted" or not lab["segments"]:
            continue
        docs = {d["pages"][0]: d for d in f["documents"]}
        for seg in lab["segments"]:
            n["segments"] += 1
            d = docs.get(seg["pages"][0])
            if d is None:
                miss(lab, seg, "document found", seg["pages"], [x["pages"] for x in f["documents"]])
                continue
            n["found"] += 1
            if d["category"] == seg["category"]:
                n["category"] += 1
            else:
                miss(lab, seg, "category", seg["category"], d["category"])
            ok_status = {seg["expected_status"], *seg.get("acceptable_statuses", [])}
            if d["status"] in ok_status or (d["status"] == "reviewer_fixed" and "needs_review" in ok_status):
                n["status"] += 1
            else:
                miss(lab, seg, "status", sorted(ok_status), d["status"])
            exp, got = set(seg["expected_flags"]), set(d["flags"])
            n["flag_tp"] += len(exp & got)
            n["flag_fn"] += len(exp - got)
            n["flag_fp"] += len(got - exp - FLAG_EXTRAS)
            if exp - got or got - exp - FLAG_EXTRAS:
                miss(lab, seg, "flags", sorted(exp), sorted(got))
            if seg.get("duplicate_of"):
                n["dups"] += 1
                if d["status"] == "duplicate_blocked":
                    n["dups_blocked"] += 1
            inv = d.get("invoice")
            if seg["category"] in BOOKABLE and seg["expected_status"] in ("extracted", "needs_review") and inv:
                fld = seg["fields"]
                checks = {
                    "number": (_norm(fld["document"]["number"]), _norm(inv.get("invoice_number"))),
                    "date": (fld["document"]["date"], inv.get("invoice_date")),
                    "subtotal": (_money(fld["amounts"]["subtotal"]), _money(inv.get("subtotal"))),
                    "vat": (_money(fld["amounts"]["vat"]), _money(inv.get("vat_amount"))),
                    "total": (_money(fld["amounts"]["total"]), _money(inv.get("total"))),
                }
                if seg.get("creditor_id"):
                    checks["supplier"] = (seg["creditor_id"], inv.get("supplier_id"))
                for name, (e, g) in checks.items():
                    if e in (None, ""):
                        continue
                    n["field_checks"] += 1
                    t = by_field.setdefault(name, [0, 0])
                    t[1] += 1
                    if e == g:
                        n["field_ok"] += 1
                        t[0] += 1
                    else:
                        miss(lab, seg, f"field {name}", e, g)
                due = seg.get("expected_due") or []
                if len(due) == 1 and seg["category"] in ("supplier_invoice",):
                    n["due_checks"] += 1
                    if inv.get("due_date") == due[0]["due"]:
                        n["due_ok"] += 1
                    else:
                        miss(lab, seg, "due date", due[0]["due"], inv.get("due_date"))

    def pct(a, b):
        return None if b == 0 else round(100 * a / b, 1)

    metrics = {
        "files": len(labels), "files_missing": n["files_missing"], "segments": n["segments"],
        "intake_accuracy": pct(n["intake_ok"], n["intake_checks"]),
        "segments_found": pct(n["found"], n["segments"]),
        "category_accuracy": pct(n["category"], n["found"]),
        "status_accuracy": pct(n["status"], n["found"]),
        "flag_recall": pct(n["flag_tp"], n["flag_tp"] + n["flag_fn"]),
        "flag_precision": pct(n["flag_tp"], n["flag_tp"] + n["flag_fp"]),
        "field_accuracy": pct(n["field_ok"], n["field_checks"]),
        "field_accuracy_by_field": {k: pct(a, b) for k, (a, b) in sorted(by_field.items())},
        "due_date_accuracy": pct(n["due_ok"], n["due_checks"]),
        "duplicates_blocked": f"{n['dups_blocked']} of {n['dups']}",
        "mismatches": len(rows),
    }
    return metrics, rows


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="build", choices=["build", "test", "all"])
    ap.add_argument("--system", default=str(OUT / "system.json"))
    args = ap.parse_args(argv)
    system = json.loads(Path(args.system).read_text(encoding="utf-8"))
    metrics, rows = score(load_labels(args.split), system)
    metrics["split"] = args.split
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "invoice_scores.json").write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    with (OUT / "invoice_mismatches.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, ["file", "segment", "check", "expected", "got"])
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(metrics, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
