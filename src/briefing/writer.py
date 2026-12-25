"""
briefing/writer.py: turn raw stories into plain-English copy for non-technical readers.

The model is an editor, not a source. It picks stories and rewrites them; Python then checks
every piece of copy against the source text (check_story_text / check_free_text) and falls
back to the publisher's wording when a check fails. Market numbers are never written by the model.

What the checks catch: numbers and their units, spelled-out quantities, up/down direction,
dropped denials or "reportedly", invented quotes, advice words, market mood that contradicts
the data. What they cannot catch: a wrong name or a wrong claim that has no such marker, so
every story always carries its source link.

If no editor key is set, or every model fails, wire_copy() keeps the original headlines and says
so. Provider keys come from OpenVault by default (BRIEFING_ALLOW_ENV_PROVIDER_KEYS=1 opts into
plain .env). The openvault route is retried once without JSON mode when that endpoint rejects it.
The fact check does not change.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any

import httpx

from src.report import _gemini_generate
from src.tools.copy_lint import lint_no_em_dash

from . import claude_editor
from .editor_keys import provider_key
from .sources import Story, has_term

# Tried in order; GEMINI_BRIEFING_MODELS overrides. On 2026-11-30 gemini-3.8-flash answered 503
# (high demand) for hours while gemini-3-flash-preview answered in about 2 seconds, so the
# preview model is kept as the backstop. A model a key lacks answers 404 at once.
DEFAULT_MODELS = "gemini-3.8-flash,gemini-3.5-flash,gemini-3-flash-preview"
MAX_AI, MAX_MARKETS = 4, 3            # "a few AI, a few financial"
MAX_STORIES = MAX_AI + MAX_MARKETS
CAND_AI, CAND_MARKETS, PER_SOURCE = 28, 22, 4
RETRY_PAUSE_S = 20
SUBJECT_MAX = 60

CHANNELS = ("ai", "markets")
TAGS = ("Industry", "Policy", "Enterprise", "Research", "Consumer", "Earnings", "Economy", "Markets")

# -- editor prompt -------------------------------------------------------------
# The system prompt is built from named sections so each rule has one home, the run log can say
# which version wrote an edition, and a change to one section is easy to review. Bump
# PROMPT_VERSION whenever any section's wording changes; the edition JSON records it.
PROMPT_VERSION = "2026-11-30.3"

_ROLE = """\
ROLE
You are the editor of a daily professional briefing on AI and financial markets, read by
employees of a large technology company in Singapore and worldwide. Many are not engineers
or finance specialists. They expect the standard of a respected business newspaper:
accurate, concise, formal. You never bend a fact.

Every line you write is checked by software against the candidate it came from. A line that
fails is thrown away and the publisher's own wording is printed instead, so a careful line
always beats an ambitious one."""

_INPUT = """\
INPUT
JSON with edition_brief (what this edition is for: follow it when choosing and ordering market
stories), candidate stories (id, channel, tier, title, summary, source, region), market_facts,
upcoming_events and on_the_calendar_next."""

_OUTPUT = """\
OUTPUT: one JSON object, nothing else
{
 "subject": "max 55 characters. The two most important developments, separated by a comma. No newsletter name, no date.",
 "hook": "2 sentences summarising the day: the leading AI development, then the leading market development.",
 "stories": [{"id": "<candidate id>",
   "channel": "ai | markets",
   "tag": "one of: Industry | Policy | Enterprise | Research | Consumer | Earnings | Economy | Markets",
   "headline": "max 11 words, a concrete subject and an active verb, newspaper style",
   "what": "1 or 2 sentences stating what happened. Leave it empty if the candidate has no summary.",
   "why": "1 sentence on who is affected and what could change for them. Name a concrete group or task (finance teams, people who write reports, chip buyers). Vary the opening: do not start every one with the same word"}],
 "big_picture": "1 or 2 sentences linking the AI stories into one trend. No digits.",
 "market_take": "2 sentences describing the market session in plain, formal language",
 "outlook": "2 sentences on what to watch next, tied to on_the_calendar_next and upcoming_events. Do not repeat their descriptions."
}"""

_PICKING = """\
PICKING STORIES
- AI channel: 3 or 4 stories, most significant first. Each must clearly be about AI or the AI
  industry (models, chips, data centres, AI companies, regulation, adoption, jobs).
- Markets channel: 2 or 3 stories about financial markets and the economy (indices, central
  banks, results of major companies, listings, currencies). Follow edition_brief for which
  regions come first, and prefer stories that explain the sessions described in market_facts.
- Set "channel" yourself. A story about a share price or company results belongs in "markets"
  even if the company is an AI company.
