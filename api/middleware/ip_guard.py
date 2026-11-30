from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

_ip_log: dict[str, list[float]] = defaultdict(list)
_banned: set[str] = set()

ABUSE_RULES = {
    "agent_generate": {"limit": 5, "window": 86400},
    "auth_attempt": {"limit": 10, "window": 3600},
    "api_default": {"limit": 200, "window": 3600},
}

_EVENTS_FILE = Path(__file__).resolve().parents[2] / "knowledge" / "security" / "ip-events.jsonl"


def check_ip(ip: str, action: str) -> tuple[bool, str]:
    if ip in _banned:
        return False, "ip_banned"
    rule = ABUSE_RULES.get(action, ABUSE_RULES["api_default"])
    now = time.time()
    bucket = f"{ip}:{action}"
    _ip_log[bucket] = [ts for ts in _ip_log[bucket] if now - ts < rule["window"]]
    if len(_ip_log[bucket]) >= rule["limit"]:
        if action == "auth_attempt":
            _banned.add(ip)
        return False, "rate_limited"
    _ip_log[bucket].append(now)
    return True, "ok"


def log_ip_event(ip: str, action: str, allowed: bool, reason: str) -> None:
    _EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "ts": int(time.time()),
        "ip": ip,
        "action": action,
        "allowed": allowed,
        "reason": reason,
    }
    with _EVENTS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=True) + "\n")
