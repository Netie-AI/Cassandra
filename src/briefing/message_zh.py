"""
briefing/message_zh.py: the daily Chinese message for the group chat.

  【市场洞悉】 a teaser built from the day's biggest market move (Python, from checked prices)
  【风险提示】 fixed wording plus how many markets rose or fell (Python)
  【AI 要闻】  the edition's AI headlines, translated by Gemini; a translation whose numbers differ
              from the English is refused and the English headline is used instead
  【一天一个AI小知识】 one tip from config/briefing_zh.yaml, in rotation by date
  【每日工具】 optional text supplied by the caller (kept out of this public repository)

No model ever writes a market number here.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
from typing import Any, Callable

from . import sources, writer

DISCLAIMER = "以上为公开市场数据整理，不构成任何投资建议。"


def load_zh() -> dict[str, Any]:
    return sources.load_config("briefing_zh")


def _rows(ed: dict) -> list[tuple[str, dict]]:
    return [(b.get("key", ""), r) for b in ed["markets"] for r in b["rows"]
            if r.get("pct") is not None and not r.get("fx") and not r.get("old")]


def _pct(v: float) -> str:
    return f"{abs(round(v, 1)):.1f}%"


def teaser(ed: dict, zh: dict) -> str:
    """The headline line: biggest one-day move in the edition's tables and where it ranks."""
    rows = _rows(ed)
    if not rows:
        return f"{ed['date_label']}：今日市场数据暂缺"
    _, top = max(rows, key=lambda kr: abs(kr[1]["pct"]))
    name = zh["names"].get(top["label"], top["label"]) + ("盘中" if top.get("live") else "")
    pick = dt.date.fromisoformat(ed["date"]).toordinal()
    p = round(top["pct"], 1)
    if p >= 5:
        return f"{name}大涨{_pct(p)}，{zh['ask_up'][pick % len(zh['ask_up'])]}"
    if p <= -5:
        return f"{name}重挫{_pct(p)}，{zh['ask_down'][pick % len(zh['ask_down'])]}"
    if abs(p) < 0.2:
        return f"{name}基本持平，表内各主要市场波动有限"
    asks = zh["ask_up"] if p > 0 else zh["ask_down"]
    return f"{name}{'上涨' if p > 0 else '下跌'}{_pct(p)}，{asks[pick % len(asks)]}"


def market_lines(ed: dict, zh: dict) -> list[str]:
    lines = []
    for b in ed["markets"]:
        cells = [f"{zh['names'].get(r['label'], r['label'])} {r['pct_text']}"
                 for r in b["rows"][:3] if not r.get("fx") and r.get("pct") is not None]
        if cells:
            label = zh["blocks"].get(b.get("key", ""), b["title"]) + ("（盘中）" if b.get("live") else "")
            lines.append(f"{label}：" + "｜".join(cells))
    return lines


def risk(ed: dict) -> str:
    rows = _rows(ed)
    up = sum(1 for _, r in rows if round(r["pct"], 1) > 0)
    down = sum(1 for _, r in rows if round(r["pct"], 1) < 0)
    big = [r for _, r in rows if abs(round(r["pct"], 1)) >= 5]
    head = f"表内 {len(rows)} 项中 {up} 涨 {down} 跌。"
    if big:
        head += "单日涨跌超过 5% 属于剧烈波动，大涨之后常有大跌，追涨杀跌风险很高。"
    else:
        head += "短期波动难以预测，请留意仓位与风险承受能力。"
    return head + DISCLAIMER


_NUM = re.compile(r"\d+(?:\.\d+)?")


def _digits(text: str) -> list[str]:
    return sorted(_NUM.findall(text.replace(",", "")))


def translate(headlines: list[str], call: Callable[[str], str] | None = None) -> tuple[list[str], list[str]]:
    """Chinese headlines in the same order, plus notes. A translation that changes, adds or drops a
    number keeps the English headline. No key or a failed call: English headlines, noted."""
    if not headlines:
        return [], []
    if call is None:
        call = any_editor(SYSTEM_ZH)
        if call is None:
            return headlines, ["no AI editor key set: headlines left in English"]
    try:
        out = json.loads(writer._strip_fences(call(json.dumps(headlines, ensure_ascii=False))))
        if isinstance(out, dict):                 # {"headlines": [...]}: take the list inside
            out = next((v for v in out.values() if isinstance(v, list)), None)
        if not (isinstance(out, list) and len(out) == len(headlines)):
            raise ValueError("wrong shape")
    except Exception as exc:
        return headlines, [f"translation unavailable ({type(exc).__name__}): headlines left in English"]
    result, notes = [], []
    for en, zh in zip(headlines, out):
        zh = str(zh).strip()
        hype = [w for w in load_zh().get("banned", []) if w in zh]
        if zh and _digits(en) == _digits(zh) and "—" not in zh and not hype:
            result.append(zh)
        else:
            result.append(en)
            why = f"banned word {hype[0]}" if hype else "numbers changed in translation"
            notes.append(f"kept English ({why}): {en[:60]}")
    return result, notes


