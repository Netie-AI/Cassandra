"""The public /agents page reads /api/agents/latest, not an ops route (CASS-READY-04, #16)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import rate_limit
from api.middleware import ip_guard

REMOTE = ("198.51.100.7", 50000)
FILE = """---
run_id: run-secret-123
date: 2026-12-03
edition: evening
---

# Agent outputs · 2026-12-03 · evening

## NewsRead
```json
{"capex_cut_signal": 0.31, "note": "PAYLOAD-MARKER"}
```
## StructureRead
```json
{"breadth": 0.4}
```
"""


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    for var in ("IP_DENYLIST", "IP_ALLOWLIST", "PIPELINE_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(main, "AGENTS_DIR", tmp_path)
    ip_guard.reset()
    rate_limit._hits.clear()
    yield
    ip_guard.reset()
    rate_limit._hits.clear()


def test_remote_gets_headings_only(tmp_path):
    (tmp_path / "2026-12-02-1800-agent-outputs.md").write_text("---\ndate: 2026-12-02\n---\n## OldRead\n")
    (tmp_path / "2026-12-03-1800-agent-outputs.md").write_text(FILE, encoding="utf-8")
    r = TestClient(main.app, client=REMOTE).get("/api/agents/latest")
    assert r.status_code == 200
    assert r.json() == {"asof": "2026-12-03", "edition": "evening",
                        "agent_outputs": ["NewsRead", "StructureRead"]}
    assert "PAYLOAD-MARKER" not in r.text and "run-secret-123" not in r.text


def test_no_agent_file_is_empty_not_error():
    r = TestClient(main.app, client=REMOTE).get("/api/agents/latest")
    assert r.status_code == 200 and r.json()["agent_outputs"] == []


def test_ops_latest_is_no_longer_a_separate_open_handler():
    paths = [getattr(route, "path", "") for route in main.app.routes]
    assert "/api/ops/run/latest" not in paths


def test_agents_page_uses_public_route_and_text_rendering():
    html = (Path(main.ROOT) / "web" / "static" / "agents.html").read_text(encoding="utf-8")
    assert "/api/agents/latest" in html and "/api/ops/" not in html
    assert "${row}" not in html and "textContent = row" in html
