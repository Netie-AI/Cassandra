"""Live watchlist movers via Finnhub — gates on NYSE market status."""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from datetime import datetime, timezone

import httpx

from ..schemas import MoverRead
from ._env import get_key, load_env

load_env()
_LOG = logging.getLogger(__name__)
_BASE = "https://finnhub.io/api/v1"
_WATCHLIST = ("LEU", "NOW", "BABA", "MU", "TSM")
_SKIP_SYMBOLS = frozenset({"SPACEX", "SPACE"})
MARKET_STATUS_LABELS = {
    "live": {"label": "LIVE", "color": "var(--c-ok)"},
    "closed": {"label": "CLOSED", "color": "var(--c-muted)"},
    "post_market": {"label": "POST-MKT", "color": "var(--c-warn)"},
    "pre_market": {"label": "PRE-MKT", "color": "var(--c-warn)"},
    "historical": {"label": "HIST", "color": "var(--c-muted)"},
    "unverified": {"label": "UNVERIF", "color": "var(--c-danger)"},
}


def _get(path: str, params: dict | None = None) -> dict | list | None:
    key = get_key("FINNHUB_API_KEY")
    if not key:
        return None
    try:
        r = httpx.get(
            f"{_BASE}{path}",
            params={"token": key, **(params or {})},
            timeout=12,
        )
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        _LOG.debug("Finnhub %s failed: %s", path, exc)
        return None


def nyse_is_open() -> bool | None:
    """True when US equity session is open; None if status unavailable."""
    data = _get("/stock/market-status", {"exchange": "US"})
    if not isinstance(data, dict):
        return None
    return bool(data.get("isOpen"))


def _quote(symbol: str) -> MoverRead | None:
    if symbol.upper() in _SKIP_SYMBOLS:
        _LOG.info("Skipping non-listed symbol %s", symbol)
        return None
    data = _get("/quote", {"symbol": symbol.upper()})
    if not isinstance(data, dict):
        return None
    price = data.get("c")
    pct = data.get("dp")
    if price is None and pct is None:
        return None
    pct_f = float(pct) if pct is not None else None
    if pct_f is not None and abs(pct_f) > 12.0:
        _LOG.warning(
            "MOVERS_OUTLIER symbol=%s pct=%.2f — verify against yfinance",
            symbol.upper(),
            pct_f,
        )
    return MoverRead(
        symbol=symbol.upper(),
        price=float(price) if price is not None else None,
        pct_change=pct_f,
        source="finnhub",
    )


def _yf_quote(symbol: str) -> dict | None:
    try:
        from .yfinance_client import fetch_quotes

        row = fetch_quotes([symbol.upper()]).get(symbol.upper())
        if not row:
            return None
        return {
            "price": float(str(row.get("px", "")).replace(",", "")),
            "pct_change": float(row.get("pct") or 0.0),
            "source": f"yfinance:{symbol.upper()}",
        }
    except Exception:
        return None


def _market_status() -> str:
    open_status = nyse_is_open()
    if open_status is None:
        return "historical"
    return "live" if open_status else "closed"


def fetch_watchlist_movers(*, symbols: tuple[str, ...] = _WATCHLIST) -> list[MoverRead]:
    """
    Pull live quotes for the desk watchlist.
    Returns empty list when FINNHUB_API_KEY is absent (coverage unaffected).
    """
    if not get_key("FINNHUB_API_KEY"):
        return []

    open_status = nyse_is_open()
    if open_status is False:
        _LOG.info("NYSE closed — skipping live mover quotes")
        return []

    out: list[MoverRead] = []
    for sym in symbols:
        if sym.upper() in _SKIP_SYMBOLS:
            _LOG.info("Skipping non-listed symbol %s", sym)
            continue
        v = verified_quote(sym)
        if v:
            out.append(
                MoverRead(
                    symbol=v["symbol"],
                    price=float(str(v["price"]).replace(",", "")),
                    pct_change=float(v.get("pct_change") or 0.0),
                    source=v.get("source") or "finnhub",
                )
            )
    out.sort(key=lambda m: abs(m.pct_change or 0.0), reverse=True)
    return out


