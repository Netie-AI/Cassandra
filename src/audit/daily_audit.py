"""
Daily accuracy audit — runs 05:45 MYT before morning pipeline.

Loads yesterday evening agent outputs, compares overnight price action,
writes knowledge/audits/TODAY-audit.md via Claude Sonnet.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, timedelta
from pathlib import Path

import httpx

from ..tools._env import load_env

load_env()

ROOT = Path(__file__).resolve().parents[2]

AUDIT_PROMPT = """
You are reviewing yesterday's evening Cassandra agent outputs against overnight price action.

Agent signals: {agent_outputs}
Overnight prices: {price_data}

For each signal that was directionally testable:
- Was it correct? (yes/no/partial)
- Confidence was: {{conf}}
- Actual outcome: {{outcome}}

Write a structured markdown audit. Be brutally honest. This improves future generation.
Format: ## Audit {{date}}
### Signal: [name]
**Called:** ...
**Result:** ...
**Verdict:** ✓/✗/~
"""


def _yesterday() -> date:
    return date.today() - timedelta(days=1)


def _agent_outputs_path(day: date) -> Path:
    return ROOT / "knowledge" / "agents" / f"{day.isoformat()}-1800-agent-outputs.md"


def _load_agent_outputs(day: date) -> str:
    path = _agent_outputs_path(day)
    if not path.exists():
        return f"_No evening agent outputs found at {path.name}_"
    return path.read_text(encoding="utf-8")[:16000]


def _overnight_prices(watchlist: list[str] | None = None) -> str:
    watchlist = watchlist or ["NVDA", "MU", "AMD", "MSFT", "AMZN", "QQQ", "SPY"]
    key = os.getenv("FINNHUB_API_KEY")
    if not key:
        return json.dumps({"note": "FINNHUB_API_KEY not set", "watchlist": watchlist})
    rows: list[dict] = []
    for sym in watchlist[:12]:
        try:
            r = httpx.get(
                "https://finnhub.io/api/v1/quote",
                params={"symbol": sym, "token": key},
                timeout=15,
            )
            r.raise_for_status()
            q = r.json()
            rows.append({
                "symbol": sym,
                "current": q.get("c"),
                "open": q.get("o"),
                "high": q.get("h"),
                "low": q.get("l"),
                "prev_close": q.get("pc"),
                "change_pct": round((float(q.get("c") or 0) - float(q.get("pc") or 0)) / max(float(q.get("pc") or 1), 0.01) * 100, 2),
            })
        except Exception as exc:
            rows.append({"symbol": sym, "error": str(exc)[:120]})
    return json.dumps(rows, indent=2)


def _llm_audit(agent_outputs: str, price_data: str, audit_date: date) -> str:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return (
            f"## Audit {audit_date.isoformat()}\n\n"
            "_LLM audit skipped — OPENROUTER_API_KEY not configured._\n\n"
            f"### Agent outputs excerpt\n{agent_outputs[:2000]}\n\n"
            f"### Price data\n```json\n{price_data[:2000]}\n```"
        )
    prompt = AUDIT_PROMPT.format(agent_outputs=agent_outputs[:12000], price_data=price_data[:8000])
    prompt = prompt.replace("{date}", audit_date.isoformat())
    model = os.getenv("OPENROUTER_AUDIT_MODEL", "anthropic/claude-sonnet-4-6")
    body = {
        "model": model,
        "max_tokens": 1200,
        "messages": [
            {"role": "user", "content": prompt},
        ],
    }
    r = httpx.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=body,
        timeout=90,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def run_audit(*, force: bool = False) -> Path:
    today = date.today()
    yesterday = _yesterday()
    agent_outputs = _load_agent_outputs(yesterday)
    price_data = _overnight_prices()
    body = _llm_audit(agent_outputs, price_data, today)
    out = ROOT / "knowledge" / "audits" / f"{today.isoformat()}-audit.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"---\ndate: {today.isoformat()}\nsource_evening: {yesterday.isoformat()}-1800\n---\n\n"
    )
    out.write_text(header + body, encoding="utf-8")
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Cassandra daily accuracy audit")
    p.add_argument("--run", action="store_true", help="Run audit now")
    args = p.parse_args()
    if args.run:
        path = run_audit(force=True)
        print(json.dumps({"ok": True, "path": str(path)}))
    else:
        p.print_help()


if __name__ == "__main__":
    main()
