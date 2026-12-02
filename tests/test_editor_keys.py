"""Briefing editor key resolution: OpenVault default, env opt-in."""
from __future__ import annotations

from src.briefing import editor_keys
from src.tools.openvault_client import OpenVaultError


def test_env_keys_blocked_unless_flag_is_one(monkeypatch):
    monkeypatch.delenv("BRIEFING_ALLOW_ENV_PROVIDER_KEYS", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    monkeypatch.setattr(editor_keys, "reveal_key", lambda _label: (_ for _ in ()).throw(OpenVaultError("no vault")))
    assert editor_keys.provider_key("ANTHROPIC_API_KEY") == ""


def test_env_keys_allowed_only_when_flag_is_exactly_one(monkeypatch):
    monkeypatch.setenv("BRIEFING_ALLOW_ENV_PROVIDER_KEYS", "true")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    monkeypatch.setattr(editor_keys, "reveal_key", lambda _label: "vault")
    assert editor_keys.provider_key("ANTHROPIC_API_KEY") == "vault"

    monkeypatch.setenv("BRIEFING_ALLOW_ENV_PROVIDER_KEYS", "1")
    assert editor_keys.provider_key("ANTHROPIC_API_KEY") == "from-env"


def test_vault_tried_before_giving_up(monkeypatch):
    monkeypatch.delenv("BRIEFING_ALLOW_ENV_PROVIDER_KEYS", raising=False)
    calls: list[str] = []

    def fake(label: str) -> str:
        calls.append(label)
        if label == "GOOGLE_API_KEY":
            return "g-key"
        raise OpenVaultError("miss")

    monkeypatch.setattr(editor_keys, "reveal_key", fake)
    assert editor_keys.provider_key("GEMINI_API_KEY", "GOOGLE_API_KEY") == "g-key"
    assert calls == ["GEMINI_API_KEY", "GOOGLE_API_KEY"]