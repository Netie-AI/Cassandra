"""Quotes are cached per symbol so public traffic cannot drain the provider (CASS-READY-11, #30)."""
from __future__ import annotations

import pytest

from src.tools import movers


class _Row:
    def __init__(self, price):
        self.price = price
        self.pct_change = 1.0


@pytest.fixture
def provider(monkeypatch):
    calls: list[str] = []
    clock = {"t": 1000.0}

    def fake_quote(sym):
        calls.append(sym)
        return None if sym == "MISS" else _Row(100.0)

    monkeypatch.setattr(movers, "get_key", lambda name: "k")         # Finnhub path, no network
    monkeypatch.setattr(movers, "_quote", fake_quote)
    monkeypatch.setattr(movers, "nyse_is_open", lambda: True)
    monkeypatch.setattr(movers.time, "monotonic", lambda: clock["t"], raising=False)

    def no_yahoo(*a, **k):
        raise RuntimeError("offline")

    monkeypatch.setattr("src.briefing.sources._yahoo_quote", no_yahoo)
    getattr(movers, "_QUOTE_CACHE", {}).clear()
    yield calls, clock
    getattr(movers, "_QUOTE_CACHE", {}).clear()


def test_same_symbol_within_window_calls_provider_once(provider):
    calls, clock = provider
    a = movers.verified_quote("MU")
    clock["t"] += 59
    b = movers.verified_quote("mu")
    assert a == b and a["price"] == 100.0
    assert calls == ["MU"]


def test_window_expiry_refetches(provider):
    calls, clock = provider
    movers.verified_quote("MU")
    clock["t"] += 61
    movers.verified_quote("MU")
    assert calls == ["MU", "MU"]


def test_symbols_are_separate_and_misses_are_cached(provider):
    calls, _ = provider
    movers.verified_quote("MU")
    movers.verified_quote("NOW")
    assert movers.verified_quote("MISS") is None
    assert movers.verified_quote("MISS") is None
    assert calls == ["MU", "NOW", "MISS"]


def test_bad_symbol_never_reaches_provider_or_cache(provider):
    calls, _ = provider
    assert movers.verified_quote("../etc") is None
    assert calls == [] and len(movers._QUOTE_CACHE) == 0


def test_cache_is_bounded(provider):
    for i in range(600):
        movers.verified_quote(f"S{i}")
    assert len(movers._QUOTE_CACHE) <= 512
    assert "S599" in movers._QUOTE_CACHE and "S0" not in movers._QUOTE_CACHE


def test_concurrent_callers_never_raise(provider):
    """Many threads refreshing and evicting the same keys at once (the verify's race)."""
    from concurrent.futures import ThreadPoolExecutor

    movers._QUOTE_CACHE_MAX, old_max = 8, movers._QUOTE_CACHE_MAX
    try:
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(movers.verified_quote, [f"T{i % 20}" for i in range(4000)]))
        assert all(r and r["price"] == 100.0 for r in results)
        assert len(movers._QUOTE_CACHE) <= 8
    finally:
        movers._QUOTE_CACHE_MAX = old_max
