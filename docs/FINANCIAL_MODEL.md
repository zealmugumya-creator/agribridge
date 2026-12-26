# AgriBridge financial model

How money moves from the buyer to the farmer, the transporter, the reserves and AgriBridge. Everything here is built, tested by simulation, and **switched off**: no migration has been applied and nothing is deployed. See `FINANCIAL_AUDIT.md` for the current system and `FEE_SYSTEM.md` for fee rules.

## 1. The split of one order
Worked example: UGX 200,000 of produce, UGX 20,000 transport, paid by MTN MoMo, farmer past the new-seller promotion, default rules.

| Step | Amount (UGX) |
|---|---|
| Buyer pays (exactly the quote) | 223,300 = 200,000 order + 3,300 service fee + 20,000 transport |
| Farmer receives | 190,000 (200,000 less 10,000 commission) |
| Transporter receives | 18,400 (20,000 less 1,600 logistics levy) |
| AgriBridge income | 14,900 = 10,000 + 3,300 + 1,600 |
| Set aside in reserves (not profit) | 1,199 = refund 266 + dispute 133 + logistics 800 |
| Our costs (provider fees, paid by us, never by users) | 6,630 = collection 3,350, farmer payout 2,280, transporter payout 1,000 |
| **Net profit** | **7,071** = 14,900 - 1,199 - 6,630 |

Check: 190,000 + 18,400 + 14,900 = 223,300, so every shilling the buyer pays is accounted for.

## 2. Ledger journals for that order (real output of the simulator)
| Reference | Debit | Credit |
|---|---|---|
| `payment:AB-1` | PROVIDER_CLEARING 223,300 | FARMER_PAYABLE 200,000; SUSPENSE_OVERPAYMENT 23,300 |
| `feehold:AB-1` | SUSPENSE 3,300 | BUYER_FEE_HELD 3,300 |
| `transporthold:AB-1` | SUSPENSE 20,000 | TRANSPORTER_PAYABLE 20,000 |
| `gwfee:AB-1:collection` | PROVIDER_FEE_EXPENSE 3,350 | PROVIDER_CLEARING 3,350 |
| `settlement:<farmer payout>` | FARMER_PAYABLE 200,000 | COMMISSION_REVENUE 10,000; PROVIDER_CLEARING 190,000 |
| `feeearn:<farmer payout>` | BUYER_FEE_HELD 3,300 | BUYER_FEE_REVENUE 3,300 |
| `reserve:fee:<farmer payout>` | COMMISSION_REVENUE 399 | REFUND_RESERVE 266; DISPUTE_RESERVE 133 |
| `gwfee:<batch>:payout` (farmer) | PROVIDER_FEE_EXPENSE 2,280 | PROVIDER_CLEARING 2,280 |
| `tsettle:<transporter payout>` | TRANSPORTER_PAYABLE 20,000 | DELIVERY_REVENUE 1,600; PROVIDER_CLEARING 18,400 |
| `reserve:logistics:<transporter payout>` | DELIVERY_REVENUE 800 | LOGISTICS_RESERVE 800 |
| `gwfee:<batch>:payout` (transporter) | PROVIDER_FEE_EXPENSE 1,000 | PROVIDER_CLEARING 1,000 |

Existing journals (`payment:`, `settlement:`) are unchanged. New ones are `feehold`/`feeearn` (0039), `transporthold`, `tsettle`, `reserve:*`, `refundrec`, `refundfund`, `release`.

## 3. Balances are never mixed
- **Liabilities** (owed to others): FARMER_PAYABLE, TRANSPORTER_PAYABLE, CUSTOMER_REFUND_PAYABLE, BUYER_FEE_HELD, SUSPENSE_OVERPAYMENT.
- **Reserves** (restricted, ours to hold but not to spend as profit): REFUND_RESERVE, DISPUTE_RESERVE, LOGISTICS_RESERVE. They are carved out of revenue, so revenue falls when they are funded.
- **Revenue**: COMMISSION_REVENUE, BUYER_FEE_REVENUE, DELIVERY_REVENUE (all net of reserves) and RESERVE_RELEASE_INCOME (only after an explicit admin release).
- **Expenses**: PROVIDER_FEE_EXPENSE, REFUND_LOSS_EXPENSE, LOGISTICS_EXPENSE.
- **Profit** = revenue - expenses. Reports also show profit before reserves.
- Refund after the farmer was paid: paid from REFUND_RESERVE first; any shortfall is booked to REFUND_LOSS_EXPENSE. Farmers and buyers never fund it.

