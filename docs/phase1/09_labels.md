# 1.9 Ground-truth labels

The Phase 2 generator writes one label file next to every generated file:
`schemas/label.schema.json`. Example: `schemas/examples/label_rescan_photo.json` (a phone photo of
an invoice that another outlet uploaded as a PDF). **Agents never read labels.** The evaluation
harness (Phase 10) compares agent results with them.

## What a label records

| Part | Used for |
| --- | --- |
| `file_name`, `sha256`, `outlet_id` | Linking the label to the uploaded file |
| `split` (`build` / `test`) | 80/20 split; `test` files are never used while building |
| `layout`, `visual` (digital / scanned / phone photo) | Accuracy broken down by layout and quality |
| `intake_expected` | Gate accuracy: accepted, duplicate, rejected (with reason), ignored |
| `segments[]` | Per logical document: pages, category, expected status, expected flags, correct creditor, the correct extraction (same shape as the extraction schema), duplicate-of (file, segment, scope, kind), expected due dates |
| `seeded_problems` | Which planted problem(s) this file carries |

## How each brief metric uses the labels

| Metric | Compared |
| --- | --- |
| Field-level extraction accuracy | `segments[].fields` vs `agent.segment_results.extraction_json`, field by field |
| VAT and total accuracy | `fields.amounts` vs agent's amounts and math verdict |
| Duplicate precision and recall | `duplicate_of` vs `DUPLICATE_BLOCKED` decisions |
| Supplier-match accuracy | `creditor_id` (null = unknown) vs agent's match |
| Due-date accuracy | `expected_due` vs `workflow.batch_lines.due_date` |
| Reconciliation differences found | problem register (Phase 2) vs `workflow.recon_differences` |
| Autonomy rate | segments finished without any human action ÷ all segments |
| Cost per document / batch | `audit.model_calls` + `audit.tool_calls` per segment / per batch version |

## Required seeded problems (from the brief)

cross-outlet duplicate · re-scanned duplicate · total that doesn't add up · supplier name
variant · unknown supplier · unapplied credit note · delivery received but never invoiced.
Phase 2 adds the extra edge cases listed in the schema's `seeded_problems` enum.