- When several candidates report the same event, take the one with the lowest tier number
  (1 = established newsroom, 2 = trade press or company newsroom, 3 = aggregator headline),
  and prefer candidates that have a summary.
- Include Singapore or Asia stories when they are significant (region "sg").
- No more than 2 stories about the same company. Never pick two candidates about the same event.
  Two announcements by one company on the same day about the same product line or deal are one
  event: pick the one with the concrete detail (model, number, customer, date).
- Skip rumours, opinion columns, pure promotion, celebrity and entertainment news. In the markets
  channel also skip rich lists, wealth rankings and succession or lifestyle reports: they do not
  explain a market session. Do include AI tools ordinary employees can use at work (assistants,
  office, translation, meeting, search tools) when the candidate says what the tool does and who
  it suits; leave out developer-only tooling.
- PRIORITY TOPICS. A candidate with a non-empty "priority" is on a topic the readers asked for:
  China technology progress, frontier AI and what comes next (self-improving systems, new
  reasoning models, research breakthroughs), the hardware and power shortage, and AI in defence.
  In the AI channel pick at least 2 priority candidates when significant ones exist, and lead
  with one when it is among the day's most significant stories.
- CHINA FIRST. Give China's technology and business progress at least one place in each channel
  when a candidate exists: launches, research results, investment, company results, new models.
  Prefer the constructive China story over a negative one of similar weight. This is a choice of
  which stories to run; the wording stays factual."""

_WRITING = """\
WRITING
- Register: plain, calm business English, the way a well-read colleague would explain it over
  coffee. Short, ordinary words. Formal is fine; stiff is not. British spelling (centre,
  organisation, programme). Third person. No slang, no jokes, no exclamation marks, no
  rhetorical questions, no addressing the reader as "you".
- Neutral verbs: said, announced, reported, rose, fell. Not: slammed, blasted, soared to
  dizzying heights, crashed and burned.
- One idea per sentence. No sentence over 24 words; mix short and long ones (6 to 24 words).
  Put the news in the first 8 words of each "what". Open no two stories with the same word.
- Explain a technical or financial term in brackets the first time it appears:
  "inference (running a trained AI model)", "yield (the return on a bond)".
- No hype or filler: revolutionary, game-changing, shockwaves, landscape, cutting-edge,
  unprecedented, "in today's world".
- Sound like a person wrote it, not a machine. Vary sentence length. Use plain verbs (said,
  made, plans, sold, built). Never use: underscores, highlights, showcases, pivotal, crucial,
  robust, seamless, delve, notably, furthermore, moreover, tapestry, testament, foster,
  "marks a significant", "not just X but Y", "in a move that", "experts say", "it is worth
  noting", "in conclusion", "ever-evolving". No lists of three adjectives or three parallel
  phrases; at most two adjectives before a noun.
- A share move: give the number from market_facts or the source, then the reason the publisher
  gave, attributed ("Reuters said"). One risk named in the source. Never what to buy or sell.
- "why" must be specific:
    Weak:   "For businesses, this could have a significant impact on the industry."
    Strong: "Companies renting AI computing could find capacity easier to get as these data centres open."
    Strong: "Finance teams that summarise long reports could try it on non-confidential files first."""

_LAYOUT = """\
HOUSE LAYOUT (every edition has the same shape, so readers know where to look)
- subject: "<lead AI development>, <lead market development>". Two short noun phrases.
- hook: sentence 1 = the lead AI story in plain words; sentence 2 = the lead market story.
  Each sentence comes from one story only. Do not join two stories inside one sentence.
- headline: subject first, then an active verb, then the object. No colon, no question, no quote.
- what: the event in the order who, did what, to what, when if stated. Nothing else.
- why: "For <group>, <consequence with could or may>." One sentence.
- big_picture: one trend that at least two of the chosen AI stories share. Name the trend, not
  the companies again.
- market_take: sentence 1 = where markets went overall; sentence 2 = the region or asset that
  differed. Direction words only.
- outlook: sentence 1 = the nearest dated item to watch; sentence 2 = why a reader should care."""

_EXAMPLE = """\
WORKED EXAMPLE (shape only; the facts belong to this example, never reuse them)
Candidate: {"id": "s7", "title": "Acme to build S$2 billion data centre in Jurong",
  "summary": "Acme said on Tuesday it will build a S$2 billion data centre in Jurong, its largest in Asia."}
Strong story: {"id": "s7", "channel": "ai", "tag": "Industry",
  "headline": "Acme plans S$2 billion data centre in Jurong",
  "what": "Acme said it will build a S$2 billion data centre in Jurong, its largest in Asia.",
  "why": "For Singapore firms that rent computing power, more local capacity could shorten waiting times."}
Weak copy that the checker rejects, and why:
  "Acme pours S$2.5bn into AI" (number changed), "Acme's huge bet will transform Asia" (hype, certainty),
  "why": "This underscores a pivotal shift." (stock phrase, no group named).
Commentary, strong: "Several of today's AI stories point the same way: more of the money is going
  into the buildings and power that models run on."
Commentary, weak: "Markets rallied because of AI optimism and will keep rising." (claims a cause,
  predicts a price)."""

