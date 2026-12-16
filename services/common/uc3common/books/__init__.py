"""The only code allowed to write business tables (documents, invoices, review items, batch
versions, approvals, payments, allocations). Agents and API routes call these functions; nothing
else runs INSERT/UPDATE on those tables (docs/CONTRACT.md §0).

Modules and owners (docs/WORK_PLAN.md):
  base.py       P1  transactions, status-move checks, audit rows
  documents.py  P2  intake.files / intake.documents (agent progress, extraction results)
  invoices.py   P2  accounting.invoices / invoice_lines (booking, fixes, holds)
  reviews.py    P2  workflow.review_items (raise, resolve)
  batches.py    P3  workflow.batch_versions / batch_lines, invoices in batch, proposed allocations
  approvals.py  P3  workflow.approvals, download, mark paid
  payments.py   P3  accounting.payments / allocations after mark-paid (close-out)

Every function takes `conn` (a pyodbc connection from uc3common.sql.connect) and commits nothing
itself unless its docstring says so: callers wrap work in `base.transaction(conn)`.
"""
