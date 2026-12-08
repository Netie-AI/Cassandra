# Cassandra paper edition

One edition = `edition.json` (English and Chinese text, sources) -> `build.py` -> pictures, email HTML and web HTML.

```
bash scripts/edition/fetch_fonts.sh
python3 scripts/edition/build.py <web-edition-url>   # writes out/img, out/email.html, out/index.html
python3 scripts/edition/lean.py                       # out/email_lean.html: inline styles moved to one <style> block
```

Layout (from FT FirstFT, NYT The Morning, Economist Espresso): gothic nameplate, dateline, greeting,
The Day in Brief (3 lines), lead story with one chart, Markets in Thirty Seconds, AI and Chips,
Hong Kong and China, Data Centres and Power, Tomorrow in Singapore, What to Watch with Hint of the Day,
Jargon Buster, one light closing line, footer. No byline. No status or debug lines in the paper.

Email: English first, full Chinese edition below (Gmail runs no scripts, so a real language switch is not
possible inside Gmail). The top line jumps to the Chinese half and links the web edition, which has an
English/Chinese button. Email pictures are inline (cid); charts carry both languages so one email needs
10 pictures: nameplate, 7 section plates, 2 charts.

Numbers come from the owner's Gemini scheduled mails ([cassandra] US and AI overnight, HK premarket,
Midday movers, Singapore tomorrow). Check figures against the linked pages before sending.
