# AI Briefing

A plain-English AI and markets newsletter for non-technical readers in Singapore and beyond.
It reuses the existing subscriber list and Resend/SMTP sender (`src/newsletter/send.py`).

## Editions (Singapore time, set in `config/briefing.yaml`)

| Edition | When | What is in it |
|---|---|---|
| Morning | Mon to Fri 07:30 | Greater China, Singapore and Asia-Pacific first, then how Wall Street closed overnight, AI news while you slept, what to watch (Monday looks back over the weekend) |
| Evening | Mon to Fri 20:30 | The US first (last close, futures before tonight's open, tonight's data), then how China and Asia traded today, today's AI news |
| Weekly  | Sun 09:00 | Five-session market moves, the week's biggest AI stories, events in the next 45 days |

Every edition has the same shape: hook, Markets in 30 seconds, What happened in AI
(headline, what happened, why it matters, source link), What to watch next (opinion line plus
event countdown), Jargon buster.

## Run it

```
python -m src.briefing --edition morning            # build only, writes reports/briefings/
python -m src.briefing --edition evening --dry-run  # build + list who would get it
python -m src.briefing --edition auto --send        # what the scheduler calls
```

Preview the last build at `/briefing` on the local API, or open `reports/briefings/latest.html`.
Schedule on Windows: `scripts/register-laptop-tasks.ps1` (see "Windows laptop" below). The
older `scripts/register-briefing-tasks.ps1` (calls `scripts/run-briefing.ps1`) emails and posts to
WeLink but does not publish the website, and needs an elevated PowerShell. Register one or the
other, not both.

Step-by-step setup on your own machine: `docs/RUN_ON_YOUR_COMPUTER.md`.

Step-by-step setup on your own machine: `docs/RUN_ON_YOUR_COMPUTER.md`.

On the box (no systemd unit), cron calls `scripts/run_daily_box.sh`. That script fetches the
Gemini chat (scheduled actions only when `GEMINI_SOURCE` is `scheduled` or `both`), builds the
edition, and pushes a `gh-pages` checkout as `cassandra-briefing`.
It exits non-zero if the fetch fails, if a Gemini check held the edition, or if the editor fell
back to wire copy. Exit 3 and exit 4 each print a one-line reason and stop before the build, so
nothing is published. Suggested UTC crontab, which is 08:05 and 20:35 Singapore (inside the edition
window, and after the 07:50 checks):

```
5 0 * * 1-5   /path/to/Cassandra/scripts/run_daily_box.sh
35 12 * * 1-5 /path/to/Cassandra/scripts/run_daily_box.sh
```

`BRIEFING_SITE_DIR` may point at an existing `gh-pages` checkout. If it is unset, the script
clones `https://github.com/Netie-AI/Cassandra.git` (branch `gh-pages`) next to the repo. Push
uses credentials already on the box. The script does not mint tokens and does not print key values.

### Windows laptop

`scripts/run-daily-laptop.ps1` is the Windows twin of `run_daily_box.sh`: Gemini inbox, build, gate,
publish to `gh-pages`. Run it from a checkout on the internal drive, not a removable one: a task
pointing at an unplugged drive just fails. The laptop's run copy is `C:\Users\<you>\Cassandra-run`
(its own `.venv`, a copy of `.env`); with `-Update` each run first fast-forwards it to the latest
pushed code, so changes reach it by `git push`. Register the tasks once from that copy, as the
signed-in user (no admin needed):

```
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register-laptop-tasks.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register-laptop-tasks.ps1 -Remove
```

That creates "Cassandra Briefing Morning" (Mon to Fri 08:05), "Evening" (Mon to Fri 20:35) and
"Weekly" (Sun 09:05), local time, plus "Catch-up" (at Windows sign-in, 10:00 and 22:00). Each wakes
the laptop on mains power, runs on battery, and stops after 30 minutes. A laptop that was switched
off at 08:05 misses the 90-minute edition window even when the task starts late, so Catch-up
(`-CatchUp`) builds a missed morning between 09:00 and 13:00, a missed evening after 21:00, or a
missed Sunday weekly between 10:00 and 18:00. The tasks run only while you are signed in to
Windows, because they need the Cassandra Chrome window.

