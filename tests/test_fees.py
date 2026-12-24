# Copyright (C) 2026 zealmugumya-creator. All rights reserved.
"""Fee engine: arithmetic, fairness guardrails and change control."""
from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from services import fees

P = fees.DEFAULT_PARAMS
NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def test_default_schedule_is_valid():
    assert fees.validate_schedule(P) == []


def test_worked_example_200k_momo():
    q = fees.quote(P, 200_000, payment_method="momo", seller_completed_orders=50)
    assert q.seller_commission == 10_000          # 5%
    assert q.buyer_fee == 3_300                   # 1.5% + 300 flat
    assert q.seller_net == 190_000
    assert q.buyer_total == 203_300
    assert q.seller_commission + q.seller_net == q.order_amount


def test_progressive_bands_have_no_cliff():
    below = fees.quote(P, 499_999, seller_completed_orders=99).seller_commission
    above = fees.quote(P, 500_001, seller_completed_orders=99).seller_commission
    assert above >= below and above - below <= 2
    # 1,000,000 = 500k*5% + 500k*4%
    assert fees.quote(P, 1_000_000, seller_completed_orders=99).seller_commission == 45_000


def test_total_never_decreases_as_order_grows():
    prev = Decimal(0)
    for amt in range(1_000, 3_000_000, 7_919):
        q = fees.quote(P, amt, seller_completed_orders=99)
        assert q.seller_commission >= prev
        prev = q.seller_commission


def test_seller_cap_applies():
    q = fees.quote(P, 5_000_000, seller_completed_orders=99)
    assert q.seller_commission == 45_000 and "seller_commission" in q.capped


def test_new_seller_promotion_waives_commission_only():
    q = fees.quote(P, 100_000, seller_completed_orders=0)
    assert q.seller_commission == 0 and "new_seller_promotion" in q.waived
    assert q.buyer_fee > 0
    assert fees.quote(P, 100_000, seller_completed_orders=3).seller_commission == 5_000


def test_card_costs_buyer_more_cash_does_not():
    mom = fees.quote(P, 100_000, payment_method="momo").buyer_fee
    card = fees.quote(P, 100_000, payment_method="card").buyer_fee
    assert card == mom + 1_000


def test_tiny_order_respects_total_take_ceiling():
    q = fees.quote(P, 1_000, payment_method="card", seller_completed_orders=99)
    assert q.seller_commission + q.buyer_fee <= 120          # 12% of 1,000
    assert q.seller_net >= 880


def test_property_invariants_random_orders():
    rnd = random.Random(7)
    for _ in range(3000):
        amt = rnd.choice([rnd.randint(500, 50_000), rnd.randint(50_000, 5_000_000), rnd.randint(1, 40_000_000)])
        m = rnd.choice(["momo", "card", "cash", "bank"])
        q = fees.quote(P, amt, payment_method=m, seller_completed_orders=rnd.choice([0, 1, 10, 100]),
                       delivery_cost_ugx=rnd.choice([0, 0, 15_000]))
        assert q.seller_commission >= 0 and q.buyer_fee >= 0
        assert q.seller_commission + q.seller_net == q.order_amount
        assert q.seller_commission + q.buyer_fee <= q.order_amount * Decimal("0.12") + 1
        assert q.seller_net >= q.order_amount * Decimal("0.88") - 1


def test_validate_rejects_unfair_schedules():
    bad = copy.deepcopy(P)
    bad["seller_commission"]["bands"][0]["pct"] = 15
    assert any("above the seller limit" in p for p in fees.validate_schedule(bad))
    rising = copy.deepcopy(P)
    rising["seller_commission"]["bands"] = [{"from": 0, "pct": 4}, {"from": 100_000, "pct": 6}]
    assert any("must not rise" in p for p in fees.validate_schedule(rising))
    nofirst = copy.deepcopy(P)
    nofirst["seller_commission"]["bands"] = [{"from": 10, "pct": 5}]
    assert any("first band must start at 0" in p for p in fees.validate_schedule(nofirst))
    assert fees.validate_schedule({}) != []


