"""FastAPI backend for crash.netie.ai dashboard."""
from __future__ import annotations

import logging
import os
import secrets
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote_plus

from fastapi import BackgroundTasks, Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .auth import (
    FREE_DELAY_DAYS,
    TRIAL_MAX_DAYS,
    entitlement_for_request,
    gate_score,
    get_user_tier,
    is_master,
    is_paid,
    normalize_tier,
    resolve_score_dict,
    subscription_checkout_options,
    tier_caps,
)
from src import desk_prices
from .rate_limit import check as rate_limit_check
from .middleware.ip_guard import check_ip as ip_guard_check, log_ip_event

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web" / "static"

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from src.tools._env import load_env
    from .startup import log_activation_state

    load_env()
    log_activation_state()
    # No score is seeded: store/seed holds a row built from neutral placeholders, not from data.
    yield


app = FastAPI(title="CASSANDRA", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        ip = request.client.host if request.client else "unknown"
        action = "api_default"
        if path.startswith("/api/auth/"):
            action = "auth_attempt"
        elif path == "/api/agent/generate":
            action = "agent_generate"
        allowed, reason = ip_guard_check(ip, action)
        log_ip_event(ip, action, allowed, reason)
        if not allowed:
            return JSONResponse({"error": reason}, status_code=429)
        if not rate_limit_check(path, ip):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
    return await call_next(request)

if WEB.exists():
    app.mount("/static", StaticFiles(directory=WEB), name="static")


_PROXY_HEADERS = ("x-forwarded-for", "x-real-ip", "forwarded", "cf-connecting-ip")


def _is_direct_local(request: Request) -> bool:
    """Loopback caller with no proxy header. A same-host proxy also connects from 127.0.0.1."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1"):
        return False
    return not any(h in request.headers for h in _PROXY_HEADERS)


def _require_ops(
    request: Request,
    x_pipeline_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    """Ops and pipeline routes. Direct localhost is allowed; anyone else needs PIPELINE_KEY.

    Fails closed: with PIPELINE_KEY unset, remote callers get 403.
    """
    if _is_direct_local(request):
        return
    expected = os.getenv("PIPELINE_KEY") or ""
    if not expected:
        raise HTTPException(403, "Set PIPELINE_KEY for remote ops access")
    token = (authorization or "").removeprefix("Bearer ").strip()
    for given in (x_pipeline_key or "", token):
        if given and secrets.compare_digest(given.encode(), expected.encode()):
            return
    raise HTTPException(401, "Invalid or missing X-Pipeline-Key")


_require_pipeline_key = _require_ops


def _require_user(authorization: str | None = Header(default=None)) -> dict:
    """Per-user routes: a verified Supabase session, the check /api/auth/me already uses.

    With Supabase unset no token verifies, so these routes answer 401 to everyone.
    """
    from src.db.supabase_auth import user_from_token

    user = user_from_token(authorization)
    if not user:
        raise HTTPException(401, "Not signed in")
    return user


def _usage_key(user: dict | None) -> str:
    """Daily agent-generation counter key. A session with no email counts under its user id."""
    if not user:
        return "anonymous"
    return str(user.get("email") or f"user:{user['id']}").lower()


def _compact_score(score: dict) -> dict:
    extra = score.get("extra") or {}
    out = {
        "crs": score["crs"],
        "band": score["band"],
        "fragility": score["fragility"],
        "trigger": score["trigger"],
        "phase": score["phase"],
        "phase_confidence": score["phase_confidence"],
        "coverage": score["coverage"],
        "asof": score["asof"],
        "band_halfwidth": score.get("band_halfwidth"),
        "confidence": score.get("confidence"),
        "factors": score.get("factors"),
        "momentum_state": score.get("momentum_state"),
        "capex_cut_nlp": extra.get("capex_cut_nlp"),
    }
    if score.get("delayed"):
        out["delayed"] = True
        out["delay_days"] = score.get("delay_days", 2)
    return out


def _static_page(name: str) -> FileResponse:
    path = WEB / name
    if not path.exists():
        raise HTTPException(404, f"{name} not found")
    return FileResponse(path)


def _coming_soon(page: str, **params: str) -> RedirectResponse:
    q = f"page={page}"
    for k, v in params.items():
        if v:
            q += f"&{k}={v}"
    return RedirectResponse(f"/static/coming-soon.html?{q}")


KNOWN_STOCK_DEMOS = frozenset({"NOW", "MU"})


def _score_for_tier_asof(tier: str, asof: str | None) -> dict | None:
    from src.store import latest_score, score_delayed_by_days, score_on_or_before

    if not asof:
        return resolve_score_dict(tier)

    if is_paid(tier):
        return score_on_or_before(asof) or latest_score()

    delayed = score_delayed_by_days(FREE_DELAY_DAYS)
    if not delayed:
        return None
    delayed_asof = delayed.get("asof")
    if delayed_asof and asof <= delayed_asof:
        picked = score_on_or_before(asof)
        return picked or delayed
    out = dict(delayed)
    out["delayed"] = True
    out["delay_days"] = FREE_DELAY_DAYS
    return out


def _free_cutoff(tier: str) -> str | None:
    """Newest edition date this tier may read: None for paid, the free-delay date otherwise.

    Same rule as /api/latest. "" means nothing is released to free yet.
    """
    if is_paid(tier):
        return None
    free = resolve_score_dict(tier)
    return str(free["asof"]) if free and free.get("asof") else ""


@app.get("/docs/methodology")
def methodology_doc():
    return _static_page("docs-methodology.html")


@app.get("/agent")
@app.get("/agent-chat")
def agent_page():
    return RedirectResponse("/agents")


@app.get("/platform")
def platform_page():
    return _coming_soon("platform")


@app.get("/docs/methodology/raw")
def methodology_raw():
    path = ROOT / "docs" / "METHODOLOGY.md"
    if not path.exists():
        raise HTTPException(404, "Methodology doc not found")
    return FileResponse(path, media_type="text/markdown; charset=utf-8")


@app.get("/docs/api")
def docs_api():
    return _static_page("docs-api.html")


@app.get("/docs/institutional")
def docs_institutional():
    return _static_page("docs-institutional.html")


@app.get("/")
def index():
    return _static_page("index.html")


@app.get("/newspaper-report")
def newspaper_report():
    return _static_page("newspaper-report.html")


@app.get("/briefing")
def briefing_latest():
    """Latest AI Briefing edition as built by `python -m src.briefing` (same HTML as the email).
    Falls back to the newest dated edition, then to a page that explains how to build one."""
    folder = ROOT / "reports" / "briefings"
    path = folder / "latest.html"
    if not path.is_file():
        dated = sorted(folder.glob("????-??-??-*.html")) if folder.is_dir() else []
        dated = [p for p in dated if p.stem.count("-") == 3]          # skip -ai / -markets channel files
        path = dated[-1] if dated else None
    if path is None:
        public = os.getenv("BRIEFING_PUBLIC_URL", "https://netie-ai.github.io/Cassandra/briefing/")
        return HTMLResponse(
            "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>AI Briefing</title><body style='font-family:Georgia,serif;max-width:40rem;margin:4rem auto;"
            "padding:0 1rem;line-height:1.5;background:#fbfaf8;color:#141414'>"
            "<h1>AI Briefing</h1><p>No edition has been built on this server yet.</p>"
            f"<p>Read the latest published edition at <a href='{public}'>{public}</a>, or build one here with "
            "<code>python -m src.briefing --edition morning</code>.</p></body>",
            status_code=200,
        )
    return FileResponse(path, media_type="text/html; charset=utf-8")


@app.get("/agents")
@app.get("/agents.html")
def agents_page():
    return _static_page("agents.html")


@app.get("/pricing")
@app.get("/subscribe")
def pricing():
    return _static_page("pricing.html")


@app.get("/privacy")
def privacy_page():
    return _static_page("privacy.html")


@app.get("/terms")
def terms_page():
    return _static_page("terms.html")


@app.get("/login")
def login_page():
    return _static_page("login.html")


@app.get("/signup")
def signup_page():
    return _static_page("signup.html")


@app.get("/404")
def page_not_found():
    return _static_page("404.html")


@app.get("/500")
def page_server_error():
    return _static_page("500.html")


@app.get("/ops")
def ops_page():
    return _static_page("ops.html")


@app.get("/stocks/{ticker}")
def stock_demo(ticker: str):
    sym = ticker.upper()
    path = WEB / "stocks" / sym / "index.html"
    if sym in KNOWN_STOCK_DEMOS and path.exists():
        return FileResponse(path)
    return _coming_soon("stock-agent", ticker=sym)


AGENTS_DIR = ROOT / "knowledge" / "agents"


@app.get("/api/agents/latest")
def agents_latest():
    """Public: section names of the newest agent-output file. No payloads, no run id."""
    files = sorted(AGENTS_DIR.glob("*-agent-outputs.md"), reverse=True)
    if not files:
        return {"asof": None, "edition": None, "agent_outputs": []}
    meta: dict[str, str] = {}
    outputs: list[str] = []
    for line in files[0].read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith(("date: ", "edition: ")) and not outputs:
            key, _, val = line.partition(": ")
            meta[key] = val.strip()
        elif line.startswith("## "):
            outputs.append(line.removeprefix("## ").strip())
    return {"asof": meta.get("date"), "edition": meta.get("edition"), "agent_outputs": outputs[:12]}


@app.get("/api/health")
def health(tier: str = Depends(get_user_tier)):
    """Process liveness (Docker HEALTHCHECK): 200 whatever the score's age. crs follows the tier."""
    from src.diagnostics import health_check
    return health_check(resolve_score_dict(tier))


@app.get("/api/health/score")
def health_score():
    """For an uptime monitor: 503 when the daily score has stopped updating. Date only, no score."""
    from src.diagnostics import score_health

    body = score_health()
    return JSONResponse(body, status_code=503 if body["stale"] else 200)


@app.get("/api/geo")
def geo(x_country: str | None = Header(default=None, alias="X-Country")):
    country = x_country or os.getenv("DEV_GEO_COUNTRY", "US")
    return {"country": country.upper()[:2]}


@app.get("/api/latest")
def latest(
    asof: str | None = Query(default=None, description="YYYY-MM-DD edition date"),
    tier: str = Depends(get_user_tier),
):
    raw = _score_for_tier_asof(tier, asof)
    if not raw:
        raise HTTPException(404, "No score yet — run pipeline locally")
    return _compact_score(gate_score(raw, tier))


@app.get("/api/report/highlights")
def report_highlights(
    asof: str | None = Query(default=None, description="YYYY-MM-DD edition date"),
    tier: str = Depends(get_user_tier),
):
    from datetime import datetime, timedelta, timezone

    from src.store import latest_highlights

    score = _score_for_tier_asof(tier, asof)
    if not score:
        released = datetime.now(timezone.utc).date() - timedelta(days=FREE_DELAY_DAYS)
        return latest_highlights(None if is_paid(tier) else released.isoformat())
    picked_asof = score.get("asof")
    out = latest_highlights(picked_asof)
    if score.get("delayed"):
        out["delayed"] = True
        out["delay_days"] = score.get("delay_days", FREE_DELAY_DAYS)
    return out


@app.get("/api/dashboard")
def dashboard(
    asof: str | None = Query(default=None, description="YYYY-MM-DD edition date"),
    tier: str = Depends(get_user_tier),
):
    from src.store import latest_metrics
    raw = _score_for_tier_asof(tier, asof)
    if not raw:
        raise HTTPException(404, "No score yet — POST /api/run first")
    score = gate_score(raw, tier)
    metrics = latest_metrics() if is_paid(tier) else []
    return {"score": score, "metrics": metrics, "tier": tier}


def _sections_for_tier(tier: str) -> dict:
    """Report sections from the score this tier may read: free gets the delayed one, S/B/C hidden."""
    from src.report import generate_report_sections

    score = gate_score(resolve_score_dict(tier), tier)
    if not score:
        raise HTTPException(404, "No score yet")
    return generate_report_sections(score, tier if is_paid(tier) else "free")


@app.get("/api/report/sections")
def report_sections(tier: str = Depends(get_user_tier)):
    return _sections_for_tier(tier)


@app.get("/api/report/html")
def report_html(tier: str = Depends(get_user_tier)):
    from src.report import render_report_html

    return HTMLResponse(render_report_html(_sections_for_tier(tier)))


@app.get("/api/newspaper-body")
def newspaper_body(
    date: str | None = Query(default=None, description="YYYY-MM-DD edition date"),
    lang: str = Query(default="en"),
    tier: str = Depends(get_user_tier),
):
    from datetime import date as dt_date
    from src.store import get_newspaper_body, latest_score
    cutoff = _free_cutoff(tier)
    d = dt_date.fromisoformat(date) if date else None
    if d is None:
        latest = latest_score() if cutoff is None else ({"asof": cutoff} if cutoff else None)
        if not latest or not latest.get("asof"):
            raise HTTPException(404, "No pipeline body for this date/lang")
        d = dt_date.fromisoformat(str(latest["asof"]))
    if cutoff is not None and d.isoformat() > cutoff:
        raise HTTPException(403, "paid_edition")
    body = get_newspaper_body(d, lang)
    if not body:
        raise HTTPException(404, "No pipeline body for this date/lang")
    return body


@app.get("/api/indices")
def api_indices():
    from src.market_snapshot import index_snapshot
    return index_snapshot()


def _watchlist_owner(authorization: str | None, client_user: str) -> str:
    """Storage key for a watchlist: the signed-in user, never a client-chosen id.

    Only without a verified token (local dev on the X-Tier stub) is the client value used.
    """
    from src.db.supabase_auth import user_from_token

    user = user_from_token(authorization)
    if user and user.get("id"):
        return f"user:{user['id']}"
    return client_user or "local"


def _can_watchlist(tier: str) -> bool:
    """DESK_PRICES_DIR marks the owner's private desk, which has no plans to sell."""
    return desk_prices.folder() is not None or bool(tier_caps(tier).get("can_watchlist"))


@app.get("/api/watchlist")
def api_watchlist(
    user: str = Query(default="local"),
    tier: str = Depends(get_user_tier),
    authorization: str | None = Header(default=None),
):
    if not _can_watchlist(tier):
        return {
            "user_id": user,
            "tickers": [],
            "rows": [],
            "locked": True,
            "tier": tier,
            "note": "Watchlist is The Agent (or the 90-day registration trial). After day 90 you drop to Free.",
        }
    from src.watchlist import get_watchlist
    return get_watchlist(_watchlist_owner(authorization, user))


@app.post("/api/watchlist/update")
def api_watchlist_update(
    body: dict = Body(...),
    tier: str = Depends(get_user_tier),
    authorization: str | None = Header(default=None),
):
    if not _can_watchlist(tier):
        return JSONResponse(
            {
                "error": "watchlist_locked",
                "tier": tier,
                "note": "Watchlist is The Agent (or the 90-day registration trial). After day 90 you drop to Free.",
            },
            status_code=403,
        )
    from src.watchlist import update_watchlist
    user = _watchlist_owner(authorization, str(body.get("user") or "local"))
    tickers = body.get("tickers") or []
    if not isinstance(tickers, list):
        raise HTTPException(400, "tickers must be a list")
    return update_watchlist(user, tickers)


@app.get("/api/movers")
def api_movers(
    tf: str = Query(default="1D"),
    sector: str = Query(default="tech,semis"),
    limit: int = Query(default=10, ge=1, le=20),
):
    from src.market_snapshot import top_movers
    return top_movers(tf=tf, sector=sector, limit=limit)


@app.get("/api/signals/fear_greed")
def api_fear_greed():
    from src.market_snapshot import fear_greed
    return fear_greed()


@app.post("/api/agent/gate")
def api_agent_gate(
    request: Request,
    body: dict = Body(...),
    authorization: str | None = Header(default=None),
):
    """Pre-LLM relevance gate for chat widget."""
    from src.store import is_agent_banned, log_agent_gate_block, record_agent_abuse
    from src.tools.agent_gate import gate_message

    actor = _agent_actor(request, authorization)
    if is_agent_banned(actor):
        return JSONResponse(
            {"allowed": False, "score": 0.0, "reason": "banned", "response": "Chat suspended."},
            status_code=403,
        )

    text = str(body.get("message") or "")
    result = gate_message(text)
    if not result.allowed:
        log_agent_gate_block(text, result.score, result.reason)
        strikes = record_agent_abuse(actor, result.reason)
        if strikes >= 10:
            return JSONResponse(
                {"allowed": False, "score": result.score, "reason": "banned", "response": "Chat suspended."},
                status_code=403,
            )
    return {
        "allowed": result.allowed,
        "score": result.score,
        "reason": result.reason,
        "response": result.response,
    }


def _agent_actor(request: Request, authorization: str | None) -> str:
    from src.db.supabase_auth import user_from_token

    user = user_from_token(authorization)
    if user and user.get("id"):
        return str(user["id"])
    ip = request.client.host if request.client else "unknown"
    return f"ip:{ip}"


@app.post("/api/agent/chat")
def api_agent_chat(
    request: Request,
    body: dict = Body(...),
    tier: str = Depends(get_user_tier),
    authorization: str | None = Header(default=None),
):
    """Compact-context desk chat — trading engine tone, max ~320 tokens."""
    from src.tools.agent_chat import chat

    text = str(body.get("message") or "")
    if not text.strip():
        raise HTTPException(400, "message required")
    actor = _agent_actor(request, authorization)
    return chat(text, tier=tier, actor_key=actor, score=resolve_score_dict(tier))


def _agent_generate_limit(tier: str) -> int | None:
    """None = unlimited; int = daily cap for non-VIP tiers."""
    if tier_caps(tier).get("can_generate_agents"):
        return None
    return 1


@app.post("/api/agent/generate")
def api_agent_generate(
    request: Request,
    body: dict = Body(default={}),
    authorization: str | None = Header(default=None),
    tier: str = Depends(get_user_tier),
):
    """VIP-only agent generation scaffold — master always allowed."""
    from datetime import datetime, timezone

    from src.db.supabase_auth import user_from_token
    from src.store import get_agent_usage, increment_agent_usage

    caps = tier_caps(tier)
    token = authorization or ""
    if not is_master(token) and not caps.get("can_generate_agents"):
        return JSONResponse({"error": "agent_generation_vip_only"}, status_code=403)
    scope = str(body.get("scope") or "watchlist")[:64]
    tickers = body.get("tickers") or []
    if not isinstance(tickers, list):
        tickers = []
    tickers = [str(t).upper()[:8] for t in tickers[:20]]

    user = user_from_token(authorization)
    email = _usage_key(user)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    limit = _agent_generate_limit(tier)
    count = get_agent_usage(email, day)
    if limit is not None and count >= limit:
        return JSONResponse(
            {"error": "daily_limit", "generated": count, "limit": limit},
            status_code=429,
        )
    generated = increment_agent_usage(email, day)

    return {
        "status": "queued",
        "scope": scope,
        "tickers": tickers,
        "generated": generated,
        "message": "Agent generation request accepted. Outputs appear on your desk when the next pipeline completes.",
    }


@app.get("/api/agent/usage")
def api_agent_usage(
    date: str = Query(default="today"),
    tier: str = Depends(get_user_tier),
    user: dict = Depends(_require_user),
):
    from datetime import datetime, timezone

    from src.store import get_agent_usage

    email = _usage_key(user)
    day = (
        datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if date == "today"
        else str(date)[:10]
    )
    count = get_agent_usage(email, day)
    limit = _agent_generate_limit(tier)
    return {
        "generated": count,
        "limit": limit,
        "can_generate": limit is None or count < limit,
    }


@app.get("/api/stock/cassandra-target")
def api_stock_cassandra_target(
    crs: float = Query(..., ge=0, le=100),
    morningstar_fv: float = Query(..., gt=0),
    capex_score: float | None = Query(default=None, ge=0, le=1),
    tier: str = Depends(get_user_tier),
):
    from src.tools.price_target import capex_score_from_score_dict, compute_cassandra_target

    # The score this tier may see (free: the delayed one), so capex_mult cannot reveal
    # today's capex-cut signal to a free caller.
    score = resolve_score_dict(tier)
    capex = capex_score if capex_score is not None else capex_score_from_score_dict(score)
    return compute_cassandra_target(morningstar_fv, crs, capex)


@app.post("/api/auth/login")
def auth_login(body: dict = Body(default={})):
    from src.db.supabase_auth import sign_in

    email = str(body.get("email") or "").strip()
    password = str(body.get("password") or "")
    if not email or not password:
        raise HTTPException(400, "Email and password required")
    result = sign_in(email, password)
    if result.get("error"):
        code = 503 if result["error"] == "auth_not_configured" else 401
        return JSONResponse(result, status_code=code)
    return result


@app.post("/api/auth/signup")
def auth_signup(body: dict = Body(default={})):
    from src.db.supabase_auth import sign_up

    email = str(body.get("email") or "").strip()
    password = str(body.get("password") or "")
    if not email or not password:
        raise HTTPException(400, "Email and password required")
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    result = sign_up(email, password)
    if result.get("error"):
        code = 503 if result["error"] == "auth_not_configured" else 400
        return JSONResponse(result, status_code=code)
    return result


@app.get("/api/auth/me")
def auth_me(authorization: str | None = Header(default=None)):
    from src.db.supabase_client import is_configured
    from src.db.supabase_auth import user_from_token

    if not is_configured():
        return {
            "auth_configured": False,
            "tier": "free",
            "note": "Auth is stub until SUPABASE_SERVICE_ROLE_KEY and SUPABASE_JWT_SECRET are set.",
        }
    user = user_from_token(authorization)
    if not user:
        raise HTTPException(401, "Not signed in")
    extra = entitlement_for_request(authorization)
    return {"auth_configured": True, **user, "entitlement": extra}


@app.post("/api/auth/logout")
def auth_logout():
    """Clear client session — always 200."""
    return {"ok": True}


@app.get("/api/auth/oauth/{provider}")
def auth_oauth(provider: str, request: Request):
    from src.db.supabase_auth import get_oauth_url

    redirect_back = f"{request.base_url}api/auth/callback"
    try:
        url = get_oauth_url(provider, redirect_back)
    except RuntimeError:
        return JSONResponse({"error": "auth_not_configured"}, status_code=503)
    except ValueError:
        raise HTTPException(400, "Unsupported provider")
    return RedirectResponse(url)


@app.get("/api/auth/callback")
def auth_callback(
    request: Request,
    access_token: str | None = Query(default=None),
    refresh_token: str | None = Query(default=None),
):
    parts: list[str] = []
    if access_token:
        parts.append(f"access_token={quote_plus(access_token)}")
    if refresh_token:
        parts.append(f"refresh_token={quote_plus(refresh_token)}")
    hash_q = "#" + "&".join(parts) if parts else ""
    return RedirectResponse(f"/{hash_q}")


@app.post("/api/webhooks/stripe")
async def stripe_webhook(request: Request):
    """Signed Stripe events → entitlement (checkout / invoice.paid / subscription.deleted)."""
    from src.billing import apply_mapped_event, construct_event, map_stripe_event, webhook_secret

    if not webhook_secret():
        raise HTTPException(503, "Stripe webhook not configured")
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = construct_event(payload, sig)
    except ImportError as exc:
        raise HTTPException(503, "Install stripe package for webhook verification") from exc
    except Exception as exc:
        raise HTTPException(400, "Invalid Stripe signature") from exc

    mapped = map_stripe_event(event)
    if not mapped:
        return {"received": True, "mapped": False}
    try:
        result = apply_mapped_event(mapped)
    except RuntimeError:
        result = {"applied": False, "reason": "supabase_stub", **mapped}
    return {"received": True, **result}


@app.api_route("/api/billing/checkout", methods=["GET", "POST"])
async def billing_checkout(
    request: Request,
    tier: str = Query(default="report"),
    authorization: str | None = Header(default=None),
):
    """Stripe Checkout for Report / Briefing / Agent. No trial_period_days (no auto-convert)."""
    from src.billing import BillingError, create_checkout_session
    from src.db.supabase_auth import stripe_customer_id_for_user, user_from_token

    payload: dict = {}
    if request.method == "POST":
        try:
            raw = await request.json()
            if isinstance(raw, dict):
                payload = raw
        except Exception:
            payload = {}
    wanted = normalize_tier(str(payload.get("tier") or tier or "report"))
    user = user_from_token(authorization)
    email = payload.get("email") or (user or {}).get("email")
    uid = (user or {}).get("id")
    customer_id = stripe_customer_id_for_user(str(uid)) if uid else None
    base = str(request.base_url).rstrip("/")
    try:
        session = create_checkout_session(
            tier=wanted,
            success_url=f"{base}/pricing?checkout=success&tier={wanted}",
            cancel_url=f"{base}/pricing?checkout=cancel&tier={wanted}",
            customer_email=str(email) if email else None,
            user_id=str(uid) if uid else None,
            customer_id=customer_id,
        )
    except BillingError as exc:
        raise HTTPException(503, str(exc)) from exc
    if request.method == "GET":
        return RedirectResponse(session["url"])
    return session


@app.api_route("/api/billing/portal", methods=["GET", "POST"])
def billing_portal(
    request: Request,
    authorization: str | None = Header(default=None),
):
    """Stripe Customer Portal. Requires an existing Stripe customer."""
    from src.billing import BillingError, create_portal_session
    from src.db.supabase_auth import stripe_customer_id_for_user, user_from_token

    user = user_from_token(authorization)
    if not user:
        raise HTTPException(401, "Sign in to manage billing")
    customer_id = stripe_customer_id_for_user(str(user["id"]))
    if not customer_id:
        raise HTTPException(404, "No Stripe customer on this account yet")
    base = str(request.base_url).rstrip("/")
    try:
        portal = create_portal_session(customer_id=customer_id, return_url=f"{base}/pricing")
    except BillingError as exc:
        raise HTTPException(503, str(exc)) from exc
    if request.method == "GET":
        return RedirectResponse(portal["url"])
    return portal


@app.post("/api/digest/signup")
def digest_signup(background: BackgroundTasks, body: dict = Body(...)):
    """Free daily digest — auto-confirmed at signup (no double-opt-in)."""
    from src.newsletter.resend_contacts import add_contact
    from src.store import save_digest_subscriber

    email = str(body.get("email") or "").strip()
    if not email or "@" not in email:
        raise HTTPException(400, "Valid email required")
    source = str(body.get("source") or "newspaper")[:32]
    _is_new, confirmed, unsub_token = save_digest_subscriber(email, source)
    if confirmed and unsub_token:
        # After the response: Resend takes longer for an address it already has.
        background.add_task(add_contact, email, unsub_token, source=source)
    # Same body for new and existing addresses: the public route must not reveal who is
    # subscribed, nor the list size (ops reads that from /api/digest/subscribers).
    if os.getenv("DIGEST_DOUBLE_OPTIN", "false").lower() == "true":
        message = "Check your inbox to confirm, unless this address is already on the list."
    else:
        message = "You're on the free daily list. The next trading-day edition arrives in your inbox."
    return {"ok": True, "message": message}


@app.get("/api/digest/confirm")
def digest_confirm(token: str = Query(..., min_length=8)):
    """Double opt-in confirm — returns 501 until DIGEST_DOUBLE_OPTIN=true."""
    import os

    from src.store import confirm_digest_subscriber

    if os.getenv("DIGEST_DOUBLE_OPTIN", "false").lower() != "true":
        raise HTTPException(501, "Double opt-in not enabled")
    if confirm_digest_subscriber(token):
        return {"ok": True, "confirmed": True}
    raise HTTPException(400, "Invalid or expired confirmation token")


_UNSUB_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Unsubscribed — Cassandra</title>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500&display=swap" rel="stylesheet"/>
<style>body{{font-family:'DM Sans',sans-serif;max-width:480px;margin:4rem auto;padding:0 1.25rem;color:#1a1a1a;line-height:1.6;}}
h1{{font-size:1.5rem;font-weight:500;}}p{{color:#444;}}a{{color:#1a1a1a;}}</style></head>
<body><h1>{title}</h1><p>{body}</p><p><a href="/">← Back to desk</a></p></body></html>"""


@app.get("/unsubscribe")
@app.get("/api/digest/unsubscribe")
def digest_unsubscribe(token: str = Query(..., min_length=8)):
    from src.newsletter.resend_contacts import remove_contact
    from src.store import unsubscribe_digest

    email = unsubscribe_digest(token)
    if email:
        remove_contact(email)
        html = _UNSUB_HTML.format(
            title="Unsubscribed ✓",
            body="You will no longer receive the Cassandra free daily edition at this address.",
        )
        return HTMLResponse(html)
    html = _UNSUB_HTML.format(
        title="Link not found",
        body="This unsubscribe link is invalid or was already used.",
    )
    return HTMLResponse(html, status_code=400)


@app.get("/api/digest/subscribers")
def digest_subscribers(_: None = Depends(_require_pipeline_key)):
    """Ops visibility — confirmed subscribers only (PIPELINE_KEY gated)."""
    from src.store import count_confirmed_digest_subscribers, recent_digest_subscribers

    return {
        "count": count_confirmed_digest_subscribers(),
        "recent": recent_digest_subscribers(5),
    }


@app.get("/api/diagnostics")
def api_diagnostics(_: None = Depends(_require_ops)):
    from src.diagnostics import server_snapshot
    return server_snapshot()


@app.post("/api/contact")
def api_contact(body: dict = Body(...)):
    from src.diagnostics import format_contact_body
    from src.store import log_contact

    message = str(body.get("message") or "").strip()
    if len(message) < 4:
        raise HTTPException(400, "Message too short")
    email = str(body.get("email") or "").strip() or None
    client = body.get("client") if isinstance(body.get("client"), dict) else {}
    log_id = log_contact(email, message, client)
    plain, html = format_contact_body(message=message, email=email, client=client)
    sent = False
    to_addr = os.getenv("CONTACT_TO", "desk@netie.ai")
    try:
        from src.newsletter.send import send_edition
        send_edition(
            to=to_addr,
            # No visitor text in the subject; the email is in the (escaped) body.
            subject=f"[Cassandra contact #{log_id}] {'email given' if email else 'anonymous'}",
            html=html,
            text=plain,
            tags={"type": "contact"},
            purpose="contact",
        )
        sent = True
    except Exception:
        pass
    return {"ok": True, "logged_id": log_id, "email_sent": sent}


@app.get("/api/subscribe/options")
def subscribe_options(
    tier: str = Query(default="report"),
    first_sub: bool = Query(default=True, description="First-time subscriber eligible for trial"),
):
    """Checkout flags. Registration trial is 90 days of Agent, then Free. No auto-convert."""
    del first_sub
    opts = subscription_checkout_options(tier)
    opts["trial_days"] = 0
    opts["registration_trial_days"] = TRIAL_MAX_DAYS
    opts["auto_converts"] = False
    opts["checkout_path"] = "/api/billing/checkout"
    opts["portal_path"] = "/api/billing/portal"
    return opts


@app.get("/api/account/vouchers")
def vouchers(ref: str | None = Query(default=None), _: dict = Depends(_require_user)):
    """Referral voucher stub — Supabase wiring in PARKING_LOT.md."""
    code = ref or secrets.token_hex(4).upper()
    return {
        "referral_code": f"NETIE-{code[:6]}",
        "referral_rule": "When a referral registers, they get 3 months of The Agent. Referrer voucher is a later add-on.",
        "vouchers": [],
        "activate_url": "/subscribe?voucher=pending",
    }


@app.get("/api/backtest")
def api_backtest(
    start: str = Query(..., description="YYYY-MM-DD"),
    end: str = Query(..., description="YYYY-MM-DD"),
    _: None = Depends(_require_pipeline_key),
):
    from src.backtest import run_backtest

    return run_backtest(start, end).model_dump()


@app.post("/api/newsletter/dispatch")
def newsletter_dispatch(
    body: dict = Body(default={}),
    _: None = Depends(_require_pipeline_key),
):
    """Internal batch dispatch — PIPELINE_KEY gated only."""
    from src.newsletter.send import dispatch_digest

    dry_run = True if "dry_run" not in body else bool(body.get("dry_run"))
    live = bool(body.get("live"))
    if live:
        dry_run = False
    try:
        return dispatch_digest(dry_run=dry_run)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post("/api/run")
def run_cycle(_: None = Depends(_require_pipeline_key)):
    from src.pipeline import run_pipeline
    score = run_pipeline()
    return {"ok": True, "crs": score.crs, "band": score.band_label, "asof": str(score.asof)}


@app.get("/api/scores/history")
def score_history(limit: int = 30, tier: str = Depends(get_user_tier)):
    """Score series. Free stops at the same delayed date /api/latest serves free."""
    import sqlite3
    from src.store import DB
    if not DB.exists():
        return {"history": []}
    limit = max(1, min(limit, 365))
    cutoff = "9999-12-31"
    if not is_paid(tier):
        free = resolve_score_dict(tier)
        if not free or not free.get("asof"):
            return {"history": []}
        cutoff = str(free["asof"])
    with sqlite3.connect(DB) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(
            "SELECT asof, crs, band, fragility, trigger, confidence FROM daily_scores "
            "WHERE asof <= ? ORDER BY asof DESC LIMIT ?", (cutoff, limit)
        ).fetchall()
    return {"history": [dict(r) for r in rows]}


@app.get("/api/report/archive")
def report_archive(limit: int = 90, tier: str = Depends(get_user_tier)):
    from src.store import report_archive
    editions = report_archive(limit=max(1, min(limit, 365)))
    cutoff = _free_cutoff(tier)
    if cutoff is not None:
        editions = [e for e in editions if str(e.get("asof") or "") <= cutoff]
    return {"editions": editions}


@app.get("/api/quote/{symbol}")
def api_quote(symbol: str):
    from src.tools.movers import verified_quote

    q = verified_quote(symbol)
    if not q:
        raise HTTPException(404, "Quote unavailable")
    return q


@app.get("/api/report/edition")
def report_edition(
    asof: str = Query(..., description="YYYY-MM-DD"),
    lang: str = Query(default="en"),
    tier: str = Depends(get_user_tier),
):
    from src.store import report_by_asof
    cutoff = _free_cutoff(tier)
    if cutoff is not None and asof > cutoff:
        raise HTTPException(403, "paid_edition")
    out = report_by_asof(asof)
    if not out:
        raise HTTPException(404, "Edition not found")
    lang = lang.lower()[:2]
    report = out.get("report") or {}
    if report.get("score"):
        report["score"] = gate_score(report["score"], tier)
    if lang != "en" and report.get("i18n", {}).get(lang):
        block = report["i18n"][lang]
        out["report"] = {
            **report,
            "headline": block.get("headline", report.get("headline")),
            "sub_headline": block.get("sub_headline", report.get("sub_headline")),
            "sections": block.get("sections", report.get("sections")),
            "lang": lang,
        }
    return out


@app.get("/api/ops/runs")
def ops_runs(
    request: Request,
    _: None = Depends(_require_ops),
):
    from src.store import get_run_history

    return {"runs": get_run_history(30)}


@app.get("/api/ops/run/{run_id}")
def ops_run_detail(
    run_id: str,
    request: Request,
    _: None = Depends(_require_ops),
):
    from src.store import get_run_detail

    detail = get_run_detail(run_id)
    if not detail:
        raise HTTPException(404, "Run not found")
    return detail


@app.post("/api/ops/pipeline/trigger")
def ops_pipeline_trigger(
    request: Request,
    body: dict = Body(default={}),
    _: None = Depends(_require_ops),
):
    """Start orchestrator --run in background subprocess."""
    from datetime import datetime, timedelta, timezone

    from src.store import get_last_pipeline_completed_at

    last = get_last_pipeline_completed_at()
    if last and not body.get("force"):
        if datetime.now(timezone.utc) - last < timedelta(hours=2):
            raise HTTPException(
                409,
                detail={
                    "error": "recent_run",
                    "message": "Last pipeline run was less than 2 hours ago. Pass force:true to override.",
                    "last_completed_at": last.isoformat(),
                },
            )
    proc = subprocess.Popen(
        [sys.executable, "-m", "src.orchestrator", "--run"],
        cwd=str(ROOT),
        env=os.environ.copy(),
    )
    return {"status": "started", "run_id": None, "pid": proc.pid}


@app.post("/api/ops/newsletter/send")
def ops_newsletter_send(
    request: Request,
    _: None = Depends(_require_ops),
):
    from src.newsletter.send import dispatch_digest
    from src.store import get_run_history, latest_run_id, mark_newsletter_sent, was_newsletter_sent

    runs = get_run_history(1)
    if not runs:
        raise HTTPException(404, "No pipeline runs yet")
    latest = runs[0]
    run_id = latest["run_id"]
    latest_id = latest_run_id()
    if latest_id and run_id != latest_id:
        return JSONResponse({"error": "can_only_send_latest_edition"}, status_code=409)
    if latest_id and was_newsletter_sent(latest_id):
        return JSONResponse({"error": "already_sent_this_edition"}, status_code=409)
    if was_newsletter_sent(run_id):
        return JSONResponse({"error": "already_sent_this_edition"}, status_code=409)
    try:
        result = dispatch_digest(dry_run=False)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    mark_newsletter_sent(run_id)
    return {"sent": result.get("sent", 0), "failed": result.get("failed", 0), "run_id": run_id}


@app.get("/api/ops/reports")
def ops_reports_list(
    request: Request,
    date: str = Query(..., description="YYYY-MM-DD"),
    edition: str = Query(default="morning", description="morning or evening"),
    _: None = Depends(_require_ops),
):
    from src.store import list_report_markdown

    edition = edition.lower()
    if edition not in ("morning", "evening"):
        raise HTTPException(400, "edition must be morning or evening")
    files = list_report_markdown(date=date, edition=edition)
    return {"date": date, "edition": edition, "files": files}


@app.get("/api/ops/reports/{filename}")
def ops_reports_get(
    filename: str,
    request: Request,
    _: None = Depends(_require_ops),
):
    from src.store import read_report_markdown

    content = read_report_markdown(filename)
    if content is None:
        raise HTTPException(404, "Report file not found")
    return {"filename": Path(filename).name, "markdown": content}
