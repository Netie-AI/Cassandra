"""Phase 16 schedule, knowledge graph, and tier gate tests."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

from api.auth import normalize_tier, tier_caps, subscription_checkout_options
from src.orchestrator import EDITION_CONTEXT, get_edition
from src.store import append_signal_history, list_report_markdown, save_report_markdown


def test_get_edition_morning():
    with patch("src.orchestrator.dt.datetime") as mock_dt:
        mock_dt.utcnow.return_value = datetime(2026, 6, 26, 2, 0)
        assert get_edition() == "morning"


def test_get_edition_evening():
    with patch("src.orchestrator.dt.datetime") as mock_dt:
        mock_dt.utcnow.return_value = datetime(2026, 6, 26, 14, 0)
        assert get_edition() == "evening"


def test_edition_context_keys():
    assert set(EDITION_CONTEXT) == {"morning", "evening"}


def test_vip_tier_caps():
    caps = tier_caps("vip")
    assert caps["can_generate_agents"] is True
    assert caps["can_chat"] is True


def test_vip_no_trial():
    opts = subscription_checkout_options("agent", is_first_subscription=True)
    assert opts["trial_days"] == 0


def test_normalize_tier_aliases():
    assert normalize_tier("api") == "agent"
    assert normalize_tier("VIP") == "agent"


def test_save_and_list_report_markdown(tmp_path, monkeypatch):
    import src.store as store

    monkeypatch.setattr(store, "ROOT", tmp_path)
    save_report_markdown("morning", "en", "# Hello", "run-test")
    files = list_report_markdown(date=datetime.utcnow().strftime("%Y-%m-%d"), edition="morning")
    assert any(f.endswith("-EN.md") for f in files)


def test_append_signal_history(tmp_path, monkeypatch):
    import src.store as store

    monkeypatch.setattr(store, "ROOT", tmp_path)
    append_signal_history({"date": "2026-06-26", "crs": 40.0, "f": 0.7, "t": 0.3})
    path = tmp_path / "knowledge" / "graph" / "signal-history.jsonl"
    assert path.exists()
    assert "crs" in path.read_text(encoding="utf-8")
