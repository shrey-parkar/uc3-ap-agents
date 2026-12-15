# 1.4 Status machines and approval rules

The machine-readable version is `data/master/status_machines.json`; `ap-api` will refuse any
move not listed there. A test checks the state names equal the SQL CHECK lists.

## File (`intake.documents.status`)

The file's journey only. What the file *means* lives on its segments.

```
receiving ──► received ──► processing ──► done
    │             ▲            │
    ▼             └── retry ───┤ (attempt failed; queue redelivers)
upload_failed                  ▼
(hash freed)                 error ──(accountant: Retry)──► received
```

## Segment (`intake.document_segments.status`)

One logical document inside a file.

| From | To | By | When |
| --- | --- | --- | --- |
| processing | extracted | Invoice Agent | no flags |
| processing | needs_review | Invoice Agent | any blocking flag |
| processing | duplicate_blocked | Invoice Agent | duplicate found |
| processing | not_payable | Invoice Agent | sales document, statement, other |
| processing | error | Invoice Agent | could not be processed |
| needs_review | reviewer_fixed | Accountant | all its review items resolved |
| needs_review | duplicate_blocked | Accountant | confirms a duplicate |
| needs_review | rejected | Accountant | not an AP document for us |
| duplicate_blocked | reviewer_fixed | Accountant | override with a reason |
| error | processing | Invoice Agent | retry |

**Only segments that are `extracted` or `reviewer_fixed` produce payable invoices**
(brief: "only invoices that passed the Invoice Agent, or were fixed by a reviewer").

## Invoice in the books (`accounting.ap_documents.status`)

```
draft ──► open ◄──► on_hold
  │        │  ▲
  │        ▼  │ (version rejected / superseded / bank line failed)
  │      in_batch ──► paid
  │        │    └──► partially_paid ──► in_batch (remaining balance)
  ├──► blocked_duplicate
  └──► cancelled
```

- `draft`: booked from a segment that still needs review. Never payable.
- `open`: payable. The Payment Agent only ever selects `open` or `partially_paid`.
- `in_batch`: selected in the current pending version. Locked against other batches.

## Batch and versions

| Batch (`workflow.batches`) | Meaning |
| --- | --- |
| open | being prepared or approved (only one at a time) |
| paid / partially_paid | owner marked it paid (some lines may have failed) |
| archived | follow-up finished: invoices updated, outputs archived |
| cancelled | owner cancelled |

| Version (`workflow.batch_versions`) | Meaning |
| --- | --- |
| preparing | Payment Agent is building it |
| needs_attention | validator still failing after 2 tries; owner notified |
| pending_approval | files written, email sent |
| approved | two different accountants approved |
| rejected | any accountant rejected (reason required) → agent builds the next version |
| superseded | replaced by a newer version (Run now, owner change, hold, bank change) |
| paid | owner marked it paid |

## Approval rules

1. Two approvals from two **different** users with role `accountant`, on the **same version**.
2. Anyone in `batch_version_authors` for that version (prepared or edited it) cannot approve it.
   Versions are prepared by `payment-agent`, so the two accountants can always approve.
3. One decision per user per version.
4. The approver's `bank_file_sha256_seen` must equal the version's `bank_file_sha256`.
5. A rejection ends that version; approvals on earlier versions never count for a later one.
6. Only the owner can download the bank file and mark paid, and only for an `approved` version.
7. No agent identity can approve, reject, download the bank file or mark paid.
