# Evaluation (Phase 10)

Owners: P2 (Invoice Agent scores), P3 (Payment Agent scores), P4 (runner and the final report).
Compares the system's results (SQL + Excel) with the ground-truth labels in `data/generated/labels/`
(format: `docs/phase1/09_labels.md`). Tune on the 212 build files only; run the 53 test files once at
the end (`manifest.csv`, column `split`). Planned files: `run.py`, `score_invoice.py`,
`score_payment.py`, `report.py` — see docs/WORK_PLAN.md.
