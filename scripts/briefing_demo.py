"""Build the shareable page (Morning + Evening tabs) from the latest edition JSON files.
Usage: python scripts/briefing_demo.py OUT.html [DATA_DIR]   (run python -m src.briefing --edition ... first;
DATA_DIR defaults to reports/briefings). The newest edition is the first, selected tab.

Layout: two channels. One column on phones (AI Channel, then Markets Channel, then glossary);
from 980px the AI Channel is the main column and the Markets Channel a right-hand rail.

Language: Chinese first. Each text is written in both languages and the page CSS shows one; the
中文/EN button in the masthead switches. Chinese comes from the edition's checked translations
(ed["zh"], src/briefing/zh_page.py) and fixed names in config/briefing_zh.yaml. A string with no
checked translation shows in English in both modes.

Pictures are our own: original story art (src/briefing/art.py), a heat map of the day's market
moves and a one-month trend line per market row, drawn from the edition's own prices.
"""
import glob, json, pathlib, sys
from html import escape as e

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.briefing import message_zh, zh_page  # noqa: E402
from src.briefing.art import story_art  # noqa: E402
from src.briefing.render import _when, _day, _row_note, providers, read_minutes  # noqa: E402

TAGS_ZH = {"Industry": "产业", "Policy": "政策", "Enterprise": "企业", "Research": "研究", "Consumer": "消费",
           "Earnings": "财报", "Economy": "经济", "Markets": "市场"}


def load_editions(data_dir) -> list[dict]:
    """Latest morning and latest evening edition, newest first. Raises if there is none at all."""
    eds = []
    for k in ("morning", "evening"):
        files = sorted(glob.glob(str(pathlib.Path(data_dir) / f"????-??-??-{k}.json")))
        if files:
            eds.append(json.load(open(files[-1], encoding="utf-8")))
    if not eds:
        raise SystemExit(f"no edition JSON in {data_dir}")
    return sorted(eds, key=lambda ed: ed["generated_at"], reverse=True)


def bi(en: str, zh: str | None = None) -> str:
    """Both languages, escaped; the page CSS shows one. Plain English when there is no Chinese."""
    if not zh or zh == en:
        return e(en)
    return f'<span class="zh" lang="zh-CN">{e(zh)}</span><span class="en" lang="en">{e(en)}</span>'


def tr_fn(table: dict):
    """bi() with the Chinese looked up in this edition's translation table."""
    return lambda en: bi(en, table.get(en.strip())) if en else ""


def story(s, tr=None, top=False, n=None):
    """One story. n numbers it in a list (01, 02 ...) on the same line as its topic."""
    t = tr_fn(tr or {})
    kick = [bi(s["tag"], TAGS_ZH.get(s["tag"]))] if s.get("tag") else []
    kick += [bi("Singapore", "新加坡")] if s.get("region") == "sg" else []
    no = f'<i class="no">{n:02d}</i>' if n else ""
    kicker = f'<span class="kick">{no}{" · ".join(kick)}</span>' if kick or no else ""
    what = f'<p>{t(s["what"])}</p>' if s.get("what") else ""
    why = f'<p class="why"><b>{bi("Why it matters", "为何重要")}</b> {t(s["why"])}</p>' if s.get("why") else ""
    src = s["source"]
    credit = (bi(f"As reported by {src}", f"据 {src} 报道") if s.get("verbatim")
              else bi(f"Source: {src}", f"来源：{src}"))
    art = f'<div class="thumb">{story_art(s, wide=top)}</div>'
    return (f'<article class="story{" top" if top else ""}">{art if top else ""}{kicker}'
            f'<div class="sbody">{"" if top else art}<div><h3><a href="{e(s["url"], quote=True)}">{t(s["headline"])}</a></h3>'
            f'{what}{why}</div></div>'
            f'<a class="src" href="{e(s["url"], quote=True)}">{credit} ↗</a></article>')


def _cls(pct) -> str:
    return "flat" if pct is None or round(pct, 1) == 0 else ("up" if pct > 0 else "down")


def spark(series: list) -> str:
    """One-month trend line from the row's own daily closes. Empty when there are too few."""
    vals = [v for v in series or [] if isinstance(v, (int, float))]
    if len(vals) < 5:
        return ""
    w, h, lo, hi = 64, 24, min(vals), max(vals)
    span = (hi - lo) or 1.0
    pts = [(2 + i * (w - 6) / (len(vals) - 1), h - 3 - (v - lo) / span * (h - 6)) for i, v in enumerate(vals)]
    month = (vals[-1] / vals[0] - 1) * 100
    label = e(f"Past month {month:+.1f}% · 近一个月 {month:+.1f}%", quote=True)
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return (f'<svg class="spark {_cls(month)}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-label="{label}"><title>{label}</title><polyline points="{line}" fill="none" stroke="currentColor" '
            f'stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="2.4" fill="currentColor"/></svg>')


def row_note(r, tr) -> str:
    en = _row_note(r)
    base = tr.get(r["note"].strip()) if r.get("note") else None
    if not base:
        return e(en)
    zh = base + (f" · 最后交易日 {zh_page.zh_day(r['session_date'])}" if r.get("old") else "") \
        + (" · 交易中" if r.get("live") else "")
    return bi(en, zh)