def test_decrease_is_immediate():
    new = copy.deepcopy(P)
    new["seller_commission"]["bands"][0]["pct"] = 4.0
    v = fees.check_change(P, new, now=NOW, last_increase_at=NOW - timedelta(days=1))
    assert v.allowed and v.kind == "decrease" and v.earliest_effective == NOW


def test_small_increase_needs_notice():
    new = copy.deepcopy(P)
    new["seller_commission"]["bands"][0]["pct"] = 6.0
    v = fees.check_change(P, new, now=NOW)
    assert v.allowed and v.kind == "increase"
    assert v.earliest_effective == NOW + timedelta(days=14)


def test_large_increase_is_refused():
    new = copy.deepcopy(P)
    new["seller_commission"]["bands"][0]["pct"] = 9.0     # +3 points
    v = fees.check_change(P, new, now=NOW)
    assert not v.allowed and any("percentage points" in r for r in v.reasons)


def test_frequent_increase_is_refused():
    new = copy.deepcopy(P)
    new["seller_commission"]["bands"][0]["pct"] = 6.0
    v = fees.check_change(P, new, now=NOW, last_increase_at=NOW - timedelta(days=5))
    assert not v.allowed and any("raised recently" in r for r in v.reasons)


def test_new_draft_cannot_loosen_its_own_approval_limits():
    new = copy.deepcopy(P)
    new["seller_commission"]["bands"][0]["pct"] = 9.0
    new["change_control"]["max_step_pp"] = 50          # ignored: limits come from the old schedule
    assert not fees.check_change(P, new, now=NOW).allowed


def test_unit_economics_200k_and_minimum_order():
    e = fees.unit_economics(P, 200_000, payment_method="momo", seller_completed_orders=99)
    assert e.revenue == 13_300
    assert e.collection_cost == 3_050             # 1.5% of 203,300
    assert e.payout_cost == 2_280                 # 1.2% of 190,000 (>= 125,000 so percentage)
    assert e.sms_cost == 105
    assert e.contribution == 13_300 - 3_050 - 2_280 - 105
    small = fees.unit_economics(P, 5_000, payment_method="momo", seller_completed_orders=99)
    assert small.contribution < 0
    m = fees.minimum_profitable_order(P)
    assert m is not None and 5_000 < m < 50_000


def test_batching_payouts_lowers_cost():
    one = fees.unit_economics(P, 20_000, seller_completed_orders=99, variable={"orders_per_payout": 1})
    many = fees.unit_economics(P, 20_000, seller_completed_orders=99, variable={"orders_per_payout": 10})
    assert many.payout_cost < one.payout_cost


def test_split_whole_adds_up_exactly():
    parts = fees.split_whole(Decimal(1_001), [Decimal(1), Decimal(1), Decimal(1)])
    assert sum(parts) == 1_001 and max(parts) - min(parts) <= 1
    assert fees.split_whole(Decimal(0), [Decimal(1)]) == [Decimal(0)]


def test_simulate_and_break_even():
    orders = [{"amount": a, "payment_method": "momo", "seller_completed_orders": 99}
              for a in (20_000, 50_000, 200_000, 200_000, 1_000_000)]
    s = fees.simulate(P, orders, fixed_monthly_ugx=3_000_000, days=30)
    assert s["orders"] == 5 and s["contribution"] > 0
    assert s["break_even_orders_per_month"] and s["break_even_orders_per_day"]
    assert 0 < s["take_pct"] <= 12


def test_bad_input_raises():
    with pytest.raises(fees.FeeError):
        fees.quote(P, 0)
    with pytest.raises(fees.FeeError):
        fees.quote(P, "abc")


def test_logistics_levy_comes_from_driver_not_buyer():
    q = fees.quote(P, 100_000, delivery_cost_ugx=20_000)
    assert q.delivery_margin == 1_600                 # 8% of the transport fee
    assert q.driver_net == 18_400
    assert q.buyer_total == 100_000 + q.buyer_fee + 20_000   # buyer's delivery price unchanged
    big = fees.quote(P, 100_000, delivery_cost_ugx=500_000)
    assert big.delivery_margin == 8_000               # capped
    assert fees.quote(P, 100_000).driver_net == 0


def test_combined_burden_stays_light_on_a_typical_order():
    q = fees.quote(P, 200_000, seller_completed_orders=50)
    assert q.total_take_pct < Decimal("7")
