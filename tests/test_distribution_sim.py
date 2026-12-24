"""End-to-end proof that money balances and nobody is charged more than they were quoted.

Every test runs the real ledger/fee/distribution code against SimLedger (a faithful copy of
post_journal) and an independent SimBank. `Sim.verify()` must return [] after each scenario.
"""
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from services import distribution as dist
from services import finance_reports as rep
from services import fees
from services.finance_sim import Sim

EAGER = {"settlement": {"mode": "per_order", "approval_required": False, "hold_days": 0, "min_payout_ugx": 0}}
MATURE = 10**6   # a farmer past the new-seller promotion


def eager(**over):
    p = {k: dict(v) for k, v in EAGER.items()}
    for k, v in over.items():
        p.setdefault(k, {}).update(v)
    return p


def mature(sim, farmer="f1"):
    sim.completed[farmer] = 99
    return sim


# ── 1. every payment method, with and without transport ───────────────────────
@pytest.mark.parametrize("method", ["momo", "airtel", "card", "bank", "cash"])
@pytest.mark.parametrize("transport", [0, 20_000])
def test_single_order_balances_for_every_method(method, transport):
    s = mature(Sim(eager()))
    o = s.place_order(amount=200_000, method=method, transport_fee=transport)
    s.deliver(o.id)
    s.run_settlement()
    assert s.verify() == []
    # buyer fee only where it can be collected online
    assert (o.plan.buyer_fee > 0) == (method in ("momo", "airtel", "card"))
    # nothing left owed once everything is paid out
    rpt = s.profit_report()
    assert all(v == 0 for v in rpt["liabilities"].values())


def test_worked_example_200k_momo_with_20k_transport():
    s = mature(Sim(eager()))
    o = s.place_order(amount=200_000, method="momo", transport_fee=20_000)
    p = o.plan
    assert p.buyer_total == 223_300                   # 200,000 + 3,300 fee + 20,000 transport
    assert (p.farmer_commission, p.farmer_net) == (10_000, 190_000)
    assert (p.transporter_levy, p.transporter_net) == (1_600, 18_400)
    assert p.income == 10_000 + 3_300 + 1_600
    # reserves come out of income: 2% + 1% of (commission + buyer fee) and 50% of the levy
    assert (p.refund_reserve, p.dispute_reserve, p.logistics_reserve) == (266, 133, 800)
    assert dist.conservation_check(p) == []
    s.deliver(o.id)
    s.run_settlement()
    assert s.verify() == []
    rpt = s.profit_report()
    # revenue recognised = income; reserves carved out; profit = income - reserves - expenses
    gross = p.income
    assert rpt["revenue_after_reserves"] == gross - p.reserves
    assert rpt["reserves_total"] == p.reserves
    assert rpt["net_profit"] == gross - p.reserves - rpt["expenses"]
    assert rpt["profit_before_reserves"] == gross - rpt["expenses"]


# ── 2. the buyer is charged exactly the quote; nobody pays more than the rules allow ──
def test_no_unexpected_charges_across_500_random_orders():
    rnd = random.Random(7)
    s = Sim(eager())
    ceiling = Decimal(str(s.params["guardrails"]["max_total_take_pct"]))
    for _ in range(500):
        amount = rnd.choice([1_000, 3_000, 7_500, 15_000, 40_000, 120_000, 480_000, 900_000, 2_500_000, 6_000_000])
        amount += rnd.randrange(0, 999)
        method = rnd.choice(["momo", "airtel", "card", "bank", "cash"])
        transport = rnd.choice([0, 0, 5_000, 15_000, 60_000, 400_000])
        f = rnd.choice(["f1", "f2", "f3"])
        o = s.place_order(farmer=f, amount=amount, method=method, transport_fee=transport)
        p = o.plan
        assert o.charged == o.quoted_total == p.buyer_total
        assert p.buyer_total == p.order_amount + p.buyer_fee + p.transport_fee   # no hidden line
        assert p.farmer_net + p.farmer_commission == p.order_amount
        assert p.transporter_net + p.transporter_levy == p.transport_fee
        assert p.farmer_commission + p.buyer_fee <= p.order_amount * ceiling / 100 + 1
        assert p.farmer_commission <= 45_000 and p.buyer_fee <= 12_000 and p.transporter_levy <= 8_000
        assert p.transporter_net >= p.transport_fee * Decimal("0.92") - 1 if p.transport_fee else True
        if method in ("cash", "bank"):
            assert p.buyer_fee == 0
        s.deliver(o.id)
    s.run_settlement()
    assert s.verify() == []
    assert not s.led.refused