Buttons (`scripts\laptop-buttons.ps1`, Desktop and Start menu): Cassandra Briefing (open the site),
Run briefing (catch-up now, window shows the log), Briefing log, Start app and Stop app
(`scripts\app-local.ps1`: the local app on port 8080 stops by itself after 60 idle minutes).

Differences from the box runner:

- The runner starts Cassandra's own Chrome (profile `%LOCALAPPDATA%\cassandra-chrome`, debugging on
  `127.0.0.1:9223`) when it is not running, and closes it cleanly after the fetch
  (`gemini_fetch.py --close-browser`; the sign-in stays in the profile). Sign in to Google in that
  window once by hand.
- A failed Gemini fetch (Google signed the window out, no results) logs a warning. On a weekday the
  runner then tries `scripts/gemini_scout.py`: the same scout prompt (prompt 1 in
  `BRIEFING_GEMINI_PROMPTS.md`) over the API key with Google Search grounding, no browser. It keeps
  a row only when its link is one of the search results or opens on one of their sites, and its
  published time is inside the edition window; it writes `inbox/gemini/<date>-scout-api.json`.
  Google Search grounding needs billing on the key's Google project: on the free tier every model
  answers HTTP 429 and the scout exits 3 with that reason (seen 2026-12-01). Either way the
  edition is still built from the feeds (which include Google News searches for the same four
  topics) and the API editors. Pass `-RequireGemini` to stop instead, as the box does.
- It does not email subscribers. Pass `-Email` to add `--send`.
- `-PublishOnly` republishes what is already in `reports\briefings` without fetching or building.

The log is `reports\briefings\laptop-run.log`. `BRIEFING_SITE_DIR` and `SITE_URL` work as on the box;
the runner also reads `SITE_URL` from `.env`.

The public address is your `SITE_URL` from `.env` (example: `https://<YOUR_BRIEFING_HOST>/briefing/`): GitHub Pages with a custom domain
(Cloudflare DNS: CNAME `cassandra` → `netie-ai.github.io`, DNS only, so GitHub issues the
certificate). The old https://netie-ai.github.io/Cassandra/... links redirect to it.

Optional second home on a cPanel host (Spaceship Web Hosting): after building the
site the runner calls `scripts/publish_ftp.py`, which uploads the changed files over FTP with TLS.
Set `SITE_FTP_HOST`, `SITE_FTP_USER` and `SITE_FTP_PASSWORD` (optionally `SITE_FTP_DIR`,
`SITE_FTP_PORT`) in `.env`; until then the step is skipped. Check the login with
`python scripts/publish_ftp.py <site>\briefing --check`. GitHub Pages keeps publishing, and the
dead-man still watches the GitHub Pages copy.

## Daily website (one link for phone and laptop)

The box (or the Windows laptop) publishes each edition to GitHub Pages at the configured `SITE_URL`
(formerly https://netie-ai.github.io/Cassandra/briefing/, which now redirects there).
`.github/workflows/briefing.yml` is manual only (`workflow_dispatch`). The old GitHub schedule
was removed so a cloud run cannot race the box. The link never changes: readers bookmark it or
use "Add to Home Screen" (Android and iPhone get a Cassandra app icon). Each run's summary shows
the message to paste into the group chat; it is also at `.../briefing/message.txt`. Edition JSON
files are kept in `briefing/data/` on `gh-pages`.

`GEMINI_API_KEY` is optional. A blank key skips Gemini and is not a failure. Optional cloud
fallbacks are `MISTRAL_API_KEY` and `CEREBRAS_API_KEY`. The on-box editor is OpenVault
(`OV_CASSANDRA_TOKEN`, `http://127.0.0.1:5000/v1/chat/completions`, model `claude-sonnet-5-5`),
the first entry under `writers:` in `config/briefing.yaml`. To run the workflow by hand: Actions
tab, "Daily AI Briefing", Run workflow. A held edition is not pushed. A manual cloud run that
falls back to wire copy is still published after one retry, labelled on the page. The box runner
does not publish wire copy. The page is public: it carries public news and links only. Build it
locally with `python scripts/briefing_site.py OUT_DIR reports/briefings URL`.

The page is Chinese first, with an EN button in the masthead (the choice is remembered on the
phone). `src/briefing/zh_page.py` translates every string the page shows once, with
`gemini-3.1-flash-lite` first (`GEMINI_TRANSLATE_MODELS` overrides; about 4 s per 40 strings), and
keeps a translation only when its numbers have the same values as the English ("$2 billion" =
"20亿美元"; an invented date or a rounded figure is refused and that sentence stays English).
Translations are saved in the edition JSON and in `briefing/data/zh_memory.json`, so a rebuild asks
again only for refused strings. Market names and table titles come from `config/briefing_zh.yaml`,
never from a model, and the group message uses the same Chinese headlines as the page. No web
fonts: the page uses each phone's own Chinese face (Google Fonts is slow and blocked in mainland
China). Pictures are our own: the original story art, a heat map of the day's market moves, a
one-month trend line per market row (daily closes kept as `series` in each row), and market tiles
on the `share.png` link preview. Publisher photos are never used, and AI image generation answers
HTTP 429 on this key's free tier, like search grounding.

