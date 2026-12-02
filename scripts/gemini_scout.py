#!/usr/bin/env python3
"""Gemini scout over the API key: no browser, no Google sign-in.

Sends the scout prompt the Gemini app runs on a schedule (docs/BRIEFING_GEMINI_PROMPTS.md, prompt 1,
with the documented evening changes) to the Gemini API with Google Search grounding, using only
GEMINI_API_KEY or GOOGLE_API_KEY from .env. Writes inbox/gemini/<date>-scout-api.json in the format
scripts/gemini_fetch.py writes, so the build reads it when CASSANDRA_GEMINI_INBOX=1.

Nothing is invented and every row is checked before it is kept:
- the link must be one of the pages Google Search gave the model (a grounding source), or open
  (HTTP status below 400) on the site of one of those sources;
- the published time must carry a time zone and fall inside the edition's window.
Kept rows are copied as the model wrote them; a grounding redirect link is replaced by the page it
redirects to.

Exit codes: 0 rows written, 2 no API key, 3 Google Search not enabled for the key (HTTP 429 on
every model: the free tier has no search quota), 4 no row survived the checks, 1 other failure.
The key goes in a request header, never in a URL, and is never printed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.gemini_fetch import record_result  # noqa: E402
from src.briefing.gemini_inbox import SG, _parse_when, parse_markdown_response  # noqa: E402

PROMPTS = ROOT / "docs" / "BRIEFING_GEMINI_PROMPTS.md"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = "gemini-3.5-flash,gemini-3-flash-preview"
LABEL = "scout-api"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36"}
MAX_SOURCES = 40
_HEADER = "| Topic | Headline | Publisher | Published | Link | Sentence |\n|---|---|---|---|---|---|"
_MD_LINK = re.compile(r"\]\((https?://[^)\s]+)\)")
_BARE = re.compile(r"https?://[^\s|<>)\]]+")
_REDIRECT = "vertexaisearch.cloud.google.com"


def edition_for(now: dt.datetime) -> str:
    return "morning" if now.astimezone(SG).hour < 15 else "evening"


def scout_prompt(edition: str, now: dt.datetime, doc: str | None = None, *, window_hours: int = 24) -> str:
    """Prompt 1 from the prompts doc, with today's date and the edition's window written in."""
    doc = (doc if doc is not None else PROMPTS.read_text(encoding="utf-8")).replace("\r\n", "\n")
    m = re.search(r"^## 1\. Morning scout[^\n]*\n+```\n(.*?)```", doc, re.S | re.M)
    if not m:
        raise ValueError("scout prompt not found in docs/BRIEFING_GEMINI_PROMPTS.md")
    body = m.group(1).strip()
    if edition == "evening":
        body = body.replace("in this order of priority:\n",
                            "in this order of priority:\n0. How mainland China, Hong Kong and Singapore markets "
                            "closed today, and the main reason given by the publisher.\n", 1)
    body = body.replace("the last 24 hours", f"the last {window_hours} hours", 1)
    local = now.astimezone(SG)
    return (f"Today is {local:%A %d %B %Y}, {local:%H:%M} Singapore time (UTC+8).\n\n{body}\n\n"
            "Answer with the markdown table and the Sources checked line only. In Link give the full "
            "article URL, not a search page or a redirect link. In Published give the date, time and "
            "time zone, for example 30 Nov 2026 21:15 +0800.")


def ask(key: str, model: str, prompt: str, *, post=None, timeout: float = 180) -> tuple[str, list[dict]]:
    """(answer text, grounding sources [{uri, title}]) from one grounded generateContent call."""
    post = post or httpx.post
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            # Gemini 3 counts thinking inside maxOutputTokens; 16000 as in writer._editors.
            "generationConfig": {"maxOutputTokens": 16000}}
    r = post(API.format(model=model), headers={"x-goog-api-key": key}, json=body, timeout=timeout)
    r.raise_for_status()
    cand = (r.json().get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "\n".join(p["text"] for p in parts if p.get("text") and not p.get("thought"))
    chunks = (cand.get("groundingMetadata") or {}).get("groundingChunks") or []
    sources = [{"uri": c["web"]["uri"], "title": str(c["web"].get("title") or "")}
               for c in chunks if isinstance(c.get("web"), dict) and c["web"].get("uri")]
    return text, sources[:MAX_SOURCES]


def site(url_or_host: str) -> str:
    host = urlsplit(url_or_host).hostname if "://" in url_or_host else url_or_host
    return (host or "").lower().strip(".").removeprefix("www.")


def same_site(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def url_key(url: str) -> str:
    p = urlsplit(url.strip())
    return f"{site(p.hostname or '')}{p.path.rstrip('/')}"


def clean_link(cell: str) -> str:
    """The URL in a Link cell: a markdown link's target, else the first bare http(s) URL."""
    m = _MD_LINK.search(cell or "") or _BARE.search(cell or "")
    return m.group(1) if m and m.groups() else (m.group(0) if m else "")


def resolve(uri: str, *, get=None) -> str:
    """Where a grounding redirect points (one hop, not followed further). The uri itself on failure."""
    get = get or httpx.get
    if site(uri) != _REDIRECT:
        return uri
    try:
        r = get(uri, follow_redirects=False, timeout=10, headers=UA)
    except httpx.HTTPError:
        return uri
    loc = r.headers.get("location", "")
    return loc if loc.startswith("http") else uri


