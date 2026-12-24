# Financial architecture audit (read-only)

Scope: how money enters, is held, is paid out and is recorded today. Everything below was read from the repository (migrations, `app.py`, `services/`, `docs/`). **The live database was not queried**; the `payouts` table is not created by any migration in this repo, so its live columns are inferred from the code that reads and writes it.

## 1. Money in
| Method | Provider code | Where it lands | Notes |
|---|---|---|---|
| MTN MoMo | `_mtn_momo_initiate`, webhook `pay_webhook_mtn_momo` | PROVIDER_CLEARING | Production blocked on MTN go-live |
| Airtel MoMo | `_airtel_momo_initiate`, webhook | PROVIDER_CLEARING | Direct route not audited with Airtel |
| Mobile money and card via Flutterwave / Africa's Talking | `_flw_momo_initiate`, `_at_momo_initiate` | PROVIDER_CLEARING | |
| Pesapal | `services/pesapal.py` | PROVIDER_CLEARING | Published fee unknown |
| Cash on delivery | order flow | COD_CASH_HELD | `cod:` reference |
| Bank transfer | manual confirmation | PROVIDER_CLEARING | admin marks paid |

`payment_transactions` (0035) records every attempt (statuses initiated/processing/paid/failed/cancelled/refunded, unique `(provider, provider_ref)`); `payment_events` is its append-only log. Verified receipts post `payment:<tx_ref>` via `ledger.post_verified_payment`.

## 2. Ledger (0013, `services/ledger.py`)
- Tables `ledger_accounts`, `ledger_journals` (unique `reference` = idempotency), `ledger_lines`. Balance is enforced at COMMIT by a constraint trigger; lines and journals are append-only; corrections only through `reverse_journal`. Writes go through `post_journal` (service role only).
- Accounts that exist: PROVIDER_CLEARING, COD_CASH_HELD, FARMER_PAYABLE, TRANSPORTER_PAYABLE, CUSTOMER_REFUND_PAYABLE, SUSPENSE_OVERPAYMENT, COMMISSION_REVENUE, DELIVERY_REVENUE, LOGISTICS_EXPENSE. Added by the fee engine (0039, not applied): BUYER_FEE_HELD, BUYER_FEE_REVENUE, PROVIDER_FEE_EXPENSE.
- Account types allowed: asset, liability, revenue, expense. There is no equity or reserve type.

## 3. Money out
- **Farmers:** `payouts` (one row per delivered and paid order, created by trigger `create_payout_for_order`, commission snapshotted). Admin settles it via `POST /api/mgmt-ab19/payouts/<id>/settle` against an operator-verified transfer; the route posts `settlement:<payout_id>` first and only then calls `mark_payout_paid`, which refuses without that journal. Statuses used today: `pending` and `paid` only. No `processing` or `failed` state, no retry workflow, no batching, no schedule. **No payout API is integrated**; a person sends the money and enters the reference.
- **Transporters:** nothing. `deliveries.transport_fee_ugx` stores the agreed fee but the buyer is not charged it at checkout, no payable is posted, and no payout exists. The Finance API reports `available: false` for transporter payables and delivery revenue.
- **Refunds:** `refunds` (0036) and `POST /api/mgmt-ab19/orders/<id>/refund`, which posts Dr CUSTOMER_REFUND_PAYABLE / Cr PROVIDER_CLEARING. There is no reserve to fund a refund made after the farmer was paid.

## 4. Costs
No cost is recorded today. Provider fees are not captured from provider responses; the fee engine (0039) adds `gateway_costs` estimates and `PROVIDER_FEE_EXPENSE`, entered by an admin.

## 5. Findings that shape the design
1. Commission is recognised at settlement only (correct, kept as is).
2. Transport money does not flow through AgriBridge, so a transporter levy has nothing to be deducted from until the delivery fee is collected at checkout. This is a business decision as well as a code change.
3. No reserve concept exists; reserves must be separate liability accounts so they never read as profit.
4. Payout state is two-valued and unbatched; every payout costs a separate transfer fee.
5. The `payouts` live schema and CHECK constraints are unknown here, so the design adds new tables for new states instead of altering `payouts`.
6. Payout and receipt flows already guard against duplicates with unique journal references; that pattern is reused for everything new.

## 6. Existing behaviour that must not change
Order creation, `payment:<ref>` posting, `settlement:<payout_id>` posting and `mark_payout_paid`, refund route, the pre-fee-engine commission trigger. All new work is additive and off by default.

## 7. Additional finding from the simulation (existing refund route)
`POST /api/mgmt-ab19/orders/<id>/refund` debits CUSTOMER_REFUND_PAYABLE, but an order that was paid and **not** cancelled at receipt never credited that account (its value sits in FARMER_PAYABLE). After such a refund, CUSTOMER_REFUND_PAYABLE is negative and FARMER_PAYABLE is overstated. `tests/test_distribution_sim.py::test_audit_finding_existing_refund_route_leaves_payables_wrong` demonstrates it. The route was **not changed**; the new flow adds a `refundrec:` journal first (Dr FARMER_PAYABLE or TRANSPORTER_PAYABLE / Cr CUSTOMER_REFUND_PAYABLE). Recommend switching the route to that sequence when the fee engine goes live.
