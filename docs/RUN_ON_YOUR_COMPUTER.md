# Run the AI Briefing on your computer

> Since 9 December 2026 readers get the paper at https://cassandra.netie.ai/paper/, which a
> separate private pipeline builds twice a day. The old `/briefing/` page only
> redirects there. You need this guide to run the older briefing pipeline yourself; for the daily
> group message only step 7 matters.

The daily run lives on your own machine (the "box"): Linux, macOS, or Windows with WSL. It reads
your Gemini chat from a signed-in Chrome, builds the edition, checks it, and publishes it to
https://netie-ai.github.io/Cassandra/briefing/. On Friday evening it also draws the weekly comic.
About 30 minutes to set up once.

## 1. Get the code (5 min)

```bash
git clone https://github.com/Netie-AI/Cassandra.git
cd Cassandra
git checkout master            # everything is on master once PR #2 is merged
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium          # for the share image and the comic
sudo apt-get install -y fonts-noto-cjk          # Linux only: Chinese fonts for the images
```

Check it: `python -m pytest tests -q` should end with `passed` and nothing skipped (about 10 seconds,
offline). `python -m pytest -m live` runs the live AI calibration on purpose; it fails, with the cause,
when the AI cannot be reached.

## 2. Keys (5 min)

Copy `.env.example` to `.env` (git ignores `.env`). **Editor API keys are not stored here by default.**
The briefing run reveals them from **OpenVault** at call time (never printed to the log).

| Variable | What for | Needed? |
|---|---|---|
| `OPENVAULT_HOME` | Folder with OpenVault `admin_token` (Windows default: `C:\netie-run\openvault-home`) | yes on the laptop when OpenVault manages keys |
| `OPENVAULT_URL` | OpenVault HTTP base (default `http://127.0.0.1:5000`) | optional |
| Vault labels `OV_CASSANDRA_TOKEN`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, … | Same names as in `.env.example`; add them with your DMS `Add-Keys.ps1` | yes for editors |
| `BRIEFING_ALLOW_ENV_PROVIDER_KEYS=1` | **Dev only:** read provider keys from `.env` instead of OpenVault | off by default; only `1` enables |

Do not copy vault secrets into `.env` for scheduled runs. Start OpenVault before the Task Scheduler slot (or use the Netie run stack).

## 3. Chrome signed in to Gemini (5 min)

Start a separate Chrome profile with remote debugging on port 9223 (Chrome only allows this on a
non-default profile):

```bash
google-chrome --remote-debugging-port=9223 --user-data-dir="$HOME/.cassandra-chrome" https://gemini.google.com
```

Sign in, open the chat named **AI Briefing Automation Setup** (set in `config/gemini_actions.yaml`),
and leave that window open. Check it: `python scripts/gemini_fetch.py --probe` exits 0.
Exit 3 means signed out or Google's "unusual traffic" page: sign in again in that window.

## 4. Permission to publish (5 min)

The script pushes the `gh-pages` branch with the git credentials already on this machine. Make
sure `git push` to `github.com/Netie-AI/Cassandra` works here (SSH key, or a token with contents
write). The script never prints or stores a key.

## 5. One run by hand (10 min)

```bash
python -m src.briefing --edition morning                       # build only, writes reports/briefings/
python scripts/briefing_site.py /tmp/site reports/briefings https://netie-ai.github.io/Cassandra/briefing/
xdg-open /tmp/site/index.html                                  # macOS: open; WSL: explorer.exe
cat /tmp/site/message_zh.txt                                   # the group message
python -m src.briefing.comic reports/briefings /tmp/site       # the weekly comic, any day, to check it
```

When that looks right, do the real thing once: `scripts/run_daily_box.sh`. Then open the live link.

## 6. Schedule it

`crontab -e`, with the machine clock on UTC:

```
5 0 * * 1-5   cd /path/to/Cassandra && PATH=$PWD/.venv/bin:$PATH scripts/run_daily_box.sh >> reports/box.log 2>&1
35 12 * * 1-5 cd /path/to/Cassandra && PATH=$PWD/.venv/bin:$PATH scripts/run_daily_box.sh >> reports/box.log 2>&1
```

That is 08:05 and 20:35 Singapore time. If the machine clock is on Singapore time, use `5 8` and
`35 20` instead. The Friday 20:35 run also makes the weekly comic.

## 7. Every morning

1. `python scripts/briefing_message_zh.py` prints the Chinese group message from today's live paper.
   It refuses an edition that is not today's. Do not use `/briefing/message_zh.txt` on the site: it
   stopped on 3 December 2026.
2. To add the day's internal tool guide: `python scripts/briefing_message_zh.py --tool
   config/tools/<tool>.txt`. Guides live in `config/tools/`, which git ignores: the repo and the site are public.
3. Paste into the group. The link preview shows the share image.

## When something stops

| You see | Meaning | Do |
|---|---|---|
| `gemini fetch failed: needs-login` | Chrome signed out or blocked | sign in again in the debugging Chrome window |
| `gemini fetch failed: none-found` | chat not in the sidebar | check the chat title in `config/gemini_actions.yaml` |
| `Held. ...` | a Gemini check said MISMATCH or HOLD | read the reason; fix or rerun after checking |
| editor fell back to wire copy | no editor answered (OpenVault down, Gemini 503) | start OpenVault; rerun |
| `weekly comic failed` | comic only; the edition still published | rerun `python -m src.briefing.comic ...` |
| page older than a day | the dead-man check fails on GitHub | look at `reports/box.log` |
