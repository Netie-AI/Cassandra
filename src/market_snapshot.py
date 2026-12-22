"""Market snapshot for homepage widgets — demo fallback when live feeds unavailable."""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from . import desk_prices

# (file key, label) for the files guanjia-prices writes. Nothing here is a price.
_INDICES = (("spx", "S&P 500"), ("ixic", "Nasdaq"), ("dji", "Dow"), ("rut", "Russell 2000"),
            ("sti", "STI"), ("hsi", "Hang Seng"))
_STOCKS = (("nvda", "NVDA"), ("tsm", "TSM"), ("avgo", "AVGO"), ("amd", "AMD"), ("samsung", "Samsung"),
           ("skhynix", "Hynix"), ("tencent", "Tencent"), ("alibaba", "Alibaba"))
_SESSIONS = {"1D": 1, "5D": 5, "1M": 21}
_SCALE = {"1D": 14.0, "5D": 16.0, "1M": 30.0}


def top_movers(tf: str = "1D", sector: str = "tech,semis", limit: int = 10, now: datetime | None = None) -> dict:
    tf = tf.upper() if tf.upper() in _SESSIONS else "1D"
    rows = []
    for key, label in _STOCKS:
        q = desk_prices.quote(key, sessions=_SESSIONS[tf], now=now)
        if q:
            rows.append({"sym": label, "pct": q["pct"], "date": q["date"], "stale": q["stale"],
                         "fetched": q["fetched"], "source": q["source"]})
    rows.sort(key=lambda r: abs(r["pct"]), reverse=True)
    return {"tf": tf, "sector": sector, "scale": _SCALE[tf], "movers": rows[: max(1, min(limit, 20))]}


def index_snapshot(now: datetime | None = None) -> dict:
    rows = []
    for key, label in _INDICES:
        q = desk_prices.quote(key, now=now)
        if q:
            rows.append({"sym": label, "val": f"{q['close']:,.2f}", "pct": q["pct"], "spark": q["closes"],
                         "date": q["date"], "stale": q["stale"], "fetched": q["fetched"], "source": q["source"]})
    return {"indices": rows}


_FNG_URL = "https://api.alternative.me/fng/"


def _fng_label_color(value: int) -> tuple[str, str]:
    if value < 45:
        return "Fear", "#B91C1C"
    if value > 55:
        return "Greed", "#15803D"
    return "Neutral", "#92400E"


def _fetch_alternative_me_fng() -> dict | None:
    """Alternative.me crypto Fear & Greed — no key, used as sentiment proxy."""
    try:
        r = httpx.get(_FNG_URL, params={"limit": 28}, timeout=8)
        r.raise_for_status()
        data = r.json().get("data") or []
        if not data:
            return None
        latest = data[0]
        value = int(latest["value"])
        label, color = _fng_label_color(value)
        spark = [float(d["value"]) for d in reversed(data)]
        ts = latest.get("timestamp")
        asof = (
            datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()
            if ts
            else datetime.now(timezone.utc).date().isoformat()
        )
        return {
            "value": value,
            "label": label,
            "color": color,
            "source": "alternative.me:fng",
            "asof": asof,
            "note": "Crypto Fear & Greed proxy until CNN equity index is wired.",
            "spark": spark,
        }
    except Exception:
        return None


def fear_greed() -> dict:
    """alternative.me crypto Fear & Greed, or an empty value when it does not answer."""
    return _fetch_alternative_me_fng() or {"value": None, "source": "alternative.me:fng"}