def market(b, tr=None, zh_cfg=None):
    tr, zh_cfg = tr or {}, zh_cfg or {}
    t = tr_fn(tr)
    rows = ""
    for r in b["rows"]:
        chart = spark(r.get("series")) if r["pct"] is not None else ""
        rows += (f'<tr><td><b>{bi(r["label"], tr.get(r["label"]))}</b><span>{row_note(r, tr)}</span></td>'
                 f'<td class="ch">{chart}</td>'
                 f'<td class="px">{e(r["close"])}</td><td class="pct {_cls(r["pct"])}">{e(r["pct_text"])}</td></tr>')
    if b["live"]:
        asof = bi("Snapshot when this edition was written", "本期撰写时的即时行情")
    else:
        asof = bi(f"Closing prices, {_day(b['asof'])}", f"{zh_page.zh_day(b['asof'])}收盘价")
    return (f'<div class="mkt"><h4>{bi(b["title"], zh_page.block_title(b, zh_cfg))}</h4><p class="sum">{t(b["summary"])}</p>'
            f'<div class="tw"><table>{rows}</table></div><p class="asof">{asof}</p></div>')


def heat(blocks, tr=None) -> str:
    """Every market's one-day move as a coloured tile: the day at a glance."""
    tr = tr or {}
    tiles = []
    for b in blocks:
        for r in b["rows"]:
            if r.get("fx") or r["pct"] is None or r.get("old"):
                continue
            a = min(abs(r["pct"]) / 3, 1)                      # a 3% move gets the full colour
            tiles.append(f'<li class="{_cls(r["pct"])}" style="--a:{a:.2f}"><b>{bi(r["label"], tr.get(r["label"]))}</b>'
                         f'<span class="v">{e(r["pct_text"])}</span></li>')
    if len(tiles) < 3:
        return ""
    return (f'<ul class="heat" aria-label="One-day moves · 单日涨跌">{"".join(tiles)}</ul>'
            f'<p class="asof">{bi("Colour shows the size of the one-day move; a 3% move or more is darkest.", "颜色深浅代表单日涨跌幅，3% 及以上最深。")}</p>')


def sec(name, title, body):
    return f'<section class="sec s-{name}" data-sec="{name}"><h2>{title}</h2>{body}</section>'


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def zh_when(ev) -> str:
    span = (zh_page.zh_day(ev["start"]) if ev["start"] == ev["end"]
            else f'{zh_page.zh_day(ev["start"])}至{zh_page.zh_day(ev["end"])}')
    if ev["ongoing"]:
        tag = "进行中"
    elif ev["days_away"] == 0:
        tag = "今天"
    elif ev["days_away"] == 1:
        tag = "明天"
    else:
        tag = f"{ev['days_away']} 天后"
    if not ev.get("confirmed", True):
        tag += "，主办方尚未确认日期"
    return f"{span} · {tag}"


