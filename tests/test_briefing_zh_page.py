"""Chinese page text (src/briefing/zh_page.py) and the bilingual page with our own charts
(scripts/briefing_demo.py)."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import briefing_demo  # noqa: E402
import briefing_site  # noqa: E402
from src.briefing import zh_page  # noqa: E402


def test_numbers_are_compared_by_value_across_languages():
    assert zh_page.same_numbers("Nvidia sold $2 billion of chips, up 30 per cent", "英伟达售出20亿美元芯片，增长30%")
    assert zh_page.same_numbers("A $5m round", "500万美元融资")
    assert zh_page.same_numbers("Results on Tue 01 Dec at 21:30", "12月1日（周二）21:30公布结果")
    assert zh_page.same_numbers("S&P 500 fell 1.2%", "标普500下跌1.2%")
    assert not zh_page.same_numbers("Shares rose 3.4%", "股价上涨3%")                      # rounded
    assert not zh_page.same_numbers("He spoke on Monday", "他于12月2日（周一）发言")          # invented date
    assert not zh_page.same_numbers("Revenue of $2 billion", "营收2亿美元")                  # wrong scale
    assert zh_page.same_numbers("They may meet again", "他们可能再次会面")                    # "may" is not May


def test_translations_are_checked_cached_and_not_asked_twice():
    ed = {"hook": "Chips rose 3.4%.", "big_picture": "", "stories": [
        {"headline": "Alibaba ships a model", "what": "It costs $2 billion.", "why": ""}],
        "markets": [], "calendar": [], "events": [], "glossary": []}
    asked = []

    def call(prompt):
        items = json.loads(prompt)
        asked.append(items)
        zh = {"Chips rose 3.4%.": "芯片股上涨3%。", "Alibaba ships a model": "阿里巴巴发布模型",
              "It costs $2 billion.": "耗资20亿美元。"}
        return json.dumps({k: zh[v] for k, v in items.items()}, ensure_ascii=False)

    notes = zh_page.ensure(ed, call)
    assert ed["zh"] == {"Alibaba ships a model": "阿里巴巴发布模型", "It costs $2 billion.": "耗资20亿美元。"}
    assert notes == ["Chinese page: 1 items kept in English (numbers changed or no answer)"]
    zh_page.ensure(ed, call)                       # only the refused string is asked again
    assert list(asked[1].values()) == ["Chips rose 3.4%."]


def test_no_key_leaves_the_page_english(monkeypatch):
    monkeypatch.setattr(zh_page, "default_call", lambda: None)
    ed = {"hook": "Hello world", "stories": [], "markets": [], "calendar": [], "events": [], "glossary": []}
    assert zh_page.ensure(ed) == ["Chinese page: no AI editor key set, page left in English"]


def _ed():
    return {"edition": "morning", "title": "Morning Edition", "date": "2026-12-01", "date_label": "Tue 01 Dec 2026",
            "generated_at": "2026-11-30T23:35:00+00:00", "subject": "s", "hook": "Chips rose.", "big_picture": "",
            "market_take": "", "outlook": "", "writer": "gemini", "rejected": [], "problems": [], "notes": [],
            "candidates": 9, "events": [], "calendar": [], "glossary": [],
            "stories": [{"headline": "Alibaba ships a model", "what": "w", "why": "", "url": "https://ex.com/a",
                         "source": "Src", "channel": "ai", "tag": "Industry", "verbatim": False},
                        {"headline": "Second story", "what": "", "why": "", "url": "https://ex.com/b",
                         "source": "Src", "channel": "ai", "tag": "", "verbatim": False}],
            "markets": [{"key": "us", "title": "Wall Street, last close", "summary": "S&P 500 rose (+0.6%).", "live": False,
                         "asof": "2026-11-30", "providers": ["Yahoo Finance"], "rows": [
                             {"label": "S&P 500", "note": "500 biggest US companies", "close": "6,000.00", "pct": 0.6,
                              "pct_text": "+0.6%", "session_date": "2026-11-30", "live": False, "fx": False, "old": False,
                              "series": [100, 101, 99, 102, 103, 104]},
                             {"label": "Nasdaq Composite", "note": "tech-heavy", "close": "20,000.00", "pct": -1.2,
                              "pct_text": "-1.2%", "session_date": "2026-11-30", "live": False, "fx": False, "old": False},
                             {"label": "Dow Jones", "note": "30 big companies", "close": "45,000.00", "pct": 3.5,
                              "pct_text": "+3.5%", "session_date": "2026-11-30", "live": False, "fx": False, "old": False}]}],
            "zh": {"Chips rose.": "芯片股上涨。", "Alibaba ships a model": "阿里巴巴发布模型",
                   "500 biggest US companies": "美国500家大公司"}}


def test_page_is_chinese_first_with_english_alongside_and_our_own_charts():
    html = briefing_demo.render([_ed()])
    assert '<span class="zh" lang="zh-CN">阿里巴巴发布模型</span><span class="en" lang="en">Alibaba ships a model</span>' in html
    assert "Second story" in html and '<i class="no">02</i>' in html          # untranslated stays English, numbered
    assert "data-lang-toggle" in html and "html:not([data-lang=\"en\"]) .en { display: none; }" in html
    assert "fonts.googleapis.com" not in html                                 # no web fonts: slow, blocked in China
    assert "2026年12月1日 周二" in html and "早报" in html and "美股 · 11月30日（周一）收盘" in html
    assert html.count('<svg class="spark up"') == 1                          # trend line only where closes exist
    assert '<ul class="heat"' in html and 'class="up" style="--a:1.00"' in html  # +3.5% is full colour
    assert "标普500" in html                                                    # names from config, not a model


def test_spark_needs_enough_points_and_colours_the_month():
    assert briefing_demo.spark([1, 2, 3]) == ""
    assert 'class="spark down"' in briefing_demo.spark([5, 4, 4, 3, 2])
    assert "近一个月 -60.0%" in briefing_demo.spark([5, 4, 4, 3, 2])


def test_site_build_saves_translations_into_the_edition_file(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing_site.message_zh, "any_editor", lambda system: None)
    data = tmp_path / "data"
    data.mkdir()
    ed = _ed()
    del ed["zh"]
    (data / "2026-12-01-morning.json").write_text(json.dumps(ed), encoding="utf-8")

    def call(prompt):
        return json.dumps({k: "中文" + "甲乙丙丁戊己庚辛壬癸"[int(k) % 10] for k in json.loads(prompt)},
                          ensure_ascii=False)

    monkeypatch.setattr(zh_page, "default_call", lambda: call)
    briefing_site.build(tmp_path / "site", data, "https://example.org/b/", card=False)
    saved = json.loads((data / "2026-12-01-morning.json").read_text(encoding="utf-8"))
    assert saved["zh"]["Alibaba ships a model"].startswith("中文")
    zh_msg = (tmp_path / "site" / "message_zh.txt").read_text(encoding="utf-8")
    assert saved["zh"]["Alibaba ships a model"] in zh_msg                   # group message = page headline


def test_share_card_tiles_take_the_lead_market_of_each_table_in_chinese():
    tiles = briefing_site.card_tiles(_ed(), {"S&P 500": "标普500"})
    assert tiles.count("<div") == 1 and "标普500" in tiles and "+0.6%" in tiles and "rgba(21,128,61" in tiles


def test_translation_memory_survives_a_fresh_copy_of_the_edition_file(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing_site.message_zh, "any_editor", lambda system: None)
    data = tmp_path / "data"
    data.mkdir()
    ed = _ed()
    del ed["zh"]
    raw = json.dumps(ed)
    (data / "2026-12-01-morning.json").write_text(raw, encoding="utf-8")
    calls = []

    def call(prompt):
        calls.append(prompt)
        return json.dumps({k: "中文" + "甲乙丙丁戊己庚辛壬癸"[int(k) % 10] for k in json.loads(prompt)}, ensure_ascii=False)

    monkeypatch.setattr(zh_page, "default_call", lambda: call)
    briefing_site.build(tmp_path / "site", data, "https://example.org/b/", card=False)
    (data / "2026-12-01-morning.json").write_text(raw, encoding="utf-8")     # the runner copies a fresh file
    briefing_site.build(tmp_path / "site", data, "https://example.org/b/", card=False)
    assert len(calls) == 2 and "Alibaba ships a model" not in calls[1]       # only refused strings are asked again
    assert "S&P 500 rose (+0.6%)." in calls[1]
    assert "阿里巴巴" not in (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert "中文" in (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
