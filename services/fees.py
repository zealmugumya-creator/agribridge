# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""AgriBridge fee engine: pure money rules, no database, no network.

What it does
  * quote()            fees for one order from a fee schedule (seller commission,
                       buyer service fee, optional delivery margin)
  * validate_schedule()  refuses schedules that would be unfair or malformed
  * check_change()     change control: how fast and how far fees may move
  * unit_economics()   what each order really leaves after gateway and SMS costs
  * minimum_profitable_order(), break_even_orders()

Fairness rules that this module enforces in code, not by convention:
  1. Progressive bands: a rate applies only to the slice of the order inside its
     band, so there is no cliff where a slightly larger order pays more in total
     than a much larger one.
  2. Hard ceiling on the combined take (`max_total_take_pct`). If the schedule
     would exceed it on a small order, the buyer's flat fee is cut first, then the
     seller's commission. A seller's net is never below (100 - max_total_take_pct)%
     of the order.
  3. Fees only ever rise in small, announced steps (`check_change`); they may fall
     at any time.
  4. Money is whole UGX, rounded half-up, and the lines always add up exactly:
     seller_net = gross - seller_commission.

All amounts are whole UGX held as Decimal. The database keeps the snapshot of what
was quoted, so changing a schedule never rewrites an existing order.
"""
from __future__ import annotations

import copy
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ZERO = Decimal(0)
HUNDRED = Decimal(100)

# Amounts the change-control test uses to compare an old and a new schedule.
REFERENCE_ORDERS = (5_000, 20_000, 50_000, 200_000, 1_000_000, 5_000_000)

DEFAULT_PARAMS: dict[str, Any] = {
    "currency": "UGX",
    "seller_commission": {
        # Progressive bands: `pct` applies to the part of the order at or above `from`
        # and below the next band.
        "bands": [
            {"from": 0, "pct": 5.0},
            {"from": 500_000, "pct": 4.0},
            {"from": 2_000_000, "pct": 3.0},
        ],
        "min_ugx": 0,
        "max_ugx": 45_000,
    },
    "buyer_service_fee": {
        "bands": [
            {"from": 0, "pct": 1.5},
            {"from": 2_000_000, "pct": 1.0},
        ],
        "flat_ugx": 300,
        "max_ugx": 12_000,
        # Extra percentage points per payment method (card collection costs more,
        # cash on delivery has no gateway cost).
        "method_pct_delta": {"card": 1.0, "cash": 0.0},
    },
    # Logistics levy: a share of the agreed transport fee, kept from the driver's
    # pay (the buyer's delivery price does NOT go up). It funds support, insurance
    # and dispute handling for deliveries.
    "delivery_margin": {"pct": 8.0, "max_ugx": 8_000},
    # Reserves are carved out of fee income into separate restricted balances. They are
    # NOT profit and never appear in the profit figure (see services/distribution.py).
    "reserves": {
        "refund_pct": 2.0,             # % of commission + buyer fee, held for refunds
        "dispute_pct": 1.0,            # % of commission + buyer fee, held for disputes
        "logistics_pct_of_levy": 50.0,  # % of the transporter levy, held for delivery incidents
    },
    # How and when money is paid out. Scheduled batches cost one transfer fee, not many.
    "settlement": {
        "mode": "scheduled",           # per_order | scheduled
        "frequency": "weekly",         # daily | weekly | monthly (scheduled mode)
        "weekday": 4,                  # 0=Mon .. 6=Sun (weekly)
        "month_day": 1,                # 1..28 (monthly)
        "hold_days": 1,                # days after delivery before money is released
        "min_payout_ugx": 5_000,       # smaller balances wait for the next run
        "approval_required": True,     # an admin must approve before money moves
        "auto_initiate": False,        # start eligible payouts without a click (needs approval off or pre-approved)
    },
    # Protect against orders that cost more to process than they earn, without raising
    # normal fees. All off (0) by default.
    "cost_recovery": {
        "min_order_ugx": 0,            # 0 = no minimum order
        "small_order_threshold_ugx": 0,  # orders below this carry the small-order fee
        "small_order_fee_ugx": 0,      # lifts the buyer fee up to this on small orders (still under the ceiling)
        "loss_policy": "flag",         # allow | flag | block  (what to do with projected-loss orders)
        "min_margin_ugx": 0,           # projected profit below this counts as low margin
    },
    "promotions": {
        # A new farmer sells their first N orders with no commission.
        "new_seller_free_orders": 3,
        "new_seller_free_days": 0,
    },
    "guardrails": {
        "max_seller_pct": 10.0,        # highest commission rate any band may have
        "max_buyer_pct": 5.0,          # highest buyer rate (excl. flat fee) any band may have
        "max_total_take_pct": 12.0,    # combined seller + buyer fees as % of order, always
    },
    "change_control": {
        "notice_days": 14,             # an increase takes effect no sooner than this
        "min_days_between_increases": 30,
        "max_step_pp": 1.5,            # largest rise in combined take, percentage points
    },
}


class FeeError(ValueError):
    """Raised for an invalid schedule or an unusable input."""


def D(value, default=None) -> Decimal:
    if value is None or value == "":
        if default is not None:
            return Decimal(str(default))
        raise FeeError("a number is required")
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise FeeError(f"not a number: {value!r}") from exc
    if not d.is_finite():
        raise FeeError(f"not a finite number: {value!r}")
    return d


def whole(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def _bands(spec: dict | None) -> list[tuple[Decimal, Decimal]]:
    raw = (spec or {}).get("bands") or []
    out = sorted(((D(b["from"]), D(b["pct"])) for b in raw), key=lambda x: x[0])
    return out


def _progressive(amount: Decimal, bands: list[tuple[Decimal, Decimal]]) -> Decimal:
    """Percentage fee where each band's rate applies only to its own slice."""
    if amount <= ZERO or not bands:
        return ZERO
    total = ZERO
    for i, (start, pct) in enumerate(bands):
        end = bands[i + 1][0] if i + 1 < len(bands) else None
        if amount <= start:
            break
        top = amount if end is None else min(amount, end)
        total += (top - start) * pct / HUNDRED
    return total


