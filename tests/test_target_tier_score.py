"""cassandra-target reads the tier's score, not today's capex signal (CASS-READY-13, #34)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.middleware import ip_guard


def _day(offset: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=offset)).isoformat()


def _row(asof: str, capex: float) -> dict:
    return {"asof": asof, "crs": 40.0, "band": "Awareness", "band_halfwidth": 2.0, "confidence": 0.8,
            "fragility": 0.5, "trigger": 0.4, "coverage": 0.25, "factors_json": "{}",
            "momentum_state": "plateau", "df_dt": 0.0, "phase": "accumulation", "phase_confidence": 0.4,
            "payload_json": json.dumps({"capex_cut_nlp": capex})}


@pytest.fixture(autouse=True)
def _store(monkeypatch, tmp_path):
    for var in ("ALLOW_X_TIER", "ALLOW_X_TIER_MASTER", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY",
                "SUPABASE_JWT_SECRET", "MASTER_EMAIL", "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    from src import store

    monkeypatch.setattr(store, "DB", tmp_path / "scores.sqlite")
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"version": 1, "rows": [_row(_day(5), 0.1), _row(_day(0), 0.9)]}))
    store.seed_scores_if_empty(seed)
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def _mult(query: str, headers=None) -> float:
    r = TestClient(main.app, client=("198.51.100.7", 50000)).get(
        f"/api/stock/cassandra-target?crs=40&morningstar_fv=100{query}", headers=headers or {})
    assert r.status_code == 200, r.text[:200]
    return r.json()["capex_mult"]


def test_free_default_uses_the_delayed_score():
    assert _mult("") == 1.0


def test_paid_default_uses_today(monkeypatch):
    monkeypatch.setenv("ALLOW_X_TIER", "true")                 # test-only tier header
    assert _mult("", {"X-Tier": "agent"}) == 0.8


def test_caller_supplied_score_is_used_as_is():
    assert _mult("&capex_score=0.9") == 0.8
