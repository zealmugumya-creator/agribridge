# AgriBridge fee system

Automatic, fair, adjustable fees with a full audit trail. Ships **OFF**: nothing changes for users until an admin activates a schedule and switches the engine on.

## What it does
- Charges a **farmer commission** (taken from the payout) and a small **buyer service fee** (added at checkout), per order, automatically.
- Uses **progressive bands**: each band's rate applies only to the part of the order inside it, so there is no cliff where a slightly bigger order suddenly costs far more.
- Every order stores an immutable **fee snapshot**, so later rule changes never alter an order already placed.

## Default schedule (all editable in Admin → Finance → Fees)
| Item | Default |
|---|---|
| Farmer commission | 6% up to UGX 500,000; 5% from 500k to 2M; 4% above 2M; capped at UGX 60,000 per order |
| New farmers | first 3 orders commission-free |
| Buyer fee | 1.5% (1% above 2M) + UGX 300, capped at UGX 12,000; +1 point for card |
| Cash and bank transfer | no buyer fee (it cannot be collected or held) |
| Logistics levy | 8% of the agreed transport fee (max UGX 8,000), kept from the driver's pay; the buyer's delivery price does not go up. Recorded in the fee quote; **driver payouts are not automated yet, so deduct it when paying drivers** |

## Fairness guardrails (enforced in code, not just policy)
- Farmer rate max 10%, buyer rate max 5%, combined take max 12% of the order. If exceeded, the buyer fee is cut first, then the farmer's.
- Decreases are immediate. Increases: at most 1.5 percentage points per change, 14 days' notice, 30 days between increases.
- Schedules are immutable once active; changes create a new version.
- Every action needs a written reason (8+ characters) and is stored in the append-only `fee_events` log and the admin audit log.

## Accounting (ledger)
All entries are idempotent journals:
- `feehold:<payment_ref>`: buyer fee received. Debit SUSPENSE_OVERPAYMENT, credit BUYER_FEE_HELD.
- `feeearn:<payout_id>`: recognised when the farmer is paid. Debit BUYER_FEE_HELD, credit BUYER_FEE_REVENUE.
- `feerefund:<order_id>`: cancelled paid order. Debit BUYER_FEE_HELD, credit CUSTOMER_REFUND_PAYABLE.
- `gwfee:<ref>:<kind>`: actual provider fee. Debit PROVIDER_FEE_EXPENSE, credit PROVIDER_CLEARING.
Farmer commission continues to be recognised at settlement as before.

## Costs and unit economics
The admin Fees tab shows, per order size: fee, payment cost, payout cost, SMS cost and what AgriBridge keeps, plus the **smallest order that pays for itself** and **break-even orders per month** against fixed costs you enter (hosting, SMS, staff).
**Gateway costs are estimates** (MTN/Airtel collect 1.5%, Flutterwave 3%, payout UGX 1,000 flat under 125k else 1.2%). Replace them with your contract rates; rows show "estimate" until you do.

## Switching on (runbook)
1. Review and approve migration `0039_fee_engine` (not applied yet; run in the Supabase SQL Editor of the live project).
2. Deploy this branch.
3. Admin → Finance → Fees: set the real gateway costs and fixed costs, simulate, save a draft, activate it.
4. Switch the engine ON with a reason. Test with a small real order on each payment method.
5. To roll back: switch the engine OFF (old flat commission resumes immediately). Existing orders keep their snapshot.

## Known limits
- Not yet tested against the live database or with real payments.
- The levy is calculated but driver payouts are not in the ledger yet. Bank-transfer orders still need manual marking as paid.
- Small orders (about UGX 5,000 or less) lose money after payment costs; consider a minimum order or weekly payout batching.
- Research: marketplace take rates for physical goods commonly range 5-20%; tiered fees and time-limited new-seller promotions are standard. Uganda's MoMo excise duty is paid by the cash-out recipient, not by us. Some competitor figures found were low reliability.