# ── 3. settlement: schedule, approval, hold, minimum, batching ────────────────
def test_scheduled_settlement_waits_for_the_run_and_batches_into_one_transfer():
    s = mature(Sim({"settlement": {"mode": "scheduled", "frequency": "weekly", "weekday": 4, "hold_days": 1,
                                   "approval_required": False, "min_payout_ugx": 5_000}}))
    ids = []
    for _ in range(10):
        o = s.place_order(amount=80_000, method="momo")
        s.deliver(o.id)
        ids.append(o.id)
    plan, res = s.run_settlement(due=False)                # not a run day
    assert res == [] and all(x["reason"] in ("waiting_for_scheduled_run", "inside_hold_period") for x in plan["skipped"])
    s.advance(days=4)                                       # Friday 06:00 UTC
    plan, res = s.run_settlement(due=True)
    assert len(res) == 1 and res[0]["status"] == "successful"
    assert len(s.bank.transfers) == 1                       # ten farmer payouts, ONE transfer
    batched_fee = res[0]["fee"]
    per_order_fee = sum((fees.payout_cost(fees.DEFAULT_GATEWAY_COSTS["mtn_momo"], o.plan.farmer_net, 1)
                         for o in s.orders.values()), Decimal(0))
    assert batched_fee < per_order_fee                      # batching genuinely saves money
    assert s.verify() == []


def test_approval_and_hold_period_are_respected():
    s = mature(Sim({"settlement": {"mode": "per_order", "approval_required": True, "hold_days": 2,
                                   "min_payout_ugx": 0}}))
    o = s.place_order(amount=100_000)
    s.deliver(o.id)
    plan, res = s.run_settlement()
    assert res == [] and plan["skipped"][0]["reason"] == "awaiting_approval"
    s.approve_all()
    plan, res = s.run_settlement()
    assert res == [] and plan["skipped"][0]["reason"] == "inside_hold_period"
    s.advance(days=2, minutes=1)
    plan, res = s.run_settlement()
    assert len(res) == 1 and res[0]["status"] == "successful"
    assert s.verify() == []


def test_small_balances_carry_over_instead_of_paying_a_fee_for_nothing():
    s = mature(Sim(eager(settlement={"min_payout_ugx": 50_000})))
    o = s.place_order(amount=20_000)
    s.deliver(o.id)
    plan, res = s.run_settlement()
    assert res == [] and plan["skipped"][0]["reason"] == "below_minimum_payout_carried_over"
    o2 = s.place_order(amount=40_000)
    s.deliver(o2.id)
    plan, res = s.run_settlement()
    assert len(res) == 1 and res[0]["total"] == o.plan.farmer_net + o2.plan.farmer_net
    assert s.verify() == []


# ── 4. no duplicate payouts, failure and retry ────────────────────────────────
def test_running_settlement_repeatedly_never_pays_twice():
    s = mature(Sim(eager()))
    o = s.place_order(amount=150_000, transport_fee=10_000)
    s.deliver(o.id)
    s.run_settlement()
    sent_after_first = s.bank.sent
    journals_after_first = len(s.led.journals)
    for _ in range(5):
        plan, res = s.run_settlement()
        assert res == []
        assert all(x["reason"] in ("not_pending", "already_has_a_payout_in_progress_or_paid") for x in plan["skipped"])
    assert s.bank.sent == sent_after_first and len(s.led.journals) == journals_after_first
    assert s.verify() == []


def test_failed_transfer_posts_nothing_and_retry_pays_once():
    s = mature(Sim(eager()))
    o = s.place_order(amount=150_000)
    s.deliver(o.id)
    s.bank.fail_next = 1
    before = len(s.led.journals)
    plan, res = s.run_settlement()
    assert res[0]["status"] == "failed"
    assert len(s.led.journals) == before                    # no settlement journal for a failed transfer
    assert o.farmer_payout["status"] == "pending" and s.bank.sent == 0
    assert [a["status"] for a in s.attempts] == ["failed"]
    plan, res = s.run_settlement()                          # retry creates a NEW attempt
    assert res[0]["status"] == "successful"
    assert [a["status"] for a in s.attempts] == ["failed", "successful"]
    assert s.verify() == []
    assert s.bank.sent == o.plan.farmer_net                 # paid exactly once


def test_payout_state_machine_rejects_illegal_moves():
    assert dist.can_transition("pending", "processing") and dist.can_transition("processing", "successful")
    assert dist.can_transition("processing", "failed") and dist.can_transition("failed", "pending")
    assert not dist.can_transition("successful", "pending")
    assert not dist.can_transition("successful", "failed")
    assert not dist.can_transition("pending", "successful")   # cannot skip processing


