"""Write data/samples/bank_file_example.csv: a valid UC3-BULK-1 file built from master data.

The amounts are illustrative only. Usage:  python tools/make_sample_bank_file.py
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER = ROOT / "data" / "master"
OUT = ROOT / "data" / "samples" / "bank_file_example.csv"


def main() -> None:
    company = json.loads((MASTER / "company.json").read_text(encoding="utf-8"))
    suppliers = {s["creditor_id"]: s for s in json.loads((MASTER / "suppliers.json").read_text(encoding="utf-8"))}
    picks = [
        ("CR-001", "4870.00", "B-2026-W51 FF-2026-0457 FF-2026-0461 FF-2026-0470"),
        ("CR-002", "12450.50", "B-2026-W51 GMT/2211 GMT/2219"),
        ("CR-004", "3307.80", "B-2026-W51 AND-7781"),
    ]
    body = []
    total = Decimal("0.00")
    for seq, (cid, amount, ref) in enumerate(picks, start=1):
        s = suppliers[cid]
        name = s["name_en"].replace(",", " ")
        body.append(f"P,{seq},{name},{s['bank']['iban']},{s['bank']['bic']},{amount},AED,{ref}")
        total += Decimal(amount)
    header = f"H,UC3-BULK-1,B-2026-W51,v2,{company['iban']},2026-12-22,{len(body)},{total:.2f}"
    content_lines = [header] + body
    digest = hashlib.sha256("\n".join(content_lines).encode("utf-8")).hexdigest()
    trailer = f"T,{len(body)},{total:.2f},{digest}"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(content_lines + [trailer]) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
