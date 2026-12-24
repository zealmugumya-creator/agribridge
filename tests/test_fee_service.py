# Copyright (C) 2026 zealmugumya-creator. All rights reserved.
"""Fee engine wiring: snapshots, journals, checkout amount, admin controls."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

import app as app_mod
from services import fee_service, fees, ledger

SCHED = {"id": "00000000-0000-0000-0000-0000000000a1", "version": 1, "status": "active",
         "params": fees.DEFAULT_PARAMS, "effective_from": "2026-01-01T00:00:00+00:00", "superseded_at": None}


class FakeDB:
    def __init__(self, enabled=True, schedule=SCHED, orders=None):
        self.tables = {
            "fee_settings": [{"id": 1, "engine_enabled": enabled, "sms_per_order_ugx": 105, "orders_per_payout": 1}],
            "fee_schedules": [schedule] if schedule else [],
            "orders": orders or [],
            "fee_snapshots": [], "farmers": [], "fee_events": [], "gateway_costs": [], "platform_costs": [],
        }
        self.journals = []

    def select(self, table, filters=None, limit=100):
        rows = list(self.tables.get(table, []))
        for k, v in (filters or {}).items():
            if isinstance(v, str) and v.startswith("eq."):
                rows = [r for r in rows if str(r.get(k)) == v[3:]]
        return rows[:limit]

    def insert(self, table, rows):
        rows = rows if isinstance(rows, list) else [rows]
        for r in rows:
            self.tables.setdefault(table, []).append({"id": f"id{len(self.tables[table])}", **r})
        return SimpleNamespace(ok=True, data=rows, error="")

    def rpc(self, fn, args):
        assert fn == "post_journal"
        self.journals.append(args)
        return SimpleNamespace(ok=True, data="journal-1", error="")


def _orders():
    return [{"id": "o1", "farmer_id": "f1", "buyer_id": "u1", "total_amount": 100000, "payment_ref": "AB-1"},
            {"id": "o2", "farmer_id": "f2", "buyer_id": "u1", "total_amount": 50000, "payment_ref": "AB-1"}]


def test_engine_off_does_nothing():
    db = FakeDB(enabled=False, orders=_orders())
    assert fee_service.snapshot_checkout(db, "AB-1", "momo") == {"enabled": False}
    assert db.tables["fee_snapshots"] == []
    assert fee_service.public_quote(db, [{"farmer_id": "f1", "amount": 100000}], "momo") == {"enabled": False}


def test_snapshot_checkout_spreads_one_buyer_fee_over_lines():
    db = FakeDB(orders=_orders())
    res = fee_service.snapshot_checkout(db, "AB-1", "momo")
    assert res["ok"] and res["rows"] == 2
    snaps = db.tables["fee_snapshots"]
    # one checkout of 150,000: 1.5% + 300 flat = 2,550, charged once
    assert res["buyer_fee"] == 2_550 and sum(s["buyer_fee"] for s in snaps) == 2_550
    # f1/f2 are new sellers (no history): promotion waives commission
    assert all(s["seller_commission"] == 0 for s in snaps)
    assert fee_service.snapshot_buyer_fee_total(db, "AB-1") == Decimal(2_550)


def test_snapshot_is_idempotent():
    db = FakeDB(orders=_orders())
    fee_service.snapshot_checkout(db, "AB-1", "momo")
    again = fee_service.snapshot_checkout(db, "AB-1", "momo")
    assert again.get("already") and len(db.tables["fee_snapshots"]) == 2


def test_cash_and_bank_orders_carry_no_buyer_fee():
    for m in ("cash", "bank"):
        db = FakeDB(orders=_orders())
        res = fee_service.snapshot_checkout(db, "AB-1", m)
        assert res["buyer_fee"] == 0


def test_public_quote_hides_seller_commission():
    db = FakeDB()
    q = fee_service.public_quote(db, [{"farmer_id": "f1", "amount": 200000}], "momo")
    assert q["buyer_fee"] == 3_300 and q["buyer_total"] == 203_300
    assert "seller_commission" not in q and "rows" not in q


def test_fee_journals_balance_and_use_stable_references():
    db = FakeDB()
    assert fee_service.post_fee_hold(db, "AB-1", 3300)["ok"]
    assert fee_service.post_fee_earned(db, "P1", "o1", 3300)["ok"]
    assert fee_service.post_fee_refund(db, "AB-1", "o1", 3300, "cancelled")["ok"]
    assert fee_service.post_provider_fee(db, "AB-1", "collection", 3065, "mtn_momo")["ok"]
    refs = [j["p_reference"] for j in db.journals]
    assert refs == ["feehold:AB-1", "feeearn:P1", "feerefund:o1", "gwfee:AB-1:collection"]
    for j in db.journals:
        d = sum(Decimal(l["amount"]) for l in j["p_lines"] if l["side"] == "debit")
        c = sum(Decimal(l["amount"]) for l in j["p_lines"] if l["side"] == "credit")
        assert d == c > 0


def test_zero_fee_posts_nothing_and_bad_provider_fee_rejected():
    db = FakeDB()
    assert fee_service.post_fee_hold(db, "AB-1", 0).get("skipped")
    assert db.journals == []
    assert not fee_service.post_provider_fee(db, "x", "weird", 10, "mtn")["ok"]
    assert not fee_service.post_provider_fee(db, "x", "payout", 0, "mtn")["ok"]


def test_current_schedule_respects_effective_date_and_supersession():
    future = {**SCHED, "id": "b", "effective_from": "2099-01-01T00:00:00+00:00"}
    db = FakeDB()
    db.tables["fee_schedules"] = [future, {**SCHED, "id": "a"}]
    # the db fake does not sort/filter by date, so emulate what PostgREST returns
    db.select = lambda table, filters=None, limit=100: (
        [r for r in db.tables[table] if table != "fee_schedules" or r["effective_from"] <= filters["effective_from"][4:]]
        if table == "fee_schedules" else FakeDB.select(db, table, filters, limit))
    assert fee_service.get_current_schedule(db)["id"] == "a"


# ── checkout amount ───────────────────────────────────────────────────────────
def test_checkout_amount_includes_buyer_fee(monkeypatch):
    db = FakeDB(orders=_orders())
    fee_service.snapshot_checkout(db, "AB-1", "momo")
    monkeypatch.setattr(app_mod, "SUPA", db)
    monkeypatch.setattr(app_mod, "supa_get", lambda t, f=None, limit=100: _orders())
    amount, err = app_mod._checkout_amount("u1", "AB-1", 150000)
    assert err is None and amount == 152_550
    # a client asking for less than owed is raised to the server's figure
    amount, _ = app_mod._checkout_amount("u1", "AB-1", 1)
    assert amount == 152_550


def test_checkout_amount_unchanged_when_engine_off(monkeypatch):
    db = FakeDB(enabled=False, orders=_orders())
    monkeypatch.setattr(app_mod, "SUPA", db)
    monkeypatch.setattr(app_mod, "supa_get", lambda t, f=None, limit=100: _orders())
    amount, err = app_mod._checkout_amount("u1", "AB-1", 150000)
    assert err is None and amount == 150_000


# ── admin routes ──────────────────────────────────────────────────────────────
@pytest.fixture
def client():
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as c:
        yield c


def _admin():
    return {"Authorization": "Bearer " + app_mod.make_token({"sub": "admin", "role": "admin"})}


def test_admin_routes_require_admin(client):
    for method, path in (("get", "/api/mgmt-ab19/fees/overview"), ("post", "/api/mgmt-ab19/fees/simulate"),
                         ("post", "/api/mgmt-ab19/fees/settings"), ("post", "/api/mgmt-ab19/fees/schedules")):
        assert getattr(client, method)(path).status_code in (401, 403)


def test_settings_change_needs_reason_and_a_schedule(client, monkeypatch):
    db = FakeDB(enabled=False, schedule=None)
    monkeypatch.setattr(app_mod, "SUPA", db)
    r = client.post("/api/mgmt-ab19/fees/settings", json={"engine_enabled": True}, headers=_admin())
    assert r.status_code == 400 and r.get_json()["code"] == "reason_required"
    r = client.post("/api/mgmt-ab19/fees/settings", json={"engine_enabled": True, "reason": "go live test"}, headers=_admin())
    assert r.status_code == 409 and r.get_json()["code"] == "no_schedule"


def test_proposing_an_unfair_schedule_is_rejected(client, monkeypatch):
    monkeypatch.setattr(app_mod, "SUPA", FakeDB())
    params = {"seller_commission": {"bands": [{"from": 0, "pct": 20}]}}
    r = client.post("/api/mgmt-ab19/fees/schedules", json={"name": "Greedy", "params": params,
                                                              "reason": "testing the limits"}, headers=_admin())
    assert r.status_code == 422 and any("limit" in p for p in r.get_json()["problems"])


def test_simulate_reports_problems_and_numbers(client, monkeypatch):
    monkeypatch.setattr(app_mod, "SUPA", FakeDB())
    monkeypatch.setattr(app_mod.fee_service, "recent_paid_orders", lambda db, days=60, limit=2000: [
        {"amount": 200000, "payment_method": "momo", "seller_completed_orders": 99},
        {"amount": 50000, "payment_method": "momo", "seller_completed_orders": 99}])
    r = client.post("/api/mgmt-ab19/fees/simulate", json={"params": {}}, headers=_admin())
    j = r.get_json()
    assert r.status_code == 200 and j["simulation"]["orders"] == 2 and j["simulation"]["contribution"] > 0
    assert j["minimum_profitable_order"] and j["change"]["allowed"]
