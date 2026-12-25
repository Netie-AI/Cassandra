#!/usr/bin/env python3
"""Fail when the page readers open does not show the edition that is due.

Reads the front page of The Cassandra (https://cassandra.netie.ai/paper/) and compares the date and
the edition name printed on it with the publishing schedule, Singapore time:

  Monday to Friday 07:15   Pre-market Edition (Monday: Week Ahead)
  Monday to Friday 17:45   Evening Edition (Friday: Week in Review)

An edition counts as due 45 minutes after its slot. A weekend expects Friday's evening edition.

HTTP dates are never used: GitHub Pages stamps every file with the time of the last deploy, so a page
nobody has updated for weeks looks minutes old. That kept this check green from 3 to 25 December 2026
while briefing/data did not change.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from zoneinfo import ZoneInfo

SG = ZoneInfo("Asia/Singapore")
PAGE_URL = "https://cassandra.netie.ai/paper/"
GRACE = dt.timedelta(minutes=45)
SLOTS = ((dt.time(7, 15), "morning"), (dt.time(17, 45), "evening"))
EDITIONS = {"Pre-market Edition": "morning", "Week Ahead": "morning",
            "Midday Edition": "midday", "Evening Edition": "evening", "Week in Review": "evening"}
_TITLE = re.compile(r"<title>[^<]*?(\d{4}-\d{2}-\d{2})[^<]*</title>")
_LABEL = re.compile("<span>(" + "|".join(EDITIONS) + ")</span>")


def due(now: dt.datetime) -> tuple[dt.date, str]:
    """(date, "morning" or "evening") of the newest edition that should be on the page."""
    local = now.astimezone(SG) - GRACE
    day = local.date()
    while True:
        if day.weekday() < 5:
            for at, part in reversed(SLOTS):
                if dt.datetime.combine(day, at, SG) <= local:
                    return day, part
        day -= dt.timedelta(days=1)


def shown(html: str) -> tuple[dt.date, str] | None:
    """(date, edition name) printed on the page, None when either cannot be read."""
    title, label = _TITLE.search(html or ""), _LABEL.search(html or "")
    if not title or not label:
        return None
    try:
        return dt.date.fromisoformat(title.group(1)), label.group(1)
    except ValueError:
        return None


def decide(now: dt.datetime, status: int, html: str) -> tuple[int, str]:
    """(exit code, one-line reason)."""
    day, part = due(now)
    want = f"the {day:%a} {day} {part} edition is due"
    if status != 200:
        return 1, f"{PAGE_URL} answered {status or 'nothing'}; {want}"
    got = shown(html)
    if got is None:
        return 1, f"no date and edition name could be read on {PAGE_URL}; {want}"
    rank = {"morning": 0, "midday": 1, "evening": 2}
    have = f"the page shows {got[0]} {got[1]}"
    if (got[0], rank[EDITIONS[got[1]]]) < (day, rank[part]):
        return 1, f"STALE: {have}; {want}"
    return 0, f"{have}; {want}"


def main() -> int:
    import httpx
    try:
        r = httpx.get(PAGE_URL, timeout=30, follow_redirects=True,
                      headers={"User-Agent": "cassandra-briefing-deadman", "Cache-Control": "no-cache"})
        status, html = r.status_code, r.text
    except httpx.HTTPError as exc:
        print(f"fetch failed: {type(exc).__name__}")
        status, html = 0, ""
    code, msg = decide(dt.datetime.now(dt.timezone.utc), status, html)
    print(msg)
    return code


if __name__ == "__main__":
    sys.exit(main())
