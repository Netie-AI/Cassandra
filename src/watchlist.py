"""Per-user watchlist persistence (SQLite). Default: LEU + mega-cap semis. No demo prices."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import desk_prices
from .store import _conn

DEFAULT_TICKERS = ["LEU", "NVDA", "MSFT", "AMZN", "TSM"]

def _ensure_table() -> None:
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS watchlists (
                user_id TEXT PRIMARY KEY,
                tickers_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)


def _row(sym: str) -> dict:
    """File close first, then the keyless quote path. No answer means no figure."""
    q = desk_prices.quote(sym)
    if q:
        return {"sym": sym, "px": f"{q['close']:,.2f}", "pct": q["pct"], "date": q["date"],
                "fetched": q["fetched"], "stale": q["stale"], "source": q["source"]}
    try:
        from .tools.movers import verified_quote

        live = verified_quote(sym)
    except Exception:
        live = None
    if not live or live.get("price") is None:
        return {"sym": sym, "px": None, "pct": None}
    return {"sym": sym, "px": f"{float(live['price']):,.2f}", "pct": live.get("pct_change"),
            "date": str(live.get("as_of") or "")[:10], "source": live.get("source"),
            "fetched": datetime.now(timezone.utc).isoformat(timespec="minutes"),
            "market_status": live.get("market_status")}


def get_watchlist(user_id: str = "local") -> dict:
    _ensure_table()
    uid = (user_id or "local").strip()[:64] or "local"
    with _conn() as c:
        db_row = c.execute(
            "SELECT tickers_json, updated_at FROM watchlists WHERE user_id = ?",
            (uid,),
        ).fetchone()
    if db_row:
        tickers = json.loads(db_row["tickers_json"])
    else:
        tickers = list(DEFAULT_TICKERS)
    rows = [_row(t.upper()) for t in tickers]
    return {
        "user_id": uid,
        "tickers": tickers,
        "rows": rows,
        "updated_at": db_row["updated_at"] if db_row else None,
    }


def update_watchlist(user_id: str, tickers: list[str]) -> dict:
    _ensure_table()
    uid = (user_id or "local").strip()[:64] or "local"
    cleaned = []
    seen: set[str] = set()
    for t in tickers:
        s = str(t).strip().upper()
        if not s or not s.isalpha() or len(s) > 6:
            continue
        if s in seen:
            continue
        seen.add(s)
        cleaned.append(s)
    if not cleaned:
        cleaned = list(DEFAULT_TICKERS)
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO watchlists (user_id, tickers_json, updated_at) VALUES (?,?,?)",
            (uid, json.dumps(cleaned), now),
        )
    return get_watchlist(uid)
