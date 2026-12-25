"""Reveal API keys from a local OpenVault instance. Never logs secret values."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import httpx


class OpenVaultError(RuntimeError):
    """Vault unreachable, sealed, or label missing. Messages are safe to log."""


def _base_url() -> str:
    return (os.getenv("OPENVAULT_URL") or "http://127.0.0.1:5000").rstrip("/")


def _admin_token_path() -> Path:
    home = os.getenv("OPENVAULT_HOME", "").strip()
    if home:
        return Path(home) / "admin_token"
    win = Path(r"C:\netie-run\openvault-home\admin_token")
    if win.is_file():
        return win
    raise OpenVaultError("OPENVAULT_HOME is not set and no default admin_token was found")


def _read_admin_token() -> str:
    path = _admin_token_path()
    if not path.is_file():
        raise OpenVaultError(f"OpenVault admin token not found at {path}")
    return path.read_text(encoding="utf-8").strip()


def _vault_status(base: str) -> dict:
    try:
        r = httpx.get(f"{base}/api/freeroute/status", timeout=5.0)
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, dict) else {}
    except httpx.HTTPError as exc:
        raise OpenVaultError(f"OpenVault is not running on {base}") from exc


@lru_cache(maxsize=64)
def reveal_key(label: str) -> str:
    """Return the active secret for an env-style label (e.g. ANTHROPIC_API_KEY). Cached in-process."""
    label = (label or "").strip()
    if not label:
        raise OpenVaultError("empty key label")
    base = _base_url()
    status = _vault_status(base)
    if status.get("sealed"):
        raise OpenVaultError("OpenVault is sealed; unlock it before revealing keys")
    admin = _read_admin_token()
    headers = {"X-OpenVault-Admin": admin}
    try:
        listed = httpx.get(f"{base}/api/keys", headers=headers, timeout=15.0)
        listed.raise_for_status()
        keys = listed.json().get("keys") or []
    except httpx.HTTPError as exc:
        raise OpenVaultError(f"OpenVault key list failed ({exc.response.status_code if exc.response else 0})") from exc
    rows = [
        k for k in keys
        if k.get("enabled") and k.get("lifecycle") == "active"
        and (k.get("label") == label or str(k.get("label") or "").startswith(f"{label} ("))
    ]
    if not rows:
        raise OpenVaultError(f"no active {label} in OpenVault")
    row = sorted(rows, key=lambda r: r.get("label") != label)[0]
    try:
        r = httpx.get(
            f"{base}/api/keys/{row['id']}/secret",
            headers={**headers, "X-OpenVault-Reveal": "intentional"},
            timeout=15.0,
        )
        r.raise_for_status()
        secret = str(r.json().get("secret") or "").strip()
    except httpx.HTTPError as exc:
        raise OpenVaultError(f"OpenVault reveal failed for {label}") from exc
    if not secret:
        raise OpenVaultError(f"OpenVault returned an empty value for {label}")
    return secret