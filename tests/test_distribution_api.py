"""Admin distribution endpoints: auth, validation, and read-only behaviour."""
import importlib
import os

import pytest

os.environ.setdefault("JWT_SECRET", "x" * 40)
app_mod = importlib.import_module("app")


@pytest.fixture
def client():
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as c:
        yield c


def _admin():
    return {"Authorization": "Bearer " + app_mod.make_token({"sub": "admin", "role": "admin"})}


def test_endpoints_require_admin(client):
    for path in ("preview?amount=1000", "report", ):
        assert client.get("/api/mgmt-ab19/finance/distribution/" + path).status_code in (401, 403)
    assert client.get("/api/mgmt-ab19/finance/settlement/plan").status_code in (401, 403)


def test_preview_returns_a_balanced_plan_and_rejects_bad_input(client, monkeypatch):
    monkeypatch.setattr(app_mod.fee_service, "get_current_schedule", lambda db: None)
    monkeypatch.setattr(app_mod, "_fee_context", lambda: (app_mod.fees.DEFAULT_GATEWAY_COSTS, {"sms_per_order_ugx": 105, "orders_per_payout": 1}, 0))
    r = client.get("/api/mgmt-ab19/finance/distribution/preview?amount=200000&method=momo&transport=20000", headers=_admin())
    body = r.get_json()
    assert r.status_code == 200 and body["conservation_problems"] == []
    assert body["plan"]["buyer_total"] == body["plan"]["order_amount"] + body["plan"]["buyer_fee"] + body["plan"]["transport_fee"]
    assert client.get("/api/mgmt-ab19/finance/distribution/preview?amount=abc", headers=_admin()).status_code == 400
    assert client.get("/api/mgmt-ab19/finance/distribution/preview?amount=-5", headers=_admin()).status_code == 400
    assert client.get("/api/mgmt-ab19/finance/distribution/report?granularity=year", headers=_admin()).status_code == 400


def test_schedule_validation_rejects_bad_reserve_and_settlement_settings():
    from services import fees
    p = fees.merge_with_defaults({"reserves": {"refund_pct": 25, "dispute_pct": 10}})
    assert any("30%" in m or "between" in m for m in fees.validate_distribution(p))
    assert fees.validate_distribution(fees.merge_with_defaults(None)) == []
    bad = fees.merge_with_defaults({"settlement": {"frequency": "hourly"}, "cost_recovery": {"loss_policy": "yolo"}})
    assert len(fees.validate_distribution(bad)) == 2


def test_settlement_routes_need_admin_and_refuse_while_engine_is_off(client, monkeypatch):
    paths = ["approve", "run", "confirm", "fail", "requeue"]
    for p in paths:
        assert client.post("/api/mgmt-ab19/finance/settlement/" + p, json={}).status_code in (401, 403)
    monkeypatch.setattr(app_mod.settlement_service, "engine_on", lambda db: False)
    for p in paths:
        r = client.post("/api/mgmt-ab19/finance/settlement/" + p, json={}, headers=_admin())
        assert r.status_code == 409 and r.get_json()["code"] == "engine_off"


def test_settlement_routes_validate_input_when_engine_is_on(client, monkeypatch):
    monkeypatch.setattr(app_mod.settlement_service, "engine_on", lambda db: True)
    h = _admin()
    assert client.post("/api/mgmt-ab19/finance/settlement/approve", json={"payout_ids": []}, headers=h).status_code == 400
    assert client.post("/api/mgmt-ab19/finance/settlement/approve", json={"payout_ids": ["nope"]}, headers=h).status_code == 400
    assert client.post("/api/mgmt-ab19/finance/settlement/confirm", json={"batch_key": "k"}, headers=h).status_code == 400
    assert client.post("/api/mgmt-ab19/finance/settlement/fail", json={"batch_key": "k"}, headers=h).status_code == 400
    assert client.post("/api/mgmt-ab19/finance/settlement/requeue", json={"attempt_id": "x"}, headers=h).status_code == 400


def test_run_is_a_dry_run_unless_explicitly_told_otherwise(client, monkeypatch):
    monkeypatch.setattr(app_mod.settlement_service, "engine_on", lambda db: True)
    seen = {}
    monkeypatch.setattr(app_mod.settlement_service, "run", lambda db, **kw: seen.update(kw) or {"ok": True, "batches": [], "skipped": [], "next_run": "x"})
    client.post("/api/mgmt-ab19/finance/settlement/run", json={}, headers=_admin())
    assert seen["dry_run"] is True
    client.post("/api/mgmt-ab19/finance/settlement/run", json={"dry_run": False}, headers=_admin())
    assert seen["dry_run"] is False
