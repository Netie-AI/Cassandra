"""Private GET routes refuse unauthenticated callers; public content stays open.

Ops routes use the PIPELINE_KEY guard (_require_ops). Per-user routes need a verified
Supabase session, the same check /api/auth/me and /api/billing/portal use. Tokens here are
real HS256 JWTs checked by src.db.supabase_auth.user_from_token; only the Supabase client
is stubbed out so nothing leaves the machine.
"""
from __future__ import annotations

import time

import jwt
import pytest
from fastapi.testclient import TestClient

from api import rate_limit
from api.main import app
from api.middleware import ip_guard

PIPELINE_KEY = "test-pipeline-key-123"
JWT_SECRET = "test-jwt-secret-0123456789abcdef0123456789"
REMOTE = ("198.51.100.7", 50000)
LOCAL = ("127.0.0.1", 50000)

OPS_ROUTES = [
    "/api/digest/subscribers",
    "/api/diagnostics",
    "/api/ops/runs",
    "/api/ops/run/some-run-id",
    "/api/ops/reports?date=2026-12-01",
    "/api/ops/reports/2026-12-01-morning.md",
    "/api/backtest?start=2026-01-01&end=2026-01-02",
]
# Ops routes whose handler returns 200 on an empty store once the key is given.
OPS_OK_WITH_KEY = ["/api/digest/subscribers", "/api/diagnostics", "/api/ops/runs"]

USER_ROUTES = ["/api/account/vouchers", "/api/agent/usage"]

PUBLIC_ROUTES = ["/api/health", "/api/agents/latest", "/api/report/archive", "/api/subscribe/options"]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for var in ("IP_DENYLIST", "IP_ALLOWLIST", "PIPELINE_KEY", "ALLOW_X_TIER", "MASTER_EMAIL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr("src.tools._env.load_env", lambda *a, **k: None, raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setattr("src.db.supabase_auth.get_client", lambda: None)   # no network
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def _token(secret: str = JWT_SECRET, **claims) -> str:
    payload = {"sub": "uid-1", "email": "user@example.com", "aud": "authenticated",
               "exp": int(time.time()) + 600, **claims}
    return "Bearer " + jwt.encode(payload, secret, algorithm="HS256")


def _remote() -> TestClient:
    return TestClient(app, client=REMOTE)


@pytest.mark.parametrize("path", OPS_ROUTES)
def test_ops_route_refuses_remote_without_key(path, monkeypatch):
    assert _remote().get(path).status_code == 403          # key unset: fail closed
    monkeypatch.setenv("PIPELINE_KEY", PIPELINE_KEY)
    assert _remote().get(path).status_code == 401
    assert _remote().get(path, headers={"Authorization": _token()}).status_code == 401  # a user session is not ops


@pytest.mark.parametrize("path", OPS_ROUTES)
def test_ops_route_refuses_tunnel_traffic_from_loopback(path, monkeypatch):
    """cloudflared on the same host connects from 127.0.0.1 but adds CF-Connecting-IP."""
    monkeypatch.setenv("PIPELINE_KEY", PIPELINE_KEY)
    c = TestClient(app, client=LOCAL)
    r = c.get(path, headers={"CF-Connecting-IP": "203.0.113.9", "X-Forwarded-For": "203.0.113.9"})
    assert r.status_code in (401, 403), (path, r.status_code)


@pytest.mark.parametrize("path", OPS_OK_WITH_KEY)
def test_ops_route_serves_with_key(path, monkeypatch):
    monkeypatch.setenv("PIPELINE_KEY", PIPELINE_KEY)
    r = _remote().get(path, headers={"X-Pipeline-Key": PIPELINE_KEY})
    assert r.status_code == 200, (path, r.text[:200])


def test_subscriber_emails_only_with_key(monkeypatch):
    from src.store import save_digest_subscriber

    save_digest_subscriber("reader@example.com", "test")
    monkeypatch.setenv("PIPELINE_KEY", PIPELINE_KEY)
    assert "reader@example.com" not in _remote().get("/api/digest/subscribers").text
    r = _remote().get("/api/digest/subscribers", headers={"X-Pipeline-Key": PIPELINE_KEY})
    assert r.status_code == 200 and "reader@example.com" in r.json()["recent"]


@pytest.mark.parametrize("path", USER_ROUTES)
def test_user_route_refuses_without_session(path):
    assert _remote().get(path).status_code == 401
    assert _remote().get(path, headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401
    assert _remote().get(path, headers={"Authorization": _token("wrong-secret-0123456789abcdef0123")}).status_code == 401
    assert _remote().get(path, headers={"Authorization": _token(exp=int(time.time()) - 60)}).status_code == 401


@pytest.mark.parametrize("path", USER_ROUTES)
def test_user_route_refuses_when_auth_not_configured(path, monkeypatch):
    """With Supabase unset (the NAS today) no token can verify, so the route stays shut."""
    token = _token()
    monkeypatch.delenv("SUPABASE_JWT_SECRET")
    assert _remote().get(path, headers={"Authorization": token}).status_code == 401


@pytest.mark.parametrize("path", USER_ROUTES)
def test_user_route_serves_signed_in_user(path):
    r = _remote().get(path, headers={"Authorization": _token()})
    assert r.status_code == 200, (path, r.text[:200])


def test_agent_usage_counts_the_signed_in_user():
    from datetime import datetime, timezone

    from src.store import increment_agent_usage

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    increment_agent_usage("user@example.com", day)
    increment_agent_usage("anonymous", day)
    increment_agent_usage("anonymous", day)
    r = _remote().get("/api/agent/usage?date=today", headers={"Authorization": _token()})
    assert r.status_code == 200 and r.json()["generated"] == 1


def test_agent_usage_without_an_email_is_not_the_shared_anonymous_count():
    """A Supabase session can carry no email (phone or some OAuth accounts)."""
    from datetime import datetime, timezone

    from src.store import increment_agent_usage

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    increment_agent_usage("anonymous", day)
    r = _remote().get("/api/agent/usage", headers={"Authorization": _token(email="")})
    assert r.status_code == 200 and r.json()["generated"] == 0


def test_generate_and_usage_count_under_the_same_user(monkeypatch):
    """What one signed-in user generates shows in that user's count and in nobody else's."""
    monkeypatch.setenv("ALLOW_X_TIER", "true")                 # test-only tier header
    monkeypatch.setattr("api.main.tier_caps", lambda tier: {"can_generate_agents": True})
    for claims in ({"sub": "uid-a", "email": ""}, {"sub": "uid-b", "email": "b@example.com"}):
        auth = {"Authorization": _token(**claims)}
        assert _remote().post("/api/agent/generate", json={}, headers=auth).status_code == 200
        assert _remote().get("/api/agent/usage", headers=auth).json()["generated"] == 1
    other = {"Authorization": _token(sub="uid-c", email="")}
    assert _remote().get("/api/agent/usage", headers=other).json()["generated"] == 0


@pytest.mark.parametrize("path", PUBLIC_ROUTES)
def test_public_content_stays_open(path):
    r = _remote().get(path)
    assert r.status_code == 200, (path, r.status_code, r.text[:200])
