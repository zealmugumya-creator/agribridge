"""Run simulated marketplaces through the real money code and print the evidence.

    PYTHONPATH=. python scripts/simulate_finances.py

Exit code is non-zero if any check fails. Nothing here touches a database or a provider.
"""
import logging
import random
import sys
from decimal import Decimal

logging.disable(logging.CRITICAL)
from services.finance_sim import Sim  # noqa: E402

M = ("momo", "momo", "airtel", "card", "bank", "cash")
AMOUNTS = (8_000, 25_000, 60_000, 150_000, 420_000, 1_200_000)


def run(name, params, days, per_day, seed, refund_rate=0.06, fail_rate=0.15):
    rnd = random.Random(seed)
    s = Sim(params)
    for _ in range(days):
        for _ in range(rnd.randint(0, per_day)):
            o = s.place_order(farmer=rnd.choice(["f1", "f2", "f3", "f4", "f5"]), amount=rnd.choice(AMOUNTS) + rnd.randrange(999),
                              method=rnd.choice(M), transport_fee=rnd.choice([0, 0, 8_000, 20_000, 45_000]))
            if o is None:
                continue
            if rnd.random() < refund_rate:
                s.refund(o.id)
            else:
                s.deliver(o.id, hours_after=rnd.randint(1, 30))
        s.advance(days=1)
        if s.now.weekday() == 4:
            s.approve_all()
            s.bank.fail_next = 1 if rnd.random() < fail_rate else 0
            s.run_settlement(due=True)
    s.advance(days=3)
    s.approve_all()
    s.run_settlement(due=True)
    s.run_settlement(due=True)
    problems = s.verify()
    r = s.profit_report()
    d, c = s.led.total_debits_credits()
    orders = list(s.orders.values())
    over = [o for o in orders if o.charged != o.quoted_total]
    return {"name": name, "orders": len(orders), "journals": len(s.led.journals), "debits": d, "credits": c,
            "buyer_paid": sum((o.charged for o in orders), Decimal(0)), "profit": r["net_profit"],
            "reserves": r["reserves_total"], "owed": sum(r["liabilities"].values()), "transfers": len(s.bank.transfers),
            "failed_attempts": sum(1 for a in s.attempts if a["status"] == "failed"),
            "charged_more_than_quoted": len(over), "problems": problems}


def main():
    eager = {"settlement": {"mode": "per_order", "approval_required": False, "hold_days": 0, "min_payout_ugx": 0}}
    sched = {"settlement": {"mode": "scheduled", "frequency": "weekly", "weekday": 4, "hold_days": 1,
                            "approval_required": True, "min_payout_ugx": 5_000}}
    runs = [run("90 days, weekly batches, approval on", sched, 90, 8, 1),
            run("90 days, per_order mode (run on Fridays)", eager, 90, 8, 2),
            run("30 days, small-order fee and block policy",
                {**sched, "cost_recovery": {"small_order_threshold_ugx": 20_000, "small_order_fee_ugx": 800, "loss_policy": "block"}}, 30, 10, 3)]
    ok = True
    print(f"{'scenario':46} {'orders':>6} {'journals':>8} {'Dr = Cr':>8} {'transfers':>9} {'failed':>6} {'over-quote':>10} {'result':>7}")
    for r in runs:
        balanced = r["debits"] == r["credits"]
        good = balanced and not r["problems"] and r["charged_more_than_quoted"] == 0
        ok &= good
        print(f"{r['name']:46} {r['orders']:>6} {r['journals']:>8} {'yes' if balanced else 'NO':>8} {r['transfers']:>9} "
              f"{r['failed_attempts']:>6} {r['charged_more_than_quoted']:>10} {'PASS' if good else 'FAIL':>7}")
        print(f"   buyers paid UGX {int(r['buyer_paid']):,} | net profit {int(r['profit']):,} | reserves held {int(r['reserves']):,} | still owed to users {int(r['owed']):,}")
        for p in r["problems"][:5]:
            print("   PROBLEM:", p)
    sys.exit(0 if ok else 1)


main()
