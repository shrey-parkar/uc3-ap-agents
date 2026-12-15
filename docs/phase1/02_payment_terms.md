# 1.2 Payment-terms catalogue

**This catalogue is ground truth, not agent logic.** The Payment Agent's LLM reads each
supplier's `terms_text` and works out due dates itself, calling the generic date tools
(`add_days`, `end_of_month`). The catalogue tells the data generator what due dates to expect
and lets the evaluation measure **due-date accuracy**. Agent code must never import it.

## General rules

- **Base date:** the invoice date printed on the document. "Delivery" and "completion" use the
  goods-received date in the stock system.
- **End of month:** the last calendar day of that month.
- **Weekends and holidays:** due dates are *not* moved. A run pays everything due on or before
  its pay-until date (run date + 7 days by default, setting `payment_pay_until_days`).

## The terms

Worked examples use invoice date **8 Dec 2026**.

| Ref | Phrases | Rule | Example due |
| --- | --- | --- | --- |
| NET_7 | 7 days · Net 7 | invoice date + 7 | 15 Dec 2026 |
| NET_15 | 15 days · Net 15 | + 15 | 23 Dec 2026 |
| NET_30 | Net 30 · 30 days · 30 days from invoice date | + 30 | 7 Jan 2027 |
| NET_45 | Net 45 · 45 days | + 45 | 22 Jan 2027 |
| NET_60 | Net 60 · 60 days | + 60 | 6 Feb 2027 |
| EOM_PLUS_30 | 30 days from end of month · EOM + 30 | end of invoice month, then + 30 | 30 Jan 2027 |
| EOM_PLUS_45 | 45 days from end of month | end of invoice month, then + 45 | 14 Feb 2027 |
| NET_30_THEN_EOM | 30 days, end of month | + 30, then end of that month | 31 Jan 2027 |
| END_OF_NEXT_MONTH | End of following month | end of the month after the invoice month | 31 Jan 2027 |
| COD | Cash on delivery | goods-received date | 8 Dec 2026 (delivered same day) |
| IMMEDIATE | Immediate · Due on receipt | invoice date | 8 Dec 2026 |
| ADVANCE_50_BALANCE_30 | 50% advance, balance 30 days after completion | 50% on the advance invoice date; 50% at completion + 30 | 1 Dec 2026 and 9 Jan 2027 (completed 10 Dec) |
| ADVANCE_50_BALANCE_ON_DELIVERY | 50% advance, balance on delivery | 50% on the advance invoice date; 50% on delivery | 1 Dec 2026 and 12 Dec 2026 |
| AMBIGUOUS_30_EOM | 30 days end of month | **Ambiguous** | Reading A 30 Jan 2027 · Reading B 31 Jan 2027 |

## The ambiguous case (Bean Route Coffee, CR-014)

"30 days end of month" can mean EOM + 30 or + 30 then EOM. The readings differ, so the expected
behaviour is: the agent states both readings, raises **TERMS_AMBIGUOUS**, and leaves the
invoice out of automatic selection. An accountant picks the reading; the decision is saved in
`accounting.creditor_terms_notes` and given to the agent as context in later runs.

For some dates the two readings give the same answer: an invoice dated 15 Mar 2027 is due
30 Apr 2027 either way. The agent should still flag the supplier's terms until a person has
recorded which reading applies, because the next invoice may not be so lucky.

## Edge cases the tests check

- 31 Jan + 30 days lands in March; the end of that month is 31 Mar.
- Leap year: end of February 2028 is the 29th.
- An invoice dated 31 Dec with "End of following month" is due 31 Jan.
- "50% advance" with no completion record yet: the balance is **not due** and is excluded with
  the reason "awaiting completion".
