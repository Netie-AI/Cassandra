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
from .comic_art import H as ART_H, MOODS, SCENES, W as ART_W, render_svg

WHO = ("小卡", "阿克")
MAX_SAYS, MAX_TITLE, MAX_SFX = 38, 14, 4

SYSTEM_COMIC = """\
你是一位科技漫画编剧。为一家大型科技公司员工的每周简报写一则四格漫画脚本，用简体中文。
角色只有两个原创角色：小卡（一只冷静的猫头鹰分析师）和阿克（一个乐观、好奇的机器人）。
内容基于输入的本周新闻标题，轻松、友善、有一点幽默，最后一格给一句温和的提醒（比如保持冷静、
多核实信息、注意风险）。

规则：不出现任何数字或百分比；不提任何真实人物的名字；不评价、不嘲讽任何公司、政府或个人；
不谈政治、制裁、出口管制、国家安全、军事；不给投资建议；不用破折号。
不用网络热词和夸张词（震惊、炸裂、重磅、王炸、刚刚），不用空话（赋能、闭环、底层逻辑、至关重要、此外）；
笑点来自具体的事，不来自感叹。中文和英文或数字之间加一个空格。
每格台词不超过 38 个字，标题不超过 14 个字。

只输出 JSON：
{"title": "...", "panels": [{"who": "小卡 或 阿克", "says": "...", "mood": "happy|surprised|thinking|calm|worried|excited",
 "scene": "office|city|servers|market_up|market_down|factory|lab|globe|calm", "sfx": "可选，不超过 4 个字的拟声词，如 哇！ 叮！ 嗖～，没有就留空"}, ...四格]}

写作要求：第一格提出问题或引出话题，第二格和第三格讲本周最有意思的两件事（可以有一个反转或笑点），
第四格温和收尾。两个角色轮流说话，场景要贴合内容（芯片和算力用 servers，涨跌用 market_up 或
market_down，研究用 lab，制造和机器人用 factory，全球话题用 globe，收尾用 calm）。"""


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


_UP_ZH = ("涨", "回暖", "上扬", "走高", "反弹", "攀升")
_DOWN_ZH = ("跌", "回落", "走低", "下滑", "重挫", "下挫")
_END = "。！？～…!?"


def week_dirs(eds: list[dict]) -> set[str]:
    """Directions the week's newest edition's market tables show ({"up"}, {"down"}, both, or none)."""
    if not eds:
        return set()
    from .build import market_dirs
    return market_dirs(max(eds, key=lambda e: e["generated_at"]).get("markets", []))


def check(script: Any, stories: list[dict], rules: dict, dirs: set[str] | None = None) -> list[str]:
    """Reasons a script may not be drawn. Empty list: fine. `dirs`: market directions the data
    shows; a line saying markets rose (or fell) when the data shows no riser (or faller) is refused."""
    if not isinstance(script, dict) or not isinstance(script.get("panels"), list) or len(script["panels"]) != 4:
        return ["not four panels"]
    bad = []
    title = str(script.get("title", "")).strip()
    if not title or len(title) > MAX_TITLE:
        bad.append("title missing or too long")
    texts = [title]
    for i, p in enumerate(script["panels"], 1):
        if not isinstance(p, dict) or p.get("who") not in WHO or p.get("scene") not in SCENES \
                or p.get("mood") not in MOODS:
            bad.append(f"panel {i}: unknown character, scene or mood")
            continue
        says = str(p.get("says", "")).strip()
        if not says or len(says) > MAX_SAYS:
            bad.append(f"panel {i}: line missing or too long")
        elif says[-1] not in _END:
            bad.append(f"panel {i}: line does not end as a sentence")
        if len(str(p.get("sfx", "") or "")) > MAX_SFX:
            bad.append(f"panel {i}: sound effect too long")
        texts += [says, str(p.get("sfx", "") or "")]
    joined = " ".join(texts)
    if re.search(r"[0-9０-９]|[%％]", joined):
        bad.append("contains a number")
    if writer._sensitive(joined, rules) or any(t in joined for t in message_zh.load_zh().get("sensitive", [])):
        bad.append("touches a sensitive topic")
    if writer.disrespectful(joined):
        bad.append("gossip or insult wording")
    if "—" in joined or "–" in joined:
        bad.append("contains a dash")
    hype = [w for w in message_zh.load_zh().get("banned", []) if w in joined]
    if hype:
        bad.append(f"uses a banned word ({hype[0]})")
    if any(n.lower() in joined.lower() for n in _names(stories)):
        bad.append("names a person from the news")
    if dirs is not None:
        if any(w in joined for w in _UP_ZH) and "up" not in dirs:
            bad.append("says markets rose, the data shows no riser")
        if any(w in joined for w in _DOWN_ZH) and "down" not in dirs:
            bad.append("says markets fell, the data shows no faller")
    return bad


def fallback(heads: list[str]) -> dict:
    """A plain strip from the week's checked (and translated) headlines."""
    h = [x if x[-1:] in _END else x[:MAX_SAYS - 1] + "。"
         for x in (heads + ["本周新闻不多", "市场在等待新的消息"])[:2]]
    return {"title": "本周 AI 一分钟", "panels": [
        {"who": "阿克", "says": "小卡，这周 AI 圈有什么大事？", "mood": "excited", "scene": "office", "sfx": "叮！"},
        {"who": "小卡", "says": h[0][:MAX_SAYS], "mood": "thinking", "scene": "servers", "sfx": ""},
        {"who": "小卡", "says": h[1][:MAX_SAYS], "mood": "surprised", "scene": "globe", "sfx": ""},
        {"who": "阿克", "says": "消息很多，先看原文，再下结论！", "mood": "happy", "scene": "calm", "sfx": ""}]}


def write_script(stories: list[dict], call: Callable[[str], str] | None = None,
                 eds: list[dict] | None = None) -> tuple[dict, str, list[str]]:
    """(script, source, notes). source is "ai" or "fallback". A refused script is sent back once
    with the reasons; a second refusal gives the fallback."""
    rules = writer.sensitive_rules(sources.load_config())
    stories = [s for s in stories if not writer._sensitive(f"{s.get('title', '')} {s.get('summary', '')}", rules)]
    heads, notes = message_zh.translate([s["headline"] for s in stories[:2]])
    call = call or message_zh.any_editor(SYSTEM_COMIC)
    if call is None:
        return fallback(heads), "fallback", notes + ["no AI editor key set: fallback comic"]
    dirs = week_dirs(eds or [])
    latest = max(eds, key=lambda e: e["generated_at"]) if eds else {}
    ask = {"本周新闻": [s["headline"] for s in stories[:8]],
           "本周市场（英文，只可描述方向）": [b["summary"] for b in latest.get("markets", [])]}
    for attempt in (1, 2):
        try:
            script = json.loads(writer._strip_fences(call(json.dumps(ask, ensure_ascii=False))))
        except Exception as exc:
            return fallback(heads), "fallback", notes + [f"comic script unavailable ({type(exc).__name__}): fallback comic"]
        bad = check(script, stories, rules, dirs)
        if not bad:
            return script, "ai", notes + (["comic script accepted on the second try"] if attempt == 2 else [])
        notes.append(f"comic script refused (try {attempt}): " + "; ".join(bad))
        ask["上一版的问题，请改正"] = bad
    return fallback(heads), "fallback", notes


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
            pg = b.new_page(viewport={"width": ART_W, "height": ART_H})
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
    script, source, notes = write_script(stories, call, eds)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"comic-{today.isoformat()}"
    svg = render_svg(script, today)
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