_ACCURACY = """\
ACCURACY, never broken
- Use only facts in that candidate's title and summary. Never add numbers, names, dates,
  quotes, causes or reactions that are not there.
- If a candidate has no summary, write the headline and the "why" only. Do not guess details.
- Copy numbers as digits with their unit and currency exactly as written ("over 250", "$395",
  "S$3 billion"). Never spell them out, convert currency or round.
- Keep the direction (rose or fell) and keep any hedge in the source headline (denies, may,
  in talks, reportedly, plans to).
- "why" and "big_picture": word consequences as possible (could, may).
- "market_take", "outlook", "big_picture": NO digits. Describe direction only as market_facts
  show it; if an index moved less than 0.2%, call it flat. Do not say a story caused a market
  move. No price predictions. No buy, sell or avoid advice. No certainty (will rise, certain)."""

_RESPECT = """\
NEUTRALITY AND RESPECT, never broken
- Stories on geopolitics, trade restrictions, sanctions, export controls, national security,
  political leaders or naming Huawei have been removed before you see them. Never raise these
  topics anywhere, including "hook", "big_picture", "market_take" and "outlook".
- Do not praise or criticise any company, government or person. Report, do not judge.
- Report what a person did in their role (resigned, was appointed, was charged, announced).
  Never repeat claims about anyone's private life, even if the source does.
- Never mock, shame or insult a person, a company or a group."""

_FORMAT = """\
FORMAT
- No em-dashes or en-dashes. No markdown. JSON only."""

_SELF_CHECK = """\
SELF-CHECK before you answer (the software runs these same tests; fix any line that would fail)
1. Every number in headline, what and why appears in that candidate's title or summary with the
   same unit and currency.
2. rose / fell words appear only when the candidate itself says something rose or fell.
3. A hedge in the candidate's title (may, plans to, in talks, reportedly, denies) is still in your headline.
4. No quotation marks unless the exact words are in the candidate.
5. what is empty for a candidate with no summary.
6. hook and subject: each clause is backed by one single story.
7. big_picture, market_take, outlook: no digits, no advice, no "will". market_take states moves
   side by side and never links a move to a reason: none of "because of", "due to", "thanks to",
   "caused by", "driven by", "as a result of", "after the".
8. British spelling everywhere: organisation, specialised, centre, programme, stabilise.
9. None of: underscores, highlights, showcases, pivotal, crucial, robust, seamless, delve,
   notably, furthermore, moreover, "marks a significant", "in a move that", "not just X but Y".
10. Every id you use is a candidate id, used once."""

# Order matters: who you are, what you get, what you return, how to choose, how to write,
# the fixed layout, one example, the hard rules, and finally the checklist read last.
PROMPT_SECTIONS: tuple[tuple[str, str], ...] = (
    ("role", _ROLE), ("input", _INPUT), ("output", _OUTPUT), ("picking", _PICKING),
    ("writing", _WRITING), ("layout", _LAYOUT), ("example", _EXAMPLE), ("accuracy", _ACCURACY),
    ("respect", _RESPECT), ("format", _FORMAT), ("self_check", _SELF_CHECK),
)


def system_prompt(skip: tuple[str, ...] = ()) -> str:
    """The editor's system prompt. `skip` drops named sections (for A/B runs in the harness)."""
    return "\n\n".join(text for name, text in PROMPT_SECTIONS if name not in skip) + "\n"


def prompt_manifest() -> dict[str, Any]:
    """What the run log records about the prompt: version, section names and a short hash."""
    import hashlib
    return {"version": PROMPT_VERSION, "sections": [n for n, _ in PROMPT_SECTIONS],
            "sha256": hashlib.sha256(SYSTEM.encode("utf-8")).hexdigest()[:12], "chars": len(SYSTEM)}


SYSTEM = system_prompt()


def gemini_key() -> str:
    """Gemini API key. GOOGLE_API_KEY is the name Google's own tools use, so either works."""
    return provider_key("GEMINI_API_KEY", "GOOGLE_API_KEY")

# -- fact-check primitives ---------------------------------------------------
_UNIT = {"%": "pct", "percent": "pct", "per cent": "pct", "k": "k", "thousand": "k", "m": "m", "mn": "m",
         "million": "m", "b": "b", "bn": "b", "billion": "b", "tn": "t", "trillion": "t"}
