"""The public newsletter page and the daily group message (scripts/briefing_site.py)."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import briefing_site  # noqa: E402


def _ed(edition, date, at, headline):
    return {"edition": edition, "title": f"{edition.title()} Edition", "date": date, "date_label": "Mon 23 Nov 2026",
            "generated_at": at, "subject": "s", "hook": "h", "big_picture": "", "market_take": "", "outlook": "",
            "stories": [{"headline": headline, "what": "w", "why": "", "url": "https://ex.com/a", "source": "Src",
                         "channel": "ai", "tag": "", "verbatim": False}],
            "markets": [{"title": "Wall Street", "summary": "S&P 500 fell (-1.0%).", "rows": [], "live": False,
                         "asof": "2026-11-20", "providers": ["Yahoo Finance"]}],
            "events": [], "calendar": [], "glossary": [], "writer": "gemini", "rejected": [], "problems": [],
            "notes": [], "candidates": 10}


def test_site_has_latest_editions_newest_first_an_app_icon_and_the_group_message(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing_site.message_zh, "any_editor", lambda system: None)   # no network in tests
    data = tmp_path / "data"
    data.mkdir()
    for name, ed in (("2026-11-20-evening", _ed("evening", "2026-11-20", "2026-11-20T12:35:00+00:00", "Old evening")),
                     ("2026-11-19-morning", _ed("morning", "2026-11-19", "2026-11-18T23:35:00+00:00", "Older morning")),
                     ("2026-11-23-morning", _ed("morning", "2026-11-23", "2026-11-22T23:35:00+00:00", "Alibaba ships a model"))):
        (data / f"{name}.json").write_text(json.dumps(ed), encoding="utf-8")
    briefing_site.build(tmp_path / "site", data, "https://example.org/briefing/", card=False)
    text = (tmp_path / "site" / "message.txt").read_text(encoding="utf-8")
    zh = (tmp_path / "site" / "message_zh.txt").read_text(encoding="utf-8")
    assert zh.startswith("【市场洞悉】") and "【每日工具】" not in zh            # internal guides never reach the site
    assert json.loads((tmp_path / "site" / "latest.json").read_text())["date"] == "2026-11-23"
    html = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>") and 'rel="manifest"' in html and 'name="viewport"' in html
    assert 'property="og:image" content="https://example.org/briefing/share.png"' in html and 'property="og:title"' in html
    assert html.index("Alibaba ships a model") < html.index("Old evening") and "Older morning" not in html
    assert json.loads((tmp_path / "site" / "manifest.webmanifest").read_text())["display"] == "standalone"
    assert (tmp_path / "site" / "icon-512.png").stat().st_size > 0
    assert text.splitlines()[0] == "Cassandra Morning Edition · Mon 23 Nov 2026"
    assert "• Alibaba ships a model" in text and text.rstrip().endswith("https://example.org/briefing/")


def test_weekly_comic_is_on_the_page_and_announced_on_its_day(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing_site.message_zh, "any_editor", lambda system: None)
    data = tmp_path / "data"
    data.mkdir()
    (data / "2026-11-27-evening.json").write_text(json.dumps(
        _ed("evening", "2026-11-27", "2026-11-27T12:35:00+00:00", "Fri story")), encoding="utf-8")
    site = tmp_path / "site"
    site.mkdir()
    (site / "comic-2026-11-27.png").write_bytes(b"png")
    (site / "comic-2026-11-13.png").write_bytes(b"png")                       # older than a week: ignored
    briefing_site.build(site, data, "https://example.org/b/", card=False)
    html = (site / "index.html").read_text(encoding="utf-8")
    assert 'src="comic-2026-11-27.png"' in html and "comic-2026-11-13" not in html
    assert "【每周漫画】https://example.org/b/comic-2026-11-27.png" in (site / "message_zh.txt").read_text(encoding="utf-8")
