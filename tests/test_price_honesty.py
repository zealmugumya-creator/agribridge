# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""Price honesty: a number shown as a price must come from real listings, never typed in.

A buyer saw maize at UGX 700 on the site while sellers quoted UGX 1,700. The ticker, splash
slide, chatbot, USSD menu and the prices-page fallback all carried fixed numbers. These
tests keep them out.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

import app as app_mod

REPO = Path(__file__).resolve().parent.parent
HTML = (REPO / "static" / "index.html").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _reset_cache():
    app_mod._LIVE_CACHE.update(t=0.0, data=None)
    yield
    app_mod._LIVE_CACHE.update(t=0.0, data=None)


def _board(rows):
    app_mod._LIVE_CACHE.update(t=time.time(), data={"ok": True, "rows": rows})


def _ussd_crop(option):
    return app_mod.ussd_route(["1", option], 2, option, "sess", "+256700000000")


def _row(**kw):
    base = {"crop": "Maize", "avg": None, "low": None, "high": None, "sellers": 0, "ref_price": None, "ref_market": ""}
    base.update(kw)
    return base


def test_ussd_shows_the_real_listing_average():
    _board([_row(avg=1700, low=1500, high=1900, sellers=3)])
    out = _ussd_crop("1")
    assert "1,700" in out and "1,500-1,900" in out and "3 seller" in out
    assert "750" not in out and "Updated: Today" not in out


def test_ussd_says_so_when_nobody_has_listed_the_crop(monkeypatch):
    _board([])
    out = _ussd_crop("1")
    assert out.startswith("END No current price")
    assert not re.search(r"UGX\s*[\d,]+", out)


def test_ussd_uses_reference_price_only_when_labelled(monkeypatch):
    _board([_row(ref_price=1650, ref_market="Kampala")])
    out = _ussd_crop("1")
    assert "Reference price" in out and "1,650" in out


def test_ussd_survives_an_unreachable_database(monkeypatch):
    app_mod._LIVE_CACHE.update(t=0.0, data=None)

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(app_mod, "_build_live_board", boom)
    assert _ussd_crop("1").startswith("END No current price")


def test_ussd_livestock_quotes_no_fixed_price():
    out = app_mod.ussd_route(["2", "1"], 2, "1", "sess", "+256700000000")
    assert not re.search(r"UGX\s*[\d,]+", out)


def test_no_typed_in_live_prices_in_the_page():
    assert "samplePrices" not in HTML, "fallback sample prices must not come back"
    ticker = re.search(r'id="priceTicker">(.*?)</div>', HTML, re.S).group(1)
    assert "UGX" not in ticker, "the ticker is filled from /api/market/live, not typed in"
    for stale in ("UGX 750/kg ↑", "UGX 900 /kg", "UGX 700–800", "UGX 720/kg", "Fresh Tilapia — UGX"):
        assert stale not in HTML, f"typed-in price still in the page: {stale}"
    assert "sp-live-pill" not in re.search(r'id="spSlideLabel".*?</div>', HTML, re.S).group(0)


def test_chatbot_has_no_price_tables_of_its_own():
    assert "_abChatPrices(p)" in HTML
    block = HTML[HTML.index("const cropData"):]
    block = block[: block.index("\n  };")]
    assert "price:" not in block


def test_crop_guide_shows_live_prices_not_typed_in_ranges():
    guide = HTML[HTML.index("function renderCrops()"):]
    guide = guide[: guide.index("\nfunction ", 20)]
    assert "${c.price}" not in guide, "the guide must not print the typed-in price range"
    assert "_abCropPriceShort(c.name)" in guide


def test_headings_use_one_plain_font():
    assert "Syne" not in HTML, "Syne was replaced by Plus Jakarta Sans for readability"
    assert "family=Plus+Jakarta+Sans" in HTML
