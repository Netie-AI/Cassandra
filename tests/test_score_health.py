"""GET /api/health/score tells an uptime monitor that the daily score stopped (CASS-READY-14, #36)."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.middleware import ip_guard

MONDAY = date(2026, 12, 7)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for var in ("SCORE_MAX_AGE_WEEKDAYS", "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr("src.diagnostics._utc_today", lambda: MONDAY)
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def _get(path: str = "/api/health/score"):
    return TestClient(main.app, client=("198.51.100.7", 50000)).get(path)


def _store(asof: str) -> None:
    from src import store

    with store._conn() as c:
        c.execute("INSERT INTO daily_scores (asof, crs, band) VALUES (?, 41.0, 'x')", (asof,))


@pytest.mark.parametrize("asof,age,stale", [
    ("2026-12-07", 0, False),       # today
    ("2026-12-08", 0, False),       # the box runs on Singapore time, a day ahead of UTC in the morning
    ("2026-12-05", 1, False),       # a Saturday score: only Monday has passed
    ("2026-12-04", 1, False),       # last Friday
    ("2026-12-03", 2, False),       # at the default limit
    ("2026-12-02", 3, True),
    ("2026-06-25", 117, True),
])
def test_age_counts_weekdays(asof, age, stale):
    _store(asof)
    r = _get()
    assert r.json() == {"asof": asof, "age_weekdays": age, "stale": stale}
    assert r.status_code == (503 if stale else 200)


def test_no_score_is_503():
    r = _get()
    assert r.status_code == 503
    assert r.json() == {"asof": None, "age_weekdays": None, "stale": True}


def test_limit_comes_from_the_environment(monkeypatch):
    _store("2026-12-02")
    monkeypatch.setenv("SCORE_MAX_AGE_WEEKDAYS", "5")
    assert _get().status_code == 200


@pytest.mark.parametrize("value", ["", "soon", "-1"])
def test_unusable_limit_falls_back_to_two(monkeypatch, value):
    monkeypatch.setenv("SCORE_MAX_AGE_WEEKDAYS", value)
    _store("2026-12-02")
    assert _get().status_code == 503


def test_process_health_stays_200_with_a_stale_score():
    _store("2026-06-25")
    assert _get().status_code == 503
    r = _get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
