# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Browser tests: the price ticker and chatbot show real listing data, or nothing.

The fake API answers /api/market/live with whatever the test sets. The page must show
those numbers, hide the ticker when there are none, and never fall back to typed-in values.
"""
from __future__ import annotations

import json
import mimetypes
from urllib.parse import unquote, urlparse

import pytest

pw = pytest.importorskip("playwright.sync_api")

from test_buyer_ui import (  # noqa: E402
    ROOT,
    SUPABASE_STUB,
    _enter,
    _supabase_rest,
    browser,  # noqa: F401
    site,  # noqa: F401
)

API_HOST = "agribridge-1-og7a.onrender.com"
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}
MAIZE = {"crop": "Maize", "avg": 1700, "low": 1500, "high": 1900, "sellers": 3, "qty_kg": 900,
         "change_pct": 4.2, "change_basis": "24h", "ref_price": None, "ref_market": "", "districts": {}}


@pytest.fixture
def priced(browser, site):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block", bypass_csp=True)
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    state = {"rows": [MAIZE]}

    ctx.route("**/npm/@supabase/**", lambda r, q: r.fulfill(status=200, content_type="application/javascript", body=SUPABASE_STUB))
    ctx.route("**/supabase-js*", lambda r, q: r.fulfill(status=200, content_type="application/javascript", body=SUPABASE_STUB))
    ctx.route("https://*.supabase.co/**", _supabase_rest)

    def api(route, request):
        if request.method == "OPTIONS":
            return route.fulfill(status=204, headers=CORS)
        body = ({"ok": True, "updated_at": "2027-01-02T08:00:00+00:00", "rows": state["rows"]}
                if urlparse(request.url).path.endswith("/api/market/live") else {})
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
    yield page, state, errors, site
    ctx.close()


def _open(page, base):
    _enter(page, base)
    page.evaluate("abLoadTicker()")


def test_ticker_shows_real_listing_prices(priced):
    page, state, errors, base = priced
    _open(page, base)
    page.wait_for_function("!document.querySelector('.ticker-wrap').classList.contains('ab-empty')", timeout=8000)
    text = page.inner_text("#priceTicker")
    assert "Maize" in text and "1,700" in text and "4.2%" in text and "750" not in text
    assert errors == []


def test_ticker_is_hidden_when_there_is_no_data(priced):
    page, state, _, base = priced
    state["rows"] = []
    _open(page, base)
    page.wait_for_timeout(600)
    assert page.evaluate("getComputedStyle(document.querySelector('.ticker-wrap')).display") == "none"
    assert page.inner_text("#priceTicker").strip() == ""


def test_chatbot_answers_from_live_data_not_memory(priced):
    page, _, _, base = priced
    _open(page, base)
    page.wait_for_function("window.liveBoard && liveBoard.rows.length", timeout=8000)
    reply = page.evaluate("localAIResponse('what is the price of maize')")
    assert "1,700" in reply and "asking price" in reply
    assert "750" not in reply and "700–800" not in reply


def test_chatbot_admits_when_a_crop_has_no_listing(priced):
    page, state, _, base = priced
    state["rows"] = []
    _open(page, base)
    page.wait_for_timeout(600)
    page.evaluate("abBoard(true)")
    page.wait_for_function("window.liveBoard && liveBoard.rows", timeout=8000)
    reply = page.evaluate("localAIResponse('price of maize')")
    assert "no current price listings" in reply.lower()


def test_crop_guide_prints_the_live_price_or_admits_there_is_none(priced):
    page, state, _, base = priced
    _open(page, base)
    page.wait_for_function("window.liveBoard && liveBoard.rows.length", timeout=8000)
    page.evaluate("cropFilter='all'; renderCrops()")
    cards = page.evaluate("Array.from(document.querySelectorAll('#cropsGrid .crop-card')).map(c => c.innerText)")
    maize = next(c for c in cards if c.startswith("Maize") or "Maize" in c.split("\n")[0])
    assert "1,700" in maize and "asking price" in maize and "600" not in maize
    other = next(c for c in cards if "Cassava" in c)
    assert "No current listings" in other and "400" not in other
