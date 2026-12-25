"""Contact form input is escaped in the desk email HTML (CASS-READY-02, #12)."""
from __future__ import annotations

import src.diagnostics as diag

EVIL_MSG = 'Hi <a href="https://evil.example/login">verify your account</a><script>alert(1)</script>'
EVIL_EMAIL = '"><img src=x onerror=alert(1)>@x.io'
EVIL_CLIENT = {"ua": "</pre><iframe src=https://evil.example></iframe>"}


def _body(monkeypatch):
    monkeypatch.setattr(diag, "server_snapshot", lambda: {"app_version": "t"})
    return diag.format_contact_body(message=EVIL_MSG, email=EVIL_EMAIL, client=EVIL_CLIENT)


def test_html_part_has_no_visitor_markup(monkeypatch):
    _, html = _body(monkeypatch)
    for tag in ("<a ", "<script", "<img", "<iframe", "</pre><iframe"):
        assert tag not in html, tag
    assert "&lt;script&gt;" in html and "&lt;a href=" in html and "&lt;img src=x" in html
    assert "&lt;iframe" in html
    assert html.startswith("<h2>Cassandra contact</h2>")   # our own markup is kept


def test_plain_part_is_unchanged(monkeypatch):
    plain, _ = _body(monkeypatch)
    assert EVIL_MSG in plain and EVIL_EMAIL in plain


def test_missing_email_still_reads(monkeypatch):
    monkeypatch.setattr(diag, "server_snapshot", lambda: {})
    _, html = diag.format_contact_body(message="hello", email=None, client=None)
    assert "(not provided)" in html and "<pre>hello</pre>" in html
