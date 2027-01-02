"""Turn the score files into one short Markdown report: local/eval/REPORT.md.

  python tools/eval/report.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "local" / "eval"

LABELS = {
    "intake_accuracy": "Intake gate decisions right", "segments_found": "Documents found in the files",
    "category_accuracy": "Document type right", "status_accuracy": "Status right (extracted / review / blocked)",
    "flag_recall": "Problems caught (flag recall)", "flag_precision": "Flags that were real (precision)",
    "field_accuracy": "Fields read right", "due_date_accuracy": "Due dates right",
    "duplicates_blocked": "Duplicates blocked", "wrongly_paid": "Invoices paid that must not be (want 0)",
    "missed_payable": "Payable invoices missing from the run", "amount_ok": "Pay amounts within the invoice total",
}


def _table(scores: dict) -> list[str]:
    lines = ["| Measure | Result |", "|---|---|"]
    for k, v in scores.items():
        if k in ("split", "mismatches", "field_accuracy_by_field", "note"):
            continue
        shown = f"{v} %" if isinstance(v, float) else v
        lines.append(f"| {LABELS.get(k, k.replace('_', ' '))} | {shown} |")
    return lines


def render(inv: dict | None, pay: dict | None) -> str:
    md = ["# UC3 evaluation report", "",
          f"Made {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from the live database export. "
          "Ground truth: data/generated/labels (fictional documents).", ""]
    if inv:
        md += [f"## Invoice Agent ({inv.get('split')} split)", "", *_table(inv), ""]
        if inv.get("field_accuracy_by_field"):
            md += ["Fields: " + ", ".join(f"{k} {v} %" for k, v in inv["field_accuracy_by_field"].items()), ""]
        md += [f"Details: local/eval/invoice_mismatches.csv ({inv.get('mismatches', 0)} rows).", ""]
    if pay:
        md += ["## Payment Agent", "", *_table(pay), "",
               f"Details: local/eval/payment_mismatches.csv ({pay.get('mismatches', 0)} rows).", ""]
    return "\n".join(md)


def main() -> int:
    def load(name):
        p = OUT / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    text = render(load("invoice_scores.json"), load("payment_scores.json"))
    (OUT / "REPORT.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
