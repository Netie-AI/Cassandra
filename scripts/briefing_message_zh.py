"""The Chinese group message, with today's internal tool guide, built from the live paper.

  python scripts/briefing_message_zh.py --tool config/tools/gde-claw.txt

--json   an edition file or URL built by python -m src.briefing (default: today's live paper)
--allow-old  build from an edition that is not today's (Singapore date); without it an old one is refused
--tool   a plain-text guide for 【每日工具】. Keep these in config/tools/, which git ignores: they may
         hold internal links and must never reach this public repository or the public site.
The message is printed and saved to reports/briefings/message_zh-<date>.txt for copying.
"""
import argparse
import datetime as dt
import json
import pathlib
import sys
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.briefing import message_zh  # noqa: E402
from src.tools._env import load_env  # noqa: E402

PAPER = "https://cassandra.netie.ai/paper/"
SITE = PAPER + "#zh"


def main() -> int:
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="edition JSON file or URL (default: the live paper)")
    ap.add_argument("--tool", help="plain-text tool guide (kept out of git)")
    ap.add_argument("--url", default=SITE, help="link printed at the end")
    ap.add_argument("--allow-old", action="store_true", help="accept an edition that is not today's")
    a = ap.parse_args()
    if not a.json or a.json.startswith("http"):
        import httpx
        r = httpx.get(a.json or PAPER, timeout=30, follow_redirects=True).raise_for_status()
        ed = r.json() if a.json else message_zh.paper_edition(r.text)
    else:
        ed = json.loads(pathlib.Path(a.json).read_text(encoding="utf-8"))
    today = dt.datetime.now(ZoneInfo("Asia/Singapore")).date().isoformat()
    if ed["date"] != today and not a.allow_old:
        print(f"refused: the edition is from {ed['date']}, today is {today}. "
              "Pass --allow-old to use it anyway", file=sys.stderr)
        return 1
    tool = pathlib.Path(a.tool).read_text(encoding="utf-8") if a.tool else ""
    text, notes = message_zh.compose(ed, a.url, tool=tool)
    for n in notes:
        print(f"[note] {n}", file=sys.stderr)
    out = ROOT / "reports" / "briefings" / f"message_zh-{ed['date']}-{ed['edition']}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"[saved] {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