### Dead-man

`.github/workflows/briefing-deadman.yml` runs every 6 hours (`0 */6 * * *`) and on demand.
`scripts/briefing_deadman.py` fails the job when
https://netie-ai.github.io/Cassandra/briefing/data is older than 26 hours on a Singapore weekday.
Saturday and Sunday do not fail. GitHub Pages usually does not list that directory, so the script
may learn file names from the GitHub contents API and then read the JSON from the pages URL.
If that yields no timestamp it uses `briefing/latest.json` and says so. Monday before the morning
edition can fail, because Friday's file is already older than 26 hours. That is the threshold
as specified.

### Gemini inbox (named chat by default)

Founder decision 2026-11-27: the source is the Gemini chat named "AI Briefing Automation Setup".
Named-chat mode is the default. Scheduled-task mode is optional.

`scripts/gemini_fetch.py` attaches with Playwright over CDP (`GEMINI_CDP_URL`, default
`http://127.0.0.1:9223`) to a Chrome that is already signed in. It reuses the open Gemini tab and
does not call goto, reload, or new_page while that tab is on gemini.google.com. A fresh navigation
from the box gets Google's unusual-traffic page. It moves by clicking sidebar links. It never types
credentials, never types into the chat composer, never clicks send, and never edits a schedule.
The only typing is the configured chat title, and only into Search chats, and only when that
sidebar link is not already visible.

`config/gemini_actions.yaml` sets `source: chat` and lists `chats:` (title plus a filename label).
`actions:` remains the four scheduled titles from `docs/BRIEFING_GEMINI_PROMPTS.md`, used only when
`GEMINI_SOURCE` is `scheduled` or `both`. That variable overrides the file. In mode `both`, a
scheduled title that is not on the page is skipped with a count and is not an error.
`--dry-run` prints row counts and writes nothing. `--probe` prints only structure: url path, which
selector matched, response count, table-row count, and sidebar titles. It never prints a message body.
`--probe` exits 0 when that page could be read (even with zero responses), 3 on needs-login, and 4
when the chat title is not in the sidebar.

Chat results land in `inbox/gemini/` as `<YYYY-MM-DD>-<label>.md` and `.json`. The json `action`
is the chat title. Scheduled results keep `<YYYY-MM-DD>-<action>.md`. Each json has `closing` and
`sha256`. The directory is gitignored.

Exit codes from `scripts/gemini_fetch.py`:

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | other failure |
| 2 | bad config |
| 3 | needs-login, printed with `signin` or `interstitial` |
| 4 | none-found: chat title not in the sidebar, no usable model response, or scheduled mode with no tasks |
| 5 | unparsed: model responses exist, but none has an http(s) table row or a "Sources checked" line. Nothing is invented |

`scripts/run_daily_box.sh` maps exit 3 and exit 4 to a one-line reason and stops before the briefing
build. It does not publish on those codes. Any other non-zero fetch code stops the same way.

