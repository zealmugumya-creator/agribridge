# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Financial reports computed from ledger journals only: pure functions, no database.

Input journals have the shape of ledger_journals joined to ledger_lines:
  {reference, kind, posted_at (datetime), payment_ref, metadata, lines:[{account, side, amount}]}

Definitions (the same ones the admin shows):
  transaction value  customer money received for orders (receipts)
  gross revenue      commission + buyer fees + logistics levy (+ released reserves)
  reserves set aside part of revenue moved into restricted balances; NOT profit
  net revenue        gross revenue less reserves set aside
  direct expenses    provider fees + refund losses + logistics expense
  net profit         net revenue less direct expenses
  liabilities        what we owe farmers, transporters, buyers (never profit)
"""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

ZERO = Decimal(0)
REVENUE = ("COMMISSION_REVENUE", "BUYER_FEE_REVENUE", "DELIVERY_REVENUE", "RESERVE_RELEASE_INCOME")
EXPENSE = ("PROVIDER_FEE_EXPENSE", "LOGISTICS_EXPENSE", "REFUND_LOSS_EXPENSE")
RESERVES = ("REFUND_RESERVE", "DISPUTE_RESERVE", "LOGISTICS_RESERVE")
LIABILITIES = ("FARMER_PAYABLE", "TRANSPORTER_PAYABLE", "CUSTOMER_REFUND_PAYABLE",
               "SUSPENSE_OVERPAYMENT", "BUYER_FEE_HELD")
CASH = ("PROVIDER_CLEARING", "COD_CASH_HELD")
RECEIPT_KINDS = ("customer_payment", "cod_collection", "cod_payment")


def _amt(v) -> Decimal:
    return Decimal(str(v))


def effects(journal: dict) -> dict[str, Decimal]:
    """Net movement per account, positive = the account's balance grows on its normal side
    for credit-normal accounts (liability/revenue) and shrinks for debit-normal ones; we
    report everything as credit minus debit and flip signs where a report needs it."""
    out: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for ln in journal.get("lines") or []:
        a = _amt(ln["amount"])
        out[ln["account"]] += a if ln["side"] == "credit" else -a
    return out


def period_report(journals: list[dict], start: datetime, end: datetime) -> dict:
    """One period [start, end). Flows come from journals inside it; balances are as of `end`."""
    flow: dict[str, Decimal] = defaultdict(lambda: ZERO)
    value = refunds = ZERO
    receipts = refund_count = 0
    balances: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for j in journals:
        at = j["posted_at"]
        eff = effects(j)
        if at < end:
            for acct, v in eff.items():
                balances[acct] += v
        if not (start <= at < end):
            continue
        for acct, v in eff.items():
            flow[acct] += v
        if j.get("kind") in RECEIPT_KINDS:
            value += sum((_amt(ln["amount"]) for ln in j["lines"] if ln["side"] == "debit"), ZERO)
            receipts += 1
        if j.get("kind") in ("customer_refund", "refund_payment"):
            refunds += sum((_amt(ln["amount"]) for ln in j["lines"] if ln["side"] == "debit"), ZERO)
            refund_count += 1
    gross_rev = sum((flow[a] for a in REVENUE), ZERO) + sum(
        (-_amt(ln["amount"]) for j in journals if start <= j["posted_at"] < end
         if j.get("kind") == "reserve_allocation" for ln in j["lines"]
         if ln["side"] == "debit" and ln["account"] in REVENUE), ZERO)
    set_aside = sum((flow[a] for a in RESERVES), ZERO)
    expenses = -sum((flow[a] for a in EXPENSE), ZERO)
    net_revenue = sum((flow[a] for a in REVENUE), ZERO)
    return {
        "start": start.isoformat(), "end": end.isoformat(),
        "transaction_value": int(value), "receipts": receipts,
        "gross_revenue": int(gross_rev),
        "reserves_set_aside": int(set_aside),
        "net_revenue": int(net_revenue),
        "direct_expenses": int(expenses),
        "expense_detail": {a: int(-flow[a]) for a in EXPENSE if flow[a]},
        "refunds_paid": int(refunds), "refund_count": refund_count,
        "net_profit": int(net_revenue - expenses),
        "liabilities": {a: int(balances[a]) for a in LIABILITIES},
        "liabilities_total": int(sum((balances[a] for a in LIABILITIES), ZERO)),
        "reserves": {a: int(balances[a]) for a in RESERVES},
        "reserves_total": int(sum((balances[a] for a in RESERVES), ZERO)),
        "cash": {a: int(-balances[a]) for a in CASH},
    }


def periods(first: datetime, last: datetime, granularity: str) -> list[tuple[datetime, datetime]]:
    """Calendar buckets covering first..last (UTC): day, week (Mon-Sun) or month."""
    first, last = first.astimezone(UTC), last.astimezone(UTC)
    cur = first.replace(hour=0, minute=0, second=0, microsecond=0)
    if granularity == "week":
        cur -= timedelta(days=cur.weekday())
    elif granularity == "month":
        cur = cur.replace(day=1)
    out = []
    while cur <= last:
        if granularity == "day":
            nxt = cur + timedelta(days=1)
        elif granularity == "week":
            nxt = cur + timedelta(days=7)
        elif granularity == "month":
            nxt = cur.replace(year=cur.year + (cur.month == 12), month=cur.month % 12 + 1)
        else:
            raise ValueError("granularity must be day, week or month")
        out.append((cur, nxt))
        cur = nxt
    return out


def series(journals: list[dict], granularity: str) -> list[dict]:
    if not journals:
        return []
    ts = [j["posted_at"] for j in journals]
    return [period_report(journals, a, b) for a, b in periods(min(ts), max(ts), granularity)]


# ── profitability by transaction and payment method ───────────────────────────
def _order_ref(j: dict, ctx: dict) -> str | None:
    ids = ctx.get("ids") or {}
    md = j.get("metadata") or {}
    for key in ("payment_ref", "ref", "payout_id", "order_id"):
        v = md.get(key) or (j.get("payment_ref") if key == "payment_ref" else None)
        if v and str(v) in ids:
            return ids[str(v)]
    for part in str(j.get("reference", "")).split(":"):
        if part in ids:
            return ids[part]
    return None


def transaction_profitability(journals: list[dict], ctx: dict) -> dict:
    """ctx = {"ids": {any id -> order_ref}, "methods": {order_ref -> method},
              "batches": {batch_key -> {payout_id: net}}} (built from orders, payouts, attempts).

    Payout-batch fees are shared between the payouts in the batch by their size."""
    rows: dict[str, dict] = {}

    def row(ref):
        return rows.setdefault(ref, {"order_ref": ref, "method": (ctx.get("methods") or {}).get(ref, "unknown"),
                                     "net_revenue": ZERO, "expenses": ZERO, "reserves": ZERO,
                                     "value": ZERO, "unattributed": False})
    unattributed = ZERO
    for j in journals:
        eff = effects(j)
        rev = sum((eff[a] for a in REVENUE if a in eff), ZERO)
        exp = -sum((eff[a] for a in EXPENSE if a in eff), ZERO)
        res = sum((eff[a] for a in RESERVES if a in eff), ZERO)
        val = sum((_amt(ln["amount"]) for ln in j["lines"] if ln["side"] == "debit"), ZERO) \
            if j.get("kind") in RECEIPT_KINDS else ZERO
        if not (rev or exp or res or val):
            continue
        batch = (ctx.get("batches") or {}).get((j.get("metadata") or {}).get("ref"))
        if batch and exp:
            from services import fees as _fees
            pids = list(batch)
            # largest-remainder split so the per-transaction shares add up to the fee exactly
            for pid, share in zip(pids, _fees.split_whole(exp, [batch[x] for x in pids]), strict=True):
                ref = (ctx.get("ids") or {}).get(str(pid))
                if ref:
                    row(ref)["expenses"] += share
            continue
        ref = _order_ref(j, ctx)
        if ref is None:
            unattributed += rev - exp
            continue
        r = row(ref)
        r["net_revenue"] += rev
        r["expenses"] += exp
        r["reserves"] += res
        r["value"] += val
    by_method: dict[str, dict] = {}
    for r in rows.values():
        r["profit"] = r["net_revenue"] - r["expenses"]
        m = by_method.setdefault(r["method"], {"orders": 0, "value": ZERO, "net_revenue": ZERO,
                                               "expenses": ZERO, "profit": ZERO, "loss_making": 0})
        m["orders"] += 1
        m["value"] += r["value"]
        m["net_revenue"] += r["net_revenue"]
        m["expenses"] += r["expenses"]
        m["profit"] += r["profit"]
        m["loss_making"] += 1 if r["profit"] < 0 else 0
    conv = lambda d: {k: (int(v.quantize(Decimal(1))) if isinstance(v, Decimal) else v) for k, v in d.items()}  # noqa: E731
    return {"by_transaction": sorted((conv(r) for r in rows.values()), key=lambda r: r["profit"]),
            "by_method": {k: conv(v) for k, v in by_method.items()},
            "unattributed_profit": int(unattributed)}
