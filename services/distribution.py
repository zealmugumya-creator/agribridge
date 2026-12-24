# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Revenue distribution, cost recovery, reserves and profit: pure money rules.

No database and no network. Every function returns plain data or ledger lines, so the
whole lifecycle can be simulated and proven offline (tests/test_distribution_sim.py).

Money map for one order (all whole UGX):

  Buyer pays   order + buyer_fee + transport_fee
    order         -> farmer       (less commission)
    buyer_fee     -> AgriBridge   (earned on delivery)
    transport_fee -> transporter  (less logistics levy)

  AgriBridge income  = commission + buyer_fee + levy
  Reserves (carved out of income, restricted, NOT profit):
    refund reserve    = refund_pct   % of (commission + buyer_fee)
    dispute reserve   = dispute_pct  % of (commission + buyer_fee)
    logistics reserve = logistics_pct % of levy
  Expenses (paid from our own money, never taken from users):
    collection fee, farmer payout fee, transporter payout fee, SMS
  Profit = income - reserves - expenses

Nothing here charges a user anything that was not quoted: farmers and transporters are
paid `gross - their own fee`, and provider costs are ours.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from services import fees, ledger
from services.fees import D, HUNDRED, ZERO, whole

# ── accounts (restricted reserves are liabilities: money we hold, not money we own) ──
ACCOUNT_REFUND_RESERVE = "REFUND_RESERVE"
ACCOUNT_DISPUTE_RESERVE = "DISPUTE_RESERVE"
ACCOUNT_LOGISTICS_RESERVE = "LOGISTICS_RESERVE"
ACCOUNT_REFUND_LOSS = "REFUND_LOSS_EXPENSE"
ACCOUNT_RESERVE_RELEASE = "RESERVE_RELEASE_INCOME"
ACCOUNT_BUYER_FEE_HELD = "BUYER_FEE_HELD"
ACCOUNT_BUYER_FEE_REVENUE = "BUYER_FEE_REVENUE"
ACCOUNT_PROVIDER_FEE_EXPENSE = "PROVIDER_FEE_EXPENSE"

RESERVE_ACCOUNTS = (ACCOUNT_REFUND_RESERVE, ACCOUNT_DISPUTE_RESERVE, ACCOUNT_LOGISTICS_RESERVE)
REVENUE_ACCOUNTS = (ledger.ACCOUNT_COMMISSION_REVENUE, ACCOUNT_BUYER_FEE_REVENUE, "DELIVERY_REVENUE",
                    ACCOUNT_RESERVE_RELEASE)
EXPENSE_ACCOUNTS = (ACCOUNT_PROVIDER_FEE_EXPENSE, "LOGISTICS_EXPENSE", ACCOUNT_REFUND_LOSS)

ACCOUNT_TRANSPORTER_PAYABLE = "TRANSPORTER_PAYABLE"
ACCOUNT_DELIVERY_REVENUE = "DELIVERY_REVENUE"


def _pct(amount: Decimal, pct) -> Decimal:
    return whole(amount * D(pct, 0) / HUNDRED)


