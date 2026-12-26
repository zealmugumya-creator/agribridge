"""Settlement service against a fake database that enforces the same payout rules as migration 0040."""
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

from services import fees
from services import settlement_service as ss

NOW = datetime(2026, 1, 9, 6, 0, tzinfo=UTC)   # a Friday
SCHED = {"id": "s1", "version": 1, "status": "active", "name": "t", "created_at": "2026-01-01T00:00:00+00:00",
         "effective_from": "2026-01-01T00:00:00+00:00", "superseded_at": None,
         "params": fees.merge_with_defaults({"settlement": {"mode": "scheduled", "frequency": "weekly", "weekday": 4,
                                                            "hold_days": 0, "min_payout_ugx": 5000,
                                                            "approval_required": True}})}
LIVE = ("pending", "processing", "successful")


class DB:
    def __init__(self, enabled=True):
        self.t = {"fee_settings": [{"id": 1, "engine_enabled": enabled}], "fee_schedules": [SCHED],
                  "payouts": [], "transporter_payouts": [], "payout_attempts": [], "ledger_journals": [],
                  "fee_snapshots": [], "orders": [], "ledger_account_balances": []}
        self.journals = {}

    @staticmethod
    def _match(r, filters):
        for k, v in (filters or {}).items():
            if v.startswith("eq."):
                if str(r.get(k)) != v[3:]:
                    return False
            elif v.startswith("in.("):
                if str(r.get(k)) not in v[4:-1].split(","):
                    return False
        return True

    def select(self, table, filters=None, limit=100):
        return [r for r in self.t.get(table, []) if self._match(r, filters)][:limit]

    def insert(self, table, row):
        if table == "payout_attempts":                       # the partial unique index
            if row["status"] in LIVE and any(a["payee_type"] == row["payee_type"] and a["source_id"] == row["source_id"]
                                             and a["status"] in LIVE for a in self.t[table]):
                return SimpleNamespace(ok=False, data=None, error="23505 duplicate key")
        r = {"id": f"{table}-{len(self.t[table]) + 1}", **row}
        if table == "transporter_payouts":
            r["net_amount"] = Decimal(r["gross_amount"]) - Decimal(r["levy_amount"])
        self.t[table].append(r)
        return SimpleNamespace(ok=True, data=[r], error="")

    def update_checked(self, table, patch, filters):
        rows = [r for r in self.t[table] if self._match(r, filters)]
        legal = {("pending", "processing"), ("processing", "successful"), ("processing", "failed"), ("failed", "pending")}
        for r in rows:
            if "status" in patch and patch["status"] != r["status"] and table == "payout_attempts":
                assert (r["status"], patch["status"]) in legal, "illegal transition"
            r.update(patch)
        return SimpleNamespace(ok=True, data=rows, error="")

    def rpc(self, fn, args):
        assert fn == "post_journal"
        if args["p_reference"] not in self.journals:
            self.journals[args["p_reference"]] = args
            self.t["ledger_journals"].append({"reference": args["p_reference"]})
        return SimpleNamespace(ok=True, data="j", error="")


def farmer_payout(db, pid, farmer="f1", net=100_000):
    db.t["payouts"].append({"id": pid, "farmer_id": farmer, "net_amount": net, "status": "pending",
                            "created_at": "2026-01-02T00:00:00+00:00"})


def test_run_waits_for_approval_then_batches_one_transfer_per_person():
    db = DB()
    for i in range(3):
        farmer_payout(db, f"p{i}")
    plan = ss.run(db, now=NOW, dry_run=True, due=True)
    assert plan["batches"] == [] and {s["reason"] for s in plan["skipped"]} == {"awaiting_approval"}
    for i in range(3):
        assert ss.approve(db, payee_type="farmer", source_id=f"p{i}", payee_id="f1", amount=100_000, actor="a1")["ok"]
    res = ss.run(db, now=NOW, dry_run=False, due=True)
    assert len(res["started"]) == 1 and res["started"][0]["count"] == 3 and res["started"][0]["total"] == 300_000
    assert {a["status"] for a in db.t["payout_attempts"]} == {"processing"}
    # a second run cannot start them again
    again = ss.run(db, now=NOW, dry_run=False, due=True)
    assert again["started"] == []


def test_approving_twice_creates_one_attempt():
    db = DB()
    farmer_payout(db, "p1")
    a = ss.approve(db, payee_type="farmer", source_id="p1", payee_id="f1", amount=100_000, actor="a1")
    b = ss.approve(db, payee_type="farmer", source_id="p1", payee_id="f1", amount=100_000, actor="a1")
    assert a["already"] is False and b["already"] is True and len(db.t["payout_attempts"]) == 1


def test_confirm_settles_each_payout_once_and_books_one_transfer_fee():
    db = DB()
    for i in range(2):
        farmer_payout(db, f"p{i}")
        ss.approve(db, payee_type="farmer", source_id=f"p{i}", payee_id="f1", amount=100_000, actor="a1")
    key = ss.run(db, now=NOW, dry_run=False, due=True)["started"][0]["batch_key"]
    settled = []

    def settle(ptype, sid, provider, ref):
        settled.append(sid)
        return True, ""
    out = ss.confirm(db, batch_key=key, provider="mtn", provider_ref="TX9", provider_fee=1_000, settle=settle)
    assert out["ok"] and sorted(settled) == ["p0", "p1"]
    assert {a["status"] for a in db.t["payout_attempts"]} == {"successful"}
    fee_refs = [r for r in db.journals if r.startswith("gwfee:")]
    assert len(fee_refs) == 1                              # ONE fee for the whole batch
    again = ss.confirm(db, batch_key=key, provider="mtn", provider_ref="TX9", provider_fee=1_000, settle=settle)
    assert sorted(settled) == ["p0", "p1"]                 # nothing settled a second time
    assert len([r for r in db.journals if r.startswith("gwfee:")]) == 1 and again["failures"] == []