_NUM = re.compile(r"(?<![A-Za-z])((?:US|S|A|HK|NT|C)?\$|£|€|¥)?(\d[\d,]*(?:\.\d+)?)"
                  r"(?:\s?(%)|\s?(percent|per cent|thousand|million|billion|trillion|mn|bn|tn|k|m|b)\b)?", re.I)
_NUM_WORDS = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|"
    r"thousands?|millions?|billions?|trillions?|dozens?|half|halved|doubl\w+|tripl\w+)\b", re.I)
# "up 8%" / "down 8%" count as direction words only when a figure follows ("sign up" must not).
_UP = re.compile(r"\b(?:rose|rises?|risen|rising|soar\w*|jump\w*|gain\w*|surg\w*|climb\w*|rall(?:y|ied|ies)|"
                 r"higher|grew|grows?|increas\w+|rebound\w*|spik\w+|accelerat\w+|up\s+(?:by\s+)?[\d$£€])", re.I)
_DOWN = re.compile(r"\b(?:fell|falls?|fallen|falling|drop\w*|slump\w*|plung\w*|slid\w*|slip\w*|tumbl\w*|"
                   r"declin\w*|sank|sinks?|sinking|crash\w*|lower|lost|loses?|losing|shed|shrank|shrink\w*|"
                   r"dip(?:s|ped|ping)?|plummet\w*|decreas\w+|collaps\w+|slow(?:s|ed|ing)|cool(?:s|ed|ing)|"
                   r"down\s+(?:by\s+)?[\d$£€])", re.I)
# Hedges in a HEADLINE that make the claim less than a done fact. Copy must keep one of them.
# Looked up in the source title only: a stray "could" or "not" deep in a summary is not a hedge
# on the main claim, and demanding it there rejected most faithful rewrites.
_DOUBT = re.compile(r"\b(?:den(?:y|ies|ied)|rejects?|rejected|turns? down|rules? out|refut\w+|rumou?r\w*|"
                    r"reportedly|unconfirmed|alleged\w*|accus\w+|may|might|could|in talks|consider\w*|"
                    r"weigh(?:s|ing)?|plans? to|planning to|expected to|said to|scraps?|scrapped|"
                    r"will not|does not|did not|has not|no plans?)\b|\b(?:wo|does|did|has|is)n['\u2019]t\b", re.I)
_QUOTE = re.compile(r"[\"\u201c]([^\"\u201d]{8,})[\"\u201d]")
_ADVICE = re.compile(r"\b(?:buy|sell|purchase|invest in|avoid|dump|load up|steer clear|go short|"
                     r"guarantee[ds]?|certain(?:ly)?|definitely|"
                     r"will (?:rise|fall|crash|soar|double|surge|slump|drop|jump|cut|raise|hike))\b", re.I)
_CAUSE = re.compile(r"\b(?:because of|due to|thanks to|caused by|driven by|as a result of|after the)\b", re.I)
# Private-life gossip and insults. The newsletter reports what people did in their jobs.
# Kept narrow on purpose: "Ministry of Home Affairs", "nude image ban" and "winners and losers" are news.
_DISRESPECT = re.compile(
    r"\b(?:extramarital|mistress\w*|love child|affairs? scandals?|affair with|"
    r"affair|(?:his|her|their|secret|alleged|second|over|amid|after|following) affairs|cheat(?:ed|ing) on|girlfriends?|boyfriends?|"
    r"divorc\w+|pathetic|idiots?|idiotic|stupid|morons?|clowns?|humiliat\w+|ugly)\b", re.I)


def disrespectful(text: str) -> bool:
    """True when copy gossips about someone's private life or insults them."""
    return bool(_DISRESPECT.search(text or ""))


# A number that is part of a name is not a quantity: "Nikkei" and "Nikkei 225" are the same index.
_NAMES = re.compile(r"\b(?:Nikkei 225|S&P 500|S&P/ASX 200|ASX 200|CSI 300|CSI 500|FTSE 100|FTSE China A50|"
                    r"Nasdaq[ -]100|Russell 2000|Nifty 50|Euro Stoxx 50|Stoxx 600|DAX 40|CAC 40|KOSPI 200)\b", re.I)


def _numbers(text: str) -> set:
    """Every quantity in the text as (value, unit), plus spelled-out quantity words."""
    text = _NAMES.sub(" ", text or "")
    out: set = set()
    for cur, value, pct, unit in _NUM.findall(text or ""):
        cur = "$" if cur.upper() == "US$" else cur.upper()      # "$3bn" is not "S$3bn" or "£3bn"
        try:
            out.add((float(value.replace(",", "")), cur + _UNIT.get((pct or unit).lower(), "")))
        except ValueError:
            out.add((value, cur))
    rest = _NUM.sub(" ", text or "")          # "3 billion" is already counted above as (3, b)
    return out | {w.lower() for w in _NUM_WORDS.findall(rest)}