def edition(ed, hidden, zh_cfg=None):
    zh_cfg = zh_cfg if zh_cfg is not None else message_zh.load_zh()
    tr = zh_page.lookup(ed, zh_cfg)
    t = tr_fn(tr)
    ai = [x for x in ed["stories"] if x.get("channel", "ai") == "ai"]
    mk = [x for x in ed["stories"] if x.get("channel") == "markets"]
    main, side, chips = [], [], []
    if ai:
        body = story(ai[0], tr, True) + ('<div class="stories">' + "".join(story(x, tr, n=i) for i, x in enumerate(ai[1:], 2)) + "</div>" if ai[1:] else "")
        if ed.get("big_picture"):
            body += f'<p class="take"><b>{bi("The wider trend", "大势")}</b> {t(ed["big_picture"])}</p>'
        main.append(f'<div class="band" data-sec="ai">{bi("AI Channel", "AI 频道")}</div>'
                    + sec("aibody", bi("Leading developments", "今日要闻"), body))
        chips.append(("ai", bi("AI Channel", "AI 频道")))
    mbody = ""
    if ed["markets"]:
        take = (f'<p class="take"><b>{bi("In brief", "简评")}</b> {t(ed["market_take"])}</p>'
                if ed.get("market_take") else "")
        mbody += sec("markets", bi("Market summary", "市场概览"), heat(ed["markets"], tr) + take + '<div class="mkts">'
                     + "".join(market(b, tr, zh_cfg) for b in ed["markets"]) + "</div>")
    if mk:
        mbody += sec("mnews", bi("Market news", "市场新闻"), '<div class="stories">' + "".join(story(x, tr, n=i) for i, x in enumerate(mk, 1)) + "</div>")
    watch = (f'<p class="take">{t(ed["outlook"])} <i>{bi("(editorial view, not a forecast)", "（编辑观点，并非预测）")}</i></p>'
             if ed.get("outlook") else "")
    for c in ed.get("calendar", []):
        watch += (f'<div class="cal"><b>{t(c["title"])}</b><span>{t(c["when"])}</span>'
                  f'<p>{bi(_cap(c["plain"]) + ".", tr.get(c["plain"].strip()))}</p></div>')
    for ev in ed["events"]:
        where = ev.get("where", "")
        watch += (f'<div class="ev"><a href="{e(ev["source"], quote=True)}">{t(ev["name"])}</a>'
                  f'<span>{bi(_when(ev), zh_when(ev))}{" · " + t(where) if where else ""}</span><p>{t(ev["why"])}</p></div>')
    if watch:
        mbody += sec("watch", bi("Looking ahead", "前瞻"), f'<div class="watch">{watch}</div>')
    if mbody:
        side.append(f'<div class="band" data-sec="mk">{bi("Markets Channel", "市场频道")}</div>' + mbody)
        chips.append(("mk", bi("Markets Channel", "市场频道")))
        if watch:
            chips.append(("watch", bi("Looking ahead", "前瞻")))
    if ed["glossary"]:
        side.append(sec("jargon", bi("Glossary", "术语"), "<dl>" + "".join(
            f'<dt>{t(g["term"])}</dt><dd>{t(g["plain"])}</dd>' for g in ed["glossary"]) + "</dl>"))
        chips.append(("jargon", bi("Glossary", "术语")))
    notes = "".join(f'<li lang="en">{e(n)}</li>' for n in ed["problems"] + [f"Editorial check: {r}" for r in ed["rejected"]])
    nav = "".join(f'<button type="button" data-go="{k}">{label}</button>' for k, label in chips)
    mins = read_minutes(ed)
    built = ed["generated_at"].replace("T", " ")[:16]
    n, k, who, prov = ed["candidates"], len(ed["stories"]), ed["writer"], providers(ed)
    read_line = bi(f"{n} reports read, {k} selected, edited by {who}.", f"阅读 {n} 篇报道，选用 {k} 篇，由 {who} 编辑。")
    built_line = bi(f"Built {built} UTC. Prices from {prov}.", f"生成于 {built} UTC。行情来自 {prov}。")
    return "\n".join([
        f'<section class="ed" id="ed-{ed["edition"]}"{" hidden" if hidden else ""}>',
        f'<nav class="chips" aria-label="Jump to section">{nav}</nav>',
        f'<p class="meta">{bi(f"{mins} min read · {len(ai)} AI · {len(mk)} markets", f"{mins} 分钟读完 · AI {len(ai)} 条 · 市场 {len(mk)} 条")}</p>',
        (f'<p class="held"><b>{bi("Held.", "暂缓发布。")}</b> {t(ed.get("held_reason") or "A Gemini check reported a mismatch or a hold.")}</p>'
         if ed.get("held") else ""),
        f'<p class="hook"><b>{bi("Summary", "摘要")}</b>{t(ed["hook"])}</p>' if ed.get("hook") else "",
        f'<div class="cols"><div class="main">{"".join(main)}</div><aside class="side">{"".join(side)}</aside></div>',
        f'<details class="audit"><summary>{bi("How this edition was checked", "本期如何核查")}</summary><ul>'
        f'<li>{bi("Email subject line", "邮件标题")}: <span lang="en">{e(ed["subject"])}</span></li>'
        f'<li>{read_line}</li><li>{built_line}</li>'
        f'<li>{bi("Chinese text is machine-translated; a sentence whose numbers changed in translation is shown in English.", "中文为机器翻译；翻译后数字有变化的句子保留英文原文。")}</li>'
        f'{notes or "<li>" + bi("No source failed and the editorial check rejected nothing.", "没有来源失效，编辑核查未否决任何内容。") + "</li>"}</ul></details>',
        "</section>"])


def render(eds: list[dict]) -> str:
    zh_cfg = message_zh.load_zh()
    tabs = "".join(
        f'<button type="button" role="tab" id="tab-{ed["edition"]}" aria-controls="ed-{ed["edition"]}" '
        f'aria-selected="{"true" if i == 0 else "false"}">'
        f'{bi(ed["title"].replace(" Edition", ""), zh_page.EDITIONS.get(ed["edition"]))}'
        f'<small>{bi(_day(ed["date"]) + ", " + ("07:30" if ed["edition"] == "morning" else "20:30") + " SGT", zh_page.zh_day(ed["date"]) + " " + ("07:30" if ed["edition"] == "morning" else "20:30"))}</small></button>'
        for i, ed in enumerate(eds))
    body = "\n".join(edition(ed, i > 0, zh_cfg) for i, ed in enumerate(eds))
    page = open(ROOT / "scripts" / "briefing_demo_shell.html", encoding="utf-8").read()
    date = bi(eds[0]["date_label"], zh_page.zh_date_label(eds[0]["date"]))
    return page.replace("{{DATE}}", date).replace("{{TABS}}", tabs).replace("{{BODY}}", body)


if __name__ == "__main__":
    html = render(load_editions(sys.argv[2] if len(sys.argv) > 2 else ROOT / "reports" / "briefings"))
    open(sys.argv[1], "w", encoding="utf-8").write(html)
    print("ok", len(html))
