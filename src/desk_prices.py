"""Daily closes for the desk, read from the CSV files that guanjia-prices already writes on the NAS.

DESK_PRICES_DIR holds <key>.csv (Date,Open,High,Low,Close). No network call is made here. The file time
is when the data was fetched. A missing or unreadable file gives None, never a stand-in figure.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

SOURCE = "Yahoo Finance daily close (guanjia-prices)"
STALE_DAYS = 4          # a weekend plus one holiday; older than this is labelled stale
# When each market's daily bar is final. A bar fetched before this is a running price, not a close.
_CLOSE = {"samsung": ("Asia/Seoul", 15, 30), "skhynix": ("Asia/Seoul", 15, 30),
          "tencent": ("Asia/Hong_Kong", 16, 10), "alibaba": ("Asia/Hong_Kong", 16, 10),
          "hsi": ("Asia/Hong_Kong", 16, 10), "sti": ("Asia/Singapore", 17, 20)}
_US = ("America/New_York", 16, 0)


def folder() -> Path | None:
    d = (os.getenv("DESK_PRICES_DIR") or "").strip()
    return Path(d) if d else None


def series(key: str) -> tuple[list[tuple[dt.date, float]], dt.datetime | None]:
    """Finished closes, oldest first, and the time they were fetched."""
    base, key = folder(), key.lower()
    if base is None or not re.fullmatch(r"[a-z0-9]{1,12}", key):
        return [], None
    path = base / f"{key}.csv"
    rows: dict[dt.date, float] = {}
    try:
        fetched = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc)
        with path.open(encoding="utf-8", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    day, close = dt.date.fromisoformat(r["Date"][:10]), float(r["Close"])
                except (KeyError, TypeError, ValueError):
                    continue
                if math.isfinite(close) and close > 0:
                    rows[day] = close
    except OSError:
        return [], None
    out = sorted(rows.items())
    zone, hour, minute = _CLOSE.get(key, _US)
    if out and fetched < dt.datetime.combine(out[-1][0], dt.time(hour, minute), ZoneInfo(zone)):
        out.pop()
    return out, fetched


def quote(symbol: str, *, sessions: int = 1, now: dt.datetime | None = None) -> dict | None:
    """Last close and its change over `sessions` trading days; None when the files cannot give both."""
    rows, fetched = series(symbol)
    if len(rows) <= sessions:
        return None
    day, close = rows[-1]
    today = (now or dt.datetime.now(dt.timezone.utc)).date()
    return {"close": close, "pct": round((close / rows[-1 - sessions][1] - 1) * 100, 2),
            "date": day.isoformat(), "fetched": fetched.isoformat(timespec="minutes"),
            "stale": (today - day).days > STALE_DAYS, "source": SOURCE,
            "closes": [c for _, c in rows[-30:]]}
