# Copyright (C) 2026 Mugumya Zeal. All rights reserved.
"""Backend hardening from the authorization audit (Dec 2026)."""
from __future__ import annotations

import pytest

import app as app_mod


@pytest.fixture
def client():
    app_mod.app.config['TESTING'] = True
    with app_mod.app.test_client() as c:
        yield c


def _post_listing(client, mp, *, farmers_rows, role=('', ''), body=None):
    mp.setattr(app_mod, 'verify_supabase_user', lambda: ('user-1', None))
    mp.setattr(app_mod, 'is_admin_uuid', lambda uid: False)
    mp.setattr(app_mod, 'supa_get', lambda table, params=None, limit=100: farmers_rows if table == 'farmers' else [])
    mp.setattr(app_mod, 'resolve_account_type', lambda uid, meta=None: role)
    inserted = []
    mp.setattr(app_mod, 'supa_insert', lambda table, row: (inserted.append(row) if table == 'listings' else None) or row)
    payload = {'crop_name': 'Tomatoes', 'quantity_kg': 100, 'price_per_kg': 2000}
    payload.update(body or {})
    return client.post('/api/listings', json=payload), inserted


def test_buyer_cannot_post_a_listing(client, monkeypatch):
    r, inserted = _post_listing(client, monkeypatch, farmers_rows=[], role=('vendor', 'business_role'))
    assert r.status_code == 403 and r.get_json()['code'] == 'farmer_account_required'
    assert not inserted


def test_metadata_only_role_does_not_qualify(client, monkeypatch):
    r, inserted = _post_listing(client, monkeypatch, farmers_rows=[], role=('farmer', 'metadata'))
    assert r.status_code == 403 and not inserted


def test_farmer_with_profile_row_can_post(client, monkeypatch):
    r, inserted = _post_listing(client, monkeypatch, farmers_rows=[{'id': 'user-1', 'phone': '+256771234567'}])
    assert r.status_code in (200, 201) and len(inserted) == 1


def test_listing_rejects_garbage_and_absurd_numbers(client, monkeypatch):
    for bad in ({'quantity_kg': 'lots'}, {'price_per_kg': 'x'}, {'price_per_kg': 10**9}, {'quantity_kg': 10**9}):
        r, inserted = _post_listing(client, monkeypatch, farmers_rows=[{'id': 'user-1'}], body=bad)
        assert r.status_code == 400, bad
        assert not inserted


def test_airtel_webhook_fails_closed_without_a_token(client, monkeypatch):
    monkeypatch.setattr(app_mod, 'AIRTEL_WEBHOOK_TOKEN', '')
    r = client.post('/api/pay/webhook/airtel_momo', json={'transaction': {'status': 'TS', 'id': 'x'}})
    assert r.status_code == 503


def test_airtel_webhook_rejects_a_wrong_token(client, monkeypatch):
    monkeypatch.setattr(app_mod, 'AIRTEL_WEBHOOK_TOKEN', 'right')
    r = client.post('/api/pay/webhook/airtel_momo?token=wrong', json={})
    assert r.status_code == 401


def test_a_settled_payment_is_not_moved_back_to_processing(monkeypatch):
    updates = []
    monkeypatch.setattr(app_mod, 'supa_get', lambda *a, **k: [{'id': 'tx-1', 'status': 'paid'}])
    monkeypatch.setattr(app_mod, 'supa_update', lambda *a, **k: updates.append(a) or True)
    row = app_mod._upsert_payment_tx(order_ref='AB-1', provider='pesapal', provider_ref='t1',
                                     method='pesapal', amount=1000, status='processing')
    assert row == 'tx-1' and not updates
