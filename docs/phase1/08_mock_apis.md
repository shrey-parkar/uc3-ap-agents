# 1.8 Mock system APIs

Agents reach the mock accounting and stock systems only through these HTTP APIs (built in
Phase 4). Each caller authenticates with its managed identity; each endpoint has an allow-list
of callers. Anything not listed is refused and logged as `refused` in `audit.events`.

## mock-accounting

| Method and path | Purpose | Allowed callers |
| --- | --- | --- |
| GET `/creditors` | List creditors with aliases, TRN, terms text (no bank details) | invoice-agent, payment-agent, ap-api |
| GET `/creditors/{id}/bank` | Current bank account and `valid_from` | payment-agent, ap-api |
| GET `/creditors/{id}/terms-notes` | People's decisions about this supplier's terms | payment-agent, ap-api |
| POST `/creditors` | Create a creditor | ap-api (admin only) |
| PUT `/creditors/{id}/bank` | Change bank details (new history row; starts the 14-day hold) | ap-api (admin only) |
| GET `/ap-documents?creditor=&number_like=&status=` | Duplicate candidates and open payables | invoice-agent, payment-agent, ap-api |
| POST `/ap-documents` | Book an invoice or credit note (status `draft` or `open` only) | invoice-agent |
| PATCH `/ap-documents/{id}` | Status changes allowed by the status machine | ap-api, payment-agent (`open` ↔ `in_batch` only), followup |
| POST `/petty-cash` | Record a petty-cash entry | invoice-agent |
| GET `/petty-cash?outlet=&date=&total=` | Petty-cash duplicate candidates | invoice-agent |
| POST `/statements` | Record a supplier statement with lines | invoice-agent |
| GET `/statements/latest?creditor=` | Latest statement for reconciliation | payment-agent |
| GET `/payments?creditor=` | Payment history | payment-agent, ap-api |
| POST `/payments` | Record payments after the owner marked a batch paid | followup |
| POST `/credit-allocations` | Propose or apply credit-note use | payment-agent (proposed), followup (applied) |

## mock-stock

| Method and path | Purpose | Allowed callers |
| --- | --- | --- |
| GET `/goods-received?creditor=&from=&to=` | Deliveries for reconciliation and COD/advance due dates | payment-agent, ap-api |
| POST `/goods-received` | Record a delivery | ap-api (seeding and outlet staff in a later extension) |

## Never offered to any agent

Approve or reject a batch · download the bank file · mark paid · change bank details ·
delete anything. These exist only in `ap-api`, only for named human roles.
