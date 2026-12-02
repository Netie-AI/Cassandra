"""Newsletter template rendering tests."""
from __future__ import annotations

from urllib.parse import quote

import pytest

from src.newsletter.render import body_excerpt, crs_color, render_edition_html, render_edition_text

CRASH_SITE = "https://crash.netie.ai"


@pytest.fixture(autouse=True)
def _public_site(monkeypatch):
    monkeypatch.setenv("PUBLIC_SITE_URL", CRASH_SITE)


def test_crs_color_bands():
    assert crs_color(30) == "#2e7d32"
    assert crs_color(50) == "#e65100"
    assert crs_color(70) == "#d32f2f"


def test_render_edition_html_includes_share_and_unsub():
    html = render_edition_html(
        crs=42.0,
        phase="awareness",
        phase_conf=0.81,
        asof="2026-06-26",
        unsub_token="abc123",
    )
    assert "WhatsApp" in html
    assert "LinkedIn" in html
    assert "Sponsor slot vacant" in html
    assert "abc123" in html
    assert "42" in html


def test_body_excerpt_fallback():
    text = body_excerpt("2099-01-01", "en")
    assert "edition" in text.lower() or "<p" in text


def test_links_match_legacy_crash_host():
    """Same URLs as the former hard-coded crash.netie.ai template when PUBLIC_SITE_URL matches."""
    html = render_edition_html(
        crs=48.0,
        phase="awareness",
        phase_conf=0.75,
        asof="2026-08-22",
        unsub_token="tok-test",
        tier="free",
    )
    report = f"{CRASH_SITE}/newspaper-report"
    assert f'href="{report}"' in html
    assert f'href="{CRASH_SITE}/api/digest/unsubscribe?token=tok-test"' in html
    linkedin = "https://www.linkedin.com/sharing/share-offsite/?url=" + quote(report)
    assert f'href="{linkedin}"' in html
    wa = "https://wa.me/?text=" + quote("Cassandra CRS 48 today - Awareness https://crash.netie.ai")
    assert f'href="{wa}"' in html
    xt = (
        "https://x.com/intent/tweet?text="
        + quote("Cassandra CRS 48 · Awareness @netie_ai https://crash.netie.ai")
    )
    assert f'href="{xt}"' in html
    text = render_edition_text(crs=48.0, phase="awareness", asof="2026-08-22", tier="free")
    assert text.endswith(f"Read the full edition: {report}\n")


def test_template_has_no_literal_crash_host():
    from pathlib import Path

    raw = (Path(__file__).resolve().parent.parent / "src/newsletter/template.html").read_text(encoding="utf-8")
    assert "crash.netie.ai" not in raw
