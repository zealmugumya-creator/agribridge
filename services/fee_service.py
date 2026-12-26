# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Database side of the fee engine: current schedule, order snapshots, fee journals.

Everything here takes a `db` (SupabaseClient-like: .select, .insert, .rpc) so it can be
tested with a fake. Nothing in this module runs unless the admin has switched the engine
on (`fee_settings.engine_enabled`), so merging it changes no behaviour by itself.

Accounting for the buyer service fee (all idempotent journal references):
  receipt      feehold:<payment_ref>     debit SUSPENSE_OVERPAYMENT  credit BUYER_FEE_HELD
  delivered    feeearn:<payout_id>       debit BUYER_FEE_HELD        credit BUYER_FEE_REVENUE
  cancelled    feerefund:<payment_ref>   debit BUYER_FEE_HELD        credit CUSTOMER_REFUND_PAYABLE
  provider fee gwfee:<ref>:<kind>        debit PROVIDER_FEE_EXPENSE  credit PROVIDER_CLEARING
The extra money the buyer paid reaches the ledger as an overpayment in the normal receipt
journal; `feehold` reclassifies exactly the quoted fee out of it. Seller commission keeps
its existing path (recognised in the settlement journal).
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from services import fees, finance, ledger
from services.logging import get_logger

log = get_logger(__name__)

ACCOUNT_BUYER_FEE_HELD = "BUYER_FEE_HELD"
ACCOUNT_BUYER_FEE_REVENUE = "BUYER_FEE_REVENUE"
ACCOUNT_PROVIDER_FEE_EXPENSE = "PROVIDER_FEE_EXPENSE"

PAYMENT_METHOD_ALIASES = {
    "momo": "momo", "mtn": "momo", "mtn_momo": "momo", "mtn_momo_direct": "momo",
    "airtel": "momo", "airtel_momo": "momo", "airtel_momo_direct": "momo",
    "flw_momo_mtn": "momo", "flw_momo_airtel": "momo",
    "card": "card", "pesapal": "card", "flutterwave": "card",
    "cash": "cash", "cod": "cash", "direct": "cash",
    "bank": "bank",
}


ONLINE_METHODS = ("momo", "card")


def method_key(raw) -> str:
    return PAYMENT_METHOD_ALIASES.get(str(raw or "").strip().lower(), "momo")


def _now() -> datetime:
    return datetime.now(UTC)


def _parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


# ── settings and schedules ───────────────────────────────────────────────────
def get_settings(db) -> dict:
    rows = db.select("fee_settings", {"id": "eq.1"}, limit=1)
    row = rows[0] if rows else {}
    return {
        "engine_enabled": bool(row.get("engine_enabled", False)),
        "sms_per_order_ugx": float(row.get("sms_per_order_ugx", 105) or 0),
        "orders_per_payout": int(row.get("orders_per_payout", 1) or 1),
    }


def get_gateway_costs(db) -> dict:
    rows = db.select("gateway_costs", None, limit=50)
    out = {}
    for r in rows or []:
        out[r["channel"]] = {k: float(r.get(k) or 0) for k in
                             ("collect_pct", "collect_flat", "payout_pct", "payout_flat", "payout_flat_below")}
    return out or fees.DEFAULT_GATEWAY_COSTS


def get_current_schedule(db, now: datetime | None = None) -> dict | None:
    """The schedule in force at `now`, or None."""
    now = now or _now()
    rows = db.select("fee_schedules", {"status": "in.(active,retired)", "order": "effective_from.desc",
                                       "effective_from": f"lte.{now.isoformat()}"}, limit=20)
    for r in rows or []:
        sup = _parse_ts(r.get("superseded_at"))
        if r.get("effective_from") and (sup is None or sup > now):
            return r
    return None


def last_increase_at(db) -> datetime | None:
    """When fees were last raised, from the change log (details recorded at activation)."""
    rows = db.select("fee_events", {"action": "eq.activated", "order": "at.desc"}, limit=50)
    for r in rows or []:
        if (r.get("detail") or {}).get("kind") == "increase":
            return _parse_ts(r.get("at"))
    return None


