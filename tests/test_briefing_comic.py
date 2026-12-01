"""Weekly comic: the script is checked before it is drawn, with a safe fallback."""
import datetime as dt
import json

from src.briefing import comic, message_zh, sources, writer

RULES = writer.sensitive_rules(sources.load_config())
STORIES = [{"headline": "DeepSeek reviews model safety", "title": "DeepSeek reviews model safety",
            "summary": "Liang Wenfeng said the lab ran new tests.", "channel": "ai"}]


def _script(**over):
    s = {"title": "本周 AI", "panels": [
        {"who": "阿克", "says": "这周有什么新鲜事？", "mood": "excited", "scene": "office", "sfx": "叮！"},
        {"who": "小卡", "says": "模型更会自我检查了。", "mood": "thinking", "scene": "lab", "sfx": ""},
        {"who": "阿克", "says": "听起来很厉害！", "mood": "surprised", "scene": "market_up", "sfx": ""},
        {"who": "小卡", "says": "厉害也要先核实。", "mood": "calm", "scene": "calm", "sfx": ""}]}
    s.update(over)
    return s


def test_a_clean_script_passes_and_bad_ones_are_refused():
    assert comic.check(_script(), STORIES, RULES) == []
    assert "contains a number" in comic.check(_script(title="大涨三十%"), STORIES, RULES)
    p = _script()["panels"]
    p[1]["says"] = "Liang Wenfeng 说要多测试。"
    assert "names a person from the news" in comic.check(_script(panels=p), STORIES, RULES)
    p = _script()["panels"]
    p[2]["says"] = "出口管制又来了。"
    assert "touches a sensitive topic" in comic.check(_script(panels=p), STORIES, RULES)
    assert comic.check(_script(panels=p[:3]), STORIES, RULES) == ["not four panels"]
    p = _script()["panels"]
    p[0]["mood"] = "angry"
    assert "panel 1: unknown character, scene or mood" in comic.check(_script(panels=p), STORIES, RULES)
    p = _script()["panels"]
    p[0]["sfx"] = "涨9倍"
    assert "contains a number" in comic.check(_script(panels=p), STORIES, RULES)


def test_refused_or_missing_script_falls_back_and_says_so(monkeypatch):
    monkeypatch.setattr(message_zh, "any_editor", lambda system: None)
    script, source, notes = comic.write_script(STORIES, call=lambda p: json.dumps(_script(title="涨了百分之9")))
    assert source == "fallback" and sum("refused" in n for n in notes) == 2 and comic.check(script, [], RULES) == []
    replies = iter([_script(title="涨了百分之9"), _script()])
    sent = []
    script, source, notes = comic.write_script(STORIES, call=lambda p: sent.append(p) or json.dumps(next(replies)))
    assert source == "ai" and "上一版的问题" in sent[1] and "second try" in notes[-1]
    script, source, notes = comic.write_script(STORIES)
    assert source == "fallback" and any("no AI editor key" in n for n in notes)


def test_build_writes_the_strip_for_the_week(tmp_path, monkeypatch):
    monkeypatch.setattr(message_zh, "any_editor", lambda system: None)
    monkeypatch.setattr(comic, "to_png", lambda svg, path: path.write_bytes(b"png") or "comic written")
    (tmp_path / "2026-11-27-evening.json").write_text(json.dumps(
        {"date": "2026-11-27", "generated_at": "2026-11-27T12:35:00+00:00", "stories": STORIES}), encoding="utf-8")
    png, notes = comic.build(tmp_path, tmp_path / "out", today=dt.date(2026, 11, 27),
                             call=lambda p: json.dumps(_script()))
    assert png.name == "comic-2026-11-27.png" and "comic script: ai" in notes
    assert "<svg" in (tmp_path / "out" / "comic-2026-11-27.svg").read_text(encoding="utf-8")
    assert comic.build(tmp_path, tmp_path / "out", today=dt.date(2026, 12, 10))[0] is None    # nothing that week


def test_lines_must_end_as_sentences_and_match_the_market_direction():
    p = _script()["panels"]
    p[1]["says"] = "模型更会自我检查了。解"
    assert "panel 2: line does not end as a sentence" in comic.check(_script(panels=p), STORIES, RULES)
    p = _script()["panels"]
    p[2]["says"] = "市场全面回暖！"
    assert "says markets rose, the data shows no riser" in comic.check(_script(panels=p), STORIES, RULES, {"down"})
    assert comic.check(_script(panels=p), STORIES, RULES, {"up"}) == []


def test_hype_words_are_refused_in_the_comic():
    p = _script()["panels"]
    p[0]["says"] = "炸裂！这周太猛了。"
    assert "uses a banned word (炸裂)" in comic.check(_script(panels=p), STORIES, RULES)