_SYMBOL_OK = __import__("re").compile(r"^[A-Z0-9.\-^=]{1,12}$")


_QUOTE_TTL_S = 60.0
_QUOTE_CACHE_MAX = 512
# symbol -> (fetched_at monotonic, quote or None). Public /api/quote and every watchlist read
# go through here, so a burst of visitors costs one provider call per symbol per minute.
_QUOTE_CACHE: OrderedDict[str, tuple[float, dict | None]] = OrderedDict()
_QUOTE_LOCK = threading.Lock()   # sync routes run in a threadpool; guard reads and evictions
_QUOTE_INFLIGHT: dict[str, Future] = {}   # symbol -> the fetch other callers are waiting on


def verified_quote(symbol: str) -> dict | None:
    """Cached front of _fetch_quote: one provider call per symbol per _QUOTE_TTL_S.

    Callers who arrive while a symbol is being fetched wait for that fetch. Each caller gets its
    own copy, so nothing a route does to the dict reaches the next visitor.
    """
    sym = (symbol or "").strip().upper()
    if not _SYMBOL_OK.match(sym) or sym in _SKIP_SYMBOLS:
        return None
    now = time.monotonic()
    with _QUOTE_LOCK:
        hit = _QUOTE_CACHE.get(sym)
        if hit and now - hit[0] < _QUOTE_TTL_S:
            return dict(hit[1]) if hit[1] else None
        pending = _QUOTE_INFLIGHT.get(sym)
        if pending is None:
            mine = _QUOTE_INFLIGHT[sym] = Future()
    if pending is not None:
        quote = pending.result()
        return dict(quote) if quote else None
    try:
        quote = _fetch_quote(sym)          # network call outside the lock
    except BaseException as exc:
        with _QUOTE_LOCK:
            _QUOTE_INFLIGHT.pop(sym, None)
        mine.set_exception(exc)
        raise
    with _QUOTE_LOCK:
        _QUOTE_CACHE[sym] = (now, quote)
        _QUOTE_CACHE.move_to_end(sym)
        while len(_QUOTE_CACHE) > _QUOTE_CACHE_MAX:
            _QUOTE_CACHE.popitem(last=False)
        _QUOTE_INFLIGHT.pop(sym, None)
    mine.set_result(quote)
    return dict(quote) if quote else None


def _fetch_quote(symbol: str) -> dict | None:
    """One quote for the stock pages (GET /api/quote/{symbol}).

    Finnhub when FINNHUB_API_KEY is set, otherwise the keyless Yahoo chart API used by the
    briefing. Returns None (the route answers 404) for a malformed symbol or when no source
    answers; never raises, so the page falls back to its watchlist row instead of a 500.
    """
    sym = (symbol or "").strip().upper()
    if not _SYMBOL_OK.match(sym) or sym in _SKIP_SYMBOLS:
        return None
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row = _quote(sym) if get_key("FINNHUB_API_KEY") else None
    if row and row.price is not None:
        status = {True: "live", False: "closed"}.get(nyse_is_open(), "historical")
        return {"symbol": sym, "price": round(row.price, 2), "pct_change": row.pct_change,
                "source": "finnhub", "as_of": now, "market_status": status}
    try:
        from ..briefing.sources import _yahoo_quote

        q = _yahoo_quote({"symbol": sym, "label": sym})
    except Exception as exc:
        _LOG.info("verified_quote %s: no source answered (%s)", sym, type(exc).__name__)
        return None
    return {"symbol": sym, "price": round(q.close, 2), "pct_change": q.pct_1d,
            "source": "yahoo", "as_of": q.session_date,
            "market_status": "live" if q.live else "closed"}


if __name__ == "__main__":
    movers = fetch_watchlist_movers()
    print(f"movers={len(movers)} asof={datetime.now(timezone.utc).isoformat()}")
    for m in movers:
        print(f"  {m.symbol}: {m.price} ({m.pct_change:+.2f}%)" if m.pct_change is not None else f"  {m.symbol}: {m.price}")
