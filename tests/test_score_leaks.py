"""No route hands a free caller a score newer than the free tier's 2-day delay, or S/B/C."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.middleware import ip_guard

REMOTE = ("198.51.100.7", 50000)
PAID = {"X-Tier": "agent"}
OLD, NEW = 31.37, 87.53                                        # CRS values found nowhere else in a reply
CHAT = {"message": "What is CRS fragility vs trigger for NVDA sector risk?"}


def _day(offset: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=offset)).isoformat()


def _row(asof: str, crs: float, band: str) -> dict:
    factors = {"L": 0.5, "V": 0.5, "S": 0.7171, "B": 0.7272, "C": 0.7373}
    return {"asof": asof, "crs": crs, "band": band, "band_halfwidth": 2.0, "confidence": 0.8,
            "fragility": crs / 100, "trigger": 0.4, "coverage": 0.25, "factors_json": json.dumps(factors),
            "momentum_state": "plateau", "df_dt": 0.0, "phase": "accumulation", "phase_confidence": 0.4,
            "payload_json": "{}"}


def _fill(rows: list[dict]) -> None:
    from src import store

    with store._conn() as c:
        for r in rows:
            c.execute(f"INSERT INTO daily_scores ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})",
                      tuple(r.values()))
    for r in rows:
        store.save_report_graph(
            r["asof"], {"asof": r["asof"], "crs": r["crs"], "factors": json.loads(r["factors_json"])},
            sections={"headline": f"HEADLINE-{r['band']}"})
        store.save_newspaper_body(r["asof"], "en", f"<p>{r['band']}</p>", "")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for var in ("ALLOW_X_TIER", "ALLOW_X_TIER_MASTER", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY",
                "SUPABASE_JWT_SECRET", "MASTER_EMAIL", "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setitem(rate_limit.LIMITS, "/api/agent/chat", (100, 60))
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


@pytest.fixture
def two_scores():
    _fill([_row(_day(5), OLD, "Oldband"), _row(_day(0), NEW, "Newband")])


@pytest.fixture
def only_today():
    _fill([_row(_day(0), NEW, "Newband")])


def _call(method: str, path: str, headers: dict | None = None):
    kwargs = {"json": CHAT} if method == "POST" else {}
    return TestClient(main.app, client=REMOTE).request(method, path, headers=headers or {}, **kwargs)


# Every public route that reads a stored score or edition.
SCORE_ROUTES = [
    ("GET", "/api/health"),
    ("GET", "/api/latest"),
    ("GET", f"/api/latest?asof={_day(0)}"),
    ("GET", "/api/dashboard"),
    ("GET", f"/api/dashboard?asof={_day(0)}"),
    ("GET", "/api/report/highlights"),
    ("GET", "/api/report/sections"),
    ("GET", "/api/report/html"),
    ("GET", "/api/report/archive"),
    ("GET", f"/api/report/edition?asof={_day(0)}"),
    ("GET", "/api/newspaper-body"),
    ("GET", "/api/scores/history"),
    ("POST", "/api/agent/chat"),
]


def _assert_nothing_of_today(text: str) -> None:
    assert str(NEW) not in text and "0.8753" not in text and "Newband" not in text, text[:400]
    assert "0.7171" not in text and "0.7272" not in text and "0.7373" not in text, text[:400]


@pytest.mark.parametrize("method,path", SCORE_ROUTES)
def test_free_never_sees_today(two_scores, method, path):
    _assert_nothing_of_today(_call(method, path).text)


@pytest.mark.parametrize("method,path", SCORE_ROUTES)
def test_free_never_sees_today_when_nothing_older_is_stored(only_today, method, path):
    r = _call(method, path)
    assert r.status_code < 500
    _assert_nothing_of_today(r.text)


def test_free_gets_the_delayed_score_not_nothing(two_scores):
    assert _call("GET", "/api/health").json()["crs"] == OLD
    sections = _call("GET", "/api/report/sections").json()
    assert sections["score"]["asof"] == _day(5) and sections["score"]["delayed"] is True
    assert sections["score"]["factors"] == {"L": 0.5, "V": 0.5, "S": None, "B": None, "C": None}
    assert "Oldband" in _call("GET", "/api/report/html").text
    assert str(OLD) in _call("POST", "/api/agent/chat").json()["reply"]


def test_free_released_edition_hides_locked_factors(two_scores):
    r = _call("GET", f"/api/report/edition?asof={_day(5)}")
    assert r.status_code == 200 and "0.7171" not in r.text
    assert r.json()["report"]["score"]["factors"]["L"] == 0.5


def test_free_chat_snapshot_is_delayed_when_auth_is_live(two_scores, monkeypatch):
    monkeypatch.setattr("src.tools.agent_chat.is_configured", lambda: True)
    r = _call("POST", "/api/agent/chat")
    assert r.json()["reason"] == "tier_gated" and str(OLD) in r.json()["reply"]
    _assert_nothing_of_today(r.text)


def test_highlights_for_a_day_without_a_report_never_jump_ahead(two_scores):
    """The fallback edition was the newest one stored, whatever date was asked for."""
    from src import store

    with store._conn() as c:
        c.execute("DELETE FROM report_graph WHERE asof = ?", (_day(5),))
    r = _call("GET", "/api/report/highlights")
    assert r.status_code == 200 and r.json()["asof"] != _day(0)
    _assert_nothing_of_today(r.text)


def test_paid_sees_today(two_scores, monkeypatch):
    monkeypatch.setenv("ALLOW_X_TIER", "true")                 # test-only tier header
    assert _call("GET", "/api/health", PAID).json()["crs"] == NEW
    sections = _call("GET", "/api/report/sections", PAID).json()
    assert sections["score"]["crs"] == NEW and sections["score"]["factors"]["S"] == 0.7171
    assert "Newband" in _call("GET", "/api/report/html", PAID).text
    assert str(NEW) in _call("POST", "/api/agent/chat", PAID).json()["reply"]
    assert "0.7171" in _call("GET", f"/api/report/edition?asof={_day(0)}", PAID).text


def test_health_answers_200_on_an_empty_store():
    r = _call("GET", "/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["crs"] is None
