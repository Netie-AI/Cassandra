"""The editor prompt is built from named sections and must agree with the fact checker.

If the prompt teaches something the checker rejects, the model's copy is thrown away and readers
get the publisher's wording instead, so these tests pin the prompt to the checker.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from src.briefing import writer
from src.tools.copy_lint import lint_no_em_dash

ROOT = Path(__file__).resolve().parent.parent


def test_prompt_is_assembled_from_every_section_in_order():
    text = writer.system_prompt()
    heads = ["ROLE", "INPUT", "OUTPUT", "PICKING STORIES", "WRITING", "HOUSE LAYOUT", "WORKED EXAMPLE",
             "ACCURACY", "NEUTRALITY AND RESPECT", "FORMAT", "SELF-CHECK"]
    positions = [text.index(h) for h in heads]
    assert positions == sorted(positions)
    assert writer.SYSTEM == text


def test_skip_drops_only_the_named_section():
    text = writer.system_prompt(skip=("example",))
    assert "WORKED EXAMPLE" not in text and "SELF-CHECK" in text


def test_manifest_names_version_and_hash():
    m = writer.prompt_manifest()
    assert m["version"] == writer.PROMPT_VERSION
    assert m["sections"][0] == "role" and m["sections"][-1] == "self_check"
    assert re.fullmatch(r"[0-9a-f]{12}", m["sha256"]) and m["chars"] == len(writer.SYSTEM)


def test_self_check_lists_every_stock_phrase_the_checker_rejects():
    listed = writer._SELF_CHECK.lower()
    for phrase in ("underscores", "highlights", "showcases", "pivotal", "crucial", "robust", "seamless",
                   "delve", "notably", "furthermore", "moreover", "marks a significant", "in a move that"):
        assert writer.stock_phrase(phrase), phrase           # the checker rejects it ...
        assert phrase in listed, phrase                      # ... and the model is told so


def test_self_check_names_every_cause_phrase_the_checker_rejects():
    listed = writer._SELF_CHECK.lower()
    for phrase in ("because of", "due to", "thanks to", "caused by", "driven by", "as a result of", "after the"):
        assert writer.check_free_text(f"Markets rose {phrase} the news.", {"up"}), phrase
        assert f'"{phrase}"' in listed, phrase


CANDIDATE = ("Acme to build S$2 billion data centre in Jurong "
             "Acme said on Tuesday it will build a S$2 billion data centre in Jurong, its largest in Asia.")


def test_worked_example_strong_copy_passes_the_checker():
    assert writer.check_story_text("Acme plans S$2 billion data centre in Jurong", CANDIDATE) == []
    assert writer.check_story_text(
        "Acme said it will build a S$2 billion data centre in Jurong, its largest in Asia.", CANDIDATE) == []
    why = "For Singapore firms that rent computing power, more local capacity could shorten waiting times."
    assert writer.check_story_text(why, CANDIDATE) == [] and not writer.stock_phrase(why)
    strong = ("Several of today's AI stories point the same way: more of the money is going into the "
              "buildings and power that models run on.")
    assert writer.check_free_text(strong) == []


def test_worked_example_weak_copy_fails_the_checker():
    assert writer.check_story_text("Acme pours S$2.5bn into AI", CANDIDATE)
    assert writer.stock_phrase("This underscores a pivotal shift.")
    assert writer.check_free_text("Markets rallied because of AI optimism and will keep rising.", {"up"})


def test_gemini_key_falls_back_to_google_api_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "g-key")
    assert writer.gemini_key() == "g-key"
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    assert writer.gemini_key() == "gem-key"


def test_lint_turns_lookalike_hyphens_and_spaces_into_plain_ones():
    assert lint_no_em_dash("self‑improvement at S$2 bn") == "self-improvement at S$2 bn"
    assert lint_no_em_dash("a — b") == "a, b"


def _harness():
    spec = importlib.util.spec_from_file_location("briefing_harness", ROOT / "scripts" / "briefing_harness.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_harness_schedule_and_news_window():
    h = _harness()
    from src.briefing import sources
    cfg = sources.load_config()
    tz = ZoneInfo("Asia/Singapore")
    assert [e for e, _ in h.slots_on(dt.date(2026, 11, 29), cfg, tz)] == ["weekly"]          # Sunday
    assert [e for e, _ in h.slots_on(dt.date(2026, 11, 30), cfg, tz)] == ["morning", "evening"]
    monday = dt.datetime(2026, 11, 30, 7, 30, tzinfo=tz)
    since, until = h.news_window("morning", monday, cfg)
    assert until - since == dt.timedelta(hours=cfg["lookback_hours"]["after_weekend"])


def test_harness_controls_without_keys_flag_the_missing_editor():
    h = _harness()
    from src.briefing import sources
    cfg = sources.load_config()
    tz = ZoneInfo("Asia/Singapore")
    checks = {c["name"]: c for c in h.controls(cfg, tz, dt.datetime.now(tz), probe=False)}
    assert checks["Editor chain"]["ok"] is False                  # conftest removes every key
    assert checks["Scheduler picks each slot once"]["ok"] is True
    assert checks["Send guards"]["ok"] is True


def test_harness_never_prints_a_key_value(monkeypatch):
    h = _harness()
    from src.briefing import sources
    monkeypatch.setenv("GROQ_API_KEY", "SENTINEL-VALUE-123")
    cfg = sources.load_config()
    tz = ZoneInfo("Asia/Singapore")
    checks = h.controls(cfg, tz, dt.datetime.now(tz), probe=False)
    assert "SENTINEL" not in str(checks)
    assert any("GROQ_API_KEY=set" in c["detail"] for c in checks)
