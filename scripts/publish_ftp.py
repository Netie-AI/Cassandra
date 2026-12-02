"""
scripts/publish_ftp.py: copy the built briefing site to a cPanel host over FTP with TLS
(Spaceship Web Hosting and similar). GitHub Pages keeps its copy; this is a second home for the
same files when SITE_URL points at your custom domain (see SITE_URL in .env.example).

  python scripts/publish_ftp.py SITE_DIR             upload the files that changed since last time
  python scripts/publish_ftp.py SITE_DIR --all       upload every file
  python scripts/publish_ftp.py SITE_DIR --dry-run   list what would be uploaded, connect to nothing
  python scripts/publish_ftp.py SITE_DIR --check     log in and count the remote files, upload nothing

Settings, read from the environment or .env (the password is never printed):
  SITE_FTP_HOST       the server name cPanel shows for FTP
  SITE_FTP_USER       an FTP account limited to the subdomain's folder
  SITE_FTP_PASSWORD
  SITE_FTP_DIR        folder to upload into, relative to the account's home (default: the home)
  SITE_FTP_PORT       default 21 (explicit TLS)

latest.json and index.html go last, and every file is written under a temporary name and then
renamed, so a reader never gets a page that points at a file not yet uploaded.
Exit codes: 0 done or nothing changed, 2 not configured (the laptop runner skips quietly), 1 failure.
"""
from __future__ import annotations

import argparse
import ftplib
import hashlib
import io
import json
import os
import pathlib
import posixpath
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.tools._env import load_env  # noqa: E402

STATE = ROOT / "reports" / "briefings" / "ftp-state.json"
LAST = ("latest.json", "index.html")

# Apache on cPanel does not know .webmanifest, and readers should get today's page, not a cached one.
HTACCESS = b"""# written by scripts/publish_ftp.py
AddType application/manifest+json .webmanifest
AddCharset utf-8 .html .json .txt .webmanifest
<IfModule mod_headers.c>
  <FilesMatch "\\.(html|json|txt|webmanifest)$">
    Header set Cache-Control "no-cache"
  </FilesMatch>
</IfModule>
"""


def settings() -> dict | None:
    load_env()
    cfg = {k: os.getenv(f"SITE_FTP_{k.upper()}", "").strip() for k in ("host", "user", "password", "dir", "port")}
    if not (cfg["host"] and cfg["user"] and cfg["password"]):
        return None
    cfg["port"] = int(cfg["port"] or 21)
    cfg["dir"] = cfg["dir"].strip("/")
    return cfg


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def local_files(site: pathlib.Path) -> dict[str, bytes]:
    """Every file under SITE_DIR except dotfiles, keyed by its path with forward slashes."""
    out = {}
    for p in sorted(site.rglob("*")):
        rel = p.relative_to(site)
        if p.is_file() and not any(part.startswith(".") for part in rel.parts):
            out[rel.as_posix()] = p.read_bytes()
    out[".htaccess"] = HTACCESS
    return out


def order(paths) -> list[str]:
    return sorted(paths, key=lambda r: (LAST.index(r) + 1 if r in LAST else 0, r))


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")


def connect(cfg: dict, ftp_class=ftplib.FTP_TLS):
    ftp = ftp_class(timeout=60)
    ftp.connect(cfg["host"], cfg["port"])
    ftp.login(cfg["user"], cfg["password"])
    ftp.prot_p()                                   # encrypt file transfers, not only the login
    if cfg["dir"]:
        _ensure_dir(ftp, cfg["dir"], set())
        ftp.cwd(cfg["dir"])
    return ftp


def _ensure_dir(ftp, path: str, made: set) -> None:
    so_far = ""
    for part in [p for p in path.split("/") if p]:
        so_far = f"{so_far}/{part}" if so_far else part
        if so_far in made:
            continue
        try:
            ftp.mkd(so_far)
        except ftplib.error_perm:                  # 550: already there
            pass
        made.add(so_far)


def upload(ftp, rel: str, data: bytes, made: set) -> None:
    parent = posixpath.dirname(rel)
    if parent:
        _ensure_dir(ftp, parent, made)
    tmp = rel + ".part"
    ftp.storbinary(f"STOR {tmp}", io.BytesIO(data))
    try:
        ftp.rename(tmp, rel)
    except ftplib.error_perm:                      # some servers will not rename over a file
        try:
            ftp.delete(rel)
        except ftplib.error_perm:
            pass
        ftp.rename(tmp, rel)


def _scrub(text: str, cfg: dict | None) -> str:
    if cfg and cfg.get("password"):
        text = text.replace(cfg["password"], "***")
    return text[:200]


def main(argv=None, ftp_class=ftplib.FTP_TLS) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("site")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    site = pathlib.Path(a.site)
    if not site.is_dir():
        print(f"ftp: FAIL no site folder at {site}")
        return 1
    cfg = settings()
    if cfg is None and not a.dry_run:
        print("ftp: not configured (set SITE_FTP_HOST, SITE_FTP_USER and SITE_FTP_PASSWORD in .env); skipped")
        return 2
    key = f"{cfg['user']}@{cfg['host']}/{cfg['dir']}" if cfg else "unconfigured"
    files = local_files(site)
    every = _load_state()
    done = {} if a.all else dict(every.get(key, {}))
    todo = order(r for r, data in files.items() if done.get(r) != _sha(data))

    if a.dry_run:
        print(f"ftp: {len(todo)} of {len(files)} files to upload to {key}")
        for r in todo:
            print(f"  {r}")
        return 0
    if not todo and not a.check:
        print(f"ftp: nothing changed ({len(files)} files already on {cfg['host']})")
        return 0
    ftp = None
    try:
        ftp = connect(cfg, ftp_class)
        if a.check:
            print(f"ftp: logged in to {cfg['host']} as {cfg['user']}, folder '{ftp.pwd()}' has {len(ftp.nlst())} entries")
            return 0
        made: set = set()
        for r in todo:
            upload(ftp, r, files[r], made)
            done[r] = _sha(files[r])
        print(f"ftp: uploaded {len(todo)} files to {cfg['host']}")
        return 0
    except (ftplib.all_errors + (OSError,)) as exc:
        print(f"ftp: FAIL {type(exc).__name__}: {_scrub(str(exc), cfg)}")
        return 1
    finally:
        if not a.check:
            every[key] = done
            _save_state(every)
        if ftp is not None:
            try:
                ftp.quit()
            except (ftplib.all_errors + (OSError,)):
                pass


if __name__ == "__main__":
    sys.exit(main())
