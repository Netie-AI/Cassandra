"""The Chinese group message: numbers from the data only, translations that change a number refused."""
import json

import pytest

from src.briefing import message_zh


def _ed(pct_nvda=31.48, date="2026-11-24"):
    rows = [{"label": "S&P 500", "pct": 4.73, "pct_text": "+4.7%"},
            {"label": "Nvidia", "pct": pct_nvda, "pct_text": f"{pct_nvda:+.1f}%"},
            {"label": "US dollar in SGD", "pct": 9.9, "pct_text": "+9.9%", "fx": True}]       # fx never leads
    return {"date": date, "date_label": "Tue 24 Nov 2026", "title": "Morning Edition", "edition": "morning",
            "markets": [{"key": "us", "title": "Wall Street overnight", "rows": rows}],
            "stories": [{"headline": "Alibaba trains Qwen on 2 in-house chips", "channel": "ai"},
                        {"headline": "Fed holds rates", "channel": "markets"}]}


def test_teaser_uses_the_biggest_real_move_with_its_number():
    zh = message_zh.load_zh()
    assert message_zh.teaser(_ed(), zh).startswith("英伟达大涨31.5%，")
    assert message_zh.teaser(_ed(-14.01), zh).startswith("英伟达重挫14.0%，")
    assert "大涨" not in message_zh.teaser(_ed(1.0), zh) and message_zh.teaser(_ed(1.0), zh).startswith("标普500上涨4.7%")


def test_translation_that_changes_a_number_keeps_the_english():
    ok = message_zh.translate(["Nvidia sells 250 chips"], lambda p: json.dumps(["英伟达售出250颗芯片"]))
    assert ok == (["英伟达售出250颗芯片"], [])
    bad, notes = message_zh.translate(["Nvidia sells 250 chips"], lambda p: json.dumps(["英伟达售出2500颗芯片"]))
    assert bad == ["Nvidia sells 250 chips"] and notes
    broken, notes = message_zh.translate(["A", "B"], lambda p: "not json")
    assert broken == ["A", "B"] and "unavailable" in notes[0]


def test_no_key_leaves_english_and_says_so(monkeypatch):
    monkeypatch.setattr(message_zh, "any_editor", lambda system: None)
    heads, notes = message_zh.translate(["Fed holds rates"])
    assert heads == ["Fed holds rates"] and "no AI editor key" in notes[0]


