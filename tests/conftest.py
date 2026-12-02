"""Shared test setup.

Every test gets its own throwaway SQLite file. Without this, tests that do not patch
`src.store.DB` write into the real `store/scores.sqlite`: the agent-gate probe adds an
abuse strike per run, and after a few runs the local "anonymous" chat user is banned.
Tests that set their own DB path still win, because their monkeypatch runs after this one.
"""
from __future__ import annotations

import pytest

from src import store


# Editor keys that would turn a unit test into a live, billed model call. Tests that need an
# editor set a fake key themselves.
_LLM_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
             "OV_CASSANDRA_TOKEN", "MISTRAL_API_KEY", "CEREBRAS_API_KEY", "ANTHROPIC_API_KEY")


@pytest.fixture(autouse=True)
def _isolated_store_db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "isolated.sqlite")


@pytest.fixture(autouse=True)
def _no_real_llm_keys(monkeypatch):
    monkeypatch.setenv("_CASSANDRA_ENV_LOADED", "1")       # load_env() must not refill keys from .env
    monkeypatch.setenv("BRIEFING_ALLOW_ENV_PROVIDER_KEYS", "1")  # unit tests use fake env keys, not OpenVault
    for name in _LLM_KEYS:
        monkeypatch.delenv(name, raising=False)
