"""The desk shows real prices with date, fetch time and source, or says there is no data."""
from __future__ import annotations

import datetime as dt
import os

import pytest
from fastapi.testclient import TestClient

from src import desk_prices, market_snapshot, store

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 23, 2, 0, tzinfo=UTC)          # Wed 10:00 SGT


def _csv(folder, key, closes, fetched=dt.datetime(2026, 12, 22, 22, 45, tzinfo=UTC)):
    p = folder / f"{key}.csv"
    p.write_text("Date,Open,High,Low,Close\n" + "".join(f"{d},1,1,1,{c}\n" for d, c in closes))
    os.utime(p, (fetched.timestamp(), fetched.timestamp()))


@pytest.fixture
def prices(tmp_path, monkeypatch):
    monkeypatch.setenv("DESK_PRICES_DIR", str(tmp_path))
    return tmp_path


def test_quote_has_close_change_date_fetch_time_and_source(prices):
    _csv(prices, "nvda", [("2026-12-21", 100), ("2026-12-22", 110)])
    q = desk_prices.quote("NVDA", now=NOW)
    assert (q["close"], q["pct"], q["date"], q["stale"]) == (110.0, 10.0, "2026-12-22", False)
    assert q["fetched"].startswith("2026-12-22T22:45") and "guanjia-prices" in q["source"]


def test_old_close_is_marked_stale_and_missing_is_none(prices):
    _csv(prices, "nvda", [("2026-12-10", 100), ("2026-12-11", 101)])
    assert desk_prices.quote("NVDA", now=NOW)["stale"] is True
    assert desk_prices.quote("LEU", now=NOW) is None
    assert desk_prices.quote("../etc", now=NOW) is None


def test_bar_fetched_before_the_close_is_not_shown_as_a_close(prices):
    # 22 Dec 15:00 UTC is 10:00 in New York: that day's bar is still running
    _csv(prices, "nvda", [("2026-12-18", 99), ("2026-12-21", 100), ("2026-12-22", 120)],
         fetched=dt.datetime(2026, 12, 22, 15, 0, tzinfo=UTC))
    assert desk_prices.quote("NVDA", now=NOW)["date"] == "2026-12-21"


def test_indices_and_movers_come_from_files_only(prices):
    assert market_snapshot.index_snapshot(now=NOW)["indices"] == []
    assert market_snapshot.top_movers(now=NOW)["movers"] == []
    days = [(f"2026-12-{d:02d}", 100 + i) for i, d in enumerate(range(14, 23))]
    _csv(prices, "spx", days)
    _csv(prices, "amd", days)
    idx = market_snapshot.index_snapshot(now=NOW)["indices"]
    assert [(r["sym"], r["val"], r["date"]) for r in idx] == [("S&P 500", "108.00", "2026-12-22")]
    assert idx[0]["spark"] == [float(c) for _, c in days]
    five = market_snapshot.top_movers(tf="5D", now=NOW)["movers"]
    assert [(r["sym"], r["pct"]) for r in five] == [("AMD", round((108 / 103 - 1) * 100, 2))]
    assert market_snapshot.top_movers(tf="1M", now=NOW)["movers"] == []   # not enough history: no figure


def test_watchlist_on_the_desk_is_open_and_never_demo(prices, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "s.sqlite")
    monkeypatch.setattr("src.tools.movers.verified_quote", lambda s: None)
    _csv(prices, "nvda", [("2026-12-21", 100), ("2026-12-22", 110)])
    from api.main import app
    body = TestClient(app).get("/api/watchlist").json()
    rows = {r["sym"]: r for r in body["rows"]}
    assert rows["NVDA"]["px"] == "110.00" and rows["NVDA"]["date"] == "2026-12-22"
    assert rows["MSFT"]["px"] is None and rows["MSFT"]["pct"] is None


def test_without_the_desk_folder_free_tier_stays_locked(monkeypatch):
    monkeypatch.delenv("DESK_PRICES_DIR", raising=False)
    from api.main import app
    assert TestClient(app).get("/api/watchlist").json()["locked"] is True


def test_fear_greed_has_no_demo_fallback(monkeypatch):
    monkeypatch.setattr(market_snapshot, "_fetch_alternative_me_fng", lambda: None)
    assert market_snapshot.fear_greed()["value"] is None


def test_start_does_not_seed_a_placeholder_score(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "s.sqlite")
    from api.main import app
    with TestClient(app) as c:
        assert c.get("/api/latest").status_code == 404


def test_home_has_no_score_panel_or_demo_data():
    from api.main import WEB
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for gone in ("crs-gauge", "crs-hist-chart", "ft-chart", "demo-data.js", "analog-demo", "demo-tag"):
        assert gone not in html
    assert "cassandra.netie.ai/paper/" in html
    assert "CassandraDemo" not in (WEB / "app.js").read_text(encoding="utf-8")
