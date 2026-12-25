"""X-Tier is a dev stub: honoured only with ALLOW_X_TIER=true (CASS-READY-07, #22)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import api.auth as auth
import api.main as main
from api import rate_limit
from api.middleware import ip_guard

REMOTE = ("198.51.100.7", 50000)


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    for var in ("ALLOW_X_TIER", "ALLOW_X_TIER_MASTER", "SUPABASE_URL",
                "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_JWT_SECRET", "MASTER_EMAIL",
                "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    from src import store

    monkeypatch.setattr(store, "DB", tmp_path / "scores.sqlite")
    store.seed_scores_if_empty(store.SEED)          # the committed real pipeline row
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def _dashboard_tier(headers):
    r = TestClient(main.app, client=REMOTE).get("/api/dashboard", headers=headers)
    assert r.status_code == 200, r.text[:200]
    return r.json()["tier"]


def test_header_ignored_when_flag_unset_and_supabase_unset():
    assert _dashboard_tier({"X-Tier": "agent"}) == "free"
    assert auth.get_user_tier(None, "agent") == "free"


@pytest.mark.parametrize("value", ["", "1", "yes", "TRUE ", "false"])
def test_only_exact_true_enables_it(monkeypatch, value):
    monkeypatch.setenv("ALLOW_X_TIER", value)
    expected = value.strip().lower() == "true"
    assert auth._x_tier_allowed() is expected


def test_flag_true_honours_header(monkeypatch):
    monkeypatch.setenv("ALLOW_X_TIER", "true")
    assert _dashboard_tier({"X-Tier": "agent"}) == "agent"


def test_master_still_needs_its_own_flag(monkeypatch):
    monkeypatch.setenv("ALLOW_X_TIER", "true")
    assert auth.get_user_tier(None, "master") == "free"


def test_supabase_check_error_does_not_open_it(monkeypatch):
    import src.db.supabase_client as sc

    def boom():
        raise RuntimeError("supabase down")

    monkeypatch.setattr(sc, "is_configured", boom)
    assert auth._x_tier_allowed() is False