## 4. Payout lifecycle
`pending` -> `processing` -> `successful` or `failed`; `failed` -> `pending` for a retry. Anything else is refused (code in `distribution.can_transition`, database trigger in migration 0040). A partial unique index allows only one live attempt per payout, so a payout cannot be paid twice. A ledger settlement journal is posted only after the transfer succeeds. A scheduled run pays each person once, in one transfer, so one provider fee covers many payouts. Amounts under the minimum carry over.

## 5. Cost recovery without raising normal fees
- Before the buyer pays, `plan_order` projects profit and returns ok, low margin or projected loss.
- Policy per schedule: `allow`, `flag` (default) or `block` projected-loss orders; optional minimum order; optional small-order fee that lifts the buyer fee on small orders only and still respects the 12% ceiling.
- All processing costs are ours. Different methods have different costs (cash 0, bank 0, MoMo 1.5%, card 3%; estimates).

## 6. Evidence
`PYTHONPATH=. python scripts/simulate_finances.py` and `tests/test_distribution_sim.py` (29 tests). Latest run:

| Scenario | Orders | Journals | Debits = credits | Over-quote charges | Result |
|---|---|---|---|---|---|
| 90 days, weekly batches, approval on | 411 | 2,899 | yes | 0 | PASS |
| 90 days, per-order mode | 361 | 2,498 | yes | 0 | PASS |
| 30 days, small-order fee + block policy | 55 | 427 | yes | 0 | PASS |

Checks that hold after every run: every journal balances; assets = liabilities + profit; the ledger's cash equals an independent bank record; no liability or reserve is negative; the buyer was charged exactly the quote; fees stay under the ceiling; no payout attempt is duplicated; failed transfers post nothing; everything owed to users is zero after final settlement.

## 7. How it is wired (all dark: the fee engine must be ON, and migration 0040 applied)
| Step | Code |
|---|---|
| Admin approves payouts | `POST /api/mgmt-ab19/finance/settlement/approve` creates `pending` attempts |
| Scheduled run | `POST .../settlement/run` (dry run unless `dry_run:false`) groups by person, moves to `processing`, returns batch keys |
| Operator sends the transfer | outside the system (no provider API is integrated) |
| Confirm | `POST .../settlement/confirm` with the provider reference and fee: settles each payout through the existing `settlement:` path, marks attempts `successful`, books ONE transfer fee |
| Transfer failed | `POST .../settlement/fail` then `.../requeue`; nothing was posted |
| Reserves | posted automatically after each farmer settlement (`reserve:fee:<payout>`) and transporter settlement |
| Transporter payout | created at delivery confirmation only if the buyer's transport fee was collected |
| Refunds | `recognise_refund` runs before the existing refund journal: unpaid farmer money moves to the refund liability, paid money comes from the refund reserve, any shortfall is a booked loss |
| Reports | `.../finance/distribution/report` and the Fees tab |

## 8. What is not built or not proven
- The simulator copies the database rules but is not the database. Migrations 0039 and 0040 have not run on a real Postgres.
- **Transport fee is still not collected at checkout**, so transporter payouts stay inert (`transport_fee_not_collected`). Collecting it is a business decision plus a checkout change.
- No payout provider API is integrated; an operator still sends each transfer. Automatic initiation needs an MTN or Airtel disbursement adapter (needs go-live approval).
- Provider costs are estimates until you enter contract rates; actual provider fees must be entered from statements.
- The new routes are tested with fakes and unit tests, not against live Supabase.