def test_replaying_a_journal_is_idempotent():
    s = mature(Sim(eager()))
    o = s.place_order(amount=100_000)
    n = len(s.led.journals)
    from services import ledger
    again = ledger.post_verified_payment(s.led, tx_ref=o.ref, orders=[{"id": o.id, "total_amount": 100_000, "status": "pending"}],
                                         received=o.charged, provider="momo")
    assert again.ok and len(s.led.journals) == n
    assert s.verify() == []


# ── 5. refunds ────────────────────────────────────────────────────────────────
def test_refund_before_payout_returns_everything_and_balances():
    s = mature(Sim(eager()))
    o = s.place_order(amount=200_000, method="momo", transport_fee=20_000)
    s.refund(o.id)
    assert s.verify() == []
    b = s.led.balances()
    assert b["FARMER_PAYABLE"] == 0 and b["TRANSPORTER_PAYABLE"] == 0 and b["CUSTOMER_REFUND_PAYABLE"] == 0
    assert b["BUYER_FEE_HELD"] == 0 and b["BUYER_FEE_REVENUE"] == 0
    # the buyer got back exactly what they paid; the only loss is the provider's collection fee
    assert s.bank.sent == o.charged
    assert s.profit_report()["net_profit"] == -s.bank.fees


def test_refund_after_payout_is_funded_from_reserve_then_booked_as_loss():
    s = mature(Sim(eager()))
    first = s.place_order(amount=500_000, method="momo")
    s.deliver(first.id)
    s.run_settlement()
    reserve_before = s.led.balance("REFUND_RESERVE")
    assert reserve_before > 0
    s.refund(first.id)
    assert s.verify() == []
    b = s.led.balances()
    assert b["REFUND_RESERVE"] == 0                         # used up first
    assert b["REFUND_LOSS_EXPENSE"] == first.plan.order_amount + first.plan.buyer_fee - reserve_before
    assert s.profit_report()["net_profit"] < 0              # platform bears it, not a farmer or buyer


# ── 6. reserves are not profit ────────────────────────────────────────────────
def test_reserves_never_count_as_profit_until_released():
    s = mature(Sim(eager()))
    for _ in range(20):
        o = s.place_order(amount=300_000, method="momo", transport_fee=15_000)
        s.deliver(o.id)
    s.run_settlement()
    r = s.profit_report()
    assert r["reserves_total"] > 0
    assert r["net_profit"] == r["profit_before_reserves"] - r["reserves_total"]
    held = s.led.balance("DISPUTE_RESERVE")
    s._post("release:1", "reserve_release", dist.reserve_release_lines("DISPUTE_RESERVE", held))
    r2 = s.profit_report()
    assert r2["net_profit"] == r["net_profit"] + held       # only an explicit release adds to profit
    assert s.verify() == []


# ── 7. cost recovery ──────────────────────────────────────────────────────────
def test_projected_loss_is_flagged_before_the_buyer_pays():
    p = dist.plan_order(fees.DEFAULT_PARAMS, 5_000, payment_method="momo")
    assert p.verdict == "projected_loss" and p.allowed and "projected loss" in p.reasons[0]
    big = dist.plan_order(fees.DEFAULT_PARAMS, 400_000, payment_method="momo")
    assert big.verdict == "ok"


def test_block_policy_and_minimum_order_stop_unprofitable_orders():
    s = Sim(eager(cost_recovery={"loss_policy": "block"}))
    mature(s)
    assert s.place_order(amount=5_000, method="momo") is None and s.blocked
    s2 = mature(Sim(eager(cost_recovery={"min_order_ugx": 10_000})))
    assert s2.place_order(amount=9_000) is None and "minimum order" in s2.blocked[0]["reasons"][0]
    assert s2.place_order(amount=10_000) is not None


def test_small_order_fee_recovers_cost_but_never_breaks_the_ceiling():
    base = dist.plan_order(fees.DEFAULT_PARAMS, 8_000, payment_method="momo")
    cr = {"cost_recovery": {"small_order_threshold_ugx": 20_000, "small_order_fee_ugx": 800}}
    lifted = dist.plan_order(cr, 8_000, payment_method="momo")
    assert lifted.buyer_fee > base.buyer_fee and "small_order_fee_applied" in lifted.waived
    assert lifted.profit_before_reserves > base.profit_before_reserves
    assert lifted.farmer_commission + lifted.buyer_fee <= 8_000 * 12 / 100 + 1       # ceiling still holds
    # larger orders are untouched
    assert dist.plan_order(cr, 50_000, payment_method="momo").buyer_fee == dist.plan_order(fees.DEFAULT_PARAMS, 50_000, payment_method="momo").buyer_fee


