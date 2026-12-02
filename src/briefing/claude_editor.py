"""Claude (Anthropic API, ANTHROPIC_API_KEY) as the briefing editor.

Runs first in writer._editors when the key is set: the founder asked for Claude to write the
briefing (2026-12-01). The same fact check runs on its copy as on every other editor's, and
Gemini and the configured writers stay behind it as fallbacks.

By default the key is revealed from the laptop's OpenVault at call time (see editor_keys.py).
Set BRIEFING_ALLOW_ENV_PROVIDER_KEYS=1 only for local dev with keys in .env.
"""
from __future__ import annotations

import os

from .editor_keys import provider_key

DEFAULT_MODEL = "claude-opus-5-5"
# The edit picks stories and writes every line the fact check then holds it to: thinking work.
DEFAULT_EFFORT = "high"
# A policy decline is re-run on the server's default fallback model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeStop(ValueError):
    """Claude answered but the answer is unusable (refused, cut off, or empty). Safe to log: it
    carries the stop reason, never the request."""


def claude_key() -> str:
    return provider_key("ANTHROPIC_API_KEY")


def models() -> list[str]:
    """CLAUDE_BRIEFING_MODELS overrides, comma separated, tried in order."""
    return [m.strip() for m in os.getenv("CLAUDE_BRIEFING_MODELS", DEFAULT_MODEL).split(",") if m.strip()]


def generate(key: str, prompt: str, system: str, *, model: str = DEFAULT_MODEL, max_tokens: int = 16000,
             effort: str | None = None, timeout: float = 300) -> str:
    """One Messages API call. Returns the text blocks joined (thinking blocks are skipped).
    The SDK retries 429, 5xx and connection errors once; anything else raises to the caller,
    which moves on to the next editor."""
    import anthropic                    # lazy: the page build and the tests never need it

    client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=1)
    response = client.beta.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": effort or os.getenv("CLAUDE_BRIEFING_EFFORT", DEFAULT_EFFORT)},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        category = getattr(response.stop_details, "category", None) if response.stop_details else None
        raise ClaudeStop(f"refused ({category or 'no category'})")
    if response.stop_reason == "max_tokens":
        raise ClaudeStop(f"cut off at max_tokens={max_tokens}")
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise ClaudeStop(f"empty reply (stop_reason={response.stop_reason})")
    return text


def editor_calls(system: str, *, max_tokens: int = 16000) -> list[tuple[str, object]]:
    """(label, call) pairs for writer._editors; empty when ANTHROPIC_API_KEY is not set."""
    key = claude_key()
    if not key:
        return []
    return [(m, lambda p, m=m: generate(key, p, system, model=m, max_tokens=max_tokens)) for m in models()]