# ══════════════════════════════════════════════════════════════════════════════
# 1. Plan one order: who pays what, who gets what, what it costs, is it profitable
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class OrderPlan:
    order_amount: Decimal
    payment_method: str
    transport_fee: Decimal
    # what each party pays or receives
    buyer_fee: Decimal = ZERO
    buyer_total: Decimal = ZERO          # exactly what the buyer is charged
    farmer_commission: Decimal = ZERO
    farmer_net: Decimal = ZERO
    transporter_levy: Decimal = ZERO
    transporter_net: Decimal = ZERO
    # AgriBridge side
    income: Decimal = ZERO               # commission + buyer fee + levy
    refund_reserve: Decimal = ZERO
    dispute_reserve: Decimal = ZERO
    logistics_reserve: Decimal = ZERO
    # expenses (estimates until the provider's real fee is booked)
    collection_cost: Decimal = ZERO
    farmer_payout_cost: Decimal = ZERO
    transporter_payout_cost: Decimal = ZERO
    sms_cost: Decimal = ZERO
    # verdict
    verdict: str = "ok"                  # ok | low_margin | projected_loss
    allowed: bool = True
    reasons: list[str] = field(default_factory=list)
    waived: list[str] = field(default_factory=list)
    capped: list[str] = field(default_factory=list)

    @property
    def reserves(self) -> Decimal:
        return self.refund_reserve + self.dispute_reserve + self.logistics_reserve

    @property
    def expenses(self) -> Decimal:
        return (self.collection_cost + self.farmer_payout_cost
                + self.transporter_payout_cost + self.sms_cost)

    @property
    def profit_before_reserves(self) -> Decimal:
        return self.income - self.expenses

    @property
    def profit(self) -> Decimal:
        """Distributable profit: income, less restricted reserves, less expenses."""
        return self.income - self.reserves - self.expenses

    def as_dict(self) -> dict:
        i = lambda v: int(v)  # noqa: E731
        return {
            "order_amount": i(self.order_amount), "payment_method": self.payment_method,
            "transport_fee": i(self.transport_fee),
            "buyer_fee": i(self.buyer_fee), "buyer_total": i(self.buyer_total),
            "farmer_commission": i(self.farmer_commission), "farmer_net": i(self.farmer_net),
            "transporter_levy": i(self.transporter_levy), "transporter_net": i(self.transporter_net),
            "income": i(self.income),
            "reserves": {"refund": i(self.refund_reserve), "dispute": i(self.dispute_reserve),
                         "logistics": i(self.logistics_reserve), "total": i(self.reserves)},
            "expenses": {"collection": i(self.collection_cost), "farmer_payout": i(self.farmer_payout_cost),
                         "transporter_payout": i(self.transporter_payout_cost), "sms": i(self.sms_cost),
                         "total": i(self.expenses)},
            "profit_before_reserves": i(self.profit_before_reserves), "profit": i(self.profit),
            "verdict": self.verdict, "allowed": self.allowed, "reasons": list(self.reasons),
            "waived": list(self.waived), "capped": list(self.capped),
        }


def transporter_levy(params: dict, transport_fee) -> Decimal:
    fee = whole(D(transport_fee, 0))
    if fee <= ZERO:
        return ZERO
    dm = params.get("delivery_margin") or {}
    levy = _pct(fee, dm.get("pct"))
    cap = D(dm.get("max_ugx"), 0)
    if cap > ZERO and levy > cap:
        levy = whole(cap)
    return min(levy, fee)


def reserve_allocation(params: dict, *, commission, buyer_fee, levy) -> dict:
    """How much of AgriBridge's income is set aside. Whole UGX, never above the income."""
    r = params.get("reserves") or {}
    base = whole(D(commission, 0)) + whole(D(buyer_fee, 0))
    refund = _pct(base, r.get("refund_pct"))
    dispute = _pct(base, r.get("dispute_pct"))
    logistics = _pct(whole(D(levy, 0)), r.get("logistics_pct_of_levy"))
    return {"refund": min(refund, base), "dispute": min(dispute, base - min(refund, base)),
            "logistics": min(logistics, whole(D(levy, 0)))}