def fixed_monthly_costs(db) -> Decimal:
    total = Decimal(0)
    for r in db.select("platform_costs", {"active": "eq.true"}, limit=500) or []:
        amt = Decimal(str(r.get("amount_ugx") or 0))
        period = r.get("period")
        if period == "monthly":
            total += amt
        elif period == "annual":
            total += amt / 12
    return fees.whole(total)


# ── quote for a basket (buyer preview) ───────────────────────────────────────
def _seller_history(db, farmer_id) -> tuple[int | None, int | None]:
    if not farmer_id:
        return None, None
    done = db.select("orders", {"farmer_id": f"eq.{farmer_id}", "status": "eq.delivered", "select": "id"}, limit=1000)
    f = db.select("farmers", {"id": f"eq.{farmer_id}", "select": "created_at"}, limit=1)
    age = None
    created = _parse_ts((f[0] if f else {}).get("created_at"))
    if created:
        age = max(0, (_now() - created).days)
    return len(done or []), age


def quote_lines(db, lines: list[dict], payment_method: str, schedule: dict | None = None) -> dict:
    """Fee quote for a basket. `lines` = [{farmer_id, amount}]. Buyer fee is computed on the
    whole checkout once (a flat fee is charged once per checkout, not once per line), then
    spread over the lines so each order row carries its exact share."""
    schedule = schedule or get_current_schedule(db)
    if not schedule:
        return {"enabled": False}
    params = fees.merge_with_defaults(schedule["params"])
    method = method_key(payment_method)
    amounts = [fees.whole(fees.D(ln["amount"])) for ln in lines]
    total = sum(amounts, Decimal(0))
    whole_q = fees.quote(params, total, payment_method=method, seller_completed_orders=10**9)
    # Cash on delivery and bank transfer are not collected through the platform at
    # checkout, so no buyer fee is added there (it could not be collected or held).
    buyer_total_fee = whole_q.buyer_fee if method in ONLINE_METHODS else Decimal(0)
    buyer_parts = fees.split_whole(buyer_total_fee, amounts)
    rows = []
    for ln, amt, bpart in zip(lines, amounts, buyer_parts, strict=True):
        done, age = _seller_history(db, ln.get("farmer_id"))
        sq = fees.quote(params, amt, payment_method=method, seller_completed_orders=done, seller_age_days=age)
        rows.append({"farmer_id": ln.get("farmer_id"), "amount": int(amt),
                     "seller_commission": int(sq.seller_commission), "buyer_fee": int(bpart),
                     "waived": sq.waived, "capped": sq.capped})
    return {
        "enabled": True,
        "schedule_id": schedule["id"], "schedule_version": schedule.get("version"),
        "order_total": int(total), "buyer_fee": int(buyer_total_fee),
        "buyer_total": int(total + buyer_total_fee),
        "rows": rows, "capped": whole_q.capped,
    }


def public_quote(db, lines, payment_method) -> dict:
    """What the buyer is allowed to see: the fee and the total, never seller commissions."""
    settings = get_settings(db)
    if not settings["engine_enabled"]:
        return {"enabled": False}
    q = quote_lines(db, lines, payment_method)
    if not q.get("enabled"):
        return q
    return {"enabled": True, "order_total": q["order_total"], "buyer_fee": q["buyer_fee"],
            "buyer_total": q["buyer_total"], "schedule_version": q.get("schedule_version")}