def test_any_editor_uses_configured_writers_when_gemini_is_blank(monkeypatch):
    """On the box GEMINI_API_KEY may be blank: OpenVault (first writer) must still translate."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    for k in ("MISTRAL_API_KEY", "CEREBRAS_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OV_CASSANDRA_TOKEN", "t")
    seen = {}
    monkeypatch.setattr(message_zh.writer, "_openai_chat",
                        lambda url, key, model, p, **kw: seen.update(url=url, system=kw.get("system")) or "[]")
    assert message_zh.any_editor("SYS")("x") == "[]"
    assert seen["system"] == "SYS" and "127.0.0.1" in seen["url"]


def test_message_has_risk_note_tip_and_tool_only_when_given():
    call = lambda p: json.dumps(["阿里巴巴用2款自研芯片训练千问"])
    text, _ = message_zh.compose(_ed(), "https://ex.org/b/", call=call)
    assert text.startswith("【市场洞悉】英伟达大涨31.5%") and "【风险提示】" in text and "不构成任何投资建议" in text
    assert "1. 阿里巴巴用2款自研芯片训练千问" in text and "【一天一个AI小知识】" in text
    assert "【每日工具】" not in text and text.rstrip().endswith("https://ex.org/b/")
    with_tool, _ = message_zh.compose(_ed(), "https://ex.org/b/", call=call, tool="Tool guide here")
    assert "【每日工具】\nTool guide here" in with_tool


def test_translation_wrapped_in_an_object_is_accepted():
    heads, notes = message_zh.translate(["Fed holds rates"], lambda p: json.dumps({"headlines": ["美联储维持利率不变"]}))
    assert heads == ["美联储维持利率不变"] and notes == []


def test_markets_still_trading_are_labelled_intraday():
    ed = _ed()
    ed["markets"][0]["live"] = True
    ed["markets"][0]["rows"][1]["live"] = True
    zh = message_zh.load_zh()
    assert message_zh.market_lines(ed, zh)[0].startswith("美股（盘中）：")
    assert message_zh.teaser(ed, zh).startswith("英伟达盘中大涨31.5%")


def test_hype_or_padding_in_a_translation_keeps_the_english():
    heads, notes = message_zh.translate(["Nvidia sells 250 chips"], lambda p: json.dumps(["重磅！英伟达售出250颗芯片"]))
    assert heads == ["Nvidia sells 250 chips"] and "banned word 重磅" in notes[0]


# ── the message from the live paper ──────────────────────────────────────────
def _row(name, c1, c5="+9.9%"):
    return (f"<tr class='mr' role='button'><td class='mn'>{name}</td><td class='lv'>1</td><td class='ch'><span class='chg up' "
            f"data-c1='{c1}' data-c5='{c5}' data-cy='-'>{c5}</span></td></tr><tr class='md' hidden><td>1日</td></tr>")


def _mk(rows, name="AI与芯片股"):
    return f"<div class='mg'><h3>{name}</h3><table class='mk'>{rows}</table></div>"


def _zh_block(day, label, heads, tables):
    lis = "".join(f"<li><span class='n'>{i}</span><a href='#s{i}'>{h}</a></li>" for i, h in enumerate(heads, 1))
    return (f"<div class='zh' lang='zh-Hans'><div class='eh'><span>{day}</span><span>{label}</span></div>"
            f"<section class='rb'><h2>今日要点</h2><ol>{lis}</ol></section>{tables}</div>")


def _page(rows=None):
    rows = rows if rows is not None else _row("英伟达", "+0.72%") + _row("美元/新元", "-0.16%") + _row("美国10年期收益率", "+2 bp") + _row("博通", "-")
    return ("<title>The Cassandra - 2026-12-25</title><div class='en'><div class='eh'><span>Friday</span><span>Pre-market Edition</span></div></div>"
            + _zh_block("2026年12月25日 星期五", "盘前版", ["头条&amp;一", "二", "三"], _mk(rows))
            + "<div class='zh' lang='zh-Hans'><section class='earlier'><h2>此前</h2><details><div class='eh'><span>2026年12月24日</span>"
              "<span>晚间版</span></div>" + _mk(_row("英伟达", "+4.36%")) + "</details></section></div>")


def test_paper_edition_reads_only_the_newest_chinese_edition():
    ed = message_zh.paper_edition(_page())
    assert (ed["date"], ed["title"], ed["date_label"]) == ("2026-12-25", "盘前版", "2026年12月25日 星期五")
    assert [s["headline"] for s in ed["stories"]] == ["头条&一", "二", "三"]
    rows = [(r["label"], r["pct"], r["fx"]) for b in ed["markets"] for r in b["rows"]]
    # the 1D figure, not the 5D one; no basis points, no missing figure, nothing from yesterday's folded edition
    assert rows == [("英伟达", 0.72, False), ("美元/新元", -0.16, True)]


def test_the_paper_message_uses_its_headlines_without_a_model():
    def never(_):
        raise AssertionError("no model call: the paper's Chinese is already checked")
    text, notes = message_zh.compose(message_zh.paper_edition(_page()), "https://x/#zh", call=never)
    assert notes == [] and "1. 头条&一" in text and "英伟达上涨0.7%" in text and "4.4%" not in text


@pytest.mark.parametrize("page", ["", "<title>The Cassandra - 2026-12-25</title>", _page("")])
def test_a_changed_page_is_an_error_not_a_thin_message(page):
    with pytest.raises(ValueError, match="not found on the paper"):
        message_zh.paper_edition(page)


def test_an_old_edition_is_refused(tmp_path, monkeypatch, capsys):
    import importlib.util
    import pathlib
    path = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "briefing_message_zh.py"
    spec = importlib.util.spec_from_file_location("briefing_message_zh_cli", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    old = tmp_path / "e.json"
    old.write_text(json.dumps(message_zh.paper_edition(_page()) | {"date": "2026-12-03"}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["x", "--json", str(old)])
    assert cli.main() == 1
    err = capsys.readouterr()
    assert "refused" in err.err and err.out == ""
    monkeypatch.setattr("sys.argv", ["x", "--json", str(old), "--allow-old"])
    assert cli.main() == 0
