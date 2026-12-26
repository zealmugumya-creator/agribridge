# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Database side of settlement, reserves and refunds. Dark unless the fee engine is on.

`db` is the Supabase client (select / insert / update_checked / rpc). The pure rules live in
services.distribution; the whole flow is proven offline in tests/test_distribution_sim.py and
exercised here against a fake database in tests/test_settlement_service.py.

Payout lifecycle (table payout_attempts, migration 0040):
    approve  -> attempt `pending` (approved)
    run      -> attempt `processing`, grouped so one person gets ONE transfer
    confirm  -> the existing settlement path posts the ledger journals, attempt `successful`
    fail     -> attempt `failed` (nothing was posted); requeue returns it to `pending`
No payout provider API is called: an operator sends the transfer, then confirms with the
provider reference. That is exactly how farmer payouts work today.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from services import distribution as dist
from services import fee_service, fees, ledger
from services.logging import get_logger

log = get_logger("settlement")
ZERO = Decimal(0)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def engine_on(db) -> bool:
    try:
        return bool(fee_service.get_settings(db).get("engine_enabled"))
    except Exception:  # noqa: BLE001  reading settings must never break money flows
        return False


def current_params(db) -> dict:
    sched = fee_service.get_current_schedule(db)
    return fees.merge_with_defaults(sched["params"] if sched else None)


def _parse(ts):
    if isinstance(ts, datetime):
        return ts
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return _now()


# ── approval and runs ─────────────────────────────────────────────────────────
def approve(db, *, payee_type: str, source_id: str, payee_id: str, amount, actor) -> dict:
    """Admin approves one payout. Creates its (pending) attempt; repeat calls are harmless."""
    if payee_type not in ("farmer", "transporter"):
        return {"ok": False, "error": "payee_type must be farmer or transporter"}
    amt = ledger.money(amount)
    if amt <= ZERO:
        return {"ok": False, "error": "nothing to pay"}
    live = db.select("payout_attempts", {"payee_type": f"eq.{payee_type}", "source_id": f"eq.{source_id}",
                                         "status": "in.(pending,processing,successful)"}, limit=1)
    if live:
        return {"ok": True, "already": True, "status": live[0].get("status")}
    res = db.insert("payout_attempts", {
        "payee_type": payee_type, "source_id": str(source_id), "payee_id": str(payee_id),
        "batch_key": f"queued:{source_id}", "amount": f"{amt:.2f}", "status": "pending",
        "approved_by": actor, "approved_at": _now().isoformat()})
    if not res.ok:
        # the unique index says someone else got there first: treat as already approved
        if "23505" in str(res.error) or "duplicate" in str(res.error).lower():
            return {"ok": True, "already": True}
        return {"ok": False, "error": res.error}
    return {"ok": True, "already": False}


def _obligations(db) -> list[dict]:
    out = []
    for r in db.select("payouts", {"status": "eq.pending"}, limit=2000) or []:
        out.append({"payee_type": "farmer", "payee_id": r.get("farmer_id"), "source_id": r.get("id"),
                    "net_amount": r.get("net_amount"), "status": "pending", "delivered_at": _parse(r.get("created_at"))})
    for r in db.select("transporter_payouts", {"status": "eq.pending"}, limit=2000) or []:
        out.append({"payee_type": "transporter", "payee_id": r.get("transporter_id"), "source_id": r.get("id"),
                    "net_amount": r.get("net_amount"), "status": "pending", "delivered_at": _parse(r.get("created_at"))})
    return out


