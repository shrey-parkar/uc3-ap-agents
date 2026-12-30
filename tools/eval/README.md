# Evaluation

Owners: P2 (Invoice Agent scores), P3 (Payment Agent scores), P4 (runner and the final report).
Compares what the system did (live database, read-only) with the ground-truth labels in
`data/generated/labels/` (format: `docs/phase1/09_labels.md`). Tune on the build files; run the
test files once at the end (`manifest.csv`, column `split`).

    python tools/eval/run_all.py --split build              # export → score → local/eval/REPORT.md
    python tools/eval/export.py --since 2026-12-21           # only files uploaded from that day
    python tools/eval/score_invoice.py --split build         # reads local/eval/system.json
    python tools/eval/score_payment.py --split build
    python tools/eval/report.py

| File | What it does |
|---|---|
| `export.py` | Files, documents, flags, invoices and the latest payment run → `local/eval/system.json` (keyed by file SHA-256) |
| `score_invoice.py` | Intake, documents found, type, status, flags (recall/precision), fields, due dates, duplicates |
| `score_payment.py` | Wrongly paid (want 0), due dates on pay lines, amounts, payable invoices missing from the run |
| `report.py` | One Markdown report from the two score files |
| `run_all.py` | All of the above in order |

Output (`local/`) is git-ignored. Mismatch CSVs list every disagreement, for tuning prompts and validators.
`tests/test_eval.py` checks the scorers: a perfect system scores 100 % and planted mistakes are counted.