def plan_order(params: dict, order_amount, *, payment_method: str = "momo", transport_fee=0,
               seller_completed_orders: int | None = 10**6, gateways: dict | None = None,
               variable: dict | None = None, orders_per_farmer_payout: int = 1,
               orders_per_transporter_payout: int = 1, buyer_fee_applies: bool | None = None) -> OrderPlan:
    """Full projection for one order BEFORE the buyer pays.

    `buyer_fee_applies` mirrors fee_service: cash and bank orders carry no buyer fee because
    it cannot be collected there. Left None it is inferred from the payment method.
    """
    params = fees.merge_with_defaults(params)
    method = str(payment_method or "momo").lower()
    amount = whole(D(order_amount))
    tfee = whole(D(transport_fee, 0))
    gws = gateways or fees.DEFAULT_GATEWAY_COSTS
    var = {**fees.DEFAULT_VARIABLE_COSTS, **(variable or {})}
    gw_key = {"momo": "mtn_momo", "airtel": "airtel_momo"}.get(method, method)
    gw = gws.get(gw_key) or gws.get("card") or {}

    q = fees.quote(params, amount, payment_method=method, seller_completed_orders=seller_completed_orders)
    if buyer_fee_applies is None:
        buyer_fee_applies = method in ("momo", "airtel", "card", "pesapal")
    buyer_fee = q.buyer_fee if buyer_fee_applies else ZERO
    levy = transporter_levy(params, tfee)

    p = OrderPlan(order_amount=amount, payment_method=method, transport_fee=tfee)
    p.buyer_fee = buyer_fee
    p.buyer_total = amount + buyer_fee + tfee
    p.farmer_commission = q.seller_commission
    p.farmer_net = amount - q.seller_commission
    p.transporter_levy = levy
    p.transporter_net = tfee - levy
    p.income = q.seller_commission + buyer_fee + levy
    alloc = reserve_allocation(params, commission=q.seller_commission, buyer_fee=buyer_fee, levy=levy)
    p.refund_reserve, p.dispute_reserve, p.logistics_reserve = alloc["refund"], alloc["dispute"], alloc["logistics"]
    p.waived, p.capped = list(q.waived), list(q.capped)

    # expenses: collection is on everything the buyer pays through the gateway
    p.collection_cost = ZERO if method == "cash" else fees.collection_cost(gw, p.buyer_total)
    p.farmer_payout_cost = fees.payout_cost(gw, p.farmer_net, orders_per_farmer_payout)
    p.transporter_payout_cost = (fees.payout_cost(gw, p.transporter_net, orders_per_transporter_payout)
                                 if p.transporter_net > ZERO else ZERO)
    p.sms_cost = whole(D(var["sms_per_order_ugx"]))

    cr = params.get("cost_recovery") or {}
    min_order = D(cr.get("min_order_ugx"), 0)
    if min_order > ZERO and amount < min_order:
        p.allowed = False
        p.reasons.append(f"below the minimum order of UGX {int(min_order):,}")
    min_margin = D(cr.get("min_margin_ugx"), 0)
    if p.profit_before_reserves < ZERO:
        p.verdict = "projected_loss"
        p.reasons.append(f"projected loss of UGX {int(-p.profit_before_reserves):,} after processing costs")
        if str(cr.get("loss_policy", "flag")) == "block":
            p.allowed = False
    elif p.profit_before_reserves < min_margin:
        p.verdict = "low_margin"
        p.reasons.append(f"projected profit UGX {int(p.profit_before_reserves):,} is below the "
                         f"UGX {int(min_margin):,} margin target")
    return p


def conservation_check(plan: OrderPlan) -> list[str]:
    """Every shilling the buyer pays is accounted for. Returns problems (empty = balanced)."""
    out = []
    paid = plan.buyer_total
    split = plan.farmer_net + plan.transporter_net + plan.income
    if paid != split:
        out.append(f"buyer pays {paid} but farmer+transporter+AgriBridge receive {split}")
    if plan.farmer_net + plan.farmer_commission != plan.order_amount:
        out.append("farmer net + commission != order amount")
    if plan.transporter_net + plan.transporter_levy != plan.transport_fee:
        out.append("transporter net + levy != transport fee")
    if plan.reserves > plan.income:
        out.append("reserves exceed income")
    return out


# ══════════════════════════════════════════════════════════════════════════════
# 2. Ledger journals for the new events (the existing receipt, settlement and
#    fee-hold/earn journals are reused unchanged)
# ══════════════════════════════════════════════════════════════════════════════
def _bal(lines: list[dict]) -> None:
    d = sum((ledger.money(l["amount"]) for l in lines if l["side"] == "debit"), ZERO)
    c = sum((ledger.money(l["amount"]) for l in lines if l["side"] == "credit"), ZERO)
    if d != c or len(lines) < 2:
        raise ledger.LedgerError(f"journal does not balance (debit {d}, credit {c})")


def transport_hold_lines(transport_fee) -> list[dict]:
    """At receipt: the transport fee the buyer paid becomes owed to the transporter."""
    amt = ledger.money(transport_fee)
    if amt <= ZERO:
        raise ledger.LedgerError("transport fee must be positive")
    lines = [ledger._line(ledger.ACCOUNT_SUSPENSE_OVERPAYMENT, "debit", amt, "transport fee collected"),
             ledger._line(ACCOUNT_TRANSPORTER_PAYABLE, "credit", amt, "owed to transporter")]
    _bal(lines)
    return lines


def transporter_settlement_lines(gross, levy, channel_account: str = ledger.ACCOUNT_PROVIDER_CLEARING) -> list[dict]:
    """Pay a transporter: gross payable cleared, levy recognised, net leaves the bank."""
    g, lv = ledger.money(gross), ledger.money(levy)
    if g <= ZERO or lv < ZERO or lv > g:
        raise ledger.LedgerError("invalid transporter settlement amounts")
    lines = [ledger._line(ACCOUNT_TRANSPORTER_PAYABLE, "debit", g, "transporter payable settled")]
    if lv > ZERO:
        lines.append(ledger._line(ACCOUNT_DELIVERY_REVENUE, "credit", lv, "logistics levy"))
    if g - lv > ZERO:
        lines.append(ledger._line(channel_account, "credit", g - lv, "transporter payout paid"))
    _bal(lines)
    return lines


