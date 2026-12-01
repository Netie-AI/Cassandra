# Cassandra: what makes it different, and what to build next

Written 2026-12-01 from two research passes (landscape and writing craft, sources tested live) and
everything the briefing has shipped so far. Status of today's build: `docs/BRIEFING_GOALS.md`.

## 1. What is special about Cassandra

Measured against about 25 English and Chinese AI, tech and AI-stock newsletters (TLDR AI, The
Rundown, Ben's Bites, Import AI, Stratechery, Simon Willison, SemiAnalysis, 量子位, 机器之心, 晚点,
36氪, 极客公园, 少数派, 阮一峰周刊, 雪球 ...), none does all of these, and most do none:

1. **Every fact is checked against its source by code.** Numbers, units, direction, hedges,
   quotes. Market figures come from data, never from a model, and are confirmed by a second
   provider where one exists. Competitors are written by people or models with no such check.
2. **Written for one audience:** Chinese-speaking tech staff in Singapore, many not engineers,
   on phones. China first, sensitive topics left out, plain words, English and Chinese.
3. **AI and markets in one place:** the tool or model, and what it means for the AI value chain
   (chips, cloud, power), without investment advice.
4. **Owned delivery:** one stable link, an app icon, a ready-to-paste Chinese group message, a
   share image, a weekly comic.

Gaps no one fills for this audience (research): step-by-step "use this AI tool at work today"
in both languages, with a note on what is safe to paste into it; and tool news linked to market
context, fact-checked.

## 2. Two products

### A. Cassandra Tech: AI tools for work (daily)

- **AI tool of the day:** what it does, who at work it helps, how to try it in 5 minutes, one
  limitation, a privacy note (do not paste confidential files unless IT approved the tool).
  Template from the style research; 少数派's rule: real use and weaknesses, never a feature list.
- **Discovery** (tested live 2026-12-01): Product Hunt feed, Simon Willison (both added),
  Hugging Face trending and daily papers API, Hacker News Show HN (Algolia), GitHub search API
  (needs a star floor: unfiltered results are spam clones), 少数派, 量子位, 36氪 newsflash.
  Blocked or no feed: GitHub Trending page (403), There's An AI For That (403), 机器之心,
  新智元, 晚点, 虎嗅, 华尔街见闻.
- **Selection rule:** usable by a non-engineer, free tier or trial, works in Singapore, not
  developer-only, one real use case at work.

### B. Cassandra Markets: stocks, only as they relate to AI

- **AI value-chain watchlist** in config: chips (Nvidia, TSMC, AMD, Broadcom, SK hynix, Samsung,
  SMIC excluded as sensitive), cloud (Microsoft, Alphabet, Amazon, Alibaba, Tencent), power and
  data centres, China AI (Baidu, Alibaba, Xiaomi, Cambricon). Daily movers table from Yahoo,
  confirmed by Tencent, each move with the publisher's stated reason (attributed) and one risk.
- **Weekly:** the AI value chain in one chart, and the week's biggest AI-linked mover explained.
- No free, working AI-stock feed exists in Chinese (华尔街见闻 has none); 36氪 newsflash plus the
  existing market feeds and price checks cover it.

## 3. What to build, in order

| # | Step | Effort | Status |
|---|---|---|---|
| 1 | Writing style from the research, enforced in code (English and Chinese bans, plain register, attributed market reasons) | done | `2213a3e` |
| 2 | Tool feeds: Simon Willison, Product Hunt | done | this commit |
| 3 | Chinese sources (少数派, 量子位, 36氪): a Chinese AI keyword filter and a Chinese-aware fact check (numbers, direction 涨/跌, hedges 或/拟/据报道) | 1 day | next |
| 4 | "AI tool of the day" section: a tools channel, the template, the privacy note, the product page as the fact source | 1 to 2 days | |
| 5 | Hugging Face, Hacker News and GitHub search as JSON sources (new small parsers, star and point floors) | half a day | |
| 6 | AI value-chain watchlist and movers table with attributed reasons | 1 day | |
| 7 | Weekly value-chain chart (into the weekly edition and the comic week) | half a day | |
| 8 | Weekly review loop: Gemini prompt 5 output becomes config changes, checked by tests | ongoing | |

Each step ships with tests shown failing without it and a live edition read before merging
(`.claude/skills/cassandra-briefing/SKILL.md`).

## 4. Deliberately not doing

- Scraping paywalled or full-text articles (FT, Medium members-only, SemiAnalysis) to
  republish. Headline, link and our own checked rewrite only; style is learned from public pages.
- Automated Google search scraping, or driving Gemini from the cloud. The box reads the owner's
  own Gemini chat from a signed-in Chrome.
- Clickbait. CAC rules list exaggerated titles as bad content, and research links clickbait to
  readers avoiding news. A real number and an honest question are allowed; 震惊, 炸裂, 重磅 are not.

## 5. Needed from the owner

1. Merge PR #9 (CI green) so the box runs today's code.
2. 新聊芯: `config/xinliaoxin_spec.yaml` is still empty. Write its rules (or paste a sample
   issue you like) and the spec check can run on every edition.
3. A working fallback editor key (OpenRouter or a paid Gemini tier): Gemini returned 503 for long
   stretches on 2026-11-24, 11-30 and 12-01, and the Mistral (403) and Cerebras (402) keys fail.
4. Optional: a GitHub token for the search API (higher rate limits than unauthenticated calls).
5. Decide public page versus internal only (HIS Mall) before the tools section names internal tools.