@dataclass
class Quote:
    order_amount: Decimal
    seller_commission: Decimal = ZERO
    buyer_fee: Decimal = ZERO
    delivery_margin: Decimal = ZERO
    seller_net: Decimal = ZERO
    driver_net: Decimal = ZERO           # transport fee less the logistics levy
    buyer_total: Decimal = ZERO          # what the buyer pays: order + buyer_fee (+ delivery)
    waived: list[str] = field(default_factory=list)
    capped: list[str] = field(default_factory=list)

    @property
    def platform_revenue(self) -> Decimal:
        return self.seller_commission + self.buyer_fee + self.delivery_margin

    @property
    def total_take_pct(self) -> Decimal:
        if self.order_amount <= ZERO:
            return ZERO
        return (self.seller_commission + self.buyer_fee) * HUNDRED / self.order_amount

    def as_dict(self) -> dict:
        return {
            "order_amount": int(self.order_amount),
            "seller_commission": int(self.seller_commission),
            "buyer_fee": int(self.buyer_fee),
            "delivery_margin": int(self.delivery_margin),
            "seller_net": int(self.seller_net),
            "driver_net": int(self.driver_net),
            "buyer_total": int(self.buyer_total),
            "total_take_pct": float(round(self.total_take_pct, 2)),
            "waived": list(self.waived),
            "capped": list(self.capped),
        }