# ── snapshots ────────────────────────────────────────────────────────────────
def snapshot_checkout(db, payment_ref: str, payment_method: str) -> dict:
    """Record the fee quoted on every order row of a checkout. Idempotent: an order that
    already has a snapshot keeps it. Returns {"ok", "buyer_fee", "rows"} or {"enabled": False}."""
    settings = get_settings(db)
    if not settings["engine_enabled"]:
        return {"enabled": False}
    schedule = get_current_schedule(db)
    if not schedule:
        return {"enabled": False, "reason": "no_active_schedule"}
    orders = db.select("orders", {"payment_ref": f"eq.{payment_ref}",
                                  "select": "id,farmer_id,total_amount,total_price,quantity_kg,price_per_kg"}, limit=50)
    if not orders:
        return {"enabled": True, "ok": False, "error": "no orders for this checkout"}
    existing = {r["order_id"] for r in db.select("fee_snapshots", {"payment_ref": f"eq.{payment_ref}"}, limit=100) or []}
    todo = [o for o in orders if o["id"] not in existing]
    if not todo:
        return {"enabled": True, "ok": True, "already": True}
    lines = [{"farmer_id": o.get("farmer_id"), "amount": finance.order_total(o)} for o in todo]
    q = quote_lines(db, lines, payment_method, schedule)
    rows = []
    for o, r in zip(todo, q["rows"], strict=True):
        rows.append({
            "order_id": o["id"], "payment_ref": payment_ref, "schedule_id": schedule["id"],
            "order_amount": r["amount"], "seller_commission": r["seller_commission"],
            "buyer_fee": r["buyer_fee"], "payment_method": method_key(payment_method),
            "detail": {"waived": r["waived"], "capped": r["capped"] + q.get("capped", []),
                       "schedule_version": schedule.get("version")},
        })
    res = db.insert("fee_snapshots", rows)
    if not getattr(res, "ok", False):
        log.error("fees.snapshot_failed", payment_ref=payment_ref, error=str(getattr(res, "error", ""))[:200])
        return {"enabled": True, "ok": False, "error": "snapshot failed"}
    return {"enabled": True, "ok": True, "buyer_fee": q["buyer_fee"], "rows": len(rows)}


def snapshot_buyer_fee_total(db, payment_ref: str) -> Decimal:
    rows = db.select("fee_snapshots", {"payment_ref": f"eq.{payment_ref}", "select": "buyer_fee"}, limit=100)
    return sum((Decimal(str(r.get("buyer_fee") or 0)) for r in rows or []), Decimal(0))


# ── journals ─────────────────────────────────────────────────────────────────
def _post(db, reference: str, kind: str, description: str, lines: list[dict],
          payment_ref=None, metadata=None, actor=None) -> dict:
    total_d = sum((Decimal(ln["amount"]) for ln in lines if ln["side"] == "debit"), Decimal(0))
    total_c = sum((Decimal(ln["amount"]) for ln in lines if ln["side"] == "credit"), Decimal(0))
    if total_d != total_c or total_d <= 0:
        return {"ok": False, "reference": reference, "error": "journal does not balance"}
    try:
        res = db.rpc("post_journal", {
            "p_reference": reference, "p_kind": kind, "p_description": description,
            "p_lines": lines, "p_payment_ref": payment_ref, "p_actor": actor,
            "p_metadata": metadata or {}, "p_currency": "UGX"})
    except Exception as exc:  # never break a payment over bookkeeping
        log.error("fees.journal_exception", reference=reference, error=type(exc).__name__)
        return {"ok": False, "reference": reference, "error": type(exc).__name__}
    if not getattr(res, "ok", False):
        err = str(getattr(res, "error", "") or "post failed")[:300]
        log.error("fees.journal_failed", reference=reference, error=err)
        return {"ok": False, "reference": reference, "error": err}
    return {"ok": True, "reference": reference}


def _amount(value) -> str:
    return f"{ledger.money(value):.2f}"


def post_fee_hold(db, payment_ref: str, buyer_fee, actor=None) -> dict:
    """At receipt: move the quoted fee out of the overpayment suspense into BUYER_FEE_HELD."""
    fee = ledger.money(buyer_fee)
    if fee <= 0:
        return {"ok": True, "skipped": "no buyer fee"}
    lines = [ledger._line(ledger.ACCOUNT_SUSPENSE_OVERPAYMENT, "debit", fee, "buyer service fee collected"),
             ledger._line(ACCOUNT_BUYER_FEE_HELD, "credit", fee, "held until delivery")]
    return _post(db, f"feehold:{payment_ref}", "buyer_fee_hold", f"Buyer fee held for {payment_ref}",
                 lines, payment_ref=None, metadata={"payment_ref": payment_ref, "buyer_fee": _amount(fee)}, actor=actor)