def reserve_lines(*, commission, buyer_fee, levy, refund, dispute, logistics) -> list[dict]:
    """Move part of recognised income into restricted reserves (revenue goes DOWN, so
    reserves never inflate profit). Debits are taken from the revenue that earned them."""
    c, b, lv = (ledger.money(x) for x in (commission, buyer_fee, levy))
    ref, dis, lg = (ledger.money(x) for x in (refund, dispute, logistics))
    fee_alloc = ref + dis
    if fee_alloc > c + b or lg > lv:
        raise ledger.LedgerError("reserve allocation exceeds the income that funds it")
    lines: list[dict] = []
    if fee_alloc > ZERO:
        # take from commission first, then buyer fee, so each revenue account only shrinks
        from_c = min(c, fee_alloc)
        from_b = fee_alloc - from_c
        if from_c > ZERO:
            lines.append(ledger._line(ledger.ACCOUNT_COMMISSION_REVENUE, "debit", from_c, "set aside for reserves"))
        if from_b > ZERO:
            lines.append(ledger._line(ACCOUNT_BUYER_FEE_REVENUE, "debit", from_b, "set aside for reserves"))
        if ref > ZERO:
            lines.append(ledger._line(ACCOUNT_REFUND_RESERVE, "credit", ref, "refund reserve"))
        if dis > ZERO:
            lines.append(ledger._line(ACCOUNT_DISPUTE_RESERVE, "credit", dis, "dispute reserve"))
    if lg > ZERO:
        lines.append(ledger._line(ACCOUNT_DELIVERY_REVENUE, "debit", lg, "set aside for logistics reserve"))
        lines.append(ledger._line(ACCOUNT_LOGISTICS_RESERVE, "credit", lg, "logistics reserve"))
    if not lines:
        raise ledger.LedgerError("nothing to reserve")
    _bal(lines)
    return lines


def reserve_use_lines(reserve_account: str, amount, available, payable_account: str = ledger.ACCOUNT_CUSTOMER_REFUND_PAYABLE
                      ) -> list[dict]:
    """Fund a cost from a reserve. Whatever the reserve cannot cover is booked as a loss
    (an expense), never hidden and never taken from another party's money."""
    if reserve_account not in RESERVE_ACCOUNTS:
        raise ledger.LedgerError("not a reserve account")
    amt, avail = ledger.money(amount), max(ZERO, ledger.money(available))
    if amt <= ZERO:
        raise ledger.LedgerError("amount must be positive")
    from_reserve = min(amt, avail)
    loss = amt - from_reserve
    lines = []
    if from_reserve > ZERO:
        lines.append(ledger._line(reserve_account, "debit", from_reserve, "paid from reserve"))
    if loss > ZERO:
        lines.append(ledger._line(ACCOUNT_REFUND_LOSS, "debit", loss, "reserve exhausted; booked as loss"))
    lines.append(ledger._line(payable_account, "credit", amt, "cost covered"))
    _bal(lines)
    return lines


def reserve_release_lines(reserve_account: str, amount) -> list[dict]:
    """Admin decision to release surplus reserve into income. Deliberate and logged."""
    if reserve_account not in RESERVE_ACCOUNTS:
        raise ledger.LedgerError("not a reserve account")
    amt = ledger.money(amount)
    if amt <= ZERO:
        raise ledger.LedgerError("amount must be positive")
    lines = [ledger._line(reserve_account, "debit", amt, "surplus released"),
             ledger._line(ACCOUNT_RESERVE_RELEASE, "credit", amt, "reserve released to income")]
    _bal(lines)
    return lines


def refund_recognition_lines(source_account: str, amount) -> list[dict]:
    """A paid order is cancelled BEFORE its payee was paid: the money we owe that payee
    becomes money we owe the buyer. Without this step the existing refund journal
    (Dr CUSTOMER_REFUND_PAYABLE / Cr PROVIDER_CLEARING) would drive the refund liability
    negative and leave the farmer or transporter payable overstated."""
    if source_account not in (ledger.ACCOUNT_FARMER_PAYABLE, ACCOUNT_TRANSPORTER_PAYABLE):
        raise ledger.LedgerError("can only recognise refunds from farmer or transporter payable")
    amt = ledger.money(amount)
    if amt <= ZERO:
        raise ledger.LedgerError("amount must be positive")
    lines = [ledger._line(source_account, "debit", amt, "payee no longer owed: order refunded"),
             ledger._line(ledger.ACCOUNT_CUSTOMER_REFUND_PAYABLE, "credit", amt, "owed back to buyer")]
    _bal(lines)
    return lines