def quote(params: dict, order_amount, *, payment_method: str = "momo",
          seller_completed_orders: int | None = None,
          seller_age_days: int | None = None,
          delivery_cost_ugx=0) -> Quote:
    """Fees for one order. Deterministic: same inputs, same answer."""
    amount = whole(D(order_amount))
    if amount <= ZERO:
        raise FeeError("order amount must be positive")
    p = params or {}
    q = Quote(order_amount=amount)

    # --- seller commission ------------------------------------------------
    sc = p.get("seller_commission") or {}
    seller = whole(_progressive(amount, _bands(sc)))
    if seller > ZERO:
        seller = max(seller, whole(D(sc.get("min_ugx"), 0)))
        cap = D(sc.get("max_ugx"), 0)
        if cap > ZERO and seller > cap:
            seller = whole(cap)
            q.capped.append("seller_commission")
    promo = p.get("promotions") or {}
    free_orders = int(D(promo.get("new_seller_free_orders"), 0))
    free_days = int(D(promo.get("new_seller_free_days"), 0))
    if seller > ZERO and (
        (free_orders > 0 and seller_completed_orders is not None
         and seller_completed_orders < free_orders)
        or (free_days > 0 and seller_age_days is not None and seller_age_days < free_days)
    ):
        seller = ZERO
        q.waived.append("new_seller_promotion")

    # --- buyer service fee -----------------------------------------------
    bf = p.get("buyer_service_fee") or {}
    bands = _bands(bf)
    delta = D((bf.get("method_pct_delta") or {}).get(str(payment_method).lower()), 0)
    buyer = _progressive(amount, bands)
    if delta and bands:
        buyer += amount * delta / HUNDRED
    buyer = whole(buyer) + whole(D(bf.get("flat_ugx"), 0))
    bcap = D(bf.get("max_ugx"), 0)
    if bcap > ZERO and buyer > bcap:
        buyer = whole(bcap)
        q.capped.append("buyer_fee")
    cr = p.get("cost_recovery") or {}
    sm_thr, sm_fee = D(cr.get("small_order_threshold_ugx"), 0), D(cr.get("small_order_fee_ugx"), 0)
    if sm_thr > ZERO and amount < sm_thr and buyer < sm_fee:
        buyer = whole(sm_fee)
        q.waived.append("small_order_fee_applied")   # informational: the buyer fee was lifted

    # --- combined ceiling: cut buyer's fee first, then seller's ------------
    ceiling = whole(amount * D((p.get("guardrails") or {}).get("max_total_take_pct"), 100) / HUNDRED)
    if seller + buyer > ceiling:
        over = seller + buyer - ceiling
        cut = min(buyer, over)
        buyer -= cut
        over -= cut
        if cut:
            q.capped.append("buyer_fee_total_take_ceiling")
        if over > ZERO:
            seller = max(ZERO, seller - over)
            q.capped.append("seller_commission_total_take_ceiling")

    # --- optional delivery margin (only when we arranged the driver) -------
    dm = p.get("delivery_margin") or {}
    dcost = D(delivery_cost_ugx, 0)
    margin = ZERO
    if dcost > ZERO:
        margin = whole(dcost * D(dm.get("pct"), 0) / HUNDRED)
        mcap = D(dm.get("max_ugx"), 0)
        if mcap > ZERO and margin > mcap:
            margin = whole(mcap)

    q.seller_commission = seller
    q.buyer_fee = buyer
    q.delivery_margin = margin
    q.seller_net = amount - seller
    q.driver_net = dcost - margin if dcost > ZERO else ZERO
    q.buyer_total = amount + buyer + (dcost if dcost > ZERO else ZERO)
    return q


