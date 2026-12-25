"""OpenVault reveal client (offline)."""
from __future__ import annotations

import pytest

from src.tools import openvault_client as ov


def test_reveal_picks_plain_label_first(monkeypatch, tmp_path):
    admin = tmp_path / "admin_token"
    admin.write_text("admin-secret", encoding="utf-8")
    monkeypatch.setenv("OPENVAULT_HOME", str(tmp_path))
    monkeypatch.setenv("OPENVAULT_URL", "http://127.0.0.1:5999")
    ov.reveal_key.cache_clear()

    calls: list[str] = []

    class FakeResp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    class FakeClient:
        def get(self, url, **kwargs):
            calls.append(url)
            if url.endswith("/api/freeroute/status"):
                return FakeResp({"sealed": False})
            if url.endswith("/api/keys"):
                return FakeResp({"keys": [
                    {"id": "2", "label": "ANTHROPIC_API_KEY (.env)", "enabled": True, "lifecycle": "active"},
                    {"id": "1", "label": "ANTHROPIC_API_KEY", "enabled": True, "lifecycle": "active"},
                ]})
            if "/secret" in url:
                assert kwargs["headers"]["X-OpenVault-Reveal"] == "intentional"
                return FakeResp({"secret": "anthropic-plain"})
            raise AssertionError(url)

    monkeypatch.setattr(ov.httpx, "get", lambda url, **kwargs: FakeClient().get(url, **kwargs))
    assert ov.reveal_key("ANTHROPIC_API_KEY") == "anthropic-plain"
    assert any("/api/keys/1/secret" in u for u in calls)