# ══════════════════════════════════════════════════════════════════════════════
# 3. Payout lifecycle and scheduling
# ══════════════════════════════════════════════════════════════════════════════
PAYOUT_STATES = ("pending", "processing", "successful", "failed")
_TRANSITIONS = {
    "pending": {"processing"},
    "processing": {"successful", "failed"},
    "failed": {"pending"},            # an admin may re-queue a failed payout
    "successful": set(),
}


def can_transition(old: str, new: str) -> bool:
    return new in _TRANSITIONS.get(old, set())


def next_run(params: dict, now: datetime) -> datetime:
    """The next settlement run strictly after `now` (UTC, 09:00 Kampala = 06:00 UTC)."""
    st = params.get("settlement") or {}
    now = now.astimezone(timezone.utc)
    base = now.replace(hour=6, minute=0, second=0, microsecond=0)
    freq = str(st.get("frequency", "weekly"))
    if freq == "daily":
        return base if base > now else base + timedelta(days=1)
    if freq == "weekly":
        wd = int(D(st.get("weekday"), 4))
        days = (wd - base.weekday()) % 7
        cand = base + timedelta(days=days)
        return cand if cand > now else cand + timedelta(days=7)
    day = int(D(st.get("month_day"), 1))
    cand = base.replace(day=day)
    if cand > now:
        return cand
    year, month = (base.year + 1, 1) if base.month == 12 else (base.year, base.month + 1)
    return base.replace(year=year, month=month, day=day)


def plan_settlements(params: dict, obligations: list[dict], *, now: datetime,
                     live_keys: set[tuple[str, str]] | None = None, run_due: bool | None = None) -> dict:
    """Decide which obligations can be paid now, grouped so each payee gets ONE transfer.

    obligation = {payee_type: farmer|transporter, payee_id, source_id, net_amount,
                  status, delivered_at, approved: bool}
    live_keys  = {(payee_type, source_id)} that already have a pending/processing/successful
                 attempt; those are skipped, which is the duplicate-payout guard.
    """
    st = params.get("settlement") or {}
    live_keys = live_keys or set()
    mode = str(st.get("mode", "scheduled"))
    hold = timedelta(days=int(D(st.get("hold_days"), 0)))
    minimum = D(st.get("min_payout_ugx"), 0)
    need_approval = bool(st.get("approval_required", True))
    due = (mode == "per_order") if run_due is None else run_due
    batches: dict[tuple[str, str], list[dict]] = {}
    skipped: list[dict] = []
    for o in obligations:
        key = (o["payee_type"], str(o["source_id"]))
        reason = None
        if str(o.get("status")) != "pending":
            reason = "not_pending"
        elif key in live_keys:
            reason = "already_has_a_payout_in_progress_or_paid"
        elif D(o.get("net_amount"), 0) <= ZERO:
            reason = "nothing_to_pay"
        elif need_approval and not o.get("approved"):
            reason = "awaiting_approval"
        elif o.get("delivered_at") and now < o["delivered_at"] + hold:
            reason = "inside_hold_period"
        elif not due:
            reason = "waiting_for_scheduled_run"
        if reason:
            skipped.append({"source_id": o["source_id"], "payee_type": o["payee_type"], "reason": reason})
            continue
        batches.setdefault((o["payee_type"], str(o["payee_id"])), []).append(o)
    out = []
    for (ptype, payee), rows in sorted(batches.items()):
        total = sum((D(r["net_amount"]) for r in rows), ZERO)
        if total < minimum:
            for r in rows:
                skipped.append({"source_id": r["source_id"], "payee_type": ptype,
                                "reason": "below_minimum_payout_carried_over"})
            continue
        out.append({"payee_type": ptype, "payee_id": payee, "total": int(total),
                    "source_ids": [str(r["source_id"]) for r in rows], "count": len(rows)})
    return {"batches": out, "skipped": skipped, "next_run": next_run(params, now).isoformat()}


def batch_key(payee_type: str, payee_id: str, source_ids: list[str]) -> str:
    """Stable idempotency key: the same set of payables always yields the same key."""
    import hashlib
    h = hashlib.sha256("|".join(sorted(map(str, source_ids))).encode()).hexdigest()[:16]
    return f"payout:{payee_type}:{payee_id}:{h}"