def run(db, *, now: datetime | None = None, dry_run: bool = True, due: bool | None = None, actor=None) -> dict:
    """Plan what can be paid and, unless dry_run, move those attempts to `processing`."""
    now = now or _now()
    params = current_params(db)
    st = params["settlement"]
    attempts = db.select("payout_attempts", {"status": "in.(pending,processing,successful)"}, limit=5000) or []
    approved = {(a["payee_type"], str(a["source_id"])) for a in attempts if a["status"] == "pending" and a.get("approved_by")}
    live = {(a["payee_type"], str(a["source_id"])) for a in attempts if a["status"] in ("processing", "successful")}
    obligations = _obligations(db)
    need_approval = bool(st.get("approval_required", True))
    for o in obligations:
        o["approved"] = (not need_approval) or (o["payee_type"], str(o["source_id"])) in approved
    plan = dist.plan_settlements(params, obligations, now=now, live_keys=live, run_due=due)
    if dry_run:
        return {"ok": True, "dry_run": True, **plan}
    started = []
    for b in plan["batches"]:
        key = dist.batch_key(b["payee_type"], b["payee_id"], b["source_ids"])
        for sid in b["source_ids"]:
            existing = [a for a in attempts if a["payee_type"] == b["payee_type"] and str(a["source_id"]) == sid
                        and a["status"] == "pending"]
            if not existing:                      # approval not required: create the attempt now
                amt = next(o["net_amount"] for o in obligations
                           if o["payee_type"] == b["payee_type"] and str(o["source_id"]) == sid)
                r = db.insert("payout_attempts", {
                    "payee_type": b["payee_type"], "source_id": sid, "payee_id": str(b["payee_id"]),
                    "batch_key": key, "amount": f"{ledger.money(amt):.2f}", "status": "pending"})
                if not r.ok:
                    continue
            moved = db.update_checked("payout_attempts", {"status": "processing", "batch_key": key},
                                      {"payee_type": f"eq.{b['payee_type']}", "source_id": f"eq.{sid}",
                                       "status": "eq.pending"})
            if not moved.ok or not moved.data:
                continue
        started.append({**b, "batch_key": key})
    return {"ok": True, "dry_run": False, "started": started, "held_back": plan["skipped"],
            "next_run": plan["next_run"]}


def confirm(db, *, batch_key: str, provider: str, provider_ref: str, provider_fee=0, actor=None, settle) -> dict:
    """The operator has sent the transfer. `settle(payee_type, source_id, provider, ref)` posts the
    ledger journals through the existing, idempotent settlement path and returns (ok, error)."""
    rows = db.select("payout_attempts", {"batch_key": f"eq.{batch_key}", "status": "in.(processing,successful)"}, limit=500)
    if not rows:
        return {"ok": False, "error": "no processing attempts for this batch", "code": "batch_not_found"}
    results, failures = [], []
    for a in rows:
        if a["status"] == "successful":
            results.append({"source_id": a["source_id"], "status": "successful", "already": True})
            continue
        ok, err = settle(a["payee_type"], str(a["source_id"]), provider, provider_ref)
        if not ok:
            failures.append({"source_id": a["source_id"], "error": err})
            continue
        upd = db.update_checked("payout_attempts", {"status": "successful", "provider": provider,
                                                    "provider_ref": provider_ref},
                                {"id": f"eq.{a['id']}", "status": "eq.processing"})
        results.append({"source_id": a["source_id"], "status": "successful" if upd.ok else "update_failed"})
    fee_posted = None
    if not failures and ledger.money(provider_fee) > ZERO:
        fee_posted = fee_service.post_provider_fee(db, batch_key, "payout", provider_fee, provider, actor=actor)
    return {"ok": not failures, "settled": results, "failures": failures, "provider_fee": fee_posted}


def fail(db, *, batch_key: str, error: str) -> dict:
    """The transfer did not go through. Nothing was posted, so the payouts simply stay payable."""
    upd = db.update_checked("payout_attempts", {"status": "failed", "error": str(error)[:300]},
                            {"batch_key": f"eq.{batch_key}", "status": "eq.processing"})
    return {"ok": bool(upd.ok), "failed": len(upd.data or []) if upd.ok else 0, "error": None if upd.ok else upd.error}