def any_editor(system: str):
    """A call that tries every configured editor in order (Gemini if its key is set, then the writers
    in config/briefing.yaml whose keys are set, e.g. OpenVault on the box). None when none is set."""
    from src.tools._env import load_env
    load_env()          # scripts/briefing_site.py calls this without loading .env first (laptop runs)
    editors = writer._editors(writer.gemini_key(),
                              sources.load_config().get("writers") or [], system=system)
    if not editors:
        return None

    def call(prompt: str) -> str:
        errors = []
        for label, fn in editors:
            try:
                return fn(prompt)
            except Exception as exc:              # never str(exc): a URL may carry a key
                errors.append(f"{label}: {type(exc).__name__}")
        raise RuntimeError("; ".join(errors))
    return call


SYSTEM_ZH = """\
Translate each English news headline in the JSON list into a concise simplified-Chinese news
headline for business readers. Keep every number exactly as written, with its unit and currency.
Use the common Chinese name of a company or product when one exists, otherwise keep the original.
Do not add facts, opinions, emojis or punctuation flourishes. No dashes. Write natural Chinese,
not word for word. Never use 震惊, 炸裂, 重磅, 王炸, 刚刚, 竟然, 赋能, 抓手, 闭环, 颗粒度, 底层逻辑,
值得一提的是, 总而言之, 此外, 至关重要. Put a space between Chinese and English words or digits.
Return a JSON list of strings in the same order, nothing else."""


_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return html.unescape(_TAG.sub("", fragment)).strip()


def paper_edition(page: str) -> dict:
    """The newest edition on the public paper (https://cassandra.netie.ai/paper/) in the shape compose()
    reads: its Chinese headlines and its market rows, exactly as printed. ValueError when a part is
    missing, so a changed page is an error and never a thin message."""
    title = re.search(r"<title>[^<]*?(\d{4}-\d{2}-\d{2})", page)
    blocks = re.split(r"<div class='(en|zh)'(?: lang='zh-Hans')?>(?=<div class='eh'>)", page)
    block = next((body for lang, body in zip(blocks[1::2], blocks[2::2]) if lang == "zh"), "")
    block = re.split(r"<section class='earlier'", block)[0]                 # the last edition is folded below: never its rows
    head = re.search(r"<div class='eh'><span>([^<]+)</span><span>([^<]+)</span>", block)
    brief = re.search(r"<section class='rb'>.*?</section>", block, re.S)
    stories = [_text(a) for a in re.findall(r"<li><span class='n'>\d+</span>(.*?)</li>", brief.group(0), re.S)] if brief else []
    markets = []
    for name, table in re.findall(r"<div class='mg'><h3>(.*?)</h3>(.*?)</table>", block, re.S):
        rows = []
        for row in re.findall(r"<tr class='mr'.*?</tr>", table, re.S):
            label = re.search(r"<td class='mn'>(.*?)</td>", row, re.S)
            change = re.search(r"data-c1='([+-]\d+(?:\.\d+)?)%'", row)     # a yield in bp is not a percent move
            if label and change:
                rows.append({"label": _text(label.group(1)), "pct": float(change.group(1)),
                             "pct_text": change.group(1) + "%", "fx": "/" in label.group(1).replace("</", "")})
        if rows:
            markets.append({"title": _text(name), "rows": rows})
    missing = [n for n, v in (("date", title), ("edition name", head), ("Chinese headlines", stories), ("market rows", markets)) if not v]
    if missing:
        raise ValueError("not found on the paper: " + ", ".join(missing))
    return {"date": title.group(1), "edition": "paper", "date_label": _text(head.group(1)), "title": _text(head.group(2)),
            "markets": markets, "stories": [{"headline": h, "zh": True} for h in stories]}


def compose(ed: dict, url: str, *, tool: str = "", call: Callable[[str], str] | None = None,
            zh: dict | None = None) -> tuple[str, list[str]]:
    """The whole message and notes for the run log."""
    zh = zh or load_zh()
    ai = [s for s in ed["stories"] if s.get("channel", "ai") == "ai"][:3]
    if ai and all(s.get("zh") for s in ai):       # the paper's own Chinese headlines, already checked there
        heads, notes = [s["headline"] for s in ai], []
    else:
        heads, notes = translate([s["headline"] for s in ai], call)
    tips = zh["tips"]
    t = tips[dt.date.fromisoformat(ed["date"]).toordinal() % len(tips)]
    lines = [f"【市场洞悉】{teaser(ed, zh)}", f"Cassandra {ed['title']} · {ed['date_label']}", ""]
    lines += market_lines(ed, zh) + ["", f"【风险提示】{risk(ed)}", ""]
    if heads:
        lines += ["【AI 要闻】"] + [f"{i}. {h}" for i, h in enumerate(heads, 1)] + [""]
    lines += [f"【一天一个AI小知识】{t['title']}", t["body"], ""]
    if tool.strip():
        lines += ["【每日工具】", tool.strip(), ""]
    lines += [f"三分钟读完全文：{url}"]
    return "\n".join(lines) + "\n", notes