def split_whole(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Share a whole-UGX total across rows so the parts add up exactly
    (largest-remainder method). Used to spread a checkout's buyer fee over its lines."""
    total = whole(total)
    s = sum(weights, ZERO)
    if not weights:
        return []
    if s <= ZERO or total <= ZERO:
        return [ZERO for _ in weights]
    raw = [total * w / s for w in weights]
    floors = [r.to_integral_value(rounding="ROUND_FLOOR") for r in raw]
    left = int(total - sum(floors, ZERO))
    order = sorted(range(len(weights)), key=lambda i: (raw[i] - floors[i]), reverse=True)
    for i in order[:left]:
        floors[i] += 1
    return floors


# ── schedule validation ──────────────────────────────────────────────────────
def validate_schedule(params: dict) -> list[str]:
    """Return a list of problems; an empty list means the schedule is acceptable."""
    problems: list[str] = []
    if not isinstance(params, dict):
        return ["schedule must be an object"]
    g = params.get("guardrails") or {}
    try:
        max_seller = D(g.get("max_seller_pct"))
        max_buyer = D(g.get("max_buyer_pct"))
        max_total = D(g.get("max_total_take_pct"))
    except FeeError:
        return ["guardrails.max_seller_pct, max_buyer_pct and max_total_take_pct are required"]
    if not (ZERO <= max_seller <= Decimal(25)):
        problems.append("max_seller_pct must be between 0 and 25")
    if not (ZERO <= max_buyer <= Decimal(10)):
        problems.append("max_buyer_pct must be between 0 and 10")
    if not (ZERO < max_total <= Decimal(25)):
        problems.append("max_total_take_pct must be above 0 and at most 25")

    for key, limit, label in (("seller_commission", max_seller, "seller"),
                              ("buyer_service_fee", max_buyer, "buyer")):
        spec = params.get(key)
        if not isinstance(spec, dict):
            problems.append(f"{key} is missing")
            continue
        try:
            bands = _bands(spec)
        except (KeyError, FeeError, TypeError):
            problems.append(f"{key}.bands must be a list of {{from, pct}}")
            continue
        if not bands:
            problems.append(f"{key} needs at least one band")
            continue
        if bands[0][0] != ZERO:
            problems.append(f"{key}: the first band must start at 0")
        if len({b[0] for b in bands}) != len(bands):
            problems.append(f"{key}: two bands start at the same amount")
        for _start, pct in bands:
            if pct < ZERO:
                problems.append(f"{key}: a band has a negative rate")
            if pct > limit:
                problems.append(f"{key}: {pct}% is above the {label} limit of {limit}%")
        # Larger orders should never pay a higher rate (progressive, not punitive).
        pcts = [b[1] for b in bands]
        if any(pcts[i + 1] > pcts[i] for i in range(len(pcts) - 1)):
            problems.append(f"{key}: rates must not rise as the order gets larger")
        for fld in ("min_ugx", "max_ugx", "flat_ugx"):
            if fld in spec:
                try:
                    if D(spec[fld]) < ZERO:
                        problems.append(f"{key}.{fld} cannot be negative")
                except FeeError:
                    problems.append(f"{key}.{fld} is not a number")
    problems.extend(validate_distribution(params))
    try:
        # Worst case on a small order: the engine's ceiling must hold.
        for amt in (1_000, 5_000, 20_000):
            q = quote(params, amt, payment_method="card")
            if q.seller_commission + q.buyer_fee > whole(Decimal(amt) * max_total / HUNDRED):
                problems.append(f"combined fees exceed {max_total}% on a UGX {amt:,} order")
                break
    except FeeError as exc:
        problems.append(str(exc))
    return problems


def validate_distribution(params: dict) -> list[str]:
    """Checks for the reserves, settlement and cost-recovery groups."""
    out: list[str] = []

    def num(group, key, lo, hi, label):
        try:
            v = D((params.get(group) or {}).get(key), 0)
        except FeeError:
            out.append(f"{group}.{key} is not a number")
            return None
        if not (Decimal(lo) <= v <= Decimal(hi)):
            out.append(f"{label} must be between {lo} and {hi}")
        return v

    r1 = num("reserves", "refund_pct", 0, 20, "refund reserve %")
    r2 = num("reserves", "dispute_pct", 0, 20, "dispute reserve %")
    num("reserves", "logistics_pct_of_levy", 0, 100, "logistics reserve % of levy")
    if r1 is not None and r2 is not None and r1 + r2 > Decimal(30):
        out.append("refund and dispute reserves together cannot take more than 30% of fee income")
    st = params.get("settlement") or {}
    if str(st.get("mode", "scheduled")) not in ("per_order", "scheduled"):
        out.append("settlement.mode must be per_order or scheduled")
    if str(st.get("frequency", "weekly")) not in ("daily", "weekly", "monthly"):
        out.append("settlement.frequency must be daily, weekly or monthly")
    num("settlement", "weekday", 0, 6, "settlement weekday")
    num("settlement", "month_day", 1, 28, "settlement month day")
    num("settlement", "hold_days", 0, 30, "hold days")
    num("settlement", "min_payout_ugx", 0, 1_000_000, "minimum payout")
    cr = params.get("cost_recovery") or {}
    if str(cr.get("loss_policy", "flag")) not in ("allow", "flag", "block"):
        out.append("cost_recovery.loss_policy must be allow, flag or block")
    num("cost_recovery", "min_order_ugx", 0, 1_000_000, "minimum order")
    num("cost_recovery", "small_order_threshold_ugx", 0, 1_000_000, "small-order threshold")
    num("cost_recovery", "small_order_fee_ugx", 0, 5_000, "small-order fee")
    num("cost_recovery", "min_margin_ugx", 0, 100_000, "minimum margin")
    return out


# ── change control ───────────────────────────────────────────────────────────
@dataclass
class ChangeVerdict:
    allowed: bool
    kind: str                     # "decrease" | "same" | "increase"
    step_pp: Decimal              # largest rise in combined take (percentage points)
    earliest_effective: datetime
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"allowed": self.allowed, "kind": self.kind, "step_pp": float(round(self.step_pp, 2)),
                "earliest_effective": self.earliest_effective.isoformat(), "reasons": self.reasons}


