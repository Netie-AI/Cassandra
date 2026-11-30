"""Live watchlist movers via Finnhub — gates on NYSE market status."""
from __future__ import annotations

import logging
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


def verified_quote(symbol: str) -> dict | None:
    f = _quote(symbol)
    yf = _yf_quote(symbol)
    if not f and not yf:
        return None
    market_status = _market_status()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if f and yf and yf.get("price"):
        f_price = float(f.price or 0)
        y_price = float(yf["price"])
        if y_price > 0 and abs(f_price - y_price) / y_price > 0.05:
            return {
                "symbol": symbol.upper(),
                "price": f"{y_price:,.2f}",
                "pct_change": round(float(yf.get("pct_change") or 0.0), 2),
                "source": "yfinance(verified)",
                "as_of": now,
                "market_status": "unverified",
                "market_status_label": MARKET_STATUS_LABELS["unverified"]["label"],
            }
    src = f.source if f else str(yf.get("source"))
    px = float(f.price) if f and f.price is not None else float(yf.get("price") or 0.0)
    pct = float(f.pct_change) if f and f.pct_change is not None else float(yf.get("pct_change") or 0.0)
    return {
        "symbol": symbol.upper(),
        "price": f"{px:,.2f}",
        "pct_change": round(pct, 2),
        "source": src,
        "as_of": now,
        "market_status": market_status,
        "market_status_label": MARKET_STATUS_LABELS[market_status]["label"],
    }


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


def verified_quote(symbol: str) -> dict | None:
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
