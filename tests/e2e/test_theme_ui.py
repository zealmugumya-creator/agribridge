# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Browser tests: light/dark theme and text size, and a contrast scan of the light theme.

Everything is answered locally; nothing touches production.
"""
from __future__ import annotations

import json
import mimetypes
import os
from pathlib import Path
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



PAGES = ["home", "market", "prices", "crops", "training", "delivery", "about", "contact", "ussd", "supply", "cart", "orders", "animals", "community", "profile-buyer"]

CONTRAST_JS = """
() => {
  const parse = c => { const m = c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const p = m[1].split(',').map(parseFloat); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
  const lum = c => { const f = v => { v/=255; return v<=0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }; return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); };
  const blend = (fg,bg) => ({r:fg.r*fg.a+bg.r*(1-fg.a), g:fg.g*fg.a+bg.g*(1-fg.a), b:fg.b*fg.a+bg.b*(1-fg.a), a:1});
  const bgOf = el => { let stack=[]; for (let e=el; e; e=e.parentElement) { const cs=getComputedStyle(e); if (cs.backgroundImage && cs.backgroundImage!=='none') return null; const c=parse(cs.backgroundColor); if (c && c.a>0) { stack.push(c); if (c.a>=1) break; } } let base={r:255,g:255,b:255,a:1}; for (let i=stack.length-1;i>=0;i--) base=blend(stack[i],base); return base; };
  const bad = [];
  const seen = new Set();
  document.querySelectorAll('.page.active *').forEach(el => {
    if (!el.childNodes) return;
    const own = Array.from(el.childNodes).filter(n => n.nodeType===3 && n.textContent.trim().length>1);
    if (!own.length) return;
    const r = el.getBoundingClientRect(); if (r.width<4 || r.height<4) return;
    const cs = getComputedStyle(el); if (cs.visibility==='hidden' || cs.display==='none' || parseFloat(cs.opacity)<0.3) return;
    const fg = parse(cs.color); const bg = bgOf(el); if (!fg || !bg) return;
    const f = blend(fg,bg); const L1=lum(f), L2=lum(bg);
    const ratio = (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
    if (ratio < 2.6) { const key = el.className+'|'+cs.color; if (!seen.has(key)) { seen.add(key); bad.push({cls: (el.className||el.tagName).toString().slice(0,60), color: cs.color, ratio: Math.round(ratio*100)/100, text: own[0].textContent.trim().slice(0,30)}); } }
  });
  return bad;
}
"""


def _signed_in(page, base):
    _enter(page, base)
    page.evaluate("""() => {
      const user = {id:'buyer-1', email:'buyer@example.com',
        user_metadata:{name:'Buyer', role:'vendor', phone:'0771234567', district:'Kampala'}};
      window.__sb.emit('SIGNED_IN', {access_token:'tok', user:user});
    }""")
    page.wait_for_function("typeof currentUser !== 'undefined' && currentUser && currentUser.supaId", timeout=8000, polling=100)
    page.wait_for_timeout(600)


def _light(page, base):
    _signed_in(page, base)
    page.evaluate("abSetTheme('light')")


def test_default_is_dark_and_light_is_remembered_across_reloads(priced):
    page, _, errors, base = priced
    _enter(page, base)
    assert page.evaluate("document.documentElement.getAttribute('data-theme')") == "dark"
    page.evaluate("abSetTheme('light')")
    assert page.evaluate("document.documentElement.getAttribute('data-theme')") == "light"
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(243, 247, 243)"
    page.reload()
    page.wait_for_function("document.readyState === 'complete'")
    assert page.evaluate("document.documentElement.getAttribute('data-theme')") == "light"
    assert errors == []


def test_text_size_scales_the_page_and_is_remembered(priced):
    page, _, _, base = priced
    _enter(page, base)
    page.evaluate("abSetFontScale('1.3')")
    assert page.evaluate("getComputedStyle(document.documentElement).fontSize") == "20.8px"
    page.reload()
    page.wait_for_function("document.readyState === 'complete'")
    assert page.evaluate("getComputedStyle(document.documentElement).fontSize") == "20.8px"


def test_appearance_screen_is_reachable_from_settings_and_switches_theme(priced):
    page, _, _, base = priced
    _enter(page, base)
    page.evaluate("openSettings()")
    page.locator("#settingsBody .st-row", has_text="Appearance").click()
    page.locator(".ap-seg button", has_text="Light").click()
    assert page.evaluate("document.documentElement.getAttribute('data-theme')") == "light"
    page.locator(".ap-seg button", has_text="Extra large").click()
    assert page.evaluate("document.documentElement.style.fontSize") == "130%"
    assert page.locator(".ap-seg button[aria-pressed=true]").count() == 2


def test_brand_screens_stay_dark_in_light_theme(priced):
    page, _, _, base = priced
    _light(page, base)
    bg = page.evaluate("getComputedStyle(document.querySelector('#page-splash')).getPropertyValue('--bg').trim()")
    assert bg.lower() == "#050b08"


def test_light_theme_has_readable_text_on_every_main_page(priced):
    page, _, _, base = priced
    _light(page, base)
    shots = os.environ.get("AB_SHOTS")
    problems = {}
    for name in PAGES:
        page.evaluate(f"showPage('{name}')")
        page.wait_for_timeout(500)
        assert page.evaluate("document.querySelector('.page.active').id") == f"page-{name}"
        if shots:
            page.screenshot(path=str(Path(shots) / f"light-{name}.png"))
        bad = page.evaluate(CONTRAST_JS)
        if bad:
            problems[name] = bad
    assert not problems, json.dumps(problems, indent=1)[:3000]
