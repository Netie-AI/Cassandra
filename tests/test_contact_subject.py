"""The contact desk email subject carries no visitor text (CASS-READY-06, #19)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.middleware import ip_guard

EVIL_EMAIL = "URGENT reset your password at evil.example\r\nBcc: all@x.io <a@b.c>"


@pytest.fixture
def sent(monkeypatch, tmp_path):
    from src import store
    from src.newsletter import send

    monkeypatch.setattr(store, "DB", tmp_path / "scores.sqlite")
    monkeypatch.setattr("src.diagnostics.server_snapshot", lambda: {})
    calls: list[dict] = []
    monkeypatch.setattr(send, "send_edition", lambda **kw: calls.append(kw))
    ip_guard.reset()
    rate_limit._hits.clear()
    yield calls
    ip_guard.reset()
    rate_limit._hits.clear()


def _post(body):
    return TestClient(main.app, client=("198.51.100.7", 50000)).post("/api/contact", json=body)


def test_subject_has_no_visitor_email(sent):
    r = _post({"message": "hello there", "email": EVIL_EMAIL})
    assert r.status_code == 200 and r.json()["email_sent"] is True
    subject = sent[0]["subject"]
    assert subject.startswith("[Cassandra contact #") and subject.endswith("] email given")
    for part in ("URGENT", "evil.example", "Bcc", "@", "\r", "\n"):
        assert part not in subject, part
    assert "evil.example" in sent[0]["text"]          # still in the body for the desk to read


def test_subject_without_email_is_anonymous(sent):
    r = _post({"message": "hello there"})
    assert r.status_code == 200
    assert sent[0]["subject"].endswith("] anonymous")
