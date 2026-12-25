"""Ops, pipeline and customer-data routes fail closed for remote callers (CASS-READY-01, #11)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import rate_limit
from api.main import app
from api.middleware import ip_guard

# (method, path) for every route behind the ops guard. Remote callers must never reach the handler
# without the key, so a refusal is all these tests need; no store or provider is touched.
GUARDED = [
    ("get", "/api/digest/subscribers"),
    ("post", "/api/newsletter/dispatch"),
    ("get", "/api/backtest?start=2026-01-01&end=2026-01-02"),
    ("post", "/api/run"),
    ("get", "/api/diagnostics"),
    ("get", "/api/ops/runs"),
    ("post", "/api/ops/pipeline/trigger"),
    ("post", "/api/ops/newsletter/send"),
    ("get", "/api/ops/reports"),
    ("get", "/api/ops/run/run-1"),
    ("get", "/api/ops/reports/2026-12-03-morning.md"),
]

KEY = "test-pipeline-key-123"
REMOTE = ("198.51.100.7", 50000)
LOCAL = ("127.0.0.1", 50000)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for var in ("IP_DENYLIST", "IP_ALLOWLIST", "PIPELINE_KEY"):
        monkeypatch.delenv(var, raising=False)
    # Pin the key so load_env() inside a route cannot pull one from a developer .env.
    monkeypatch.setattr("src.tools._env.load_env", lambda *a, **k: None, raising=False)
    ip_guard.reset()
    rate_limit._hits.clear()
    # dispatch allows 1 call an hour per IP; these tests call it several times to check the guard.
    monkeypatch.setitem(rate_limit.LIMITS, "/api/newsletter/dispatch", (100, 3600))
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def _call(client: TestClient, method: str, path: str, headers: dict | None = None):
    kwargs = {"headers": headers or {}}
    if method == "post":
        kwargs["json"] = {}
    return getattr(client, method)(path, **kwargs)


@pytest.mark.parametrize("method,path", GUARDED)
def test_remote_without_configured_key_is_refused(method, path):
    r = _call(TestClient(app, client=REMOTE), method, path)
    assert r.status_code == 403, (path, r.status_code, r.text[:200])


@pytest.mark.parametrize("method,path", GUARDED)
def test_remote_with_wrong_key_is_refused(method, path, monkeypatch):
    monkeypatch.setenv("PIPELINE_KEY", KEY)
    c = TestClient(app, client=REMOTE)
    assert _call(c, method, path).status_code == 401
    assert _call(c, method, path, {"X-Pipeline-Key": "wrong"}).status_code == 401
    assert _call(c, method, path, {"Authorization": "Bearer wrong"}).status_code == 401


@pytest.mark.parametrize("method,path", GUARDED)
def test_loopback_behind_a_proxy_counts_as_remote(method, path):
    c = TestClient(app, client=LOCAL)
    for header in ("X-Forwarded-For", "X-Real-IP", "Forwarded", "CF-Connecting-IP"):
        r = _call(c, method, path, {header: "203.0.113.9"})
        assert r.status_code == 403, (path, header, r.status_code)


def test_right_key_passes_header_and_bearer(monkeypatch):
    monkeypatch.setenv("PIPELINE_KEY", KEY)
    c = TestClient(app, client=REMOTE)
    r = c.get("/api/diagnostics", headers={"X-Pipeline-Key": KEY})
    assert r.status_code == 200 and "app_version" in r.json()
    r = c.get("/api/diagnostics", headers={"Authorization": f"Bearer {KEY}"})
    assert r.status_code == 200


def test_direct_local_needs_no_key():
    r = TestClient(app, client=LOCAL).get("/api/diagnostics")
    assert r.status_code == 200 and "app_version" in r.json()


def test_public_health_stays_open():
    r = TestClient(app, client=REMOTE).get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def _guarded_routes() -> set[tuple[str, str]]:
    """Every (method, path template) whose handler depends on the ops guard."""
    import api.main as main

    out = set()
    for route in main.app.routes:
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        if any(d.call is main._require_ops for d in dependant.dependencies):
            for method in route.methods:
                out.add((method.lower(), route.path))
    return out


def test_every_guarded_route_is_in_the_test_list():
    import api.main as main

    covered = set()
    for method, path in GUARDED:
        bare = path.split("?")[0]
        for route in main.app.routes:
            match, _ = route.matches({"type": "http", "path": bare, "method": method.upper()})
            if match.name == "FULL":
                covered.add((method, route.path))
                break
    missing = _guarded_routes() - covered
    assert not missing, f"ops-guarded routes with no fail-closed test: {sorted(missing)}"
    assert len(_guarded_routes()) >= 11