def _take_pp(params: dict, amount: int) -> Decimal:
    q = quote(params, amount, payment_method="momo")
    return q.total_take_pct


def check_change(old: dict | None, new: dict, *, now: datetime | None = None,
                 last_increase_at: datetime | None = None) -> ChangeVerdict:
    """May `new` replace `old`, and from when?

    Decreases are always allowed and immediate. An increase must be small
    (max_step_pp), announced (notice_days) and not too frequent
    (min_days_between_increases). The limits are read from the OLD schedule so a
    new draft cannot loosen the rules that govern its own approval."""
    now = now or datetime.now(UTC)
    problems = validate_schedule(new)
    if problems:
        return ChangeVerdict(False, "same", ZERO, now, problems)
    if old is None:
        return ChangeVerdict(True, "increase", ZERO, now, ["first schedule"])
    cc = (old.get("change_control") or DEFAULT_PARAMS["change_control"])
    worst_rise = ZERO
    any_rise = False
    any_fall = False
    for amt in REFERENCE_ORDERS:
        for method in ("momo", "card", "cash"):
            a = quote(old, amt, payment_method=method)
            b = quote(new, amt, payment_method=method)
            if (b.seller_commission + b.buyer_fee) > (a.seller_commission + a.buyer_fee):
                any_rise = True
                worst_rise = max(worst_rise, b.total_take_pct - a.total_take_pct)
            elif (b.seller_commission + b.buyer_fee) < (a.seller_commission + a.buyer_fee):
                any_fall = True
    if not any_rise:
        return ChangeVerdict(True, "decrease" if any_fall else "same", ZERO, now, [])
    reasons: list[str] = []
    notice = timedelta(days=int(D(cc.get("notice_days"), 14)))
    earliest = now + notice
    if worst_rise > D(cc.get("max_step_pp"), 1.5):
        reasons.append(f"the increase is {worst_rise:.2f} percentage points; the limit per change is "
                       f"{D(cc.get('max_step_pp'), 1.5)}")
    gap = timedelta(days=int(D(cc.get("min_days_between_increases"), 30)))
    if last_increase_at and now - last_increase_at < gap:
        nxt = last_increase_at + gap
        reasons.append(f"fees were raised recently; the next increase is allowed from {nxt.date()}")
        earliest = max(earliest, nxt + notice)
    return ChangeVerdict(not reasons, "increase", worst_rise, earliest, reasons)


