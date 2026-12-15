# 1.4 Status machines and approval rules

Generated from `data/master/status_machines.json` (release 0.4.0). `ap-api` refuses any move not
listed here; `tests/test_consistency.py` checks the states match the SQL CHECK lists.

## `intake.files.processing_status`

The FILE's journey. Rejected files, exact re-uploads and cross-outlet copies are 'not_applicable' from the start. Business meaning lives on documents.

States: `receiving`, `queued`, `processing`, `done`, `error`, `upload_failed`, `not_applicable`

| From | To | By | When |
|---|---|---|---|
| `receiving` | `queued` | ap-api | file written to Blob and the queue message sent |
| `receiving` | `upload_failed` | followup (housekeeping) | stuck longer than receiving_timeout_minutes; frees the hash |
| `queued` | `processing` | invoice-agent | job takes the queue message |
| `processing` | `done` | invoice-agent | every document in the file has a final status |
| `processing` | `queued` | invoice-agent | attempt failed; the queue will redeliver (resumes from agent_runs.checkpoint_json) |
| `processing` | `error` | invoice-agent | attempts exhausted or unreadable |
| `error` | `queued` | accountant (retry) | manual retry from the review screen |

## `intake.documents.status`

Outcome of one logical document inside a file.

States: `processing`, `extracted`, `needs_review`, `reviewer_fixed`, `duplicate_blocked`, `not_payable`, `rejected`, `error`

| From | To | By | When |
|---|---|---|---|
| `processing` | `extracted` | invoice-agent | no flags |
| `processing` | `needs_review` | invoice-agent | any blocking flag (a review_items row exists) |
| `processing` | `duplicate_blocked` | invoice-agent | duplicate found (duplicate_of_document_id set) |
| `processing` | `not_payable` | invoice-agent | sales document, statement or other non-payable type |
| `processing` | `error` | invoice-agent | could not be processed |
| `needs_review` | `reviewer_fixed` | accountant | all open review items resolved with fix/accept/map/override |
| `needs_review` | `duplicate_blocked` | accountant | confirms a duplicate |
| `needs_review` | `rejected` | accountant | reject_document |
| `duplicate_blocked` | `reviewer_fixed` | accountant | override_duplicate with reason |
| `error` | `processing` | invoice-agent | retry |

## `accounting.invoices.status`

Invoice, credit note or petty-cash document in the books. Only 'open' or 'partially_paid' can enter a payment run; in_batch_version_id is set exactly while 'in_batch'.

States: `draft`, `open`, `on_hold`, `in_batch`, `partially_paid`, `paid`, `duplicate`, `void`

| From | To | By | When |
|---|---|---|---|
| `draft` | `open` | invoice-agent / accountant | document extracted or reviewer_fixed |
| `draft` | `duplicate` | invoice-agent / accountant | duplicate confirmed |
| `draft` | `void` | accountant | document rejected |
| `open` | `on_hold` | accountant | hold with reason (review_items row, blocks_payment = 1) |
| `on_hold` | `open` | accountant | hold released |
| `open` | `in_batch` | payment-agent | selected in a version (pay line, or credit note proposed) |
| `partially_paid` | `in_batch` | payment-agent | remaining balance selected |
| `in_batch` | `open` | payment-agent / followup | version rejected or invalidated, or bank line failed (nothing settled yet) |
| `in_batch` | `partially_paid` | payment-agent / followup | version rejected/invalidated or line failed, but part was settled earlier |
| `in_batch` | `on_hold` | accountant | hold placed after selection (invalidates the version) |
| `in_batch` | `paid` | followup | owner marked paid and the line succeeded; amount_settled = total |
| `in_batch` | `partially_paid` | followup | only part of the balance was paid (e.g. 50% advance) |
| `open` | `paid` | followup | a credit note fully used by allocations, or a petty-cash entry booked as already paid |

## `workflow.batch_versions.status`

One version of a payment run. Versions are never edited back: a rejection or an invalidating change makes a NEW version. Only one version is live at a time (UX_versions_one_live).

States: `preparing`, `needs_attention`, `pending_approval`, `rejected`, `invalidated`, `approved`, `marked_paid`, `archived`

| From | To | By | When |
|---|---|---|---|
| `preparing` | `pending_approval` | payment-agent | validator passed, files written (bank_file_sha256 set), email sent |
| `preparing` | `needs_attention` | payment-agent | validator still failing after 2 tries |
| `needs_attention` | `invalidated` | payment-agent / owner | replaced by a new version or cancelled |
| `preparing` | `invalidated` | payment-agent | Run now or a change arrived while preparing |
| `pending_approval` | `approved` | accountant | second approve row (slot 2) from a different accountant; trigger checks |
| `pending_approval` | `rejected` | accountant | a reject row with a reason (>= 15 chars); trigger checks |
| `pending_approval` | `invalidated` | payment-agent | owner Run now, a hold, or a bank change on a selected supplier |
| `approved` | `invalidated` | payment-agent | hold or bank change after approval forces a rebuild |
| `approved` | `marked_paid` | owner | after downloading the bank file (downloaded_at set); paid_by_role = owner |
| `marked_paid` | `archived` | followup | payments, allocations and invoice statuses updated; outputs archived |

## Approval rules

1. Two approvals from two different users with role 'accountant' on the same version: UQ_approvals_one_per_user + slots 1 and 2 (UX_approvals_slot) + FK (user_id, user_role) -> core.users(user_id, role) + CK user_role = 'accountant'.
2. Accountants only approve or reject; the Payment Agent prepares every version, so both accountants can always approve.
3. Each decision is tied to the exact bank file: FK (batch_version_id, bank_file_sha256) -> workflow.batch_versions.
4. A rejection needs a reason of at least 15 characters; the version becomes 'rejected' and the agent builds a new version (trigger_kind 'rejection'). Earlier approvals stay as history and do not count for the new version.
5. Approvals can be recorded only while the version is 'pending_approval' (trigger TR_approvals_only_pending).
6. A version can become 'approved' only with two approve rows and no reject row (trigger TR_batch_versions_rules).
7. Only the owner marks paid, only after 'approved' and the bank-file download: FK (marked_paid_by, paid_by_role) + CK paid_by_role = 'owner' + CK downloaded_at + trigger.
8. Approvals are append-only: app identities are denied UPDATE and DELETE on workflow.approvals.
9. No agent has a row in core.users, so no agent can approve, reject, download the bank file or mark paid.