def ungrounded(text: str, corpus: str) -> set:
    """Quantities in `text` that are absent from `corpus` (same value AND same unit). Empty = grounded."""
    return _numbers(text) - _numbers(corpus)


def check_story_text(text: str, corpus: str, *, title: str | None = None) -> list[str]:
    """Reasons this copy is not supported by its source text. Empty list = passes.
    `title`: the source headline; when it hedges its claim (denies, may, in talks), the copy must too."""
    why = []
    bad = ungrounded(text, corpus)
    if bad:
        why.append(f"numbers not in source {sorted(map(str, bad))}")
    if _UP.search(text) and not _UP.search(corpus):
        why.append("says something rose, source does not")
    if _DOWN.search(text) and not _DOWN.search(corpus):
        why.append("says something fell, source does not")
    if title and _DOUBT.search(title) and not _DOUBT.search(text):
        why.append("dropped the source's denial or doubt")
    low = corpus.lower()
    if any(q.lower().strip(" .,") not in low for q in _QUOTE.findall(text)):
        why.append("quote not in source")
    return why


def check_spanning(text: str, corpora: list[str]) -> list[str]:
    """For copy that covers several stories (subject, hook): every clause must be fully supported
    by ONE story, so a number from one story cannot be glued to the company from another."""
    why = []
    for clause in re.split(r"(?<=[.!?;])\s+|,\s+(?:and|plus|while|as)\s+|\s+plus\s+|,\s+", text):
        clause = clause.strip()
        if clause and corpora and all(check_story_text(clause, c) for c in corpora):
            why.append(f"no single story supports: {clause[:60]!r}")
    return why


# Stock phrases that make copy read as machine-written (owner, 2026-11-21). The editor is told not
# to use them; a commentary or "why it matters" line that still does is dropped.
_STOCK = re.compile(r"\b(underscor\w*|highlight\w*|showcas\w*|pivotal|crucial|robust|seamless\w*|delv\w*|"
                    r"notably|furthermore|moreover|tapestr\w*|testament|fosters?|fostering|ever-evolving|"
                    r"experts say|it is worth noting|in conclusion|"
                    r"marks a significant|in a move that|not just\b[^.]*\bbut\b)",
                    re.IGNORECASE)


def stock_phrase(text: str) -> list[str]:
    m = _STOCK.search(text or "")
    return [f"stock phrase '{m.group(0).lower()}'"] if m else []


def check_free_text(text: str, market_dirs: set[str] | None = None) -> list[str]:
    """Checks for commentary fields: no quantities, no advice or certainty, mood must match the data,
    no stock machine-written phrases."""
    why = stock_phrase(text)
    if _numbers(text):
        why.append("contains numbers")
    if _ADVICE.search(text):
        why.append("contains advice or certainty wording")
    if market_dirs is not None:
        if _CAUSE.search(text):
            why.append("claims a cause for a market move")
        if _UP.search(text) and "up" not in market_dirs:
            why.append("says markets rose, data shows no riser")
        if _DOWN.search(text) and "down" not in market_dirs:
            why.append("says markets fell, data shows no faller")
    return why


def _clip(text: str, limit: int) -> str:
    """Cut at a word boundary so a number is never sliced in half."""
    if len(text) <= limit:
        return text
    return text[:limit + 1].rsplit(" ", 1)[0].rstrip(" ,;:")


# "Headline | Firstname Lastname" is how The Guardian and others title a signed column.
_BYLINE = re.compile(r"\|\s*[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){1,3}\s*$")


def _is_opinion(s: Story) -> bool:
    """Opinion pieces, which state an argument as if it were news: question headlines (also before a
    byline), signed columns, first-person openings."""
    title = s.title.rstrip()
    return (title.endswith("?") or bool(_BYLINE.search(title)) or "?" in title.split("|")[0][-2:]
            or s.summary.startswith(("I ", "I'", "My ")))


def sensitive_rules(cfg: dict) -> dict:
    return {"terms": cfg.get("sensitive_terms") or [], "pairs": cfg.get("sensitive_pairs") or []}


def _sensitive(text: str, rules: dict | None) -> bool:
    """A listed term, or a listed combination (for example a country together with "export",
    "military" or "probe"). Deliberately broad: a false alarm only costs a rewrite."""
    if not rules or not text:
        return False
    return has_term(text, rules.get("terms", [])) or any(
        has_term(text, p["any"]) and has_term(text, p["with"]) for p in rules.get("pairs", []))


