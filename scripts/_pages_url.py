"""Tell digest list the GitHub Pages desk URL."""
from src.newsletter.send import send_edition
from src.store import list_digest_recipients, log_newsletter_send
from src.tools._env import load_env

HTML = """
<div style="font-family:Arial,sans-serif;max-width:600px">
<p>The public desk is up (GitHub Pages, not crash.netie.ai):</p>
<p><a href="https://netie-ai.github.io/Cassandra/">https://netie-ai.github.io/Cassandra/</a></p>
<p>Pricing: <a href="https://netie-ai.github.io/Cassandra/pricing.html">pricing.html</a></p>
<p>CRS 48 · 22 Aug 2026. Research tool. Not financial advice.</p>
</div>
"""
TEXT = (
    "Public desk: https://netie-ai.github.io/Cassandra/ "
    "Pricing: https://netie-ai.github.io/Cassandra/pricing.html "
    "CRS 48 on 22 Aug 2026. Not financial advice."
)


def main() -> None:
    load_env()
    sent = failed = 0
    for row in list_digest_recipients():
        email = row["email"]
        try:
            send_edition(
                to=email,
                subject="Cassandra desk is live on GitHub Pages",
                html=HTML,
                text=TEXT,
                purpose="digest",
                tags={"type": "pages-url", "asof": "2026-08-22"},
            )
            log_newsletter_send(email, "pages-url", ok=True)
            sent += 1
        except Exception as exc:
            log_newsletter_send(email, "pages-url", ok=False, detail=str(exc)[:200])
            failed += 1
    print("sent", sent, "failed", failed)


if __name__ == "__main__":
    main()
