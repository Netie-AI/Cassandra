"""Watchlist rows belong to the signed-in user (CASS-READY-10, #28)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.auth import get_user_tier
from api.middleware import ip_guard

TOKENS = {"Bearer tok-a": {"id": "uid-a", "email": "a@x.io"},
          "Bearer tok-b": {"id": "uid-b", "email": "b@x.io"}}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for var in ("ALLOW_X_TIER", "ALLOW_X_TIER_MASTER", "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    from src import store

    monkeypatch.setattr(store, "DB", tmp_path / "scores.sqlite")
    monkeypatch.setattr("src.db.supabase_auth.user_from_token", lambda auth: TOKENS.get(auth or ""))
    monkeypatch.setattr("src.tools.movers.verified_quote", lambda sym: None)   # no network
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    main.app.dependency_overrides.clear()
    ip_guard.reset()
    rate_limit._hits.clear()


def _client():
    return TestClient(main.app, client=("198.51.100.7", 50000))


def _agent():
    main.app.dependency_overrides[get_user_tier] = lambda: "agent"     # both users are Agent


def _save(token, tickers, user="whatever"):
    r = _client().post("/api/watchlist/update", json={"user": user, "tickers": tickers},
                       headers={"Authorization": token})
    assert r.status_code == 200, r.text[:200]


def _read(token, user="local"):
    r = _client().get(f"/api/watchlist?user={user}", headers={"Authorization": token})
    assert r.status_code == 200, r.text[:200]
    return r.json()["tickers"]


def test_users_cannot_read_each_other():
    _agent()
    _save("Bearer tok-a", ["AAA"], user="victim")
    assert _read("Bearer tok-a", user="victim") == ["AAA"]
    for guess in ("victim", "user:uid-a", "uid-a", "local"):
        assert "AAA" not in _read("Bearer tok-b", user=guess), guess


def test_users_cannot_write_each_other():
    _agent()
    _save("Bearer tok-a", ["AAA"], user="victim")
    for guess in ("victim", "user:uid-a", "uid-a"):
        _save("Bearer tok-b", ["BBB"], user=guess)
    assert _read("Bearer tok-a", user="victim") == ["AAA"]
    assert _read("Bearer tok-b", user="anything") == ["BBB"]


def test_dev_stub_without_token_keeps_client_user(monkeypatch):
    monkeypatch.setenv("ALLOW_X_TIER", "true")
    c = _client()
    r = c.post("/api/watchlist/update", json={"user": "local-dev1", "tickers": ["DEV"]},
               headers={"X-Tier": "agent"})
    assert r.status_code == 200
    r = c.get("/api/watchlist?user=local-dev1", headers={"X-Tier": "agent"})
    assert r.json()["tickers"] == ["DEV"]
