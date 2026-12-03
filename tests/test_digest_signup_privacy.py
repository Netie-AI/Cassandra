"""Digest signup does not reveal whether an address is subscribed (CASS-READY-12, #32)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.middleware import ip_guard

LEAKY = ("new", "confirmed", "subscriber_count", "resend_synced")


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for var in ("DIGEST_DOUBLE_OPTIN", "IP_DENYLIST", "IP_ALLOWLIST"):
        monkeypatch.delenv(var, raising=False)
    from src import store

    monkeypatch.setattr(store, "DB", tmp_path / "scores.sqlite")
    monkeypatch.setattr("src.newsletter.resend_contacts.add_contact", lambda *a, **k: None)
    ip_guard.reset()
    rate_limit._hits.clear()
    monkeypatch.setitem(rate_limit.LIMITS, "/api/digest/signup", (100, 300))
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def _signup(email):
    return TestClient(main.app, client=("198.51.100.7", 50000)).post(
        "/api/digest/signup", json={"email": email, "source": "newspaper"})


@pytest.mark.parametrize("double_optin", [False, True])
def test_new_and_existing_get_identical_bodies(monkeypatch, double_optin):
    if double_optin:
        monkeypatch.setenv("DIGEST_DOUBLE_OPTIN", "true")
    first = _signup("someone@example.com")
    again = _signup("someone@example.com")
    other = _signup("other@example.com")
    assert first.status_code == again.status_code == other.status_code == 200
    assert first.content == again.content == other.content
    body = first.json()
    assert body["ok"] is True and body["message"]
    assert not any(k in body for k in LEAKY)


def test_invalid_email_still_400():
    assert _signup("not-an-email").status_code == 400
