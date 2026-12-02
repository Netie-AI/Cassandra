"""
Briefing harness: walk the Singapore schedule across several days, rebuild every slot that has
already happened, plan every slot that has not, and check the controls that keep the run honest.

  python scripts/briefing_harness.py                  # plan only: no news fetch, no model call
  python scripts/briefing_harness.py --run            # also rebuild past slots (news, prices, editor)
  python scripts/briefing_harness.py --run --probe    # also ping each editor and the publish URL
  python scripts/briefing_harness.py --date 2026-11-30 --before 1 --after 1

A past slot is rebuilt the way `python -m src.briefing --as-of` does it: news published up to the
slot, prices as they had closed by then. A future slot cannot be built (its news does not exist
yet), so the harness shows what the scheduler will do: the news window, which exchanges trade
that day, the dated events in range and the editors it will try in order.

Nothing is sent or published. Key values are never printed: only whether a key name is set.
Writes reports/harness/<stamp>.json (the ledger) and <stamp>.html (the timeline page).
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.tools._env import load_env  # noqa: E402

load_env()

from src.briefing import __main__ as cli  # noqa: E402
from src.briefing import build, editor_keys, sources, writer  # noqa: E402

OUT = ROOT / "reports" / "harness"
EXCHANGES = {"Singapore": "XSES", "Hong Kong": "XHKG", "Shanghai": "XSHG", "Tokyo": "XTKS",
             "Seoul": "XKRX", "Taipei": "XTAI", "Sydney": "XASX", "New York": "XNYS"}
KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
             "OV_CASSANDRA_TOKEN", "MISTRAL_API_KEY", "CEREBRAS_API_KEY", "RESEND_API_KEY")
PAGES_URL = "https://netie-ai.github.io/Cassandra/briefing/"


# -- schedule ----------------------------------------------------------------
def slots_on(day: dt.date, cfg: dict, tz: ZoneInfo) -> list[tuple[str, dt.datetime]]:
    out = []
    for name in build.EDITIONS:
        slot = cfg["schedule"].get(name) or {}
        if build._DAYS[day.weekday()] in slot.get("days", []):
            hh, mm = (int(x) for x in slot["time"].split(":"))
            out.append((name, dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)))
    return sorted(out, key=lambda x: x[1])


def news_window(edition: str, at: dt.datetime, cfg: dict) -> tuple[dt.datetime, dt.datetime]:
    """Same rule as build.build_edition: per-edition lookback, longer on Monday morning."""
    hours = cfg["lookback_hours"][edition]
    if edition == "morning" and at.weekday() == 0:
        hours = cfg["lookback_hours"].get("after_weekend", hours)
    return at - dt.timedelta(hours=hours), at


def exchanges_open(day: dt.date) -> dict[str, bool | None]:
    try:
        import exchange_calendars as xc
    except ImportError:
        return {k: None for k in EXCHANGES}
    out = {}
    for place, code in EXCHANGES.items():
        try:
            out[place] = bool(xc.get_calendar(code).is_session(day.isoformat()))
        except Exception:
            out[place] = None
    return out


# -- controls ----------------------------------------------------------------
def editor_chain(cfg: dict) -> list[str]:
    return [label for label, _ in writer._editors(writer.gemini_key(), cfg.get("writers") or [])]


def controls(cfg: dict, tz: ZoneInfo, now: dt.datetime, *, probe: bool) -> list[dict]:
    checks: list[dict] = []

    def add(name: str, ok: bool | None, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    keys = {k: bool(editor_keys.provider_key(k)) for k in KEY_NAMES}
    chain = editor_chain(cfg)
    vault_default = not editor_keys.allow_env_provider_keys()
    add("Editor keys from OpenVault", vault_default,
        "provider keys come from OpenVault (BRIEFING_ALLOW_ENV_PROVIDER_KEYS is not 1)"
        if vault_default else "BRIEFING_ALLOW_ENV_PROVIDER_KEYS=1: keys read from .env")
    add("API-key-only mode", os.getenv("CASSANDRA_GEMINI_INBOX", "") != "1",
        "the signed-in-browser Gemini inbox is off; editors are reached by API key"
        if os.getenv("CASSANDRA_GEMINI_INBOX", "") != "1" else "CASSANDRA_GEMINI_INBOX=1 needs a signed-in Chrome")
    add("Editor chain", bool(chain), " > ".join(chain) if chain else "no editor key set: every edition would be wire copy")
    add("Keys present (names only)", keys.get("RESEND_API_KEY", False) and bool(chain),
        ", ".join(f"{k}={'set' if v else '-'}" for k, v in keys.items()))
    m = writer.prompt_manifest()
    add("Editor prompt", True, f"version {m['version']}, {len(m['sections'])} sections, {m['chars']} chars, sha {m['sha256']}")

    bad = []
    for day in (now.date() + dt.timedelta(days=d) for d in range(7)):
        for name, at in slots_on(day, cfg, tz):
            if build.pick_edition(at + dt.timedelta(minutes=5), cfg["schedule"]) != name:
                bad.append(f"{name} {at:%a %H:%M} not picked")
            if build.pick_edition(at - dt.timedelta(minutes=5), cfg["schedule"]) is not None:
                bad.append(f"something picked before {name} {at:%a %H:%M}")
    add("Scheduler picks each slot once", not bad, "; ".join(bad) or "7 days checked: each slot fires inside its window, nothing fires early")

    future = (now + dt.timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    past = (now - dt.timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    guards = {
        "future --as-of refused": cli.main(["--edition", "morning", "--as-of", future]) == 1,
        "--as-of with --send refused": cli.main(["--edition", "morning", "--as-of", past, "--send"]) == 1,
    }
    add("Send guards", all(guards.values()), ", ".join(f"{k}: {'yes' if v else 'NO'}" for k, v in guards.items()))

    if probe:
        import httpx
        answered = []
        for label, call in writer._editors(writer.gemini_key(), cfg.get("writers") or []):
            t = time.time()
            try:
                call('{"task": "reply with the JSON object {\\"ok\\": true}"}')
                answered.append(label)
                add(f"Editor answers: {label}", True, f"{time.time() - t:.1f}s")
            except Exception as exc:          # never print str(exc): a URL may carry a key
                status = getattr(getattr(exc, "response", None), "status_code", "")
                # one editor down is a warning (the chain moves on); all down is a failure below
                add(f"Editor answers: {label}", None, f"{type(exc).__name__} {status}".strip())
        add("At least one editor answers", bool(answered),
            f"first working editor: {answered[0]}" if answered else "every editor failed: editions would be wire copy")
        try:
            r = httpx.get(PAGES_URL + "latest.json", timeout=20, follow_redirects=True)
            fresh = ""
            if r.status_code == 200:
                gen = dt.datetime.fromisoformat(r.json().get("generated_at", "1970-01-01T00:00:00+00:00"))
                fresh = f", last edition {(now - gen).total_seconds() / 3600:.0f}h old"
            add("Published site", r.status_code == 200, f"{PAGES_URL} answers HTTP {r.status_code}{fresh}")
        except Exception as exc:
            add("Published site", False, f"{PAGES_URL} unreachable ({type(exc).__name__})")
    return checks


# -- one slot ----------------------------------------------------------------
def run_slot(edition: str, at: dt.datetime, cfg: dict) -> dict:
    t = time.time()
    ed = build.build_edition(edition, cfg=cfg, now=at, reconstruct=True)
    page = cli.save(ed)
    by_channel: dict[str, int] = {}
    for s in ed["stories"]:
        by_channel[s["channel"]] = by_channel.get(s["channel"], 0) + 1
    edited = sum(1 for s in ed["stories"] if s.get("edited"))
    return {
        "built": True, "seconds": round(time.time() - t), "page": str(page.relative_to(ROOT)),
        "subject": ed["subject"], "writer": ed["writer"], "editor_attempts": ed.get("editor_attempts", []),
        "stories": len(ed["stories"]), "by_channel": by_channel, "edited": edited, "candidates": ed["candidates"],
        "market_blocks": len(ed["markets"]), "rejected": ed["rejected"], "problems": ed["problems"],
        "held": ed["held"], "publish_block": build.box_publish_block(ed), "prompt": ed.get("prompt", {}),
        "fields_blank": [f for f in ("hook", "big_picture", "market_take", "outlook") if not ed.get(f)],
    }


def plan_slot(edition: str, at: dt.datetime, cfg: dict) -> dict:
    since, until = news_window(edition, at, cfg)
    weekly = edition == "weekly"
    events = sources.upcoming_events(at.date(), horizon_days=45 if weekly else 14)
    return {
        "built": False, "news_from": since.isoformat(timespec="minutes"), "news_to": until.isoformat(timespec="minutes"),
        "market_blocks": cfg["editions"][edition]["blocks"], "editors": editor_chain(cfg),
        "events": [f"{e['name']} (in {e['days_away']} days)" for e in events],
    }


# -- page ----------------------------------------------------------------------
CSS = """
:root{--bg:#f7f5f0;--card:#fff;--ink:#1c1b19;--mute:#6b6760;--line:#e3ded4;--ok:#1d7a4f;--bad:#b3261e;--warn:#9a6700;--acc:#2f5d8a}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1d1b;--ink:#ecebe7;--mute:#a19d95;--line:#33312d;--ok:#5cc28f;--bad:#f2867c;--warn:#e0b44c;--acc:#8fb6dd}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:24px 16px 48px}h1{font:600 26px/1.2 Georgia,serif;margin:0 0 4px}
h2{font:600 18px/1.3 Georgia,serif;margin:28px 0 10px}.sub{color:var(--mute);margin:0 0 18px}
.flow{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 4px}.flow span{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:4px 9px;font-size:13px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden}
td,th{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-size:14px}th{color:var(--mute);font-weight:500}
.ok{color:var(--ok);font-weight:600}.warn{color:var(--warn);font-weight:600}.bad{color:var(--bad);font-weight:600}.na{color:var(--mute)}
.days{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}
.day{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.day h3{margin:0 0 2px;font:600 16px/1.3 Georgia,serif}.day .tag{font-size:12px;color:var(--mute)}
.slot{border-left:3px solid var(--line);padding:8px 0 8px 12px;margin:12px 0}
.slot.past{border-color:var(--ok)}.slot.future{border-color:var(--acc)}.slot.held{border-color:var(--bad)}
.slot b{font-size:14px}.k{color:var(--mute);font-size:13px}.chips{display:flex;flex-wrap:wrap;gap:4px;margin-top:4px}
.chip{font-size:12px;border:1px solid var(--line);border-radius:10px;padding:1px 8px}.chip.c{color:var(--mute);text-decoration:line-through}
a{color:var(--acc)}ul{margin:4px 0 0 18px;padding:0}li{font-size:13px}
"""


def page(data: dict) -> str:
    e = html.escape
    rows = "".join(
        f"<tr><td>{e(c['name'])}</td><td class='{'ok' if c['ok'] else ('warn' if c['ok'] is None else 'bad')}'>"
        f"{'PASS' if c['ok'] else ('WARN' if c['ok'] is None else 'FAIL')}</td><td>{e(c['detail'])}</td></tr>"
        for c in data["controls"])
    days = []
    for d in data["days"]:
        slots = []
        for s in d["slots"]:
            r = s["result"]
            cls = "held" if r.get("held") or r.get("publish_block") else ("past" if r.get("built") else "future")
            if r.get("built"):
                body = (f"<div>{e(r['subject'])}</div>"
                        f"<div class='k'>{r['stories']} stories ({', '.join(f'{v} {k}' for k, v in r['by_channel'].items())}) "
                        f"from {r['candidates']} candidates, {r['market_blocks']} market tables, {r['seconds']}s</div>"
                        f"<div class='k'>editor: {e(r['writer'])}"
                        + (f" after {len(r['editor_attempts']) - 1} failed" if len(r['editor_attempts']) > 1 else "") + "</div>"
                        f"<div class='k'>fact check removed {len(r['rejected'])} item(s)"
                        + (f"; blank: {', '.join(r['fields_blank'])}" if r['fields_blank'] else "") + "</div>"
                        + (f"<div class='bad'>would not publish: {e(r['publish_block'])}</div>" if r['publish_block'] else
                           "<div class='ok'>publishable</div>")
                        + f"<div><a href='../../{e(r['page'])}'>open edition</a></div>")
            elif r.get("error"):
                body = f"<div class='bad'>build failed: {e(r['error'])}</div>"
            elif s["when"] == "past":
                body = "<div class='k'>already happened; run with --run to rebuild it</div>"
            else:
                body = (f"<div class='k'>news window {e(r['news_from'][11:16])} {e(r['news_from'][5:10])} to {e(r['news_to'][11:16])}</div>"
                        f"<div class='k'>market tables: {e(', '.join(r['market_blocks']))}</div>"
                        f"<div class='k'>editors in order: {e(' > '.join(r['editors']) or 'none')}</div>"
                        + (f"<ul>{''.join(f'<li>{e(x)}</li>' for x in r['events'][:4])}</ul>" if r['events'] else ""))
            slots.append(f"<div class='slot {cls}'><b>{e(s['edition'].title())} {e(s['at'][11:16])}</b> "
                         f"<span class='k'>{e(s['when'])}</span>{body}</div>")
        chips = "".join(f"<span class='chip{'' if v else ' c'}'>{e(k)}</span>" for k, v in d["exchanges"].items() if v is not None)
        days.append(f"<div class='day'><h3>{e(d['label'])}</h3><div class='tag'>{e(d['date'])} · {e(d['which'])}</div>"
                    f"<div class='chips'>{chips}</div>"
                    + ("".join(slots) or "<div class='slot'><span class='k'>no edition scheduled</span></div>") + "</div>")
    flow = "".join(f"<span>{e(x)}</span>" for x in (
        "RSS feeds + prices (no key)", "second price source", "sensitive-topic filter", "editor by API key",
        "fact check vs source", "page + Chinese message", "send / publish gates"))
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Briefing Harness</title><style>{CSS}</style></head><body><main>"
            f"<h1>AI Briefing harness</h1><p class='sub'>Run at {e(data['now'][:16])} Singapore · "
            f"{'past slots rebuilt' if data['ran'] else 'plan only'} · nothing sent or published</p>"
            f"<div class='flow'>{flow}</div><h2>Controls</h2><table><tr><th>Check</th><th></th><th>Detail</th></tr>{rows}</table>"
            f"<h2>Timeline</h2><div class='days'>{''.join(days)}</div></main></body></html>")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", help="centre day, YYYY-MM-DD (default: today in Singapore)")
    ap.add_argument("--before", type=int, default=1, help="days before the centre day")
    ap.add_argument("--after", type=int, default=1, help="days after the centre day")
    ap.add_argument("--run", action="store_true", help="rebuild past slots (fetches news and calls the editor)")
    ap.add_argument("--probe", action="store_true", help="ping each editor and the published site")
    args = ap.parse_args(argv)

    cfg = sources.load_config()
    tz = ZoneInfo(cfg.get("timezone", "Asia/Singapore"))
    now = dt.datetime.now(tz)
    centre = dt.date.fromisoformat(args.date) if args.date else now.date()
    data = {"now": now.isoformat(timespec="seconds"), "ran": args.run, "controls": controls(cfg, tz, now, probe=args.probe),
            "days": []}
    for off in range(-args.before, args.after + 1):
        day = centre + dt.timedelta(days=off)
        which = {-1: "yesterday", 0: "today", 1: "tomorrow"}.get((day - now.date()).days, f"{(day - now.date()).days:+d} days")
        entry = {"date": day.isoformat(), "label": f"{day:%A %d %B}", "which": which, "exchanges": exchanges_open(day), "slots": []}
        for edition, at in slots_on(day, cfg, tz):
            when = "past" if at <= now else "future"
            if when == "past" and args.run:
                print(f"[harness] rebuilding {edition} {at:%a %d %b %H:%M} ...", flush=True)
                try:
                    result = run_slot(edition, at, cfg)
                except Exception as exc:
                    result = {"built": False, "error": f"{type(exc).__name__}"}
            elif when == "past":
                result = {"built": False}
            else:
                result = plan_slot(edition, at, cfg)
            entry["slots"].append({"edition": edition, "at": at.isoformat(timespec="minutes"), "when": when, "result": result})
        data["days"].append(entry)

    OUT.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y-%m-%d-%H%M")
    (OUT / f"{stamp}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / f"{stamp}.html").write_text(page(data), encoding="utf-8")
    (OUT / "latest.html").write_text(page(data), encoding="utf-8")

    for c in data["controls"]:
        mark = "PASS" if c["ok"] else ("WARN" if c["ok"] is None else "FAIL")
        print(f"[harness] {mark} {c['name']}: {c['detail']}")
    for d in data["days"]:
        for s in d["slots"]:
            r = s["result"]
            tail = (f"{r['writer']}, {r['stories']} stories, {len(r['rejected'])} removed by fact check"
                    + (f", BLOCKED: {r['publish_block']}" if r.get("publish_block") else "") if r.get("built")
                    else r.get("error") or ("plan only" if s["when"] == "future" else "not rebuilt"))
            print(f"[harness] {d['which']:>9} {s['edition']:<8} {s['at'][11:16]} {s['when']:<6} {tail}")
    print(f"[harness] wrote {(OUT / f'{stamp}.html').relative_to(ROOT)}")
    return 0 if all(c["ok"] is not False for c in data["controls"]) else 1


if __name__ == "__main__":
    sys.exit(main())