def test_failed_confirmation_leaves_attempt_processing_and_fail_requeues():
    db = DB()
    farmer_payout(db, "p1")
    ss.approve(db, payee_type="farmer", source_id="p1", payee_id="f1", amount=100_000, actor="a1")
    key = ss.run(db, now=NOW, dry_run=False, due=True)["started"][0]["batch_key"]
    out = ss.confirm(db, batch_key=key, provider="mtn", provider_ref="X", settle=lambda *a: (False, "ledger down"))
    assert not out["ok"] and db.t["payout_attempts"][0]["status"] == "processing"
    assert not [r for r in db.journals if r.startswith("gwfee:")]          # no fee booked for an unsettled batch
    assert ss.fail(db, batch_key=key, error="transfer rejected")["failed"] == 1
    assert db.t["payout_attempts"][0]["status"] == "failed"
    assert ss.requeue(db, attempt_id=db.t["payout_attempts"][0]["id"])["ok"]
    assert db.t["payout_attempts"][0]["status"] == "pending"


def test_engine_off_blocks_transporter_reserve_and_refund_steps():
    db = DB(enabled=False)
    assert ss.create_transporter_payout(db, delivery_id="d1", order_id="o1", transporter_id="t1",
                                        transport_fee=20_000, payment_ref="AB-1")["skipped"] == "engine_off"
    assert ss.post_reserves_for_payout(db, payout_id="p1", order_id="o1")["skipped"] == "engine_off"
    assert ss.recognise_refund(db, order_ref="AB-1", amount=1000, refund_id="r1")["skipped"] == "engine_off"
    assert db.journals == {}


def test_transporter_payout_needs_collected_fee_then_settles_with_levy_and_reserve():
    db = DB()
    skip = ss.create_transporter_payout(db, delivery_id="d1", order_id="o1", transporter_id="t1",
                                        transport_fee=20_000, payment_ref="AB-1")
    assert skip["skipped"] == "transport_fee_not_collected"
    db.t["ledger_journals"].append({"reference": "transporthold:AB-1"})
    made = ss.create_transporter_payout(db, delivery_id="d1", order_id="o1", transporter_id="t1",
                                        transport_fee=20_000, payment_ref="AB-1")
    assert made["ok"] and made["levy"] == 1_600
    assert ss.create_transporter_payout(db, delivery_id="d1", order_id="o1", transporter_id="t1",
                                        transport_fee=20_000, payment_ref="AB-1")["already"] is True
    row = db.t["transporter_payouts"][0]
    assert row["net_amount"] == 18_400
    ok, err = ss.settle_transporter(db, payout_id=row["id"], provider="mtn", provider_ref="T1", channel="PROVIDER_CLEARING")
    assert ok and row["status"] == "paid"
    lines = db.journals[f"tsettle:{row['id']}"]["p_lines"]
    assert sum(Decimal(ln["amount"]) for ln in lines if ln["side"] == "debit") == sum(Decimal(ln["amount"]) for ln in lines if ln["side"] == "credit")
    assert f"reserve:logistics:{row['id']}" in db.journals
    assert ss.settle_transporter(db, payout_id=row["id"], provider="mtn", provider_ref="T1", channel="PROVIDER_CLEARING") == (True, "")
    assert len([k for k in db.journals if k.startswith("tsettle:")]) == 1


def test_refund_recognition_moves_unpaid_money_and_uses_reserve_for_paid_money():
    db = DB()
    db.t["orders"] = [{"id": "o1", "payment_ref": "AB-1", "total_amount": 100_000},
                      {"id": "o2", "payment_ref": "AB-1", "total_amount": 50_000}]
    db.t["payouts"] = [{"id": "p1", "order_id": "o1", "status": "paid"}, {"id": "p2", "order_id": "o2", "status": "pending"}]
    db.t["ledger_account_balances"] = [{"code": "REFUND_RESERVE", "balance": 30_000}]
    out = ss.recognise_refund(db, order_ref="AB-1", amount=150_000, refund_id="r1")
    assert out["ok"] and out["from_payable"] == "50000.00" and out["from_reserve"] == "100000.00"
    rec = db.journals["refundrec:r1"]["p_lines"]
    assert {(ln["account"], ln["side"]) for ln in rec} == {("FARMER_PAYABLE", "debit"), ("CUSTOMER_REFUND_PAYABLE", "credit")}
    use = {(ln["account"], ln["side"]): Decimal(ln["amount"]) for ln in db.journals["refundfund:r1"]["p_lines"]}
    assert use[("REFUND_RESERVE", "debit")] == 30_000 and use[("REFUND_LOSS_EXPENSE", "debit")] == 70_000   # shortfall is a loss
    again = ss.recognise_refund(db, order_ref="AB-1", amount=150_000, refund_id="r1")
    assert len(db.journals) == 2 and again["ok"]                                 # idempotent
