# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Browser regression tests for placing an order when the API host is slow or down.

A buyer reported that the order confirmation "doesn't load". The free API host sleeps when
idle, so a request can take 30-50s or fail; the checkout used to show nothing while it
waited. These tests run the real static/index.html against a fake API that either answers
or never answers, and check that the buyer gets immediate feedback, a clear message, an
unlocked button, and that a retry reuses one idempotency key (no duplicate order).

Nothing here touches production: every request is answered (or dropped) locally.
"""
from __future__ import annotations

import json
import mimetypes
import time
from urllib.parse import unquote, urlparse

import pytest

pw = pytest.importorskip("playwright.sync_api")

# Sibling module: reuse the same Supabase stub, listing fixtures and static server.
from test_buyer_ui import (  # noqa: E402  (pytest puts tests/e2e on sys.path)
    ROOT,
    SUPABASE_STUB,
    _enter,
    _supabase_rest,
    browser,  # noqa: F401  (fixture)
    site,  # noqa: F401  (fixture)
)

API_HOST = "agribridge-1-og7a.onrender.com"
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}


@pytest.fixture
def checkout(browser, site):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block", bypass_csp=True)
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    state = {"mode": "ok", "order_keys": []}

    ctx.route("**/npm/@supabase/**", lambda r, q: r.fulfill(status=200, content_type="application/javascript", body=SUPABASE_STUB))
    ctx.route("**/supabase-js*", lambda r, q: r.fulfill(status=200, content_type="application/javascript", body=SUPABASE_STUB))
    ctx.route("https://*.supabase.co/**", _supabase_rest)

    def api(route, request):
        path = urlparse(request.url).path
        if request.method == "OPTIONS":
            return route.fulfill(status=204, headers=CORS)
        if path.endswith("/api/orders"):
            state["order_keys"].append(request.headers.get("idempotency-key"))
        if state["mode"] == "legal":
            doc = {"doc_type": "terms", "title": "Terms of Use", "version": "2", "requires_acceptance": "accept",
                   "material": False, "summary": "", "versioned_url": "/legal/terms"}
            if path.endswith("/api/orders"):
                return route.fulfill(status=403, headers=CORS, content_type="application/json", body=json.dumps(
                    {"error": "Please review and accept the updated terms to continue.",
                     "code": "legal_acceptance_required", "outstanding": [doc]}))
            if "/api/legal/" in path:
                return route.fulfill(status=200, headers=CORS, content_type="application/json", body=json.dumps(
                    {"status": {"outstanding": [doc], "complete": False}, "outstanding": [doc]}))
        if state["mode"] == "down":
            time.sleep(0.8)  # a dead host fails after a moment; lets us observe the "Placing order" state
            return route.abort("failed")
        if path.endswith("/api/pay/providers"):
            body = {"providers": {"cod": True}, "bank_accounts": []}
        elif path.endswith("/api/orders"):
            body = {"ok": True, "order_ref": "AB-TEST1", "tracking_code": "TRK-1", "order_id": "o1"}
        else:
            body = {}
        return route.fulfill(status=200, headers=CORS, content_type="application/json", body=json.dumps(body))

    ctx.route(f"https://{API_HOST}/**", api)

    def other(route, request):
        host = urlparse(request.url).netloc
        if host.startswith("127.0.0.1"):
            rel = unquote(urlparse(request.url).path).lstrip("/") or "index.html"
            target = (ROOT / "static" / rel).resolve()
            if target.is_file() and str(target).startswith(str((ROOT / "static").resolve())):
                return route.fulfill(status=200, path=str(target),
                                     content_type=mimetypes.guess_type(target.name)[0] or "application/octet-stream")
            return route.fulfill(status=404, body="not found")
        if host.endswith("supabase.co") or host == API_HOST:
            return route.fallback()
        if "jsdelivr" in host and "supabase" in request.url:
            return route.fulfill(status=200, content_type="application/javascript", body=SUPABASE_STUB)
        route.abort()

    ctx.route("**/*", other)
    _enter(page, site)
    page.evaluate("""() => {
      const user = {id:'buyer-1', email:'buyer@example.com',
        user_metadata:{name:'Buyer', role:'vendor', phone:'0771234567', district:'Kampala'}};
      window.__sb.emit('SIGNED_IN', {access_token:'tok', user:user});
    }""")
    page.wait_for_function("typeof currentUser !== 'undefined' && currentUser && currentUser.supaId",
                           timeout=8000, polling=100)
    page.evaluate("window.__toasts=[];var st=showToast;window.showToast=function(m){window.__toasts.push(m);return st.apply(this,arguments)};")
    page.evaluate("addToBasket(101,'Tomatoes',3000,'kg','🍅','vegetables','f1',2,{},{})")
    assert page.evaluate("basketItems.length") == 1
    page.evaluate("openCheckout(); coPickMethod('cash')")
    yield page, state, errors
    ctx.close()


def _place(page):
    # Not awaited: placeOrder() is the thing under test and may legitimately take a while.
    page.evaluate("setTimeout(() => { placeOrder(); }, 0)")


def test_page_scripts_load_without_errors(checkout):
    """A missing semicolon once made the localisation block run as a call and abort."""
    page, _, errors = checkout
    assert errors == []
    assert page.evaluate("typeof window.fmtPriceShort") == "function"
    assert page.evaluate("typeof window.AB_LOCALE") == "object"


def test_order_is_placed_when_the_api_answers(checkout):
    page, state, errors = checkout
    _place(page)
    page.wait_for_function("window.__toasts.some(t => String(t).includes('AB-TEST1'))", timeout=8000, polling=100)
    assert state["order_keys"] and state["order_keys"][0]
    assert errors == []


def test_dead_api_gives_feedback_then_a_clear_message_and_unlocks_the_button(checkout):
    page, state, _ = checkout
    state["mode"] = "down"
    _place(page)
    page.wait_for_function("document.getElementById('coPayNowBtn').disabled === true", timeout=3000, polling=50)
    assert "Placing order" in page.inner_text("#coPayNowBtn")
    page.wait_for_function("window.__toasts.some(t => String(t).includes('No connection'))", timeout=10000, polling=100)
    page.wait_for_function("document.getElementById('coPayNowBtn').disabled === false", timeout=3000, polling=50)
    assert "PAY NOW" in page.inner_text("#coPayNowBtn")


def test_retry_after_a_failure_reuses_one_idempotency_key(checkout):
    page, state, _ = checkout
    state["mode"] = "down"
    _place(page)
    page.wait_for_function("window.__toasts.some(t => String(t).includes('No connection'))", timeout=10000, polling=100)
    page.wait_for_function("document.getElementById('coPayNowBtn').disabled === false", timeout=3000, polling=50)
    state["mode"] = "ok"
    _place(page)
    page.wait_for_function("window.__toasts.some(t => String(t).includes('AB-TEST1'))", timeout=8000, polling=100)
    keys = state["order_keys"]
    assert len(keys) == 2 and keys[0] == keys[1] and keys[0].startswith("web-")


def test_a_refused_order_for_unaccepted_terms_opens_the_review_screen(checkout):
    """The server refuses orders until the current terms are accepted; a toast alone left buyers stuck."""
    page, state, _ = checkout
    state["mode"] = "legal"
    _place(page)
    page.wait_for_function("document.getElementById('legalReviewModal').classList.contains('open')", timeout=8000, polling=100)
    assert "Terms of Use" in page.inner_text("#legalReviewDocs")
    assert page.evaluate("document.getElementById('coPayNowBtn').disabled") is False
