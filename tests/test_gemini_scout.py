"""scripts/gemini_scout.py: the API-key scout. No network: the API and link checks are faked."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("gemini_scout", ROOT / "scripts" / "gemini_scout.py")
scout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scout)

SG = scout.SG
NOW = dt.datetime(2026, 12, 1, 7, 0, tzinfo=SG)          # a Tuesday morning
REDIRECT = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/"


class Resp:
    def __init__(self, status=200, url="", headers=None, body=None):
        self.status_code = status
        self.url = httpx.URL(url or "https://example.com/")
        self.headers = headers or {}
        self._body = body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("POST", "https://generativelanguage.googleapis.com/")
            raise httpx.HTTPStatusError("err", request=req, response=httpx.Response(self.status_code, request=req))


def fake_get(pages: dict[str, tuple[int, str]], redirects: dict[str, str]):
    def get(url, **kw):
        if url in redirects:
            return Resp(302, url, {"location": redirects[url]})
        status, final = pages.get(url, (404, url))
        return Resp(status, final)
    return get


def table(*rows: str) -> str:
    head = "| Topic | Headline | Publisher | Published | Link | Sentence |\n|---|---|---|---|---|---|\n"
    return head + "\n".join(rows) + "\n\nSources checked: 5"


def test_prompt_comes_from_the_doc_with_date_and_evening_changes():
    morning = scout.scout_prompt("morning", NOW, window_hours=24)
    assert morning.startswith("Today is Tuesday 01 December 2026, 07:00 Singapore time")
    assert "You are a news scout" in morning and "last 24 hours" in morning
    assert "Sources checked: N" in morning
    evening = scout.scout_prompt("evening", NOW, window_hours=14)
    assert "last 14 hours" in evening and "0. How mainland China, Hong Kong and Singapore markets" in evening


def test_prompt_missing_section_is_an_error():
    with pytest.raises(ValueError):
        scout.scout_prompt("morning", NOW, doc="# nothing here")


def test_monday_morning_looks_back_to_friday():
    monday = dt.datetime(2026, 11, 30, 7, 0, tzinfo=SG)
    assert scout.window_hours("morning", monday) == 62
    assert scout.window_hours("morning", NOW) == 24
    assert scout.window_hours("evening", NOW) == 14


def test_ask_sends_key_in_header_with_search_tool_and_reads_sources():
    seen = {}

    def post(url, headers, json, timeout):
        seen.update(url=url, headers=headers, body=json)
        return Resp(body={"candidates": [{
            "content": {"parts": [{"text": "thinking", "thought": True}, {"text": "answer"}]},
            "groundingMetadata": {"groundingChunks": [{"web": {"uri": REDIRECT + "a", "title": "reuters.com"}}]}}]})

    text, sources = scout.ask("KEY", "gemini-x", "p", post=post)
    assert text == "answer"
    assert sources == [{"uri": REDIRECT + "a", "title": "reuters.com"}]
    assert "KEY" not in seen["url"] and seen["headers"]["x-goog-api-key"] == "KEY"
    assert seen["body"]["tools"] == [{"google_search": {}}]


def test_verify_keeps_grounded_and_opened_rows_and_drops_the_rest():
    sources = [{"uri": REDIRECT + "1", "title": "reuters.com"}, {"uri": REDIRECT + "2", "title": "scmp.com"}]
    redirects = {REDIRECT + "1": "https://www.reuters.com/tech/deepseek-v4/",
                 REDIRECT + "2": "https://www.scmp.com/tech/article/1",
                 REDIRECT + "9": "https://www.scmp.com/tech/article/9"}
    pages = {"https://www.scmp.com/tech/article/2": (200, "https://www.scmp.com/tech/article/2"),
             "https://madeup.example/story": (200, "https://madeup.example/story"),
             "https://www.scmp.com/tech/article/9": (200, "https://www.scmp.com/tech/article/9"),
             "https://www.scmp.com/tech/article/404": (404, "https://www.scmp.com/tech/article/404")}
    text = table(
        "| China AI | DeepSeek ships V4 | Reuters | 1 Dec 2026 05:10 +0800 | https://reuters.com/tech/deepseek-v4 | DeepSeek released V4. |",
        "| China AI | Second SCMP story | SCMP | 1 Dec 2026 06:00 +0800 | [SCMP](https://www.scmp.com/tech/article/2) | It opened. |",
        "| Chips | Redirect link | SCMP | 1 Dec 2026 06:30 +0800 | " + REDIRECT + "9 | Resolved. |",
        "| Chips | Not from search | Blog | 1 Dec 2026 06:00 +0800 | https://madeup.example/story | Made up. |",
        "| Chips | Dead link | SCMP | 1 Dec 2026 06:00 +0800 | https://www.scmp.com/tech/article/404 | Gone. |",
        "| Chips | Old story | Reuters | 25 Nov 2026 06:00 +0800 | https://www.reuters.com/tech/deepseek-v4/ | Old. |",
        "| Chips | No zone | Reuters | 1 Dec 2026 06:00 | https://www.reuters.com/x | No zone. |",
        "| Chips | No link | Reuters | 1 Dec 2026 06:00 +0800 | n/a | Nothing. |",
    )
    rows, dropped = scout.verify(text, sources, now=NOW, window_hours=24, get=fake_get(pages, redirects))
    assert [r["headline"] for r in rows] == ["DeepSeek ships V4", "Second SCMP story", "Redirect link"]
    assert rows[1]["link"] == "https://www.scmp.com/tech/article/2"
    assert rows[2]["link"] == "https://www.scmp.com/tech/article/9"
    assert dropped == {"no link": 1, "link not from search": 2, "no dated time zone": 1, "outside window": 1}


def test_markdown_round_trips_through_the_inbox_parser(tmp_path):
    rows = [{"topic": "China AI", "headline": "A | B", "publisher": "Reuters", "published": "1 Dec 2026 05:10 +0800",
             "link": "https://www.reuters.com/x", "sentence": "One  fact."}]
    md = scout.to_markdown(rows, 7)
    n = scout.record_result(tmp_path, "Gemini API scout (morning)", md, dry_run=False, now=NOW, label=scout.LABEL)
    assert n == 1
    doc = json.loads((tmp_path / "2026-12-01-scout-api.json").read_text(encoding="utf-8"))
    assert doc["rows"][0]["headline"] == "A / B" and doc["rows"][0]["link"] == "https://www.reuters.com/x"
    assert "Sources checked: 7" in doc["closing"]


def _run_main(monkeypatch, tmp_path, post, *, key="KEY"):
    monkeypatch.setattr(scout, "_now", lambda: NOW)
    monkeypatch.setenv("_CASSANDRA_ENV_LOADED", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", key)
    monkeypatch.setenv("GEMINI_BRIEFING_MODELS", "m1,m2")
    monkeypatch.setattr(scout.httpx, "post", post)
    return scout.main(["--edition", "morning", "--inbox", str(tmp_path)])


def test_main_without_key_exits_2(monkeypatch, tmp_path, capsys):
    assert _run_main(monkeypatch, tmp_path, lambda *a, **k: None, key="") == 2
    assert "GEMINI_API_KEY not available" in capsys.readouterr().out


def test_main_search_not_enabled_exits_3_and_never_prints_the_key(monkeypatch, tmp_path, capsys):
    rc = _run_main(monkeypatch, tmp_path, lambda *a, **k: Resp(429), key="SECRET-KEY-123")
    out = capsys.readouterr().out
    assert rc == 3 and "billing" in out and "SECRET-KEY-123" not in out
    assert not list(tmp_path.iterdir())


def test_main_no_surviving_row_exits_4(monkeypatch, tmp_path):
    body = {"candidates": [{"content": {"parts": [{"text": table(
        "| AI | Made up | Blog | 1 Dec 2026 06:00 +0800 | https://madeup.example/x | Nope. |")}]},
        "groundingMetadata": {"groundingChunks": []}}]}
    monkeypatch.setattr(scout.httpx, "get", fake_get({}, {}))
    assert _run_main(monkeypatch, tmp_path, lambda *a, **k: Resp(body=body)) == 4
    assert not list(tmp_path.iterdir())