def requeue(db, *, attempt_id: str) -> dict:
    upd = db.update_checked("payout_attempts", {"status": "pending", "error": None},
                            {"id": f"eq.{attempt_id}", "status": "eq.failed"})
    return {"ok": bool(upd.ok and upd.data), "error": None if (upd.ok and upd.data) else "not a failed attempt"}


# ── reserves ──────────────────────────────────────────────────────────────────
def post_reserves_for_payout(db, *, payout_id: str, order_id: str, actor=None) -> dict:
    """After a farmer payout settles: move part of the fee income into restricted reserves."""
    if not engine_on(db):
        return {"ok": True, "skipped": "engine_off"}
    snap = db.select("fee_snapshots", {"order_id": f"eq.{order_id}"}, limit=1)
    if not snap:
        return {"ok": True, "skipped": "no_fee_snapshot"}
    commission = ledger.money(snap[0].get("seller_commission"))
    buyer_fee = ledger.money(snap[0].get("buyer_fee"))
    alloc = dist.reserve_allocation(current_params(db), commission=commission, buyer_fee=buyer_fee, levy=0)
    if alloc["refund"] + alloc["dispute"] <= 0:
        return {"ok": True, "skipped": "nothing_to_reserve"}
    try:
        lines = dist.reserve_lines(commission=commission, buyer_fee=buyer_fee, levy=0, refund=alloc["refund"],
                                   dispute=alloc["dispute"], logistics=0)
    except ledger.LedgerError as exc:
        return {"ok": False, "error": str(exc)}
    return fee_service._post(db, f"reserve:fee:{payout_id}", "reserve_allocation",
                             f"Reserves for payout {payout_id}", lines,
                             metadata={"payout_id": payout_id, "order_id": order_id}, actor=actor)


def reserve_balance(db, code: str) -> Decimal:
    rows = db.select("ledger_account_balances", {"code": f"eq.{code}"}, limit=1)
    return ledger.money(rows[0].get("balance")) if rows else ZERO


# ── transporter payouts ───────────────────────────────────────────────────────
def create_transporter_payout(db, *, delivery_id: str, order_id: str, transporter_id: str,
                              transport_fee, payment_ref: str) -> dict:
    """Create what we owe a transporter. Only when the buyer's transport fee was really collected
    (journal `transporthold:<payment_ref>` exists); otherwise there is nothing to pay from."""
    if not engine_on(db):
        return {"ok": True, "skipped": "engine_off"}
    fee = fees.whole(fees.D(transport_fee, 0))
    if fee <= ZERO:
        return {"ok": True, "skipped": "no_transport_fee"}
    held = db.select("ledger_journals", {"reference": f"eq.transporthold:{payment_ref}"}, limit=1)
    if not held:
        return {"ok": True, "skipped": "transport_fee_not_collected"}
    if db.select("transporter_payouts", {"delivery_id": f"eq.{delivery_id}"}, limit=1):
        return {"ok": True, "already": True}
    params = current_params(db)
    levy = dist.transporter_levy(params, fee)
    pct = (levy * 100 / fee) if fee else ZERO
    r = db.insert("transporter_payouts", {
        "delivery_id": str(delivery_id), "order_id": str(order_id), "transporter_id": str(transporter_id),
        "gross_amount": f"{ledger.money(fee):.2f}", "levy_amount": f"{ledger.money(levy):.2f}",
        "levy_pct": f"{pct:.3f}", "status": "pending"})
    return {"ok": bool(r.ok), "error": None if r.ok else r.error, "levy": int(levy)}


