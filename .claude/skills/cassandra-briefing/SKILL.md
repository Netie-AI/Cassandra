---
name: cassandra-briefing
description: Build, change, run or check the Cassandra AI and markets briefing (src/briefing): editions, sources, the editor prompt, market tables, the Chinese group message, the weekly comic, the website, the box runner. Use for any task that touches src/briefing, config/briefing*.yaml, scripts/briefing_* or scripts/run_daily_box.sh, or when asked to run Cassandra, make an edition, a PDF, a message or a comic.
---

# Cassandra briefing

A plain-English AI and markets briefing for employees of a large Chinese technology company in
Singapore (many non-engineers, on phones, English and Chinese). Twice a day, Mon to Fri: an AI
Channel and a Markets Channel. Since 9 December 2026 readers get
https://cassandra.netie.ai/paper/, built by a separate private pipeline; `/briefing/` only redirects there. This repo keeps the older pipeline, the
Chinese group message (read from the live paper) and the alarm for a stale page.
The repo and the page are public: nothing internal to any employer goes in either.

## Where things are

| Part | File |
|---|---|
| Edition build, market tables, titles and tense | `src/briefing/build.py` |
| Feeds, quotes (Yahoo), pre-open and as-of logic | `src/briefing/sources.py` |
| Second price source (Tencent, Sina) | `src/briefing/crosscheck.py` |
| Editor prompt (`SYSTEM`), fact check, sensitive filter, editors | `src/briefing/writer.py` |
| Chinese group message | `src/briefing/message_zh.py`, `config/briefing_zh.yaml` |
| Weekly comic: script + checks / drawing | `src/briefing/comic.py` / `src/briefing/comic_art.py` |
| Website, share image, manifest | `scripts/briefing_site.py`, `scripts/briefing_demo.py` |
| Box runner (cron on the owner's machine) | `scripts/run_daily_box.sh`, `docs/RUN_ON_YOUR_COMPUTER.md` |
| Gemini inbox (signed-in Chrome over CDP) | `scripts/gemini_fetch.py`, `src/briefing/gemini_inbox.py` |
| Feeds, priority topics, sensitive terms, writers | `config/briefing.yaml` |
| Owner's goals and status | `docs/BRIEFING_GOALS.md` |

Change behaviour in config first; code only when config cannot express it.

## Run it

```bash
python -m pytest tests -q                       # offline, ~10 s, must be 0 skipped
python -m src.briefing --edition morning        # live build -> reports/briefings/
python -m src.briefing --edition evening --as-of "2026-11-19 20:30"   # rebuild a past edition
python scripts/briefing_site.py OUT reports/briefings https://netie-ai.github.io/Cassandra/briefing/
python scripts/briefing_message_zh.py --tool config/tools/<tool>.txt  # Chinese message from the live paper + internal guide
python scripts/briefing_deadman.py              # is the edition that is due on the live page?
python -m src.briefing.comic reports/briefings OUT                    # weekly comic
python -m pytest -m live                        # live LLM calibration, fails loud if unreachable
```

## Rules that never bend

1. A model never writes a market number. Figures come from Yahoo, confirmed by Tencent or Sina
   where a fresh second source exists; a disagreement withholds the figure.
2. Every headline and sentence is checked against its source text: numbers with units and
   currency, direction, hedges (may, plans to, denies), quotes. A failed field falls back to the
   publisher's words. Commentary has no digits, no advice, no certainty, no claimed cause.
3. Sensitive topics are left out entirely (owner, 2026-11-21): Huawei, sanctions, export controls,
   US chip sales to China, China ties or allegations, national security, political leaders,
   China's military. English rules in `config/briefing.yaml`, Chinese in `config/briefing_zh.yaml`.
4. China first in selection, priority topics first (China tech progress, frontier AI, hardware and
   power shortage, AI in defence). Selection only: wording stays factual.
5. Search feeds keep only `trusted_publishers`. Opinion columns ("Headline | Author") never run.
6. Nothing degrades silently: a dead feed, a missing price, a fallback editor, a refused comic
   script all appear in notes or the run log.
7. Internal guides (`config/tools/`) and chat names (`config/welink.yaml`) stay out of git.

## Lessons learned (each one cost a wrong edition)

- Before an exchange opens, Yahoo lists a bar and a tick dated today at the previous close, and
  Tencent shows the pre-open auction price. `parse_chart` drops them (`pre_open`); a newer
  second-source reading or a Tencent-only row is not used before the open.
- Yahoo's daily history can lack a session's close. Live runs use the meta block; `--as-of`
  rebuilds refuse an older close standing in for a missing one.
- `regularMarketChangePercent == 0.0` is a pre-open placeholder, not a flat day.
- A second source can be stale for months (Sina undated rows): prove freshness per code.
- Gemini returns 503 for minutes at a time; the workflow waits 5 minutes and retries once.
  Mistral (403) and Cerebras (402) keys do not work; on the box OpenVault is the editor.
- Prompt-only bans leak ("highlight"): enforce in code (`stock_phrase`).
- The editor can drop the angle that made a story sensitive ("China ties" became "executive
  departure"): filter on the source text before the editor sees it.
- GitHub Pages stamps every file with the deploy time: judge freshness by the date printed on the
  page. An alarm on Last-Modified stayed green for three weeks on dead data (Dec 2026).
- Yahoo lists some sessions with an empty close. Dropping the day makes a two-day move look like 1D.
- Test a page parser on the live page: yesterday's edition is folded into today's HTML.
- A removed story can leak into the subject line: stop it before the editor, not after.
- A translation can change a number: refuse it and keep the English.
- A model's Chinese can end with stray characters ("解"): lines must end as sentences.
- Raw Google News results are mostly aggregators: 1 in 49 frontier-AI results came from a known
  newsroom, hence the allowlist.

## Before you push

1. `python -m pytest tests -q`: all pass, nothing skipped. A new rule gets a test, shown failing
   without the change (mutate, run, restore).
2. Build an edition and read what a reader gets (JSON, page at 390 px, Chinese message, images),
   not just the log. Check a big move against Tencent before trusting it.
3. Stage explicit paths; never `git add -A`. Commit messages say what was wrong, with the live
   example, and what was verified.

## Comic

Two original characters: 小卡 (owl analyst, round glasses, red scarf) and 阿克 (robot, screen
face). Moods: happy, surprised, thinking, calm, worried, excited. Scenes: office, city, servers,
market_up, market_down, factory, lab, globe, calm. A script is refused for digits, sensitive
terms (English and Chinese), gossip, names from the week's news, a line that does not end as a
sentence, or a rise or fall the week's data does not show; one retry with reasons, then the
fallback. Check new art on a contact sheet of every scene and mood before shipping.
