# 1.7 File formats

## Bank bulk-upload file: `UC3-BULK-1` (our own design)

CSV, UTF-8, one header, one line per payment, one trailer. Validator: `tools/bank_file.py`.
Sample: `data/samples/bank_file_example.csv`.

```
H,UC3-BULK-1,<batch_code>,<version>,<debit_iban>,<value_date>,<line_count>,<total_amount>
P,<seq>,<beneficiary_name>,<iban>,<bic>,<amount>,<currency>,<payment_reference>
T,<line_count>,<total_amount>,<sha256 of the H and P lines joined by newlines>
```

| Field | Rule |
| --- | --- |
| debit_iban | the company's account (`accounting.company.iban`) |
| value_date | date the owner intends to pay, YYYY-MM-DD |
| seq | 1, 2, 3 … without gaps |
| beneficiary_name | creditor's English legal name; letters, digits, space, `. & - /` only (max 70) |
| iban, bic | from the creditor master's **current** bank account; never from an invoice |
| amount | positive, exactly 2 decimals |
| currency | AED |
| payment_reference | batch code + invoice numbers; unique within the file (max 140) |
| trailer hash | lets anyone detect a changed file; also stored as `bank_file_sha256` and bound to each approval |

The validator rejects: wrong counts or totals, a changed amount (total and hash mismatch), a bad
IBAN checksum, an IBAN that isn't a current creditor account, a repeated reference, negative or
badly formatted amounts, a missing trailer.

## Accounting-import Excel (one per outlet per month)

`outputs/<outlet>/<yyyy-mm>/AP_IMPORT_<outlet>_<yyyy-mm>.xlsx`, regenerated after each document.

| Sheet | Columns |
| --- | --- |
| `Invoices` | Segment code · Document type · Supplier code · Supplier name · TRN · Invoice no · Invoice date · Line no · Description · Qty · Unit · Unit price · Line amount · VAT rate · VAT · Line total · Document total · Status · Review reason · Source file |
| `Summary` | Count and totals by status and supplier |

Row colours: **yellow** = needs review, **grey** = duplicate blocked (with "duplicate of"),
none = extracted or fixed (fixed rows show "fixed by <user>").

## Petty-cash workbook (one per month)

`outputs/petty-cash/PETTY_CASH_<yyyy-mm>.xlsx`, one tab per outlet (MAR, DTN, MLL, AUH, JBR,
SHJ) plus a `Summary` tab.

| Columns per outlet tab |
| --- |
| Segment code · Date · Merchant · Merchant TRN · Receipt no · Description · Subtotal · VAT · Total (credits negative) · Running balance against float · Status · Review reason |

## Approval pack (per batch version)

`outputs/batches/<batch_code>/v<n>/`

| File | Contents |
| --- | --- |
| `BANK_<batch>_v<n>.csv` | the bank file above |
| `APPROVAL_<batch>_v<n>.pdf` and `.xlsx` | run date, cash limit, total, supplier count; per supplier: invoices paid, credits applied, amount, due dates with the terms reading, reason; deferred and excluded lists with reasons; open flags; reviewer fixes made this cycle; version history and rejection reasons |
| `SOA/<creditor_id>.pdf` | statement of account per supplier: opening balance, invoices, credits, payments, this run's payment, closing balance, reconciliation differences |
| `RECON_<batch>_v<n>.xlsx` | every difference: supplier, type, amount, books ref, stock ref, statement ref, explanation, action |

The summary email links to the approval screen; it never carries bank details.