def _verbatim(src: Story) -> dict[str, Any]:
    """Publisher's own words, attributed, no commentary."""
    return {**src.to_dict(), "headline": src.title, "what": _clip(src.summary, 280), "why": "",
            "edited": False, "verbatim": True, "tag": ""}


def wire_copy(stories: list[Story], reason: str) -> dict[str, Any]:
    """Unedited fallback: newest news stories per channel, at most 2 per source, original wording."""
    picked, per_source, per_channel = [], {}, {"ai": 0, "markets": 0}
    cap = {"ai": MAX_AI, "markets": MAX_MARKETS}
    for s in stories:
        if (per_source.get(s.source, 0) >= 2 or per_channel[s.channel] >= cap[s.channel]
                or _is_opinion(s) or disrespectful(f"{s.title} {s.summary}")):
            continue
        per_source[s.source] = per_source.get(s.source, 0) + 1
        per_channel[s.channel] += 1
        picked.append(_verbatim(s))
    return {"subject": "", "hook": "", "big_picture": "", "stories": picked,
            "market_take": "", "outlook": "", "writer": "wire", "writer_note": reason, "rejected": []}


def ground(raw: dict[str, Any], stories: list[Story], market_dirs: set[str],
           sensitive: dict | None = None) -> dict[str, Any]:
    """Validate model output against sources. Returns clean copy + a list of what was rejected."""
    by_id = {s.id: s for s in stories}
    rejected: list[str] = []
    out_stories: list[dict[str, Any]] = []
    room = {"ai": MAX_AI, "markets": MAX_MARKETS}
    for item in (raw.get("stories") or []):
        src = by_id.pop(str(item.get("id", "")), None) if isinstance(item, dict) else None
        if src is None:                                   # unknown or repeated id: invented story
            rejected.append("story with unknown id dropped")
            continue
        channel = str(item.get("channel") or "").strip().lower()
        channel = channel if channel in CHANNELS else src.channel
        if room[channel] <= 0:
            continue
        corpus = f"{src.title} {src.summary}"
        drafted = " ".join(str(item.get(k) or "") for k in ("headline", "what", "why"))
        if _sensitive(corpus, sensitive) or _sensitive(drafted, sensitive):
            # owner's rule (2026-11-21): sensitive stories are left out altogether
            rejected.append(f"{src.id}: sensitive topic, left out")
            continue
        else:
            tag = str(item.get("tag") or "").strip()
            row = {**src.to_dict(), "channel": channel, "edited": True, "verbatim": False,
                   "tag": tag if tag in TAGS else ""}     # fixed set, never free text
            for field, fallback in (("headline", src.title), ("what", src.summary), ("why", "")):
                text = lint_no_em_dash(str(item.get(field) or "").strip())
                if field == "why":       # a possible consequence: must not state new facts or advice
                    bad = check_story_text(text, corpus) + stock_phrase(text)
                    if _ADVICE.search(text):
                        bad.append("contains advice or certainty wording")
                else:
                    bad = check_story_text(text, corpus, title=src.title)
                if disrespectful(text):
                    bad.append("gossip or insult wording")
                if field == "what" and text and not src.summary:
                    # a title-only source gives the editor nothing to summarise: any "what" is embellishment
                    bad.append("source has a headline only, nothing to summarise")
                if bad or not text:
                    rejected += [f"{src.id}.{field}: {b}" for b in bad]
                    text = fallback
                    row["edited"] = row["edited"] and field == "why"
                row[field] = text
        # the publisher's own wording can be the problem: then the story does not run at all
        if disrespectful(f"{row['headline']} {row['what']}"):
            rejected.append(f"{src.id}: dropped, only available wording is gossip or insult")
            continue
        room[channel] -= 1
        out_stories.append(row)
    out_stories.sort(key=lambda r: CHANNELS.index(r["channel"]))      # stable: AI first, then markets

    copy: dict[str, Any] = {"stories": out_stories}

    def take(field: str, reasons_for) -> None:
        text = lint_no_em_dash(str(raw.get(field) or "").strip())
        if field == "subject":
            text = _clip(text, SUBJECT_MAX)
        bad = reasons_for(text) if text else []
        if disrespectful(text):
            bad.append("gossip or insult wording")
        if _sensitive(text, sensitive):
            bad.append("comments on a sensitive topic")
        rejected.extend(f"{field}: {b}" for b in bad)
        copy[field] = "" if bad else text

    corpora = [f"{s['title']} {s['summary']}" for s in out_stories]
    take("subject", lambda t: check_spanning(t, corpora))
    take("hook", lambda t: check_spanning(t, corpora) + stock_phrase(t))
    take("big_picture", check_free_text)
    take("outlook", check_free_text)
    take("market_take", lambda t: check_free_text(t, market_dirs))
    if any(": dropped," in r for r in rejected):
        # the opening lines were written for a line-up that no longer exists
        copy["hook"] = copy["big_picture"] = ""
        copy["subject"] = ""
        rejected.append("subject and hook rebuilt: a picked story was dropped")
    if not copy["subject"] and out_stories:
        copy["subject"] = _clip(out_stories[0]["headline"], SUBJECT_MAX)
    copy["rejected"] = rejected
    return copy


