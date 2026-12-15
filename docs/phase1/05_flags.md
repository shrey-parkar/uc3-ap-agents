# 1.5 Flag catalogue

Every problem anyone or anything detects becomes a **flag**: a row in `workflow.review_items`
with a code, severity, readable reason and the allowed resolutions. A flag never stops other
documents. Machine-readable list: `data/master/flags.json`.

Severity: **high** = money or fraud risk (owner alerted too) · **medium** = blocks payment until
resolved · **low** = informational, still confirmed by a person.

## Invoice Agent flags

| Code | Stage | Severity | Blocks payment | Meaning | Resolutions |
| --- | --- | --- | --- | --- | --- |
| NOT_AP_DOCUMENT | classify | low | no | Not an invoice, credit note, receipt or statement | reject, fix |
| LOW_CONFIDENCE_CLASS | classify | medium | yes | Type identified with confidence ≤ 0.85 | fix, accept |
| WRONG_OUTLET | classify | medium | yes | Addressed to a different outlet than the uploader | fix, accept, reject |
| MULTI_DOCUMENT_PDF | classify | low | no | File split into several documents | accept |
| LOW_CONFIDENCE_FIELD | extract | medium | yes | Any field ≤ 0.85 (fields listed) | fix, accept |
| MISSING_REQUIRED_FIELD | extract | medium | yes | Supplier, number, date or total not found | fix, reject |
| FUTURE_OR_STALE_DATE | extract | medium | yes | Future date, or older than 365 days | fix, accept, reject |
| NON_AED_CURRENCY | extract | medium | yes | Currency is not AED | fix, hold, reject |
| UNKNOWN_SUPPLIER | match | medium | yes | No creditor matches | map, request new supplier, reject |
| SUPPLIER_AMBIGUOUS | match | medium | yes | Two creditors equally likely | map |
| TRN_MISMATCH | match | **high** | yes | Name matches but TRN differs | fix, map, hold |
| BANK_DETAILS_MISMATCH | match | **high** | yes | Printed bank account ≠ master record (fraud signal) | hold, confirm bank details |
| DUPLICATE_BLOCKED | duplicates | **high** | yes | Same document already exists (within PDF / outlet / cross-outlet; may be a re-scan) | confirm, override |
| TOTAL_MISMATCH | recompute | medium | yes | Lines, subtotal and total don't add up | fix, hold, accept |
| VAT_MISMATCH | recompute | medium | yes | VAT is not 5% and no exemption explains it | fix, hold, accept |
| VALIDATOR_DISAGREES | recompute | medium | yes | Independent check differs from the model by > AED 0.01 | fix, retry |
| ERROR_UNREADABLE | read | medium | yes | Document Intelligence could not read it | retry, reject |
| ERROR_RETRIES_EXHAUSTED | any | medium | yes | Failed 3 times; last error attached | retry, reject |

## Payment Agent and validator flags

| Code | Stage | Severity | Blocks payment | Meaning | Resolutions |
| --- | --- | --- | --- | --- | --- |
| TERMS_AMBIGUOUS | due dates | medium | yes | Terms have two readings with different dates | choose reading |
| INVOICED_NOT_RECEIVED | reconcile | medium | yes | No goods-received record for the invoice | hold, accept |
| PRICE_DIFFERENCE | reconcile | medium | yes | Amount differs between books and statement or agreed price | hold, accept, fix |
| STATEMENT_UNKNOWN_PAYMENT | reconcile | low | no | Statement shows a payment we have no record of | accept, hold |
| BANK_RECENTLY_CHANGED | validate batch | **high** | yes | Bank details changed within 14 days, not confirmed | confirm bank details, hold |

## Reconciliation difference types

Written to `workflow.recon_differences` with an explanation and the action taken.

| Type | Meaning | Action in the run |
| --- | --- | --- |
| MISSING_INVOICE | On the statement (and usually in stock), not in our books | Request a copy; not paid this run |
| UNAPPLIED_CREDIT | Credit exists but isn't applied to the balance | Applied in this run |
| PRICE_DIFFERENCE | Same invoice, different amount between views | Pay the undisputed amount or hold |
| RECEIVED_NOT_INVOICED | Goods received, no invoice yet | Nothing paid; listed as expected liability |
| INVOICED_NOT_RECEIVED | Invoice without a delivery record | Held until delivery is confirmed |
| STATEMENT_UNKNOWN_PAYMENT | Statement shows a payment we didn't make | Accountant checks |
| NOT_ON_STATEMENT | We booked an invoice the statement doesn't list | Pay if received; note for supplier |

## Resolution actions

| Action | Effect |
| --- | --- |
| fix_fields | Correct fields and confirm; every change logged old → new |
| map_supplier | Link to an existing creditor (optionally save the name as a new alias) |
| request_new_supplier | Admin creates the creditor; the segment is re-processed |
| confirm_duplicate | Stays blocked |
| override_duplicate | Reason required; becomes payable |
| hold | Not payable, with a reason |
| reject_document | Not ours / not AP; no further action |
| retry | Invoice Agent runs again |
| choose_terms_reading | Saved to `creditor_terms_notes`; the invoice re-enters the next run |
| confirm_bank_details | Owner confirms through a separate channel (e.g. phone call); marks the bank row verified |
| accept | Accept the agent's result as it is |
