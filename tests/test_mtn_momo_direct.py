# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Direct MTN MoMo collection: sandbox test-mode guard, currency, callback token,
and that a verified payment closes the order through the amount-checked path."""
from __future__ import annotations

import pytest

import app as app_mod


class Resp:
    def __init__(self, status=202, j=None):
        self.status_code, self._j, self.text = status, j or {}, ""

    def json(self):
        return self._j


@pytest.fixture
def mtn(monkeypatch):
    for k, v in (("MTN_MOMO_SUB_KEY", "sub"), ("MTN_MOMO_API_USER", "u"),
                 ("MTN_MOMO_API_KEY", "k"), ("MTN_WEBHOOK_TOKEN", "tok123")):
        monkeypatch.setattr(app_mod, k, v)
    monkeypatch.setattr(app_mod, "_mtn_momo_get_token", lambda: ("bearer", None))
    monkeypatch.setattr(app_mod, "_upsert_payment_tx", lambda **kw: "tx")
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(url=url, headers=headers, body=json)
        return Resp(202)

    monkeypatch.setattr(app_mod.requests, "post", fake_post)
    return sent


def _call(email):
    with app_mod.app.test_request_context():
        app_mod.g.auth_user = {"email": email}
        resp, status = app_mod._mtn_momo_initiate("AB-1", 50000, "0770000000")
        return resp.get_json(), status


def test_sandbox_blocks_everyone_but_the_named_tester(mtn, monkeypatch):
    monkeypatch.setattr(app_mod, "MTN_MOMO_ENV", "sandbox")
    monkeypatch.setenv("MTN_TEST_EMAIL", "me@example.com")
    body, _ = _call("buyer@example.com")
    assert body["ok"] is False and body["fallback"] == "manual"
    assert not mtn  # nothing was sent to MTN


def test_sandbox_tester_uses_eur(mtn, monkeypatch):
    monkeypatch.setattr(app_mod, "MTN_MOMO_ENV", "sandbox")
    monkeypatch.setenv("MTN_TEST_EMAIL", "me@example.com")
    body, _ = _call("Me@Example.com")
    assert body["ok"] is True
    assert mtn["body"]["currency"] == "EUR"
    assert mtn["body"]["payer"]["partyId"] == "256770000000"


def test_production_uses_ugx_real_target_env_and_tokened_callback(mtn, monkeypatch):
    monkeypatch.setattr(app_mod, "MTN_MOMO_ENV", "mtnuganda")
    body, _ = _call("anyone@example.com")
    assert body["ok"] is True
    assert mtn["body"]["currency"] == "UGX"
    assert mtn["headers"]["X-Target-Environment"] == "mtnuganda"
    assert mtn["headers"]["X-Callback-Url"].endswith("/api/pay/webhook/mtn_momo?token=tok123")
    assert mtn["url"].startswith("https://proxy.momoapi.mtn.com/")


def test_verified_payment_goes_through_amount_checked_path(monkeypatch):
    seen = {}
    monkeypatch.setattr(app_mod, "_mark_checkout_paid",
                        lambda ref, **kw: seen.update(ref=ref, **kw) or True)
    assert app_mod._mark_orders_paid("AB-1~abc123", "mtn_momo", "fin-9", 50000.0) is True
    assert seen["ref"] == "AB-1" and seen["currency"] == "UGX" and seen["received"] == 50000.0
