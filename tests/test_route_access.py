"""Every /api route is classified: ops key, signed-in user, or listed here as public.

tests/test_ops_guard.py walks the routes that already carry the ops guard, so a new route that
forgets the guard is invisible to it. This test starts from the other end: a route with no guard
fails until someone adds it to PUBLIC on purpose.
"""
from __future__ import annotations

import api.main as main

# No guard dependency. Tier-gated routes are here too: they answer everyone, by tier.
PUBLIC = {
    ("GET", "/api/agents/latest"),
    ("GET", "/api/health"),
    ("GET", "/api/health/score"),            # score date and age for the uptime monitor, no score
    ("GET", "/api/geo"),
    ("GET", "/api/latest"),
    ("GET", "/api/report/highlights"),
    ("GET", "/api/dashboard"),
    ("GET", "/api/report/sections"),
    ("GET", "/api/report/html"),
    ("GET", "/api/newspaper-body"),
    ("GET", "/api/indices"),
    ("GET", "/api/watchlist"),
    ("POST", "/api/watchlist/update"),
    ("GET", "/api/movers"),
    ("GET", "/api/signals/fear_greed"),
    ("POST", "/api/agent/gate"),
    ("POST", "/api/agent/chat"),
    ("POST", "/api/agent/generate"),
    ("GET", "/api/stock/cassandra-target"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/signup"),
    ("GET", "/api/auth/me"),                 # checks the session itself
    ("POST", "/api/auth/logout"),
    ("GET", "/api/auth/oauth/{provider}"),
    ("GET", "/api/auth/callback"),
    ("POST", "/api/webhooks/stripe"),        # checks the Stripe signature itself
    ("GET", "/api/billing/checkout"),
    ("POST", "/api/billing/checkout"),
    ("GET", "/api/billing/portal"),          # checks the session itself
    ("POST", "/api/billing/portal"),
    ("POST", "/api/digest/signup"),
    ("GET", "/api/digest/confirm"),          # token link from the email
    ("GET", "/api/digest/unsubscribe"),      # token link from the email
    ("POST", "/api/contact"),
    ("GET", "/api/subscribe/options"),
    ("GET", "/api/scores/history"),
    ("GET", "/api/report/archive"),
    ("GET", "/api/quote/{symbol}"),
    ("GET", "/api/report/edition"),
}


def _calls(dependant) -> set:
    found = set()
    for dep in dependant.dependencies:
        found.add(dep.call)
        found |= _calls(dep)
    return found


def _api_routes() -> dict[tuple[str, str], set]:
    return {
        (method, route.path): _calls(route.dependant)
        for route in main.app.routes
        if getattr(route, "dependant", None) is not None and route.path.startswith("/api/")
        for method in route.methods - {"HEAD", "OPTIONS"}
    }


def test_every_api_route_is_guarded_or_listed_public():
    open_routes = {key for key, calls in _api_routes().items()
                   if not calls & {main._require_ops, main._require_user}}
    assert not open_routes - PUBLIC, f"no guard and not listed as public: {sorted(open_routes - PUBLIC)}"
    assert not PUBLIC - open_routes, f"listed as public but guarded or gone: {sorted(PUBLIC - open_routes)}"


def test_ops_and_account_paths_carry_their_guard():
    routes = _api_routes()
    ops = {k for k in routes if k[1].startswith("/api/ops/")}
    account = {k for k in routes if k[1].startswith("/api/account/")}
    assert ops and account
    assert not [k for k in ops if main._require_ops not in routes[k]]
    assert not [k for k in account if main._require_user not in routes[k]]