The briefing reads that inbox only when `CASSANDRA_GEMINI_INBOX=1` (default off; the box script
turns it on). Files not dated today in Asia/Singapore are ignored. Scout rows become tier-2
stories (source = publisher, url = link, summary = sentence). Rows without an http(s) link, and
rows whose URL is already in the feeds, are dropped. Text is stripped and capped before the
editor sees it. A Market check or Editor's check file that says MISMATCH or HOLD sets
`held` on the edition, prints it in the run summary, labels the page, and blocks publish.

Unverified live (2026-11-27): the conversation DOM selectors (`model-response`, `user-query`,
`[data-message-id]`, `role=article`, `[aria-live]`), the Search chats control, and the
scheduled-run result page. A click on a chat link changed the URL, and the conversation had not
rendered after 6 seconds. The `/scheduled` page that day had no tasks. Verified live that day:
the sidebar Scheduled link (`href` `/scheduled`), chat links (`href` `/app/<id>`, text = title),
the Google Account link when signed in. goto, reload, and a new tab hit the unusual-traffic
page. Clicking a sidebar link in the already-open tab does not.

### Daily Crash Risk Score on the same schedule

The same workflow runs `python -m src.pipeline --history site/briefing/data/score_history.json`
(continue-on-error, so the briefing still publishes when a data source is down). The runner starts
with an empty SQLite file, so the history lives on `gh-pages` and grows by one row per run; it is
also published at `.../briefing/score_history.json`. A fresh clone or container seeds the API from
`store/seed/score_history.json` (written by the same command) so `/api/latest`, `/api/dashboard`
and the home page charts show the last real run instead of a 404. Refresh the seed with
`python -m src.pipeline --history store/seed/score_history.json`. Keyless runs have low coverage
(about 25%: most factors sit at neutral defaults); the home page says so.

## API-key-only mode (no browser, no local proxy)

The edition can run on API keys alone. Leave `CASSANDRA_GEMINI_INBOX` unset (the default) so the
signed-in-Chrome Gemini inbox is never read, and set any of these in `.env`:

| Key | Editor | Notes (2026-11-30) |
|---|---|---|
| `ANTHROPIC_API_KEY` (vault label) | claude-opus-5-5 (`CLAUDE_BRIEFING_MODELS` overrides), effort high, server-side refusal fallback | runs first since 2026-12-01 when OpenVault reveals this label at runtime (see `docs/RUN_ON_YOUR_COMPUTER.md`). Never stored in the run copy's `.env` unless `BRIEFING_ALLOW_ENV_PROVIDER_KEYS=1` |
| `GEMINI_API_KEY` or `GOOGLE_API_KEY` | gemini-3.8-flash, then 3.5-flash, then 3-flash-preview | 3.8 answered 503 (busy) all afternoon; 3-flash-preview answered in about 2 s |
| `GROQ_API_KEY` | openai/gpt-oss-120b | free tier; answers in about 1 s; wrote the 30 Nov morning rebuild |
| `OPENROUTER_API_KEY` | anthropic/claude-sonnet-5.5 | needs credit on the OpenRouter account (402 on a free-tier key) |

Every editor gets the same prompt and the same fact check. The edition JSON records which editor
wrote it (`writer`), the ones that failed first (`editor_attempts`) and the prompt version (`prompt`).

## Editor prompt

`src/briefing/writer.py` builds the system prompt from named sections (`PROMPT_SECTIONS`): role,
input, output, picking, writing, house layout, a worked example, accuracy, respect, format, and a
self-check that repeats the tests the fact checker runs. Bump `PROMPT_VERSION` when any section
changes. `tests/test_briefing_prompt.py` keeps the prompt and the checker in step: the worked
example's strong copy must pass the checker, its weak copy must fail, and every stock phrase the
checker rejects must be named in the self-check.

## Harness (simulate yesterday, today, tomorrow)

```
python scripts/briefing_harness.py                  # plan only: no news fetch, no model call
python scripts/briefing_harness.py --run --probe    # rebuild past slots, ping editors and the site
```