def post_fee_earned(db, payout_id: str, order_id: str, buyer_fee, actor=None) -> dict:
    """At settlement of a delivered order: the held fee becomes revenue."""
    fee = ledger.money(buyer_fee)
    if fee <= 0:
        return {"ok": True, "skipped": "no buyer fee"}
    lines = [ledger._line(ACCOUNT_BUYER_FEE_HELD, "debit", fee, "fee earned on delivery"),
             ledger._line(ACCOUNT_BUYER_FEE_REVENUE, "credit", fee, "buyer service fee")]
    return _post(db, f"feeearn:{payout_id}", "buyer_fee_earned", f"Buyer fee earned, payout {payout_id}",
                 lines, metadata={"payout_id": payout_id, "order_id": order_id, "buyer_fee": _amount(fee)}, actor=actor)


def post_fee_refund(db, payment_ref: str, order_id: str, buyer_fee, reason: str, actor=None) -> dict:
    """Order cancelled before delivery: the buyer's service fee goes back to them."""
    fee = ledger.money(buyer_fee)
    if fee <= 0:
        return {"ok": True, "skipped": "no buyer fee"}
    lines = [ledger._line(ACCOUNT_BUYER_FEE_HELD, "debit", fee, "fee returned to buyer"),
             ledger._line(ledger.ACCOUNT_CUSTOMER_REFUND_PAYABLE, "credit", fee, "owed back to buyer")]
    return _post(db, f"feerefund:{order_id}", "buyer_fee_refund", f"Buyer fee refund, order {order_id}",
                 lines, metadata={"payment_ref": payment_ref, "order_id": order_id,
                                  "buyer_fee": _amount(fee), "reason": str(reason)[:200]}, actor=actor)


def post_provider_fee(db, ref: str, kind: str, amount, provider: str, actor=None) -> dict:
    """Record an actual fee the payment provider charged us (from their statement)."""
    amt = ledger.money(amount)
    if amt <= 0:
        return {"ok": False, "error": "amount must be positive"}
    if kind not in ("collection", "payout", "other"):
        return {"ok": False, "error": "kind must be collection, payout or other"}
    lines = [ledger._line(ACCOUNT_PROVIDER_FEE_EXPENSE, "debit", amt, f"{provider} {kind} fee"),
             ledger._line(ledger.ACCOUNT_PROVIDER_CLEARING, "credit", amt, "deducted by provider")]
    return _post(db, f"gwfee:{ref}:{kind}", "provider_fee", f"{provider} {kind} fee for {ref}",
                 lines, metadata={"ref": ref, "kind": kind, "provider": provider, "amount": _amount(amt)}, actor=actor)


# ── reporting ────────────────────────────────────────────────────────────────
def schedule_economics_inputs(db) -> tuple[dict, dict, Decimal]:
    st = get_settings(db)
    variable = {"sms_per_order_ugx": st["sms_per_order_ugx"], "orders_per_payout": st["orders_per_payout"]}
    return get_gateway_costs(db), variable, fixed_monthly_costs(db)


def recent_paid_orders(db, days: int = 60, limit: int = 2000) -> list[dict]:
    """Historical orders shaped for fees.simulate (amount, payment method, seller history)."""
    since = datetime.fromtimestamp(_now().timestamp() - days * 86400, tz=UTC).isoformat()
    rows = db.select("orders", {"payment_status": "eq.paid", "created_at": f"gte.{since}",
                                "select": "id,farmer_id,total_amount,total_price,quantity_kg,price_per_kg,payment_method"},
                     limit=limit)
    out = []
    for r in rows or []:
        amt = finance.order_total(r)
        if amt > 0:
            out.append({"amount": amt, "payment_method": method_key(r.get("payment_method")),
                        "seller_completed_orders": 10**6})
    return out