def opens(url: str, *, get=None) -> tuple[bool, str]:
    """(status below 400, final site) for a link, following redirects."""
    get = get or httpx.get
    try:
        r = get(url, follow_redirects=True, timeout=15, headers=UA)
    except httpx.HTTPError:
        return False, ""
    return r.status_code < 400, site(str(r.url))


def verify(text: str, sources: list[dict], *, now: dt.datetime, window_hours: int,
           get=None) -> tuple[list[dict], dict[str, int]]:
    """Rows that pass every check, and a count of dropped rows by reason."""
    get = get or httpx.get
    resolved = [resolve(s["uri"], get=get) for s in sources]
    exact = {url_key(u) for u in resolved if site(u) != _REDIRECT}
    sites = {site(u) for u in resolved if site(u) != _REDIRECT}
    sites |= {site(s["title"]) for s in sources if re.fullmatch(r"[\w.-]+\.[a-z]{2,}", s["title"].lower())}
    earliest = now - dt.timedelta(hours=window_hours + 8)    # publisher clocks and late updates
    latest = now + dt.timedelta(hours=1)
    kept: list[dict] = []
    dropped = {"no link": 0, "link not from search": 0, "no dated time zone": 0, "outside window": 0}
    for row in parse_markdown_response(text)["rows"]:
        link = clean_link(row.get("link", ""))
        if link and site(link) == _REDIRECT:
            link = resolve(link, get=get)
        if not link or site(link) == _REDIRECT:
            dropped["no link"] += 1
            continue
        when = _parse_when(row.get("published"))
        if when is None:
            dropped["no dated time zone"] += 1
            continue
        if not earliest <= when <= latest:
            dropped["outside window"] += 1
            continue
        if url_key(link) not in exact:
            ok, final = opens(link, get=get)
            if not (ok and any(same_site(final, s) or same_site(site(link), s) for s in sites)):
                dropped["link not from search"] += 1
                continue
        kept.append({**row, "link": link})
    return kept, {k: v for k, v in dropped.items() if v}


def to_markdown(rows: list[dict], sources_checked: int) -> str:
    def cell(v: str) -> str:
        return " ".join(str(v or "").replace("|", "/").split())
    lines = [f"| {cell(r.get('topic'))} | {cell(r.get('headline'))} | {cell(r.get('publisher'))} | "
             f"{cell(r.get('published'))} | {cell(r.get('link'))} | {cell(r.get('sentence'))} |" for r in rows]
    return "\n".join([_HEADER, *lines, "", f"Sources checked: {sources_checked}"]) + "\n"


def window_hours(edition: str, now: dt.datetime) -> int:
    """How far back the scout looks: the prompt's 24 hours in the morning (since Friday evening on a
    Monday, from lookback_hours.after_weekend), the edition's lookback in the evening (14)."""
    try:
        hours = yaml.safe_load((ROOT / "config" / "briefing.yaml").read_text(encoding="utf-8"))["lookback_hours"]
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        hours = {"morning": 16, "evening": 14, "after_weekend": 62}
    if edition == "morning":
        if now.astimezone(SG).weekday() == 0:
            return int(hours.get("after_weekend", 62))
        return max(int(hours.get("morning", 16)), 24)
    return int(hours.get(edition, 14))


def _now() -> dt.datetime:
    return dt.datetime.now(SG)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--edition", default="auto", choices=("auto", "morning", "evening"))
    ap.add_argument("--inbox", default=str(ROOT / "inbox" / "gemini"))
    ap.add_argument("--dry-run", action="store_true", help="print counts, write nothing")
    args = ap.parse_args(argv)

    from src.tools._env import load_env
    load_env()
    from src.briefing.editor_keys import provider_key
    key = provider_key("GEMINI_API_KEY", "GOOGLE_API_KEY")
    if not key:
        print("api scout: GEMINI_API_KEY not available (OpenVault or BRIEFING_ALLOW_ENV_PROVIDER_KEYS=1)")
        return 2
    now = _now()
    edition = edition_for(now) if args.edition == "auto" else args.edition
    window = window_hours(edition, now)
    prompt = scout_prompt(edition, now, window_hours=window)
    models = [m.strip() for m in os.getenv("GEMINI_BRIEFING_MODELS", DEFAULT_MODELS).split(",") if m.strip()]
    last, statuses = "", []
    for model in models:
        try:
            text, sources = ask(key, model, prompt)
        except httpx.HTTPStatusError as e:
            statuses.append(e.response.status_code)
            last = f"{model}: HTTP {e.response.status_code}"
            continue
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
            last = f"{model}: {type(e).__name__}"
            continue
        rows, dropped = verify(text, sources, now=now, window_hours=window)
        why = ", ".join(f"{n} {k}" for k, n in dropped.items()) or "none"
        print(f"api scout ({edition}, {model}): kept {len(rows)} row(s), {len(sources)} search source(s); dropped: {why}")
        if not rows:
            return 4
        record_result(Path(args.inbox), f"Gemini API scout ({edition})", to_markdown(rows, len(sources)),
                      dry_run=args.dry_run, now=now, label=LABEL)
        return 0
    if statuses and all(s == 429 for s in statuses):
        # Seen 2026-12-01: plain calls work on the free tier, Google Search grounding is refused on
        # every model until billing is on for the key's Google project.
        print("api scout: Google Search is not enabled for this API key (HTTP 429 on every model; "
              "the free tier has no search quota, turn on billing in Google AI Studio to use it)")
        return 3
    print(f"api scout: every model failed ({last})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