def test_payment_methods_have_different_costs():
    costs = {m: dist.plan_order(fees.DEFAULT_PARAMS, 100_000, payment_method=m).collection_cost
             for m in ("momo", "card", "cash", "bank")}
    assert costs["cash"] == 0 and costs["bank"] == 0 and costs["card"] > costs["momo"] > 0


# ── 8. reports ────────────────────────────────────────────────────────────────
def test_reports_reconcile_with_the_ledger_and_split_profit_by_method():
    s = Sim(eager())
    mature(s)
    start = s.now
    for m in ("momo", "momo", "airtel", "card", "cash", "bank"):
        o = s.place_order(amount=120_000, method=m, transport_fee=10_000)
        s.deliver(o.id)
        s.advance(hours=7)
    s.run_settlement()
    refund_me = s.place_order(amount=60_000, method="momo")
    s.refund(refund_me.id)
    assert s.verify() == []
    js = s.report_journals()
    total = rep.period_report(js, start - timedelta(days=1), s.now + timedelta(days=1))
    pr = s.profit_report()
    assert total["net_profit"] == pr["net_profit"]
    assert total["reserves_total"] == pr["reserves_total"]
    assert total["refunds_paid"] == refund_me.charged
    assert total["transaction_value"] == sum(o.charged for o in s.orders.values())
    assert total["liabilities_total"] == sum(pr["liabilities"].values())
    for gran in ("day", "week", "month"):
        parts = rep.series(js, gran)
        assert sum(p["net_profit"] for p in parts) == total["net_profit"]            # periods add up
        assert sum(p["transaction_value"] for p in parts) == total["transaction_value"]
    tp = rep.transaction_profitability(js, s.report_ctx())
    assert sum(r["profit"] for r in tp["by_transaction"]) + tp["unattributed_profit"] == total["net_profit"]
    assert set(tp["by_method"]) == {"momo", "airtel", "card", "cash", "bank"}
    assert tp["by_method"]["card"]["profit"] < tp["by_method"]["bank"]["profit"]


# ── 9. a long mixed run ───────────────────────────────────────────────────────
def test_three_month_mixed_simulation_stays_balanced():
    rnd = random.Random(2026)
    s = Sim({"settlement": {"mode": "scheduled", "frequency": "weekly", "weekday": 4, "hold_days": 1,
                            "approval_required": True, "min_payout_ugx": 5_000}})
    delivered = []
    for day in range(90):
        for _ in range(rnd.randint(0, 6)):
            o = s.place_order(farmer=rnd.choice(["f1", "f2", "f3", "f4"]),
                              amount=rnd.choice([8_000, 25_000, 60_000, 150_000, 420_000, 1_200_000]) + rnd.randrange(999),
                              method=rnd.choice(["momo", "momo", "airtel", "card", "bank", "cash"]),
                              transport_fee=rnd.choice([0, 0, 8_000, 20_000, 45_000]),
                              transporter=rnd.choice(["t1", "t2"]))
            if rnd.random() < 0.08:
                s.refund(o.id)
            else:
                s.deliver(o.id, hours_after=rnd.randint(1, 30))
                delivered.append(o.id)
        s.advance(days=1)
        if s.now.weekday() == 4:
            s.approve_all()
            if rnd.random() < 0.15:
                s.bank.fail_next = 1
            s.run_settlement(due=True)
    s.advance(days=3)
    s.approve_all()
    s.run_settlement(due=True)
    s.run_settlement(due=True)
    assert s.verify() == [], s.verify()
    assert not s.led.refused
    live = [(a["payee_type"], a["source_id"]) for a in s.attempts if a["status"] != "failed"]
    assert len(live) == len(set(live))


def test_audit_finding_existing_refund_route_leaves_payables_wrong():
    """Documents a gap in the CURRENT refund route (not changed here): it debits
    CUSTOMER_REFUND_PAYABLE, but a paid order that was not cancelled at receipt never credited
    that account, so it goes negative while FARMER_PAYABLE stays overstated."""
    from services import ledger
    s = mature(Sim(eager()))
    o = s.place_order(amount=100_000, method="momo")
    s._post("legacy-refund:" + o.id, "refund", [
        ledger._line("CUSTOMER_REFUND_PAYABLE", "debit", 100_000, "legacy refund"),
        ledger._line("PROVIDER_CLEARING", "credit", 100_000, "legacy refund")])
    b = s.led.balances()
    assert b["CUSTOMER_REFUND_PAYABLE"] < 0 and b["FARMER_PAYABLE"] == 100_000
    # the new flow (recognise first, then pay) leaves both at zero: see the refund tests above