For each day it lists the scheduled slots. A slot that has passed is rebuilt the way `--as-of`
does it (news up to then, prices as closed then) and saved under `reports/briefings/`. A future
slot is planned: news window, market tables, which exchanges trade that day, dated events in range
and the editors it will try. Controls checked every run: API-key-only mode, editor chain, keys
present (names only), prompt version, the scheduler firing each slot once, and the send guards
(a future `--as-of` and `--as-of --send` are both refused). `--probe` adds a live answer from each
editor and the published site. Output: `reports/harness/<stamp>.json` and `latest.html`. Nothing
is sent or published.

## Where the information comes from

| Part | Source | Key needed |
|---|---|---|
| AI news | RSS feeds listed in `config/briefing.yaml`: general press (BBC, NYT, Guardian, SCMP), tech press, Singapore and regional press, China tech (SCMP China tech, CGTN, TechNode, Pandaily), defence (Defense One, Breaking Defense), research (IEEE Spectrum, Google DeepMind, Import AI) and company blogs (OpenAI, Google, Nvidia) | none |
| Prices | Yahoo Finance chart API, checked against Tencent Finance (China, Hong Kong, US) and Sina Finance (Japan, Korea, Taiwan, Australia) where a row names `verify:` in `config/briefing.yaml`. CSI 300 and Hang Seng TECH come from Tencent alone (Yahoo has no daily history for them) | none |
| What to expect next | US data releases from the ForexFactory weekly calendar (US, high and medium impact, only those with a plain-English meaning in `config/briefing.yaml`), and results dates for a watchlist of big tech names from Nasdaq's public calendar | none |
| Events | `config/events.yaml`, hand-curated with a source URL per event | none |
| Jargon buster | `config/glossary.yaml`, hand-written definitions | none |
| Rewrite into plain English | Gemini when `GEMINI_API_KEY` or `GOOGLE_API_KEY` is set, then each writer in `config/briefing.yaml` whose key is set (Groq, OpenRouter, Mistral, Cerebras; OpenVault only when `OV_CASSANDRA_TOKEN` is set) | optional |
| Extra candidates | Gemini chat inbox in `inbox/gemini/`, only if `CASSANDRA_GEMINI_INBOX=1` | no (signed-in Chrome over CDP) |
| Delivery | Resend or SMTP, same as the CRS digest | yes |

## How accuracy is enforced

