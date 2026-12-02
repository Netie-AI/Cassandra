"""Claude as the briefing editor: chain order, request shape, and unusable answers. No network."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import anthropic
import pytest

from src.briefing import claude_editor, writer


class _FakeMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


class _FakeClient:
    last: "_FakeClient | None" = None
    response = None

    def __init__(self, **kwargs):
        self.init = kwargs
        self.beta = SimpleNamespace(messages=_FakeMessages(type(self).response))
        type(self).last = self


def _reply(*blocks, stop="end_turn", details=None):
    return SimpleNamespace(content=list(blocks), stop_reason=stop, stop_details=details)


def _text(t):
    return SimpleNamespace(type="text", text=t)


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(anthropic, "Anthropic", _FakeClient)
    return _FakeClient


def test_no_key_no_claude_in_chain():
    assert claude_editor.editor_calls("sys") == []
    assert writer._editors(None, []) == []


def test_claude_runs_first_when_key_set(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("CLAUDE_BRIEFING_MODELS", raising=False)
    labels = [label for label, _ in writer._editors("gemini-test-key", [])]
    assert labels[0] == "claude-opus-5-5"
    assert labels[1].startswith("gemini")


def test_models_override(monkeypatch):
    monkeypatch.setenv("CLAUDE_BRIEFING_MODELS", "claude-opus-5-5, claude-sonnet-5-5")
    assert claude_editor.models() == ["claude-opus-5-5", "claude-sonnet-5-5"]


def test_request_shape_and_text_join(fake):
    fake.response = _reply(SimpleNamespace(type="thinking", thinking=""), _text('{"a": '), _text("1}"))
    out = claude_editor.generate("k", "prompt", "system text", model="claude-opus-5-5")
    assert out == '{"a": 1}'
    kw = fake.last.beta.messages.kwargs
    assert kw["model"] == "claude-opus-5-5" and kw["system"] == "system text"
    assert kw["messages"] == [{"role": "user", "content": "prompt"}]
    assert kw["output_config"] == {"effort": "high"}
    assert kw["fallbacks"] == "default" and kw["betas"] == [claude_editor.FALLBACK_BETA]
    assert "thinking" not in kw and "temperature" not in kw      # both 400 on Opus 5.5
    assert fake.last.init["api_key"] == "k"


@pytest.mark.parametrize("reply, words", [
    (_reply(stop="refusal", details=SimpleNamespace(category="cyber")), "refused (cyber)"),
    (_reply(_text('{"cut'), stop="max_tokens"), "max_tokens"),
    (_reply(SimpleNamespace(type="thinking", thinking="")), "empty reply"),
])
def test_unusable_answers_raise_with_a_safe_reason(fake, reply, words):
    fake.response = reply
    with pytest.raises(claude_editor.ClaudeStop, match=words.replace("(", r"\(").replace(")", r"\)")):
        claude_editor.generate("k", "p", "s")


def test_editor_falls_back_and_logs_claude_reason(monkeypatch, fake):
    """A refusal moves on to the next editor; the run log names Claude's stop reason."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    fake.response = _reply(stop="refusal", details=None)
    monkeypatch.setattr(writer, "RETRY_PAUSE_S", 0)
    monkeypatch.setattr(writer, "gemini_key", lambda: "")
    when = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    stories = [writer.Story(id=f"s{i}", title=f"Chip maker {i} ships a new model", summary="x",
                            url=f"https://e.com/{i}", source=f"Desk {i}", region="global",
                            published=when, channel="ai", tier=1) for i in range(3)]
    copy = writer.write_copy(stories, edition="evening", date_label="1 Dec", market_facts=[],
                             market_dirs=set(), events=[])
    assert copy["writer"] == "wire"
    assert "claude-opus-5-5: ClaudeStop refused (no category)" in copy["writer_note"]
