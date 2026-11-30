"""One-shot: tell digest list crash.netie.ai DNS is down; GitHub + Stripe instead."""
from __future__ import annotations

from src.newsletter.send import send_edition
from src.store import list_digest_recipients, log_newsletter_send
from src.tools._env import load_env

HTML = """
<div style="font-family:Arial,sans-serif;max-width:600px">
<p>Evening Watch already went out with CRS 48 (22 Aug 2026).</p>
<p>The newspaper link on crash.netie.ai is down tonight (DNS serves an empty folder, not the desk). Sorry.</p>
<p>Code: <a href="https://github.com/Netie-AI/Cassandra">github.com/Netie-AI/Cassandra</a></p>
<p>If you want the paid desk (7-day trial, then monthly):</p>
<ul>
<li>Report $4.99 -- <a href="https://buy.stripe.com/fZu5kDchg1y35fK8D29ws00">pay</a></li>
<li>Pro $9.99 -- <a href="https://buy.stripe.com/bJe14n9541y3dMgbPe9ws01">pay</a></li>
<li>API $49.99 -- <a href="https://buy.stripe.com/14AfZhbdc90v9w02eE9ws02">pay</a></li>
</ul>
<p>Research tool. Not financial advice. Not an auto-trader.</p>
</div>
"""

TEXT = (
    "CRS 48 on 22 Aug 2026. crash.netie.ai DNS is down. "
    "Code: https://github.com/Netie-AI/Cassandra "
    "Report/Pro/API pay links are on Stripe. Not financial advice."
)


def main() -> None:
    load_env()
    sent = 0
    failed = 0
    for row in list_digest_recipients():
        email = row["email"]
        try:
            send_edition(
                to=email,
                subject="Cassandra: crash.netie.ai is down -- GitHub + pay links",
                html=HTML,
                text=TEXT,
                purpose="digest",
                tags={"type": "correction", "asof": "2026-08-22"},
            )
            log_newsletter_send(email, "correction-dns", ok=True)
            sent += 1
        except Exception as exc:
            log_newsletter_send(email, "correction-dns", ok=False, detail=str(exc)[:200])
            failed += 1
    print("sent", sent, "failed", failed)


if __name__ == "__main__":
    main()
