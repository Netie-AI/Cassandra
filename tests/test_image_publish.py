"""What may push ghcr.io/netie-ai/cassandra:main, the tag the NAS runs, and what goes into it.

The workflow only runs on master, so nothing in a pull request exercises it. These tests read the
files instead. The image itself is built and started by the image-smoke job in ci.yml.
"""
from __future__ import annotations

import fnmatch
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
IMAGE = "ghcr.io/netie-ai/cassandra"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _triggers(workflow: dict) -> dict:
    return workflow.get("on") or workflow[True]        # YAML 1.1 reads a bare `on` as True


def _pushers() -> list[str]:
    """Workflows that log in to a registry."""
    return sorted(p.name for p in WORKFLOWS.glob("*.yml")
                  if IMAGE in p.read_text(encoding="utf-8")
                  and any(w in p.read_text(encoding="utf-8") for w in ("docker push", "push: true")))


def test_exactly_one_workflow_publishes_the_image():
    assert _pushers() == ["image.yml"]


def test_publish_waits_for_the_whole_ci_workflow():
    wf = _load("image.yml")
    publish = wf["jobs"]["publish"]
    assert publish.get("needs") in ("ci", ["ci"])
    assert wf["jobs"]["ci"]["uses"] == "./.github/workflows/ci.yml"
    assert "if" not in wf["jobs"]["ci"] and "always()" not in str(publish.get("if"))
    ci = _load("ci.yml")
    assert "workflow_call" in _triggers(ci)
    assert {"test", "image-smoke"} <= set(ci["jobs"])


def test_only_master_can_move_the_main_tag():
    """A manual run can be started on any branch; it must not replace what the NAS runs."""
    wf = _load("image.yml")
    assert set(_triggers(wf)) == {"push", "workflow_dispatch"}
    assert _triggers(wf)["push"]["branches"] == ["master"]
    assert wf["jobs"]["publish"]["if"] == "github.ref == 'refs/heads/master'"


def test_package_write_is_held_by_the_publish_job_only():
    wf = _load("image.yml")
    assert wf["permissions"] == {"contents": "read"}
    assert wf["jobs"]["publish"]["permissions"] == {"contents": "read", "packages": "write"}
    assert "permissions" not in wf["jobs"]["ci"]
    assert _load("ci.yml")["permissions"] == {"contents": "read"}


def test_checkout_token_stays_out_of_the_build_context():
    """actions/checkout writes the job token to .git/config, and the Dockerfile copies the context."""
    steps = _load("image.yml")["jobs"]["publish"]["steps"]
    checkout = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout and all((s.get("with") or {}).get("persist-credentials") is False for s in checkout)
    assert _ignored(".git/config")


def _ignored(path: str) -> bool:
    lines = [ln.strip() for ln in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()]
    patterns = [ln.rstrip("/") for ln in lines if ln and not ln.startswith("#")]
    assert not any(p.startswith("!") for p in patterns)          # no exceptions to reason about
    parents = [path, *map(str, Path(path).parents)]
    return any(fnmatch.fnmatch(p, pat.removeprefix("**/")) for p in parents for pat in patterns)


def test_local_secrets_are_ignored_by_the_build():
    for path in (".env", ".env.local", "config/settings.yaml", "config/welink.yaml", "secrets/x",
                 "server.key", "store/scores.sqlite", "config/tools/guide.md"):
        assert _ignored(path), path
    for path in ("api/main.py", "store/seed/score_history.json", "docs/METHODOLOGY.md", "web/static/index.html"):
        assert not _ignored(path), path


def test_image_runs_as_a_normal_user_with_a_healthcheck():
    runtime = (ROOT / "Dockerfile").read_text(encoding="utf-8").split("AS runtime", 1)[1]
    lines = runtime.splitlines()
    users = [ln.split()[1] for ln in lines if ln.startswith("USER ")]
    assert users == ["${APP_UID}:${APP_GID}"] and "ARG APP_UID=1200" in lines
    assert any(ln.startswith("HEALTHCHECK ") for ln in lines) and "/api/health" in runtime
