"""
briefing/comic.py: the weekly comic, a 4-panel strip in Chinese about the week's AI and markets.

  python -m src.briefing.comic DATA_DIR OUT_DIR      (DATA_DIR: edition JSON files; OUT_DIR: where
                                                       comic-<date>.png / .svg / .json are written)

Two original characters, 小卡 (an owl analyst) and 阿克 (a robot), drawn as simple vector art.
No real person is drawn or named, no photo is used.

The script comes from any configured AI editor (Gemini, else OpenVault on the box, ...) and is
checked before it is drawn: no digits (numbers stay in the newsletter, where they are checked
against prices), no sensitive topics (config/briefing.yaml), no gossip or insults, no person names
from the week's stories, fixed lengths. A script that fails, or no editor at all, gives a plain
fallback built from the week's checked headlines. The output says which one was used.
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import pathlib
import re
import sys
from html import escape
from typing import Any, Callable

from . import message_zh, sources, writer

WHO = ("小卡", "阿克")
SCENES = ("chip", "chart_up", "chart_down", "robot", "globe", "factory", "lab", "calm")
MAX_SAYS, MAX_TITLE = 38, 14

SYSTEM_COMIC = """\
你是一位科技漫画编剧。为一家大型科技公司员工的每周简报写一则四格漫画脚本，用简体中文。
角色只有两个原创角色：小卡（一只冷静的猫头鹰分析师）和阿克（一个乐观、好奇的机器人）。
内容基于输入的本周新闻标题，轻松、友善、有一点幽默，最后一格给一句温和的提醒（比如保持冷静、
多核实信息、注意风险）。

规则：不出现任何数字或百分比；不提任何真实人物的名字；不评价、不嘲讽任何公司、政府或个人；
不谈政治、制裁、出口管制、国家安全、军事；不给投资建议；不用破折号。
每格台词不超过 38 个字，标题不超过 14 个字。