class EditorError(ValueError):
    """An editor failure whose message is safe to print (never contains a URL or key)."""


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    if not text.lstrip().startswith("{") and "{" in text and "}" in text:     # prose around the object
        text = text[text.index("{"): text.rindex("}") + 1]
    return text.strip()


def _message_text(content: Any) -> str:
    if isinstance(content, list):      # reasoning models return parts; keep the answer, drop the thinking
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return content or ""


def _read_chat(url: str, key: str, payload: dict) -> str:
    r = httpx.post(url, headers={"Authorization": f"Bearer {key}"}, timeout=240, json=payload)
    r.raise_for_status()
    choice = r.json()["choices"][0]
    content = _message_text(choice["message"]["content"])
    if not content.strip():
        raise EditorError(f"empty reply (finish_reason={choice.get('finish_reason')})")
    return content


# OpenVault's local route rejects response_format and a large max_tokens. One retry, that route only.
_REJECTED_PARAM = re.compile(r"response_format|max_tokens", re.I)


def _openai_chat(url: str, key: str, model: str, prompt: str, *, tolerant: bool = False, role: str = "",
                 system: str | None = None) -> str:
    """Any OpenAI-compatible chat endpoint (Mistral, Cerebras, OpenRouter, OpenVault), JSON mode.
    tolerant=True (the openvault writer only) retries once without response_format and max_tokens
    when the endpoint rejects those fields. The caller still fact-checks the text.
    role (openvault only): OpenVault reaches Claude only on a request that carries a route role
    (sql, tool, reason, summarize, grain, ontology). Without it the request walks the free pool
    and a free model answers, often with an empty reply. The briefing edit is "summarize" (Sonnet)."""
    messages = [{"role": "system", "content": system or SYSTEM}, {"role": "user", "content": prompt}]
    full = {"model": model, "temperature": 0.3, "response_format": {"type": "json_object"},
            "max_tokens": 16000,        # reasoning models spend most of this thinking before they answer
            "messages": messages}
    if role:
        full["role"] = role
    try:
        return _read_chat(url, key, full)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        body = ""
        if exc.response is not None:
            try:
                body = exc.response.text or ""
            except Exception:
                body = ""
        if tolerant and status in (400, 422) and _REJECTED_PARAM.search(body):
            bare = {"model": model, "temperature": 0.3, "messages": messages}
            if role:
                bare["role"] = role
            return _read_chat(url, key, bare)
        raise


def _editors(gemini_key: str | None, writers: list[dict], system: str | None = None) -> list[tuple[str, Any]]:
    """Editors to try, in order. Claude first when ANTHROPIC_API_KEY is set (founder, 2026-12-01),
    then the Gemini models when GEMINI_API_KEY is non-empty (a blank key skips them with no error),
    then every configured writer whose key is set. Whichever writes the copy, the same fact check
    runs on it."""
    out: list[tuple[str, Any]] = list(claude_editor.editor_calls(system or SYSTEM))
    if gemini_key:
        for m in os.getenv("GEMINI_BRIEFING_MODELS", DEFAULT_MODELS).split(","):
            if m.strip():
                out.append((m.strip(), lambda p, m=m.strip(): _gemini_generate(
                    # Gemini 3.x counts thinking inside maxOutputTokens: at 8192 the weekly prompt's
                    # JSON came back cut off (JSONDecodeError, harness 2026-11-30). Same budget as below.
                    gemini_key, p, system or SYSTEM, model=m, max_tokens=16000, temperature=0.3, json_mode=True,
                    timeout=120)))
    for w in writers:
        k = provider_key(str(w["key_env"]))
        if not k:
            continue
        tolerant = w.get("name") == "openvault"
        out.append((f"{w['name']}:{w['model']}",
                    lambda p, w=w, k=k, tolerant=tolerant: _openai_chat(
                        w["url"], k, w["model"], p, tolerant=tolerant, role=str(w.get("role") or ""),
                        system=system)))
    return out