# ── costs and unit economics ─────────────────────────────────────────────────
DEFAULT_GATEWAY_COSTS: dict[str, dict] = {
    # ESTIMATES to be replaced with contract rates. See docs/FEE_SYSTEM.md.
    "mtn_momo":    {"collect_pct": 1.5, "collect_flat": 0, "payout_pct": 1.2, "payout_flat": 1000,
                    "payout_flat_below": 125000},
    "airtel_momo": {"collect_pct": 1.5, "collect_flat": 0, "payout_pct": 1.2, "payout_flat": 1000,
                    "payout_flat_below": 125000},
    "flutterwave": {"collect_pct": 3.0, "collect_flat": 0, "payout_pct": 1.2, "payout_flat": 1000,
                    "payout_flat_below": 125000},
    "pesapal":     {"collect_pct": 3.0, "collect_flat": 0, "payout_pct": 1.2, "payout_flat": 1000,
                    "payout_flat_below": 125000},
    "card":        {"collect_pct": 3.0, "collect_flat": 0, "payout_pct": 1.2, "payout_flat": 1000,
                    "payout_flat_below": 125000},
    "cash":        {"collect_pct": 0.0, "collect_flat": 0, "payout_pct": 1.2, "payout_flat": 1000,
                    "payout_flat_below": 125000},
    "bank":        {"collect_pct": 0.0, "collect_flat": 0, "payout_pct": 1.2, "payout_flat": 1000,
                    "payout_flat_below": 125000},
}
DEFAULT_VARIABLE_COSTS = {"sms_per_order_ugx": 105, "orders_per_payout": 1}


def collection_cost(profile: dict, charged: Decimal) -> Decimal:
    return whole(charged * D(profile.get("collect_pct"), 0) / HUNDRED + D(profile.get("collect_flat"), 0))


def payout_cost(profile: dict, paid_out: Decimal, orders_per_payout: int = 1) -> Decimal:
    """Cost of sending a farmer's money, shared across the orders in one batch."""
    n = max(1, int(orders_per_payout))
    batch = paid_out * n
    below = D(profile.get("payout_flat_below"), 0)
    if below > ZERO and batch < below:
        total = D(profile.get("payout_flat"), 0)
    else:
        total = batch * D(profile.get("payout_pct"), 0) / HUNDRED
    return whole(total / n)


@dataclass
class Economics:
    quote: Quote
    revenue: Decimal
    collection_cost: Decimal
    payout_cost: Decimal
    sms_cost: Decimal

    @property
    def costs(self) -> Decimal:
        return self.collection_cost + self.payout_cost + self.sms_cost

    @property
    def contribution(self) -> Decimal:
        return self.revenue - self.costs

    @property
    def contribution_pct(self) -> Decimal:
        a = self.quote.order_amount
        return self.contribution * HUNDRED / a if a > ZERO else ZERO

    def as_dict(self) -> dict:
        return {**self.quote.as_dict(), "revenue": int(self.revenue),
                "collection_cost": int(self.collection_cost), "payout_cost": int(self.payout_cost),
                "sms_cost": int(self.sms_cost), "costs": int(self.costs),
                "contribution": int(self.contribution),
                "contribution_pct": float(round(self.contribution_pct, 2))}


