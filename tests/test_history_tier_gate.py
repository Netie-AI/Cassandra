"""/api/scores/history applies the free-tier delay and bounds limit (CASS-READY-08, #24)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.middleware import ip_guard

REMOTE = ("198.51.100.7", 50000)


def _day(offset: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=offset)).isoformat()


def _row(asof: str, crs: float) -> dict:
    return {"asof": asof, "crs": crs, "band": "Awareness", "band_halfwidth": 2.0, "confidence": 0.8,
            "fragility": 0.5, "trigger": 0.4, "coverage": 0.25, "factors_json": "{}",
            "momentum_state": "plateau", "df_dt": 0.0, "phase": "accumulation", "phase_confidence": 0.4,
            "payload_json": "{}"}


@pytest.fixture(autouse=True)
def store(monkeypatch, tmp_path):
    for var in ("ALLOW_X_TIER", "ALLOW_X_TIER_MASTER", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY",
                "SUPABASE_JWT_SECRET", "MASTER_EMAIL", "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    from src import store as st

    monkeypatch.setattr(st, "DB", tmp_path / "scores.sqlite")
    seed = tmp_path / "seed.json"
    rows = [_row(_day(5), 30.0), _row(_day(1), 40.0), _row(_day(0), 50.0)]
    seed.write_text(json.dumps({"version": 1, "rows": rows}))
    st.seed_scores_if_empty(seed)
    ip_guard.reset()
    rate_limit._hits.clear()
    yield st
    ip_guard.reset()
    rate_limit._hits.clear()


def _get(path, headers=None):
    r = TestClient(main.app, client=REMOTE).get(path, headers=headers or {})
    assert r.status_code == 200, r.text[:200]
    return r.json()


def test_free_history_stops_at_the_free_latest_date():
    free_asof = _get("/api/latest")["asof"]
    assert free_asof == _day(5)                                # 2-day delay picks the 5-day-old row
    hist = _get("/api/scores/history?limit=30")["history"]
    assert [h["asof"] for h in hist] == [_day(5)]
    assert all(h["asof"] <= free_asof for h in hist)


def test_paid_history_sees_today(monkeypatch):
    monkeypatch.setenv("ALLOW_X_TIER", "true")                 # test-only tier header
    hist = _get("/api/scores/history?limit=30", {"X-Tier": "agent"})["history"]
    assert [h["asof"] for h in hist] == [_day(0), _day(1), _day(5)]


@pytest.mark.parametrize("limit", [-1, 0, 100000])
def test_limit_is_bounded(monkeypatch, store, limit):
    monkeypatch.setenv("ALLOW_X_TIER", "true")
    import sqlite3

    with sqlite3.connect(store.DB) as c:
        for i in range(6, 406):
            c.execute("INSERT INTO daily_scores (asof, crs, band, fragility, trigger, confidence) "
                      "VALUES (?, 1, 'x', 0, 0, 0)", (_day(i),))
    hist = _get(f"/api/scores/history?limit={limit}", {"X-Tier": "agent"})["history"]
    assert 1 <= len(hist) <= 365
