# Phase 2 – Synthetic data: how it was generated

The set has **265 files** across the 6 outlet folders. They hold 256 logical documents: 13 files
hold none (12 junk or broken on purpose, plus one same-outlet copy the gate rejects), and two
PDFs hold three documents each. All 7
problems the brief requires are planted twice, once in the build split and once in the held-out
test split. Every file has a ground-truth label.

Regenerate everything with one command; the same seed always produces byte-identical files:

```bash
pip install -r requirements-gen.txt
python tools/gen/build.py          # about 6 seconds
python -m pytest -q                # 52 checks, about 25 seconds
```

## What is in `data/generated/`

| Path | Holds |
| --- | --- |
| `uploads/outlet-01/` … `outlet-06/` | **The flat folders staff upload**, one per outlet. Use them as-is for intake tests and the demo |
| `labels/<outlet>/<file>.json` | Ground truth per file (`schemas/label.schema.json`) |
| `manifest.csv` | One row per file: outlet, split, visual quality, layout, categories, expected statuses, intake result, planted problems, size, SHA-256 |
| `problems.csv` | All 33 planted problems, including the ones with no file (e.g. goods received but never invoiced) |
| `mock_seed/*.json` | History for the mock systems: 222 invoices (Oct–Nov), 73 payments, 369 goods-received notes |
| `di_comparison_sample.txt` | 15 build-split files covering every layout and visual quality, for the Document Intelligence comparison |
| `generation_report.json` | Counts |

The same history is also written as SQL: `db/seed/S002__history.sql` (run after `S001`).

## Counts

| | Count |
| --- | --- |
| Files | 265 (212 build, 53 test = 20%) |
| Supplier invoices | 155 documents, including duplicates and the unknown supplier |
| Credit notes | 12 |
| Petty-cash receipts / refunds | 56 / 9 |
| Supplier statements | 12 |
| Daily sales reports | 12 (not bills; the agent should mark them not payable) |
| Digital PDFs / scanned / phone photos | 177 / 36 / 40 |
| Files the gate must reject or ignore | 12 |

## How it was generated: story first, documents second

Documents are not drawn at random. `tools/gen/story.py` first decides **what happened**, then
`tools/gen/layouts.py` draws documents for it. Because every document comes from one story, the
three views (books, stock, supplier statement) agree everywhere except where a problem is planted
on purpose.

1. **Who buys from whom.** Each outlet uses the 5 core suppliers (produce, bread, poultry, dairy,
   meat) plus 10 others picked at random. Every supplier is used by at least one outlet.
2. **History, 1 Oct – 30 Nov 2026.** 222 invoices with matching goods-received notes. Weekly
   Monday payment runs pay whatever was due, using the ground-truth terms
   (`tools/gen/terms_truth.py`). Result: most October invoices paid, some November ones still
   open. This history exists only in the mock systems (seed SQL), never as files.
3. **December, 1 – 12 Dec 2026.** Deliveries per outlet and supplier (produce and bread 4×, core
   items 2×, others once). Each delivery gets a goods-received note on its date and an invoice.
   Maintenance and uniforms are invoiced first and completed or delivered 4–9 days later.
   Invoice numbers rise with date for each supplier.
4. **Credit notes.** 12 credit notes for part of an earlier delivery, with reasons such as
   damaged, short or expired goods.
5. **Supplier statements**, dated 10 Dec and covering 1 Nov – 10 Dec, for 12 suppliers: opening
   balance, invoices, payments received and credits, with a running balance.
6. **Petty cash and sales.** 9 receipts and 1–2 refunds per outlet from 8 small shops (with VAT
   only where the shop has a TRN), and 2 daily sales reports per outlet.
7. **Problems are planted** (table below), then every file gets a visual treatment and a
   realistic name in the style of that outlet's staff, e.g. `scan_0012.pdf`, `IMG_2231.jpg` or
   `WhatsApp Image 2026-12-08 at 10.14.22.jpeg`.
8. **Split**: 80/20 by *group*, so a duplicate always lands in the same split as its original.
   Each required problem is forced into both splits.

All amounts use exact decimal arithmetic, and VAT is 5% of the taxable subtotal, rounded half
up to the fil.