def unit_economics(params: dict, order_amount, *, payment_method: str = "momo",
                   gateway: str | None = None, gateways: dict | None = None,
                   variable: dict | None = None, **quote_kwargs) -> Economics:
    gws = gateways or DEFAULT_GATEWAY_COSTS
    var = {**DEFAULT_VARIABLE_COSTS, **(variable or {})}
    gw = gws.get(gateway or {"momo": "mtn_momo"}.get(payment_method, payment_method)) or gws["card"]
    q = quote(params, order_amount, payment_method=payment_method, **quote_kwargs)
    charged = q.buyer_total
    coll = collection_cost(gw, charged) if payment_method != "cash" else ZERO
    pay = payout_cost(gw, q.seller_net, int(var["orders_per_payout"]))
    sms = whole(D(var["sms_per_order_ugx"]))
    return Economics(q, q.platform_revenue, coll, pay, sms)


def minimum_profitable_order(params: dict, *, payment_method: str = "momo",
                             gateways: dict | None = None, variable: dict | None = None,
                             limit: int = 2_000_000) -> int | None:
    """Smallest order (to the nearest 1,000 UGX) that leaves a non-negative contribution."""
    for amt in range(1_000, limit + 1, 1_000):
        try:
            e = unit_economics(params, amt, payment_method=payment_method, gateways=gateways,
                               variable=variable, seller_completed_orders=10**6)
        except FeeError:
            continue
        if e.contribution >= ZERO:
            return amt
    return None


def break_even_orders(fixed_monthly_ugx, avg_contribution_ugx) -> int | None:
    c = D(avg_contribution_ugx)
    if c <= ZERO:
        return None
    return int((D(fixed_monthly_ugx) / c).to_integral_value(rounding="ROUND_CEILING"))


def simulate(params: dict, orders: Iterable[dict], *, gateways: dict | None = None,
             variable: dict | None = None, fixed_monthly_ugx=0, days: int = 30) -> dict:
    """What would `params` have earned on these historical orders?

    Each order dict needs `amount` and optionally `payment_method`,
    `seller_completed_orders`. Returns totals plus who bears what."""
    rev = costs = gmv = seller_fees = buyer_fees = ZERO
    n = 0
    losing = 0
    for o in orders:
        try:
            e = unit_economics(params, o["amount"], payment_method=o.get("payment_method") or "momo",
                               gateways=gateways, variable=variable,
                               seller_completed_orders=o.get("seller_completed_orders"))
        except FeeError:
            continue
        n += 1
        gmv += e.quote.order_amount
        rev += e.revenue
        costs += e.costs
        seller_fees += e.quote.seller_commission
        buyer_fees += e.quote.buyer_fee
        if e.contribution < ZERO:
            losing += 1
    contribution = rev - costs
    per_order = contribution / n if n else ZERO
    monthly_orders = (Decimal(n) * Decimal(30) / Decimal(max(1, days))) if n else ZERO
    return {
        "orders": n, "gmv": int(gmv), "revenue": int(rev), "costs": int(costs),
        "contribution": int(contribution),
        "contribution_per_order": int(whole(per_order)),
        "take_pct": float(round(rev * HUNDRED / gmv, 2)) if gmv else 0.0,
        "seller_fees": int(seller_fees), "buyer_fees": int(buyer_fees),
        "seller_burden_pct": float(round(seller_fees * HUNDRED / gmv, 2)) if gmv else 0.0,
        "buyer_burden_pct": float(round(buyer_fees * HUNDRED / gmv, 2)) if gmv else 0.0,
        "orders_losing_money": losing,
        "monthly_orders_at_this_pace": int(whole(monthly_orders)),
        "break_even_orders_per_month": break_even_orders(fixed_monthly_ugx, per_order),
        "break_even_orders_per_day": (
            None if break_even_orders(fixed_monthly_ugx, per_order) is None
            else int((Decimal(break_even_orders(fixed_monthly_ugx, per_order)) / 30)
                     .to_integral_value(rounding="ROUND_CEILING"))),
        "fixed_monthly_ugx": int(D(fixed_monthly_ugx, 0)),
    }


def merge_with_defaults(params: dict | None) -> dict:
    out = copy.deepcopy(DEFAULT_PARAMS)
    for k, v in (params or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(copy.deepcopy(v))
        else:
            out[k] = copy.deepcopy(v)
    return out
