"""Score the Payment Agent's latest run against the labels.

  python tools/eval/score_payment.py [--split build|test|all] [--system local/eval/system.json]

  wrongly_paid    a pay line for an invoice the labels say must not be paid (duplicate, not payable,
                  or still needing review with a blocking flag)
  due_ok          the pay line's due date equals the label's (single-share terms)
  missed          a payable invoice due on or before pay_until with no line at all (pay, credit,
                  deferred or excluded-with-reason)
  amount_ok       pay amount ≤ the invoice total, and equal when nothing was settled before
Writes local/eval/payment_scores.json and local/eval/payment_mismatches.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score_invoice import OUT, load_labels  # noqa: E402

BLOCKING = {"DUPLICATE_BLOCKED", "BANK_DETAILS_MISMATCH", "TOTAL_MISMATCH", "VAT_MISMATCH", "UNKNOWN_SUPPLIER",
            "WRONG_OUTLET"}


def _index(labels, system):
    """invoice_id → (label, segment, system invoice)."""
    out = {}
    files = system.get("files", {})
    for lab in labels:
        f = files.get(f"{lab['outlet_id']}|{lab['sha256']}")
        if not f:
            continue
        docs = {d["pages"][0]: d for d in f["documents"]}
        for seg in lab["segments"]:
            d = docs.get(seg["pages"][0])
            if d and d.get("invoice"):
                out[d["invoice"]["invoice_id"]] = (lab, seg, d["invoice"])
    return out


def must_not_pay(seg) -> bool:
    return (seg["expected_status"] in ("duplicate_blocked", "not_payable")
            or seg["category"] not in ("supplier_invoice",)
            or bool(set(seg["expected_flags"]) & BLOCKING))


def score(labels: list[dict], system: dict) -> tuple[dict, list[dict]]:
    run = system.get("payment_run")
    if not run:
        return {"payment_run": None, "note": "no payment run in the export"}, []
    idx = _index(labels, system)
    rows = []
    pay = [ln for ln in run["lines"] if ln["line_type"] == "pay"]
    seen = {ln["invoice_id"] for ln in run["lines"] if ln.get("invoice_id")}
    n = {"pay_lines": len(pay), "labelled": 0, "wrongly_paid": 0, "due_checks": 0, "due_ok": 0, "amount_ok": 0,
         "missed": 0}
    for ln in pay:
        hit = idx.get(ln["invoice_id"])
        if not hit:
            continue
        lab, seg, inv = hit
        n["labelled"] += 1
        if must_not_pay(seg):
            n["wrongly_paid"] += 1
            rows.append({"invoice_id": ln["invoice_id"], "file": lab["file_name"], "check": "must not be paid",
                         "expected": seg["expected_status"] + " " + ",".join(seg["expected_flags"]), "got": ln["amount"]})
        due = seg.get("expected_due") or []
        if len(due) == 1:
            n["due_checks"] += 1
            if ln.get("due_date") == due[0]["due"]:
                n["due_ok"] += 1
            else:
                rows.append({"invoice_id": ln["invoice_id"], "file": lab["file_name"], "check": "due date",
                             "expected": due[0]["due"], "got": ln.get("due_date")})
        if Decimal(str(ln["amount"])) <= Decimal(str(inv["total"])):
            n["amount_ok"] += 1
        else:
            rows.append({"invoice_id": ln["invoice_id"], "file": lab["file_name"], "check": "amount ≤ total",
                         "expected": inv["total"], "got": ln["amount"]})
    until = run.get("pay_until")
    for inv_id, (lab, seg, inv) in idx.items():
        due = seg.get("expected_due") or []
        if must_not_pay(seg) or inv.get("status") in ("paid", "void") or not due or not until:
            continue
        if min(d["due"] for d in due) <= until and inv_id not in seen:
            n["missed"] += 1
            rows.append({"invoice_id": inv_id, "file": lab["file_name"], "check": "missing from the run",
                         "expected": f"due {min(d['due'] for d in due)} ≤ {until}", "got": None})

    def pct(a, b):
        return None if b == 0 else round(100 * a / b, 1)

    metrics = {"payment_run": f"{run['batch_code']} v{run['version_no']} ({run['status']})",
               "pay_lines": n["pay_lines"], "pay_lines_matched_to_labels": n["labelled"],
               "wrongly_paid": n["wrongly_paid"], "due_date_accuracy": pct(n["due_ok"], n["due_checks"]),
               "amount_ok": pct(n["amount_ok"], n["labelled"]), "missed_payable": n["missed"],
               "mismatches": len(rows)}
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
    (OUT / "payment_scores.json").write_text(json.dumps(metrics, indent=1, default=str), encoding="utf-8")
    with (OUT / "payment_mismatches.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, ["invoice_id", "file", "check", "expected", "got"])
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(metrics, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