只输出 JSON：
{"title": "...", "panels": [{"who": "小卡 或 阿克", "says": "...", "scene": "chip|chart_up|chart_down|robot|globe|factory|lab|calm"}, ...四格]}"""


def week_stories(data_dir: pathlib.Path, today: dt.date, days: int = 7) -> tuple[list[dict], list[dict]]:
    """Stories (AI first, de-duplicated by headline) and editions from the last `days` days."""
    eds = []
    for f in sorted(glob.glob(str(data_dir / "????-??-??-*.json"))):
        try:
            ed = json.load(open(f, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if today - dt.timedelta(days=days) < dt.date.fromisoformat(ed["date"]) <= today:
            eds.append(ed)
    seen, ai, mk = set(), [], []
    for ed in sorted(eds, key=lambda e: e["generated_at"], reverse=True):
        for s in ed["stories"]:
            if s["headline"] in seen:
                continue
            seen.add(s["headline"])
            (ai if s.get("channel", "ai") == "ai" else mk).append(s)
    return ai + mk, eds


def _names(stories: list[dict]) -> set[str]:
    """Capitalised two-word names in the week's English text (people, mostly): never in the comic."""
    text = " ".join(f"{s.get('title', '')} {s.get('summary', '')}" for s in stories)
    return {m for m in re.findall(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b", text)}


def check(script: Any, stories: list[dict], rules: dict) -> list[str]:
    """Reasons a script may not be drawn. Empty list: fine."""
    if not isinstance(script, dict) or not isinstance(script.get("panels"), list) or len(script["panels"]) != 4:
        return ["not four panels"]
    bad = []
    title = str(script.get("title", "")).strip()
    if not title or len(title) > MAX_TITLE:
        bad.append("title missing or too long")
    texts = [title]
    for i, p in enumerate(script["panels"], 1):
        if not isinstance(p, dict) or p.get("who") not in WHO or p.get("scene") not in SCENES:
            bad.append(f"panel {i}: unknown character or scene")
            continue
        says = str(p.get("says", "")).strip()
        if not says or len(says) > MAX_SAYS:
            bad.append(f"panel {i}: line missing or too long")
        texts.append(says)
    joined = " ".join(texts)
    if re.search(r"[0-9０-９]|[%％]", joined):
        bad.append("contains a number")
    if writer._sensitive(joined, rules) or any(t in joined for t in message_zh.load_zh().get("sensitive", [])):
        bad.append("touches a sensitive topic")
    if writer.disrespectful(joined):
        bad.append("gossip or insult wording")
    if "—" in joined or "–" in joined:
        bad.append("contains a dash")
    if any(n.lower() in joined.lower() for n in _names(stories)):
        bad.append("names a person from the news")
    return bad


def fallback(heads: list[str]) -> dict:
    """A plain strip from the week's checked (and translated) headlines."""
    h = (heads + ["本周新闻不多", "市场在等待新的消息"])[:2]
    return {"title": "本周 AI 一分钟", "panels": [
        {"who": "阿克", "says": "小卡，这周 AI 圈有什么大事？", "scene": "robot"},
        {"who": "小卡", "says": h[0][:MAX_SAYS], "scene": "chip"},
        {"who": "小卡", "says": h[1][:MAX_SAYS], "scene": "globe"},
        {"who": "阿克", "says": "消息很多，先看原文，再下结论！", "scene": "calm"}]}


def write_script(stories: list[dict], call: Callable[[str], str] | None = None) -> tuple[dict, str, list[str]]:
    """(script, source, notes). source is "ai" or "fallback"."""
    rules = writer.sensitive_rules(sources.load_config())
    stories = [s for s in stories if not writer._sensitive(f"{s.get('title', '')} {s.get('summary', '')}", rules)]
    heads, notes = message_zh.translate([s["headline"] for s in stories[:2]])
    call = call or message_zh.any_editor(SYSTEM_COMIC)
    if call is None:
        return fallback(heads), "fallback", notes + ["no AI editor key set: fallback comic"]
    prompt = json.dumps({"本周新闻": [s["headline"] for s in stories[:8]]}, ensure_ascii=False)
    try:
        script = json.loads(writer._strip_fences(call(prompt)))
    except Exception as exc:
        return fallback(heads), "fallback", notes + [f"comic script unavailable ({type(exc).__name__}): fallback comic"]
    bad = check(script, stories, rules)
    if bad:
        return fallback(heads), "fallback", notes + ["comic script refused: " + "; ".join(bad)]
    return script, "ai", notes


# --------------------------------------------------------------------------- #
# Drawing: 2 x 2 panels, 1200 x 1280 px
# --------------------------------------------------------------------------- #
INK, PAPER, ACCENT, SOFT = "#141414", "#fbfaf8", "#b91c1c", "#f1efe9"


def _owl(x: int, y: int) -> str:       # 小卡
    return (f'<g transform="translate({x},{y})"><ellipse cx="0" cy="40" rx="62" ry="72" fill="#8b5e34"/>'
            f'<ellipse cx="0" cy="58" rx="40" ry="46" fill="#e8d5b5"/>'
            f'<circle cx="-24" cy="10" r="22" fill="{PAPER}" stroke="{INK}" stroke-width="4"/>'
            f'<circle cx="24" cy="10" r="22" fill="{PAPER}" stroke="{INK}" stroke-width="4"/>'
            f'<circle cx="-20" cy="12" r="8" fill="{INK}"/><circle cx="28" cy="12" r="8" fill="{INK}"/>'
            f'<path d="M-8 30 0 44 8 30Z" fill="#e0a526"/><path d="M-48 -26 -30 -6M48 -26 30 -6" stroke="{INK}" '
            f'stroke-width="6" stroke-linecap="round"/></g>')


def _robot(x: int, y: int) -> str:     # 阿克
    return (f'<g transform="translate({x},{y})"><line x1="0" y1="-52" x2="0" y2="-30" stroke="{INK}" stroke-width="4"/>'
            f'<circle cx="0" cy="-56" r="7" fill="{ACCENT}"/>'
            f'<rect x="-50" y="-30" width="100" height="78" rx="18" fill="#9fb4c7" stroke="{INK}" stroke-width="4"/>'
            f'<circle cx="-20" cy="4" r="11" fill="{PAPER}"/><circle cx="20" cy="4" r="11" fill="{PAPER}"/>'
            f'<circle cx="-18" cy="6" r="5" fill="{INK}"/><circle cx="22" cy="6" r="5" fill="{INK}"/>'
            f'<path d="M-18 28 Q0 42 18 28" stroke="{INK}" stroke-width="4" fill="none"/>'
            f'<rect x="-40" y="52" width="80" height="54" rx="12" fill="#7d93a8" stroke="{INK}" stroke-width="4"/></g>')


def _scene(kind: str, x: int, y: int) -> str:
    """A small prop in the panel corner."""
    t = f'<g transform="translate({x},{y})">'
    if kind == "chip":
        return t + f'<rect x="0" y="0" width="70" height="70" rx="6" fill="{INK}"/><rect x="20" y="20" width="30" height="30" fill="{ACCENT}"/></g>'
    if kind in ("chart_up", "chart_down"):
        d = "M0 70 25 50 45 58 80 10" if kind == "chart_up" else "M0 10 25 30 45 22 80 70"
        c = "#15803d" if kind == "chart_up" else ACCENT
        return t + f'<rect x="-6" y="-6" width="96" height="86" fill="{PAPER}" stroke="{INK}" stroke-width="3"/><path d="{d}" stroke="{c}" stroke-width="6" fill="none"/></g>'
    if kind == "globe":
        return t + f'<circle cx="40" cy="40" r="38" fill="#93c5fd" stroke="{INK}" stroke-width="3"/><path d="M2 40h76M40 2v76M14 18q26 18 52 0M14 62q26-18 52 0" stroke="{INK}" stroke-width="2" fill="none"/></g>'
    if kind == "factory":
        return t + f'<path d="M0 80V40l20 12V40l20 12V40l20 12V10h16v70Z" fill="{INK}"/></g>'
    if kind == "lab":
        return t + f'<path d="M30 0h20v26l26 50H4l26-50Z" fill="#c4b5fd" stroke="{INK}" stroke-width="3"/></g>'
    if kind == "robot":
        return t + f'<rect x="10" y="10" width="60" height="50" rx="10" fill="#9fb4c7" stroke="{INK}" stroke-width="3"/><circle cx="30" cy="34" r="6" fill="{INK}"/><circle cx="50" cy="34" r="6" fill="{INK}"/></g>'
    return t + f'<circle cx="40" cy="40" r="30" fill="#fde68a" stroke="{INK}" stroke-width="3"/></g>'


def _wrap(text: str, width: int = 13) -> list[str]:
    out, line = [], ""
    for ch in text:
        line += ch
        if len(line) >= width and ch not in "，。？！、":
            out.append(line)
            line = ""
    return out + ([line] if line else [])


def render_svg(script: dict, date_label: str) -> str:
    W, H, PW, PH = 1200, 1280, 570, 540
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
             f'<rect width="{W}" height="{H}" fill="{PAPER}"/>'
             f'<text x="30" y="70" font-size="46" font-weight="700" fill="{INK}">{escape(script["title"])}</text>'
             f'<text x="{W - 30}" y="70" font-size="24" text-anchor="end" fill="#5c5a56">Cassandra 每周漫画 · {escape(date_label)}</text>']
    for i, p in enumerate(script["panels"]):
        px, py = 20 + (i % 2) * (PW + 20), 110 + (i // 2) * (PH + 20)
        parts.append(f'<g transform="translate({px},{py})"><rect width="{PW}" height="{PH}" rx="14" fill="{SOFT}" '
                     f'stroke="{INK}" stroke-width="5"/>')
        lines = _wrap(str(p["says"]))
        bh = 40 + 44 * len(lines)
        parts.append(f'<rect x="24" y="24" width="{PW - 48}" height="{bh}" rx="22" fill="#fff" stroke="{INK}" stroke-width="4"/>'
                     f'<path d="M{150 if p["who"] == WHO[0] else 380} {24 + bh} l20 34 l16 -34Z" fill="#fff" stroke="{INK}" stroke-width="4"/>')
        for j, ln in enumerate(lines):
            parts.append(f'<text x="48" y="{70 + 44 * j}" font-size="34" fill="{INK}">{escape(ln)}</text>')
        parts.append(_owl(160, 400) if p["who"] == WHO[0] else _robot(390, 400))
        parts.append(_scene(p["scene"], 420 if p["who"] == WHO[0] else 60, 330))
        parts.append(f'<text x="{PW - 20}" y="{PH - 18}" font-size="22" text-anchor="end" fill="#5c5a56">{escape(p["who"])}</text></g>')
    parts.append(f'<text x="30" y="{H - 20}" font-size="20" fill="#5c5a56">原创角色，内容依据本周新闻，不构成投资建议</text></svg>')
    return "".join(parts)


def to_png(svg: str, path: pathlib.Path) -> str:
    """PNG via a headless browser (Playwright). Returns a note; the SVG is kept either way."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "comic PNG skipped: Python Playwright is not installed (the SVG was written)"
    html = ('<!doctype html><meta charset="utf-8"><style>body{margin:0;font-family:"Noto Sans CJK SC",'
            '"WenQuanYi Zen Hei","Microsoft YaHei",sans-serif}</style>' + svg)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1200, "height": 1280})
            pg.set_content(html)
            pg.screenshot(path=str(path))
            b.close()
        return f"comic written: {path.name}"
    except Exception as exc:
        return f"comic PNG failed ({type(exc).__name__}); the SVG was written"


def build(data_dir: pathlib.Path, out_dir: pathlib.Path, today: dt.date | None = None,
          call: Callable[[str], str] | None = None) -> tuple[pathlib.Path | None, list[str]]:
    today = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    stories, eds = week_stories(data_dir, today)
    if not stories:
        return None, [f"no editions in the 7 days to {today}: no comic"]
    script, source, notes = write_script(stories, call)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"comic-{today.isoformat()}"
    svg = render_svg(script, today.strftime("%a %d %b %Y"))
    stem.with_suffix(".svg").write_text(svg, encoding="utf-8")
    stem.with_suffix(".json").write_text(json.dumps({"date": today.isoformat(), "source": source, "script": script,
                                                     "notes": notes}, ensure_ascii=False, indent=1), encoding="utf-8")
    notes.append(f"comic script: {source}")
    notes.append(to_png(svg, stem.with_suffix(".png")))
    return stem.with_suffix(".png"), notes


if __name__ == "__main__":
    from src.tools._env import load_env
    load_env()
    png, notes = build(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
    for n in notes:
        print(f"[comic] {n}", file=sys.stderr)
    sys.exit(0 if png else 1)
