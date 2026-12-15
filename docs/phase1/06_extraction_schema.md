# 1.6 The fixed extraction structure

Every segment the Invoice Agent reads is mapped into one JSON shape:
`schemas/extraction.schema.json` (JSON Schema 2020-12). Example:
`schemas/examples/extraction_invoice_ff0457.json`.

The model's output must validate against this schema before it is used; invalid output is
retried once, then sent to review.

## Shape

| Part | Fields |
| --- | --- |
| `category` | supplier_invoice · credit_note · petty_cash_receipt · petty_cash_credit · supplier_statement |
| `supplier` | name as printed, Arabic name as printed, TRN (digits only), address, bank IBAN printed on the document (compared with master data, **never used to pay**) |
| `document` | number as printed, normalised number, date, currency, addressed-to (outlet), referenced invoice (credit notes), terms as printed, statement period |
| `amounts` | subtotal, VAT, total; opening and closing balance for statements |
| `lines` | line no, description, quantity, unit, unit price, amount, VAT rate |
| `statement_lines` | statements only: date, type, reference, debit, credit, running balance |
| `field_confidence` | confidence 0–1 per field path, e.g. `document.number`, `amounts.total`, `lines[2].amount` |
| `evidence` | per field, the exact text and page it came from (shown to reviewers) |

## Design choices

- **Money is a string with exactly two decimals** (`"189.00"`). JSON numbers are floats, and
  floats lose cents. The schema rejects `189.0`.
- **Credit notes are negative** in the extraction too, so downstream sums need no special case.
- **Confidence per field.** Starts from Document Intelligence's own field confidence; our
  validation checks lower it (e.g. TRN not 15 digits → 0.5; value the model had to change from
  what was read → capped at 0.8). Any field ≤ 0.85 → `LOW_CONFIDENCE_FIELD`.
- **Required confidences:** the guardrail (Phase 6) requires supplier name, date and total; the schema itself allows an empty map so ground-truth labels can reuse it.
- **Statements** put the closing balance in `amounts.total` and `amounts.subtotal` (VAT 0.00), the opening and closing balances in their own fields, and the rows in `statement_lines`; `lines` is empty.
- **Normalised number** (`FF20260457`) is what duplicate checks and the database guard compare;
  the printed form is kept for people.
