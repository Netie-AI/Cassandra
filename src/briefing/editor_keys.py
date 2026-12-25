"""Resolve briefing editor API keys: OpenVault by default, plain .env only on opt-in."""
from __future__ import annotations

import os

from src.tools._env import load_env
from src.tools.openvault_client import OpenVaultError, reveal_key

ALLOW_ENV_VAR = "BRIEFING_ALLOW_ENV_PROVIDER_KEYS"


def allow_env_provider_keys() -> bool:
    """When unset or any value other than ``1``, provider keys come from OpenVault only."""
    return os.getenv(ALLOW_ENV_VAR, "").strip() == "1"


def provider_key(*env_names: str) -> str:
    """First matching key for briefing editors. Never logs the value."""
    load_env()
    names = [n for n in env_names if n]
    if not names:
        return ""
    if allow_env_provider_keys():
        for name in names:
            val = os.environ.get(name, "").strip()
            if val:
                return val
        return ""
    for name in names:
        try:
            return reveal_key(name)
        except OpenVaultError:
            continue
    return ""