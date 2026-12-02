"""Tier access + highlights API tests."""
from api.auth import FREE_DELAY_DAYS, TRIAL_MAX_DAYS, gate_score, is_paid, subscription_checkout_options


def test_is_paid():
    assert is_paid("report")
    assert is_paid("master")
    assert is_paid("agent")
    assert not is_paid("free")


def test_gate_score_master_unlocked():
    raw = {"crs": 40, "factors": {"L": 0.5, "S": 0.7, "B": 0.6, "C": 0.5}}
    out = gate_score(raw, "master")
    assert out["factors"]["S"] == 0.7


def test_gate_score_locks_sbc_for_free():
    raw = {"crs": 40, "factors": {"L": 0.5, "S": 0.7, "B": 0.6, "C": 0.5}}
    out = gate_score(raw, "free")
    assert out["factors"]["S"] is None
    assert out["factors"]["L"] == 0.5


def test_gate_score_agent_keeps_sbc():
    raw = {"crs": 40, "factors": {"L": 0.5, "S": 0.7, "B": 0.6, "C": 0.5}}
    out = gate_score(raw, "agent")
    assert out["factors"]["S"] == 0.7


def test_free_delay_constant():
    assert FREE_DELAY_DAYS == 2


def test_checkout_options_no_stripe_trial():
    assert TRIAL_MAX_DAYS == 90
    opts = subscription_checkout_options("report")
    assert opts["trial_days"] == 0
    assert opts["auto_converts"] is False
    assert "3 months" in opts["trial_message"]
    assert "does not auto-convert" in opts["trial_message"].lower() or "drop to Free" in opts["trial_message"]


def test_free_delay_is_calendar_days_not_rows():
    """History with gaps: 25 Jun, 22 Aug, 30 Nov. On 30 Nov a 2-day delay shows 22 Aug,
    not the row two places back (25 Jun)."""
    import datetime as dt
    from src import store

    with store._conn() as c:
        for asof, crs in (("2026-06-25", 38.8), ("2026-08-22", 48.0), ("2026-11-30", 48.6)):
            c.execute("INSERT OR REPLACE INTO daily_scores (asof, crs, band) VALUES (?, ?, 'x')", (asof, crs))
    picked = store.score_delayed_by_days(2, today=dt.date(2026, 11, 30))
    assert picked["asof"] == "2026-08-22"
    assert store.score_delayed_by_days(2, today=dt.date(2026, 12, 2))["asof"] == "2026-11-30"