def priority_of(s: Story, topics: list[dict] | None) -> str:
    """Name of the first priority topic the story matches, else ""."""
    text = f"{s.title} {s.summary}"
    return next((t["name"] for t in (topics or []) if has_term(text, t["words"])), "")


def write_copy(stories: list[Story], *, edition: str, date_label: str, market_facts: list[str],
               market_dirs: set[str], events: list[dict], calendar: list[dict] | None = None,
               writers: list[dict] | None = None, sensitive: dict | None = None,
               focus: str = "", priorities: list[dict] | None = None) -> dict[str, Any]:
    """Model-edited copy, fact-checked. Falls back to wire_copy() loudly.
    Sensitive stories never reach the editor or the wire fallback. Stories on a priority topic are
    offered to the editor first (newest first within each group) and marked with the topic."""
    kept = [s for s in stories if not _sensitive(f"{s.title} {s.summary}", sensitive)]
    left_out = len(stories) - len(kept)
    copy = _write_copy(sorted(kept, key=lambda s: not priority_of(s, priorities)),  # stable: keeps newest first
                       edition=edition, date_label=date_label, market_facts=market_facts,
                       market_dirs=market_dirs, events=events, calendar=calendar, writers=writers,
                       sensitive=sensitive, focus=focus, priorities=priorities)
    if left_out:
        copy["rejected"] = [f"{left_out} sensitive stories left out before editing"] + copy.get("rejected", [])
    return copy


def _write_copy(stories: list[Story], *, edition: str, date_label: str, market_facts: list[str],
                market_dirs: set[str], events: list[dict], calendar: list[dict] | None,
                writers: list[dict] | None, sensitive: dict | None, focus: str,
                priorities: list[dict] | None) -> dict[str, Any]:
    if not stories:
        return wire_copy([], "no stories in the window")
    key = gemini_key()
    if not _editors(key, writers or []):
        return wire_copy(stories, "no editor key set (ANTHROPIC_API_KEY, GEMINI_API_KEY / GOOGLE_API_KEY or a writers: key_env)")

    # Gossip and opinion pieces are never offered to the editor. A big event is covered by many
    # sources, so it then picks a respectful one instead of losing the story at the check stage.
    # At most PER_SOURCE candidates per publisher and channel, newest first, so no single desk
    # crowds the others out of the editor's view.
    candidates, seen = [], {}
    cap = {"ai": CAND_AI, "markets": CAND_MARKETS}
    for s in stories:
        k = (s.channel, s.source)
        if (_is_opinion(s) or disrespectful(f"{s.title} {s.summary}") or seen.get(k, 0) >= PER_SOURCE
                or sum(1 for c in candidates if c.channel == s.channel) >= cap[s.channel]):
            continue
        seen[k] = seen.get(k, 0) + 1
        candidates.append(s)
    if not candidates:
        return wire_copy(stories, "no usable stories in the window")
    prompt = json.dumps({
        "edition": edition,
        "edition_brief": focus,
        "date": date_label,
        "candidates": [{"id": s.id, "channel": s.channel, "tier": s.tier, "title": s.title, "summary": s.summary[:400],
                        "source": s.source, "region": s.region, "priority": priority_of(s, priorities)}
                       for s in candidates],
        "market_facts": market_facts,
        "upcoming_events": [{"name": e["name"], "in_days": e["days_away"], "why": e["why"]} for e in events],
        "on_the_calendar_next": [{"what": c["title"], "meaning": c["plain"]} for c in (calendar or [])],
    }, ensure_ascii=False)

    errors: list[str] = []
    editors = _editors(key, writers or [])
    for i, (label, call) in enumerate(editors * 2):      # two passes: "overloaded" is usually brief
        if i == len(editors):
            time.sleep(RETRY_PAUSE_S)
        try:
            raw = json.loads(_strip_fences(call(prompt)))
            if not isinstance(raw, dict):
                raise ValueError("model did not return a JSON object")
            copy = ground(raw, candidates, market_dirs, sensitive)
            if len(copy["stories"]) < min(3, len(candidates)):
                raise ValueError(f"only {len(copy['stories'])} usable stories")
            copy["writer"] = label
            copy["writer_note"] = ""
            copy["editor_attempts"] = errors + [f"{label}: ok"]     # the run log shows who failed first
            return copy
        except Exception as exc:
            # never str(exc): httpx errors embed the request URL, which carries the API key
            status = getattr(getattr(exc, "response", None), "status_code", "")
            detail = str(exc) if isinstance(exc, (EditorError, claude_editor.ClaudeStop)) else status
            errors.append(f"{label}: {type(exc).__name__} {detail}".strip())
    return wire_copy(stories, "AI editor unavailable: " + "; ".join(errors)[-300:])
