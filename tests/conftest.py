"""Shared test setup.

Every test gets its own throwaway SQLite file. Without this, tests that do not patch
`src.store.DB` write into the real `store/scores.sqlite`: the agent-gate probe adds an
abuse strike per run, and after a few runs the local "anonymous" chat user is banned.
Tests that set their own DB path still win, because their monkeypatch runs after this one.
"""
from __future__ import annotations

import pytest

from src import store


@pytest.fixture(autouse=True)
def _isolated_store_db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "isolated.sqlite")