1. The model never writes a market number. Prices, percentages and the market summary sentence
   are built in Python, each table prints the date of the close it shows, and a row from an
   older session (local holiday) or one still trading is labelled.
   A second, independent provider checks each figure where one exists (`src/briefing/crosscheck.py`):
   same closed session and within 0.25 points is "confirmed"; a larger gap withholds the figure
   ("sources disagree") and logs both numbers; while a market trades the two are only compared
   for gross errors (1 point). Singapore rows, the SOX index, currencies and futures have no
   reliable second source (Sina's rows for them were measured stale by months) and are single-source.
2. The model may only pick from fetched stories. A story id it invents, or repeats, is dropped.
3. Each headline and summary is checked against that story's source text
   (`writer.check_story_text`): every number with its unit and currency ($3 million is not
   $3 billion, 5 is not 5%, US$ is not S$), spelled-out quantities, direction (rose, up 8%,
   fell, lost), hedges in the source headline (denies, may, in talks, reportedly), and quotes.
   A failed field falls back to the publisher's own wording.
4. "What it means for you" gets the same checks plus a ban on advice and certainty wording.
5. The subject line and opening line are checked clause by clause: each clause must be supported
   by one single story (`writer.check_spanning`). If a picked story is dropped, they are rebuilt.
6. Commentary ("In plain English", "Our read", the big-picture line) may contain no numbers,
   no buy/sell/avoid wording and no certainty ("will fall"); the market mood must match the
   data and may not claim a cause (`writer.check_free_text`).
7. Respect: nothing about anyone's private life and no insults (`writer.disrespectful`). The
   editor is told to report what a person did in their job only. Copy that fails is replaced,
   and a story whose only available wording fails does not run.
7a. Sensitive topics (owner's rule, 2026-11-21): a story that matches `sensitive_terms` or
   `sensitive_pairs` (a place such as China or Taiwan together with a word such as export, ban,
   probe, military, ties or short seller; political leaders) in `config/briefing.yaml` is left
   out before the editor sees it, and so is any story whose edited draft strays into one. No
   commentary line may touch these topics (`writer._sensitive`).
7b. Priority topics (owner's choice, `priority_topics` in the config): China technology progress,
   frontier AI and what comes next, the hardware and power shortage, and AI in defence. Matching
   stories are offered to the editor first and marked; the editor gives China's progress a place
   in each channel when a story exists. This decides which stories run, not what they say: the
   checks above apply to every word.
8. Event dates come only from `config/events.yaml`. Unconfirmed dates say so. Calendar items
   that have already happened are left off.
9. Nothing degrades silently. A dead feed, a missing price or a failed AI editor is printed in the
   email footer and the run log. If the AI editor is down, `--send` refuses to send raw headlines
   (exit 1) unless `--allow-wire` is passed.
10. Sending: the unsubscribe placeholder is random per run, so a link inside a story can never
    receive a reader's token. A re-run of the same edition only reaches readers not yet served.

Known limits (open, from two adversarial reviews on 2026-11-13):
- A number can be re-attached to the wrong thing inside one story ("lay off 10% of 3,600
  staff" becoming "lays off 3,600 staff"), and a wrong name or claim with no number, direction
  or hedge passes. Every story carries its source link for this reason.
- Small counts ("one", "a couple") and single-quoted quotes are not checked.
- A hedge that sits only in the summary, not the headline, is not enforced.
- The weekly change is "past five sessions", not the calendar week, and the weekly "week
  ahead" depends on the calendar source having rolled over by Sunday 09:00.
- The AI keyword filter still lets through the odd non-AI "chip" story; the editor is the backstop.
- Gemini's free tier rate-limits heavy use (many builds in an hour). A blank `GEMINI_API_KEY`
  skips Gemini. Writers under `writers:` in `config/briefing.yaml` then run in order: OpenVault
  on the box, then Mistral, Cerebras, OpenRouter. OpenVault is retried once without JSON mode
  when that endpoint rejects `response_format` or a large `max_tokens`. The fact check is the
  same for every editor. Mistral and Cerebras are unit-tested and have not produced a live
  edition: Mistral returned an unusable reply on the full prompt and then rate-limited, and the
  Cerebras key had no credit (2026-11-13).
- `config/xinliaoxin_spec.yaml` is an empty template (`items: []`, fields `id`, `text`,
  `check_type`). `src/briefing/spec_check.py` can ask the OpenVault Opus route
  (`claude-opus-5-5` on the same local endpoint) for PASS or FAIL per item. No spec text is
  filled in. Nothing calls it from the daily run.
- CSI 300 and Hang Seng TECH (Tencent only) are always marked as closed, so a run during Asian
  trading hours uses past tense for those two rows. The scheduled 07:30 and 20:30 runs are outside
  those hours.
- Stories from some feeds have a title only. They run as headline, "what it means for you" and
  source link, with no summary (the editor is not allowed to invent one).

## The goal (what every change is judged against)

A non-technical reader in Singapore opens it, understands what happened in AI and in markets in
two minutes, trusts every fact, and forwards it. In order of priority: correct, clear, worth
forwarding, on time (07:30 and 20:30 Singapore time).

## Layout rules (checked at 320, 360, 390, 430, 600, 768 and 1280px)

- Reading order on a phone: opening line, top story, lunch line, markets, more stories, the big
  picture, what to watch, jargon buster. The first story must start within the first screen.
- No sideways scrolling at any width. Body text 16px or more, labels 12px or more.
- Every link and button is at least 44px tall to tap.
- Each story carries a type label from a fixed set (`writer.TAGS`) plus "Singapore" when local.
- The demo page (`scripts/briefing_demo.py`) moves markets, watch list and jargon into a right
  rail from 980px, has section chips to jump around, and follows light and dark themes.

## Maintenance

- `config/events.yaml`: re-verify and extend about once a quarter (last verified 2026-11-12).
- Add or remove a feed, an index or a glossary term in the YAML files. No code change.
