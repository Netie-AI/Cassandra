"""scripts/publish_ftp.py against a fake FTP server: order, temp names, change detection, secrets."""
from __future__ import annotations

import ftplib
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _mod():
    spec = importlib.util.spec_from_file_location("publish_ftp", ROOT / "scripts" / "publish_ftp.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeFTP:
    files: dict = {}
    log: list = []
    fail_on: str | None = None

    def __init__(self, timeout=None):
        pass

    def connect(self, host, port):
        FakeFTP.log.append(("connect", host, port))

    def login(self, user, password):
        FakeFTP.log.append(("login", user))

    def prot_p(self):
        FakeFTP.log.append(("prot_p",))

    def mkd(self, path):
        if any(k.startswith(path + "/") for k in FakeFTP.files):
            raise ftplib.error_perm("550 exists")
        FakeFTP.log.append(("mkd", path))

    def cwd(self, path):
        FakeFTP.log.append(("cwd", path))

    def storbinary(self, cmd, fp):
        name = cmd.split(" ", 1)[1]
        if FakeFTP.fail_on and name.startswith(FakeFTP.fail_on):
            raise ftplib.error_perm(f"553 cannot write {name} for user with password hunter2")
        FakeFTP.files[name] = fp.read()
        FakeFTP.log.append(("stor", name))

    def rename(self, src, dst):
        FakeFTP.files[dst] = FakeFTP.files.pop(src)
        FakeFTP.log.append(("rename", src, dst))

    def delete(self, name):
        FakeFTP.files.pop(name, None)

    def pwd(self):
        return "/"

    def nlst(self):
        return list(FakeFTP.files)

    def quit(self):
        pass


@pytest.fixture
def env(tmp_path, monkeypatch):
    mod = _mod()
    monkeypatch.setattr(mod, "STATE", tmp_path / "state.json")
    monkeypatch.setenv("SITE_FTP_HOST", "ftp.example.test")
    monkeypatch.setenv("SITE_FTP_USER", "cassandra")
    monkeypatch.setenv("SITE_FTP_PASSWORD", "hunter2")
    site = tmp_path / "site"
    (site / "data").mkdir(parents=True)
    (site / "index.html").write_text("<p>today</p>")
    (site / "latest.json").write_text("{}")
    (site / "message.txt").write_text("hi")
    (site / "data" / "2026-11-30-morning.json").write_text("{}")
    FakeFTP.files, FakeFTP.log, FakeFTP.fail_on = {}, [], None
    return mod, site


def test_uploads_everything_with_index_last_and_via_temp_names(env, capsys):
    mod, site = env
    assert mod.main([str(site)], ftp_class=FakeFTP) == 0
    stored = [e[1] for e in FakeFTP.log if e[0] == "stor"]
    assert stored[-2:] == ["latest.json.part", "index.html.part"]
    assert all(s.endswith(".part") for s in stored)
    assert set(FakeFTP.files) == {".htaccess", "data/2026-11-30-morning.json", "index.html",
                                  "latest.json", "message.txt"}
    assert b"manifest+json" in FakeFTP.files[".htaccess"]
    assert ("prot_p",) in FakeFTP.log


def test_second_run_uploads_only_what_changed(env, capsys):
    mod, site = env
    mod.main([str(site)], ftp_class=FakeFTP)
    FakeFTP.log.clear()
    assert mod.main([str(site)], ftp_class=FakeFTP) == 0
    assert "nothing changed" in capsys.readouterr().out
    assert FakeFTP.log == []                               # did not even connect
    (site / "index.html").write_text("<p>tomorrow</p>")
    (site / "data" / "2026-12-01-morning.json").write_text("{}")
    mod.main([str(site)], ftp_class=FakeFTP)
    stored = [e[1] for e in FakeFTP.log if e[0] == "stor"]
    assert stored == ["data/2026-12-01-morning.json.part", "index.html.part"]


def test_not_configured_exits_2_without_connecting(env, monkeypatch, capsys):
    mod, site = env
    monkeypatch.delenv("SITE_FTP_PASSWORD")
    assert mod.main([str(site)], ftp_class=FakeFTP) == 2
    assert FakeFTP.log == []


def test_failure_exits_1_never_prints_the_password_and_keeps_progress(env, capsys):
    mod, site = env
    FakeFTP.fail_on = "index.html"
    assert mod.main([str(site)], ftp_class=FakeFTP) == 1
    out = capsys.readouterr().out
    assert "hunter2" not in out and "FAIL error_perm" in out
    FakeFTP.fail_on, FakeFTP.log = None, []
    assert mod.main([str(site)], ftp_class=FakeFTP) == 0
    assert [e[1] for e in FakeFTP.log if e[0] == "stor"] == ["index.html.part"]


def test_dry_run_lists_files_and_connects_to_nothing(env, capsys):
    mod, site = env
    assert mod.main([str(site), "--dry-run"], ftp_class=FakeFTP) == 0
    out = capsys.readouterr().out
    assert "5 of 5 files" in out and "index.html" in out and "hunter2" not in out
    assert FakeFTP.log == []
