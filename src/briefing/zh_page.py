"""briefing/zh_page.py: Chinese text for the briefing website.

Every English string an edition shows on the page (headlines, what happened, why it matters, the
summary lines, calendar and glossary) is translated once by the AI editor and cached in the edition
JSON under "zh" as {english: chinese}. The page shows Chinese first, with an English switch.

A translation is kept only when it carries the same numbers as the English, compared by value so
"$2 billion" and "20亿美元" agree while a rounded, added or dropped figure does not. A refused
string is shown in English. No key or a failed call: that edition's page stays English, noted.
Market names and table titles come from config/briefing_zh.yaml, never from a model.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from typing import Any, Callable

from . import message_zh, writer

WEEKDAYS = "一二三四五六日"
EDITIONS = {"morning": "早报", "evening": "晚报", "weekly": "周报"}
CHUNK = 40                     # strings per call: keeps each answer well inside the output limit
# Translation needs no reasoning model: on 2026-12-01 gemini-3.1-flash-lite translated 40 strings in
# 4 s (39 kept by the number check) where the editor chain took minutes; a call can hang, so each
# model gets 30 s before the next is tried. GEMINI_TRANSLATE_MODELS overrides.
TRANSLATE_MODELS = "gemini-3.1-flash-lite,gemini-3.5-flash-lite,gemini-3.5-flash"

SYSTEM = """\
You translate an English news briefing into simplified Chinese for business readers in Singapore
and China. The input is a JSON object of numbered English strings; return a JSON object with the
same keys and the Chinese text as values, nothing else.

Write natural, concise Chinese news prose, not word-for-word. Rules:
- Every number keeps its exact value. Write numbers in Arabic digits. You may turn English scale
  words into Chinese units ("$2 billion" -> "20亿美元", "300 million" -> "3亿"), but never round,
  add or drop a number. "30 per cent" -> "30%". Keep Q3, G7, H20, GPT-5.5 and similar codes as written.
- Dates: "Tue 01 Dec" -> "12月1日（周二）", "December 3" -> "12月3日". A weekday stays a weekday
  ("on Monday" -> "周一"): never add a date, year or time the English does not give.
- Use the usual Chinese name of a company, product, index or institution when there is one
  (英伟达, 台积电, 阿里巴巴, 美联储, 标普500); otherwise keep the original name.
