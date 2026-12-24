"""deploy.yml only runs on a push to master, so no pull request exercises it (CASS-READY-03, #13)."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def _steps() -> list[dict]:
    wf = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text(encoding="utf-8"))
    return wf["jobs"]["deploy"]["steps"]


def test_no_workflow_uses_the_removed_pages_action():
    assert not [p.name for p in WORKFLOWS.glob("*.yml")
                if "cloudflare/pages-action" in p.read_text(encoding="utf-8")]


def test_pages_deploy_uses_wrangler_action_pinned_to_a_commit():
    step = next(s for s in _steps() if "cloudflare/" in s.get("uses", ""))
    assert re.fullmatch(r"cloudflare/wrangler-action@[0-9a-f]{40}", step["uses"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", step["with"]["wranglerVersion"])


def test_pages_deploy_keeps_the_same_secrets_and_target():
    step = next(s for s in _steps() if "cloudflare/" in s.get("uses", ""))
    assert step["with"]["apiToken"] == "${{ secrets.CF_API_TOKEN }}"
    assert step["with"]["accountId"] == "${{ secrets.CF_ACCOUNT_ID }}"
    command = step["with"]["command"].split()
    assert command[:3] == ["pages", "deploy", "web/static"]
    assert {"--project-name=cassandra", "--branch=master"} <= set(command)