def settle_transporter(db, *, payout_id: str, provider: str, provider_ref: str, channel: str, actor=None) -> tuple[bool, str]:
    """Post the transporter settlement and mark the payout paid. Idempotent on `tsettle:<id>`."""
    rows = db.select("transporter_payouts", {"id": f"eq.{payout_id}"}, limit=1)
    if not rows:
        return False, "transporter payout not found"
    row = rows[0]
    if row.get("status") == "paid":
        return True, ""
    if row.get("status") != "pending":
        return False, f"payout is {row.get('status')}"
    gross, levy = ledger.money(row["gross_amount"]), ledger.money(row["levy_amount"])
    try:
        lines = dist.transporter_settlement_lines(gross, levy, channel)
    except ledger.LedgerError as exc:
        return False, str(exc)
    r = fee_service._post(db, f"tsettle:{payout_id}", "transporter_settlement",
                          f"Transporter payout {payout_id}", lines,
                          metadata={"payout_id": payout_id, "provider": provider, "provider_ref": provider_ref}, actor=actor)
    if not r.get("ok"):
        return False, str(r.get("error"))
    params = current_params(db)
    lg = dist.reserve_allocation(params, commission=0, buyer_fee=0, levy=levy)["logistics"]
    if lg > ZERO:
        rl = fee_service._post(db, f"reserve:logistics:{payout_id}", "reserve_allocation",
                               f"Logistics reserve for {payout_id}",
                               dist.reserve_lines(commission=0, buyer_fee=0, levy=levy, refund=0, dispute=0, logistics=lg),
                               metadata={"payout_id": payout_id}, actor=actor)
        if not rl.get("ok"):
            log.error("settlement.logistics_reserve_failed", payout_id=payout_id, error=rl.get("error"))
    upd = db.update_checked("transporter_payouts", {"status": "paid", "paid_at": _now().isoformat()},
                            {"id": f"eq.{payout_id}", "status": "eq.pending"})
    return (True, "") if upd.ok else (False, "journal posted but status not updated; retry")


# ── refunds ───────────────────────────────────────────────────────────────────
def recognise_refund(db, *, order_ref: str, amount, refund_id: str, actor=None) -> dict:
    """Make the books ready for a refund (see distribution.refund_recognition_lines).

    Money not yet paid to farmers moves from FARMER_PAYABLE to the buyer-refund liability;
    money already paid is funded from the refund reserve, with any shortfall booked as a loss.
    Dark unless the fee engine is on; idempotent on the refund id."""
    if not engine_on(db):
        return {"ok": True, "skipped": "engine_off"}
    amt = ledger.money(amount)
    if amt <= ZERO:
        return {"ok": False, "error": "amount must be positive"}
    orders = db.select("orders", {"payment_ref": f"eq.{order_ref}"}, limit=200) or []
    unpaid = paid = ZERO
    for o in orders:
        total = ledger.money(o.get("total_amount") or o.get("total_price") or 0)
        pay = db.select("payouts", {"order_id": f"eq.{o['id']}"}, limit=1)
        if pay and pay[0].get("status") == "paid":
            paid += total
        else:
            unpaid += total
    from_payable = min(amt, unpaid)
    from_reserve = amt - from_payable
    out = {"ok": True, "from_payable": str(from_payable), "from_reserve": str(from_reserve)}
    if from_payable > ZERO:
        r = fee_service._post(db, f"refundrec:{refund_id}", "refund_recognition", f"Refund {refund_id} recognised",
                              dist.refund_recognition_lines(ledger.ACCOUNT_FARMER_PAYABLE, from_payable),
                              payment_ref=order_ref, metadata={"refund_id": refund_id}, actor=actor)
        out["ok"] = out["ok"] and r.get("ok", False)
    if from_reserve > ZERO:
        avail = reserve_balance(db, dist.ACCOUNT_REFUND_RESERVE)
        r = fee_service._post(db, f"refundfund:{refund_id}", "reserve_use", f"Refund {refund_id} funded from reserve",
                              dist.reserve_use_lines(dist.ACCOUNT_REFUND_RESERVE, from_reserve, avail),
                              payment_ref=order_ref, metadata={"refund_id": refund_id}, actor=actor)
        out["ok"] = out["ok"] and r.get("ok", False)
    return out