## The 10 designs

| Layout | Used for | Notable features |
| --- | --- | --- |
| L01 bilingual classic | 4 bilingual suppliers | English + Arabic labels, dd/mm/yyyy dates, bank details, customer TRN printed (a second TRN the agent must not confuse with the supplier's) |
| L02 modern English | 6 suppliers + unknown supplier | Coloured band, "07 Dec 2026", Arabic name under the English one for bilingual suppliers |
| L03 VAT per line | 5 suppliers | Serif, VAT column per line, ISO dates, **no bank details** |
| L04 Arabic first | 5 bilingual suppliers | Arabic-dominant, dates and TRN also in Arabic-Indic digits (٠٧/١٢/٢٠٢٦) |
| L05 credit note | all credit notes | Positive amounts under a "CREDIT NOTE / إشعار دائن" title; the label stores them negative |
| L06 thermal receipt | petty cash | 80 mm monospaced shop receipt, sometimes no number, "05-DEC-26 13:01" |
| L07 refund slip | petty-cash credits | "REFUND", returned in cash |
| L08 statement | supplier statements | Multi-page with running balance |
| L09 sales report | daily Z-reports | Internal document, not a bill |
| L10 plain letter | 5 suppliers | Letter style, no table, amount in words |

Arabic is shaped with `arabic-reshaper` and ordered right to left with `python-bidi`, using the
bundled DejaVu Sans font (licence in `tools/gen/fonts/`).

## Visual quality

| Treatment | How | Share |
| --- | --- | --- |
| Digital | Text-layer PDF straight from the generator | 67% |
| Scanned | Page rendered to grey, tilted ±1.8°, contrast reduced, toner noise and specks, soft blur, saved as an **image-only PDF** (no text layer); one saved as TIFF | 14% |
| Phone photo | Page placed on a coloured desk with perspective distortion, uneven light, JPEG; 2 heavily blurred "low quality" receipts; one iPhone HEIC | 15% |

Resolution is chosen from the page width, so narrow receipts are photographed at a higher DPI.
Every photo is at least 600 px wide; only the deliberately tiny image is under the gate's 500 px
minimum.

## Planted problems

"Both" means one copy in the build split and one in the test split.

| Problem | Required by brief | How it was planted | Where | Expected result |
| --- | --- | --- | --- | --- |
| Cross-outlet duplicate | yes | Identical bytes uploaded by a second outlet | both | Gate accepts it as a cross-outlet copy; agent: `duplicate_blocked` |
| Re-scanned duplicate | yes | Build: scanned PDF of an invoice at the same outlet. Test: phone photo of an invoice at another outlet | both | `duplicate_blocked` (must not be excused as "just a scan") |
| Total does not add up | yes | Printed total = lines + VAT + 9 / 18 / 27 / 90 | both | `needs_review`, TOTAL_MISMATCH |
| Supplier name variant | yes | An alias printed instead of the legal name (2 labelled + about 10% of all invoices) | both | `extracted`, matched to the right creditor |
| Unknown supplier | yes | "Golden Spoon Catering Supplies" (close to Golden Crust Bakery) | both | `needs_review`, UNKNOWN_SUPPLIER |
| Unapplied credit note | yes | Credit note that the supplier's statement already deducts | both | Payment Agent applies it; UNAPPLIED_CREDIT explained |
| Received but never invoiced | yes | Goods-received note on 9 Dec, no invoice anywhere | both | RECEIVED_NOT_INVOICED explained; nothing paid |
| VAT not 5% | | VAT printed at 4%, total consistent with it | both | VAT_MISMATCH |
| Bank details mismatch | | Invoice prints another IBAN than the master record | both | BANK_DETAILS_MISMATCH (high) |
| Wrong outlet | | Addressed to another outlet than the uploader | both | WRONG_OUTLET |
| Arabic-only supplier name | | Only the Arabic name printed | both | Matched through TRN and Arabic name |
| Within-PDF duplicate | | 3-page PDF: invoice A, invoice B, A again | both | A and B extracted; page 3 `duplicate_blocked` |
| Same file twice in one upload | | `x.pdf` and `x (1).pdf` | build | Gate: duplicate |
| Petty-cash duplicate | | Same receipt photographed twice (no invoice number: date + amount + shop) | both | `duplicate_blocked` |
| Invoiced but not received | | Invoice with no goods-received note | both | INVOICED_NOT_RECEIVED, held |
| Price difference | | Invoice unit price above the agreed price; statement and stock show the agreed amount | both | PRICE_DIFFERENCE explained |
| Missing invoice | | On the statement and in stock, never uploaded | both | MISSING_INVOICE explained |
| Ambiguous terms | | All Bean Route Coffee invoices ("30 days end of month") | per file | TERMS_AMBIGUOUS, not auto-paid |
| Ambiguous date | | Every L01/L04 invoice: dd/mm with day ≤ 12 could be read as mm/dd | per file | Read as dd/mm (UAE convention, December context) |
| Low-quality photo | | Heavily blurred receipt | both | `extracted` or `needs_review` both accepted |
| Bad files | | empty, 11 MB, password, damaged, fake PDF (Windows program), blank page, 35 pages, 380 px image, PDF with JavaScript, .docx, Thumbs.db, .DS_Store | mixed | Gate rejects or ignores with the reason code below |
| Accepted unusual formats | | One TIFF scan, one iPhone HEIC photo | — | Accepted (HEIC converted to JPG) |

## Intake reason codes (used by the gate in Phase 5)

`unsupported_type` · `type_mismatch` · `empty_or_too_small` · `too_large` · `damaged` ·
`password_protected` · `page_count` · `blank` · `resolution` · `active_content` · `junk` ·
`duplicate_in_upload` · `already_uploaded`

## Labels

One JSON per file, in the format described in `docs/phase1/09_labels.md`. A few points:

- `fields` is what is **printed**, not what is "right": a total-mismatch invoice's label shows the
  wrong printed total. The flag is the expected reaction.
- Credit notes and refunds are negative in labels even though they are printed positive.
- `acceptable_statuses`: scans and photos may reasonably go to review, so `needs_review` also
  counts as correct for them. **Duplicates never get this allowance.**
- `expected_due` comes from `tools/gen/terms_truth.py`. It is `null` for ambiguous terms and for
  the second half of an advance when the job isn't finished yet.
- Duplicate pairs are symmetric for evaluation: whichever copy the system sees first is the
  "original".

## Document Intelligence comparison (subphase 2.10)

`di_comparison_sample.txt` lists the 15 files. Running them through the Layout and prebuilt models
needs the Azure resource, so the comparison script and results move to **Phase 3**, right after
Document Intelligence is deployed. The decision record (ADR-003) is finalised then.

## Checks (`tests/test_generated_data.py`)

- Volume (250–300), at least 8 document layouts, 6 outlet folders, Arabic text present, enough
  scans and photos.
- Every required problem is in both splits; the split is 17–23% test; duplicates share a split.
- Every label passes the schema and its SHA-256 matches the file.
- Every line, subtotal, VAT and total adds up, except exactly where a mismatch is planted.
- Statement running balances are correct line by line.
- Digital PDFs contain their invoice number in the text layer; scans contain no text.
- Every bad file is bad in exactly the way its label says.
- Cross-outlet copies are byte-identical to their source.
- Every delivered invoice has a goods-received note, except the planted "not received" ones.
- Statement problems are visible in the data, e.g. the missing invoice is on the statement but
  in no file and no history.
- Due dates exist for every payable invoice except ambiguous terms.
- History payments add up; the history SQL is current and passes the SQL lint.
- Two builds produce byte-identical files.

## Limitations

- Layouts are cleaner than real supplier invoices: no logos, stamps, signatures or handwriting.
- Arabic uses one font. Real documents vary more.
- The "scanned" and "photo" effects are simulated; real phone photos have glare and shadows from hands.
- History invoices in the mock accounting system carry totals only, no line items. Reconciliation
  works on totals; line detail lives in stock (agreed prices).
- File bytes can differ if you use different versions of reportlab, PyMuPDF or OpenCV. The labels
  are always rebuilt together with the files, so they stay consistent; pinned versions are in
  `requirements-gen.txt`.