- Glossary terms: Chinese term first, then the English in brackets, e.g. "高带宽内存（HBM）".
- Add no facts, opinions, emojis, exclamation marks or em dashes.
"""

_MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September",
     "October", "November", "December"], 1)}
_MONTHS.update({k[:3]: v for k, v in _MONTHS.items()})
_EN_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)(?:\s*(trillion|billion|million|thousand|tn|bn|mn)\b|(bn|m|k)\b)?",
                     re.IGNORECASE)
_EN_SCALE = {"trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6,
             "thousand": 1e3, "k": 1e3}
_MONTH_WORD = re.compile(r"\b(" + "|".join(_MONTHS) + r")\b")
_ZH_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(万亿|千亿|百亿|亿|千万|百万|万|千)?")
_ZH_SCALE = {"万亿": 1e12, "千亿": 1e11, "百亿": 1e10, "亿": 1e8, "千万": 1e7, "百万": 1e6, "万": 1e4, "千": 1e3}


def _key(v: float) -> str:
    return f"{v:.6g}"


def values_en(text: str) -> list[str]:
    """Numbers in English text by value, month names included (Chinese dates spell them as digits)."""
    out = []
    for m in _EN_NUM.finditer(text):
        scale = (m.group(2) or m.group(3) or "").lower()
        out.append(_key(float(m.group(1).replace(",", "")) * _EN_SCALE.get(scale, 1)))
    for m in _MONTH_WORD.finditer(text):
        word = m.group(1)
        if word == "May" and not re.match(r"\s+\d", text[m.end():]):   # "May" is a month only before a day
            continue
        out.append(_key(_MONTHS[word]))
    return sorted(out)


def values_zh(text: str) -> list[str]:
    return sorted(_key(float(m.group(1).replace(",", "")) * _ZH_SCALE.get(m.group(2) or "", 1))
                  for m in _ZH_NUM.finditer(text))


def same_numbers(en: str, zh: str) -> bool:
    return values_en(en) == values_zh(zh)


def zh_day(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.month}月{d.day}日（周{WEEKDAYS[d.weekday()]}）"


def zh_date_label(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.year}年{d.month}月{d.day}日 周{WEEKDAYS[d.weekday()]}"


def page_strings(ed: dict[str, Any]) -> list[str]:
    """Every English string the page shows that a model may translate, in page order, deduplicated."""
    out: list[str] = []

    def add(text: Any) -> None:
        if isinstance(text, str) and text.strip() and re.search("[A-Za-z]", text):
            out.append(text.strip())

    for k in ("hook", "big_picture"):
        add(ed.get(k))
    for s in ed.get("stories", []):
        for k in ("headline", "what", "why"):
            add(s.get(k))
    add(ed.get("market_take"))
    for b in ed.get("markets", []):
        add(b.get("summary"))
        for r in b.get("rows", []):
            add(r.get("note"))
    add(ed.get("outlook"))
    for c in ed.get("calendar", []):
        add(c.get("title")), add(c.get("when")), add(c.get("plain"))
    for ev in ed.get("events", []):
        add(ev.get("name")), add(ev.get("where")), add(ev.get("why"))
    for g in ed.get("glossary", []):
        add(g.get("term")), add(g.get("plain"))
    return list(dict.fromkeys(out))


def translate(strings: list[str], call: Callable[[str], str]) -> tuple[dict[str, str], list[str]]:
    """{english: chinese} for the strings whose translation kept every number, plus notes."""
    found: dict[str, str] = {}
    notes: list[str] = []
    for start in range(0, len(strings), CHUNK):
        part = strings[start:start + CHUNK]
        ask = {str(i): t for i, t in enumerate(part, 1)}
        try:
            got = json.loads(writer._strip_fences(call(json.dumps(ask, ensure_ascii=False))))
            if not isinstance(got, dict):
                raise ValueError("not a JSON object")
        except Exception as exc:                  # never str(exc): a URL may carry a key
            notes.append(f"Chinese page: translation unavailable ({type(exc).__name__}), {len(part)} items left in English")
            continue
        refused = 0
        for k, en in ask.items():
            zh = str(got.get(k) or "").strip()
            if zh and zh != en and "—" not in zh and same_numbers(en, zh):
                found[en] = zh
            else:
                refused += 1
        if refused:
            notes.append(f"Chinese page: {refused} items kept in English (numbers changed or no answer)")
    return found, notes


def default_call() -> Callable[[str], str] | None:
    """Fast Gemini models first, then the configured editors. None when no editor key is set."""
    editors = message_zh.any_editor(SYSTEM)      # loads .env; None means no key of any kind
    if editors is None:
        return None
    key = writer.gemini_key()
    models = [m.strip() for m in os.getenv("GEMINI_TRANSLATE_MODELS", TRANSLATE_MODELS).split(",") if m.strip()]

    def call(prompt: str) -> str:
        for m in models if key else []:
            try:
                return writer._gemini_generate(key, prompt, SYSTEM, model=m, max_tokens=16000,
                                               temperature=0.2, json_mode=True, timeout=30)
            except Exception:                     # never str(exc): a URL may carry a key
                continue
        return editors(prompt)
    return call


def ensure(ed: dict[str, Any], call: Callable[[str], str] | None = None) -> list[str]:
    """Fill ed["zh"] with translations for page strings it does not have yet. Returns notes.
    Mutates `ed`; the caller saves it so the next build of the page makes no call."""
    have: dict[str, str] = ed.setdefault("zh", {})
    todo = [t for t in page_strings(ed) if t not in have]
    if not todo:
        return []
    if call is None:
        call = default_call()
        if call is None:
            return ["Chinese page: no AI editor key set, page left in English"]
    found, notes = translate(todo, call)
    have.update(found)
    return notes


def lookup(ed: dict[str, Any], zh_cfg: dict[str, Any] | None = None) -> dict[str, str]:
    """{english: chinese} for rendering: the cached translations plus fixed names from config."""
    zh_cfg = zh_cfg or message_zh.load_zh()
    table = dict(ed.get("zh") or {})
    table.update(zh_cfg.get("names") or {})
    return table


def block_title(b: dict[str, Any], zh_cfg: dict[str, Any]) -> str | None:
    """Chinese table title from config: the region name plus when the prices are from."""
    name = (zh_cfg.get("blocks") or {}).get(b.get("key", ""))
    if not name:
        return None
    if b.get("live"):
        return f"{name} · 盘中"
    return f"{name} · {zh_day(b['asof'])}收盘" if b.get("asof") else name
