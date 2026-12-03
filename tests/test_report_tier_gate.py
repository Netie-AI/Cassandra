"""Report routes apply the free-tier delay (CASS-READY-09, #26)."""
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


def _day(offset: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=offset)).isoformat()


def _row(asof: str, crs: float) -> dict:
    return {"asof": asof, "crs": crs, "band": "Awareness", "band_halfwidth": 2.0, "confidence": 0.8,
            "fragility": 0.5, "trigger": 0.4, "coverage": 0.25, "factors_json": "{}",
            "momentum_state": "plateau", "df_dt": 0.0, "phase": "accumulation", "phase_confidence": 0.4,
            "payload_json": "{}"}


@pytest.fixture(autouse=True)
def _store(monkeypatch, tmp_path):
    for var in ("ALLOW_X_TIER", "ALLOW_X_TIER_MASTER", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY",
                "SUPABASE_JWT_SECRET", "MASTER_EMAIL", "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    from src import store as st

    monkeypatch.setattr(st, "DB", tmp_path / "scores.sqlite")
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"version": 1, "rows": [_row(_day(5), 30.0), _row(_day(0), 50.0)]}))
    st.seed_scores_if_empty(seed)
    for off, word in ((5, "OLD"), (0, "TODAY")):
        st.save_report_graph(_day(off), {"crs": 1.0}, sections={"headline": f"{word}-HEADLINE"})
        st.save_newspaper_body(_day(off), "en", f"<p>{word}-BODY</p>", "")
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def _get(path, headers=None):
    return TestClient(main.app, client=REMOTE).get(path, headers=headers or {})


def test_free_edition_stops_at_the_free_date():
    assert _get("/api/latest").json()["asof"] == _day(5)
    r = _get(f"/api/report/edition?asof={_day(0)}")
    assert r.status_code == 403 and "TODAY-HEADLINE" not in r.text
    assert _get(f"/api/report/edition?asof={_day(5)}").status_code == 200


def test_free_newspaper_body_defaults_to_the_free_date():
    r = _get("/api/newspaper-body")
    assert r.status_code == 200 and "OLD-BODY" in r.text
    r = _get(f"/api/newspaper-body?date={_day(0)}")
    assert r.status_code == 403 and "TODAY-BODY" not in r.text


def test_free_archive_lists_only_released_editions():
    eds = _get("/api/report/archive").json()["editions"]
    assert [e["asof"] for e in eds] == [_day(5)]


def test_paid_sees_today(monkeypatch):
    monkeypatch.setenv("ALLOW_X_TIER", "true")                 # test-only tier header
    r = _get(f"/api/report/edition?asof={_day(0)}", PAID)
    assert r.status_code == 200 and "TODAY-HEADLINE" in r.text
    assert "TODAY-BODY" in _get("/api/newspaper-body", PAID).text
    eds = _get("/api/report/archive", PAID).json()["editions"]
    assert [e["asof"] for e in eds] == [_day(0), _day(5)]
