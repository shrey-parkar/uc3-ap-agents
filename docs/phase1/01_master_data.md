# 1.1 Master data

All names, TRNs, banks and account numbers are fictional. The source is hand-written in
`tools/master_data_source.py`; `tools/generate_master_data.py` adds TRNs and IBANs from a fixed
seed (20261213), so the output is identical every time.

## Company

**Al Bahar Restaurants Group LLC** (مجموعة مطاعم البحر ذ.م.م), UAE, currency AED, VAT 5%.
Its IBAN is the **debit account** in every bank file.

## Outlets (6)

| outlet_id | Code | Name | Emirate | Petty-cash float (AED) |
| --- | --- | --- | --- | --- |
| outlet-01 | MAR | Al Bahar – Dubai Marina | Dubai | 3,000 |
| outlet-02 | DTN | Al Bahar – Downtown | Dubai | 3,000 |
| outlet-03 | MLL | Al Bahar – City Mall | Dubai | 2,500 |
| outlet-04 | AUH | Al Bahar – Abu Dhabi Corniche | Abu Dhabi | 3,000 |
| outlet-05 | JBR | Al Bahar – JBR Walk | Dubai | 2,500 |
| outlet-06 | SHJ | Al Bahar – Sharjah Al Majaz | Sharjah | 2,000 |

## Suppliers (25 creditors)

Each has: `creditor_id`, English and Arabic legal names, 2–5 aliases (spelling variants and a
short Arabic form for bilingual suppliers), category, 15-digit TRN, payment terms **as text**,
invoice-number prefix, whether its documents are bilingual, and a current bank account (IBAN,
BIC, bank, account name, verified date).

| ID | Supplier | Category | Terms text | Bilingual |
| --- | --- | --- | --- | --- |
| CR-001 | Fresh Farms Vegetables LLC | produce | 30 days from end of month | yes |
| CR-002 | Gulf Meat Trading LLC | meat | Net 30 | yes |
| CR-003 | Blue Ocean Seafood LLC | seafood | 15 days | no |
| CR-004 | Al Noor Dairy Products LLC | dairy | 30 days, end of month | yes |
| CR-005 | Golden Crust Bakery LLC | bakery | 7 days | yes |
| CR-006 | Desert Spring Water LLC | beverages | Net 45 | yes |
| CR-007 | Emirates Dry Foods Trading LLC | dry goods | 60 days | yes |
| CR-008 | Sparkle Clean Supplies LLC | cleaning | 30 days from invoice date | no |
| CR-009 | Al Bayan Gas Distribution LLC | gas | Cash on delivery | yes |
| CR-010 | Pearl Linen & Laundry Services LLC | laundry | End of following month | yes |
| CR-011 | PackRight Packaging LLC | packaging | Net 30 | no |
| CR-012 | CoolTech Kitchen Maintenance LLC | maintenance | 50% advance, balance 30 days after completion | no |
| CR-013 | SafeGuard Pest Control LLC | pest control | Immediate | no |
| CR-014 | Bean Route Coffee Roasters LLC | coffee | 30 days end of month (**ambiguous on purpose**) | no |
| CR-015 | Crystal Ice Factory LLC | ice | 7 days | yes |
| CR-016 | Spice Souk Trading LLC | spices | 45 days from end of month | yes |
| CR-017 | Polar Frozen Foods LLC | frozen | Net 30 | no |
| CR-018 | Uniform House Tailoring LLC | uniforms | 50% advance, balance on delivery | no |
| CR-019 | Green Cycle Waste Management LLC | waste | Net 30 | no |
| CR-020 | Alfa Trading & Supplies LLC | general | Net 30 | yes |
| CR-021 | Sunrise Poultry Farms LLC | poultry | 15 days | yes |
| CR-022 | Oasis Fruits & Juices LLC | fruit | 30 days from end of month | yes |
| CR-023 | Atlas Paper & Disposables LLC | disposables | Net 60 | no |
| CR-024 | Royal Olive Oils Trading LLC | oils | 30 days, end of month | yes |
| CR-025 | Al Fajr Bread Factory LLC | bread | 7 days | yes |

Full records, including TRNs and IBANs, are in `data/master/suppliers.json`.

## Not in the creditor list on purpose

- **Golden Spoon Catering Supplies**: the seeded *unknown supplier*. Its name is close to
  Golden Crust Bakery, so a careless match would be wrong.
- **Petty-cash merchants** (8 small shops, `petty_cash_merchants.json`): grocery, hardware,
  taxi, stationery. They are not creditors; receipts from them are petty cash, recorded per
  outlet and never paid through the bank run. Some have a TRN, most do not.

## Banks

Four fictional banks with 3-digit IBAN bank codes 901–904. UAE IBAN format:
`AE` + 2 check digits + 3-digit bank code + 16-digit account = 23 characters. Every IBAN passes
the ISO 13616 mod-97 check.

## Rules the tests enforce

- 6 outlets, 25 suppliers; unique IDs and outlet codes.
- TRNs are 15 digits and unique across the company, suppliers, unknown supplier and merchants.
- IBANs pass the checksum, are 23 characters, and are unique.
- Arabic names contain only Arabic script and punctuation.
- No name or alias can point to two different suppliers.
- The unknown supplier matches no name or alias.
- Every bilingual supplier has at least one short Arabic alias.

## Users (seeded inactive, no passwords)

| Email | Role | Outlet |
| --- | --- | --- |
| staff.outlet01@uc3-demo.test … staff.outlet06@uc3-demo.test | staff | outlet-01 … outlet-06 |
| accountant.a@uc3-demo.test, accountant.b@uc3-demo.test | accountant | — |
| owner@uc3-demo.test | owner | — |
| admin@uc3-demo.test | admin | — |

In Phase 4 the admin sets each password (stored only as a bcrypt hash) and activates the
account. Replace the `.test` emails with the team's real inboxes then; the email allow-list
setting must be updated to match.
