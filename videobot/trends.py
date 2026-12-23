"""What people are searching for right now, so Brain videos pick topics and titles that get found.

Two free sources, no sign-in or key needed:
- Google Trends "Trending now" (the public RSS feed): the searches rising fastest today in India, the US
  and the UK.
- YouTube search suggestions (the words that pop up as you type in YouTube's search box): what people
  actually type about a topic, most-searched first.

A free AI (Gemini, then Cloudflare; never the Claude plan) links today's trends to brain and mind
science, for example "daylight saving time" -> "What losing one hour of sleep does to your brain".
Everything here is best-effort: if Google doesn't answer, videos are made exactly as before.
"""
from __future__ import annotations

import html
import json
import re
import time

from pydantic import BaseModel, Field

# K (15 Dec 2026): look well beyond India, the US and the UK. English-speaking countries, since the videos are in English.
GEOS = {"IN": "India", "US": "the US", "GB": "the UK", "CA": "Canada", "AU": "Australia", "IE": "Ireland",
        "NZ": "New Zealand", "SG": "Singapore", "PH": "the Philippines", "ZA": "South Africa", "NG": "Nigeria",
        "MY": "Malaysia", "KE": "Kenya", "AE": "the UAE", "PK": "Pakistan"}
COUNTRY_WORDS = {"india": "IN", "us": "US", "usa": "US", "america": "US", "uk": "GB", "britain": "GB",
                 "england": "GB", "canada": "CA", "australia": "AU", "ireland": "IE", "new zealand": "NZ",
                 "singapore": "SG", "philippines": "PH", "south africa": "ZA", "nigeria": "NG", "malaysia": "MY",
                 "kenya": "KE", "uae": "AE", "dubai": "AE", "pakistan": "PK", "germany": "DE", "france": "FR",
                 "japan": "JP", "brazil": "BR", "mexico": "MX", "indonesia": "ID", "spain": "ES", "italy": "IT"}
OTHER_GEOS = {"DE": "Germany", "FR": "France", "JP": "Japan", "BR": "Brazil", "MX": "Mexico", "ID": "Indonesia",
              "ES": "Spain", "IT": "Italy"}


def geos_in(text: str) -> list[str]:
    """Countries named in a message, as Google Trends codes (for "only Japan" or "also Germany")."""
    low = f" {text.lower()} "
    return [code for word, code in COUNTRY_WORDS.items() if re.search(rf"\b{re.escape(word)}\b", low)]
RSS = "https://trends.google.com/trending/rss?geo={geo}"
SUGGEST = "https://suggestqueries.google.com/complete/search"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
# What people type when they want brain and mind videos: their suggestions show what's popular right now.
BRAIN_SEEDS = ["why does my brain", "brain facts", "psychology facts", "why do we", "why do i feel",
               "why do i always", "why can't i stop", "why do people", "how to train your brain"]
MIN_SCORE = 8  # raised from 7 on 15 Dec 2026 (off-topic trend videos got 2 to 14 views); out of 10: how strong and honest the link between a trend and a brain video must be

LAST: dict = {}  # what the last lookups found, for the logs and the tests


def _get(url: str, params: dict | None = None, timeout: int = 20) -> bytes:
    import requests
    r = requests.get(url, params=params, headers={"User-Agent": UA, "Accept-Language": "en"}, timeout=timeout)
    r.raise_for_status()
    return r.content


def parse_rss(xml: str, geo: str = "") -> list[dict]:
    """The trending searches in a Google Trends RSS feed: term, rough search count and news headlines."""
    out = []
    for item in re.findall(r"<item>(.*?)</item>", xml, re.S):
        def tag(name, text=item):
            m = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
            return html.unescape(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S)).strip() if m else ""
        term = tag("title")
        if not term:
            continue
        news = [tag("ht:news_item_title", n) for n in re.findall(r"<ht:news_item>(.*?)</ht:news_item>", item, re.S)]
        out.append({"term": term, "traffic": tag("ht:approx_traffic"), "geo": geo, "news": [n for n in news if n][:2]})
    return out


def trending_now(geos=tuple(GEOS)) -> list[dict]:
    """Today's fastest-rising Google searches in each country (empty if Google doesn't answer).
    Each country's top terms are interleaved, so every country gets a fair share of the list."""
    per = []
    for geo in geos:
        try:
            per.append(parse_rss(_get(RSS.format(geo=geo)).decode("utf-8", "replace"), geo))
        except Exception as e:
            print(f"Google Trends ({geo}) didn't answer: {str(e)[:150]}")
    out, seen = [], set()
    for rank in range(max((len(p) for p in per), default=0)):
        for p in per:
            if rank < len(p) and p[rank]["term"].lower() not in seen:
                seen.add(p[rank]["term"].lower())
                out.append(p[rank])
    print(f"Google Trends: {len(out)} trending searches from {len(per)} of {len(list(geos))} countries")
    return out


def parse_suggest(raw: bytes) -> list[str]:
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
        return [s for s in data[1] if isinstance(s, str)]
    except Exception:
        return []


def suggestions(query: str, country: str = "IN") -> list[str]:
    """What people type into YouTube search starting with these words, most-searched first."""
    try:
        return parse_suggest(_get(SUGGEST, {"client": "firefox", "ds": "yt", "hl": "en", "gl": country,
                                            "q": query}))
    except Exception as e:
        print(f"YouTube suggestions didn't answer: {str(e)[:150]}")
        return []


COMMON = {"why", "how", "what", "when", "who", "does", "do", "did", "the", "and", "for", "you", "your", "our",
          "are", "can", "brain", "brains", "mind", "human", "humans", "people", "body", "with", "this", "that"}


def _words(text: str) -> set[str]:
    """The words that say what a search is about ("why your brain hates saving money" -> hates, saving, money)."""
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2 and w not in COMMON}


def _matches(search: str, key: set[str]) -> bool:
    """A search fits the topic when it shares most of the topic's own words (not just "why your brain")."""
    return not key or len(_words(search) & key) >= max(1, round(len(key) * 0.6))


def _stem(word: str) -> str:
    if word.endswith("ies") and len(word) > 5:
        return word[:-3] + "y"
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 4:
            return word[: -len(end)]
    return word


def already_made(idea: str, made: list[str]) -> bool:
    """True when an idea is a video already made, even in other words: "Why your brain feels foggy when you
    are exhausted" is the same video as "Why Your Brain Feels Foggy" (K, 19 Dec 2026: no repeats)."""
    words = {_stem(w) for w in _words(idea)}
    for title in made:
        key = {_stem(w) for w in _words(re.sub(r"\|.*", "", title))}
        if key and len(words & key) >= max(1, round(len(key) * 0.6)) and len(key & words) * 2 >= len(key | words) - 1:
            return True
    return False


# Words in a search that don't say what it is about ("psychology facts about dreams" is about dreams).
VAGUE = {"psychology", "psychological", "fact", "facts", "about", "feel", "feels", "feeling", "science", "video",
         "videos", "shorts", "always", "really", "after", "before", "when", "from", "have", "has", "get", "make",
         "makes", "just", "not", "its", "me", "myself", "hindi", "english",
         "telugu", "tamil", "malayalam", "kannada", "marathi", "bengali", "urdu", "channel", "book"}
TOO_WIDE = {"love"}  # one word that fits very different videos ("Why Your Eyes Love Things That Match")


def covered(search: str, made: list[str]) -> bool:
    """True when a video already made is about everything this search asks, so it can't lead to a repeat:
    "psychology facts about dreams" is covered by "Why You Forget Your Dreams So Fast"."""
    subject = {_stem(w) for w in _words(search) - VAGUE}
    return bool(subject - TOO_WIDE) and any(subject <= {_stem(w) for w in _words(title)} for title in made)


def search_hints(topic: str, limit: int = 8) -> list[str]:
    """Real YouTube searches that match this topic, so the title and hashtags use the words people type."""
    topic = re.sub(r"[^\w\s']", " ", (topic or "").split("\n")[0]).strip()
    if not topic:
        return []
    key = _words(topic)
    queries = [topic.lower(), " ".join(topic.lower().split()[:4])]
    found: list[str] = []
    for q in dict.fromkeys(queries):
        for country in ("IN", "US"):
            for s in suggestions(q, country):
                if s not in found and _matches(s, key):
                    found.append(s)
        time.sleep(0.3)
    LAST["hints"] = found[:limit]
    return found[:limit]


def prompt_note(hints: list[str]) -> str:
    """The part of the script prompt that tells the writer what people search for."""
    if not hints:
        return ""
    return ("What people type into YouTube search about this topic right now (most-searched first): "
            + "; ".join(f'"{h}"' for h in hints) + ".\n"
            "Let the title use the key words of the closest search (so people find it), but keep the title short, "
            "clean and curious as the title rules say: plain words beat an exact search phrase. Put 2 or 3 of "
            "their key words in the hashtags, ONLY when they honestly fit this video. The facts and the story "
            "always come first: never add a claim, promise or topic just to match a search.\n")


class TrendIdea(BaseModel):
    trend: str = Field(description="The trending search, exactly as listed.")
    idea: str = Field(description="The Brain video idea: an evergreen brain or mind science question, under 12 words, in English.")
    why: str = Field(description="One short sentence on how the trend links to the idea.")
    score: int = Field(description="1 to 10: how strong, natural and honest the link is, and how likely viewers are to click.")


class TrendIdeas(BaseModel):
    ideas: list[TrendIdea] = Field(description="Up to 6 ideas, best first. Empty only if nothing in either list fits.")


class Repeats(BaseModel):
    repeats: list[int] = Field(description="The numbers of the new ideas that repeat a video already made. Empty if none do.")


def drop_repeats(ideas: list[TrendIdea], made: list[str]) -> list[TrendIdea]:
    """A second look by the free AI, for repeats that share no words with the video already made ("why your
    brain hallucinates worlds while you sleep" and a video about dreams). If no AI answers, nothing is dropped."""
    if not ideas or not made:
        return ideas
    prompt = f"""A YouTube channel must never offer a video idea on a subject it already made a video about.

Videos already made:
{chr(10).join("- " + m for m in made)}

New ideas:
{chr(10).join(f"{n}. {i.idea} (from the search: {i.trend})" for n, i in enumerate(ideas, 1))}

Give the numbers of the new ideas that repeat a video already made: the same subject, even in other words or
from another angle (dreams and "worlds you see while asleep" are the same subject). Two videos that only share
a broad area (both about memory, both about sleep) are not repeats if they answer clearly different questions.
"""
    try:
        bad = set(_ask(prompt, Repeats).repeats)
    except Exception as e:
        print(f"Repeat check: {e}")
        return ideas
    for n in sorted(bad & set(range(1, len(ideas) + 1))):
        print(f"Already made, so not offered: {ideas[n - 1].idea}")
    return [i for n, i in enumerate(ideas, 1) if n not in bad]


def _ideas_prompt(trends: list[dict], searches: list[str], avoid: list[str]) -> str:
    lines = [f"- {t['term']} ({GEOS.get(t['geo'], t['geo'])}, {t['traffic'] or '?'} searches)"
             + (f": {' / '.join(t['news'])}" if t["news"] else "") for t in trends]
    return f"""You find video ideas for a YouTube Shorts channel about the brain and the mind (brain facts,
psychology, sleep, memory, emotions, habits, senses, stress, learning, how the body and mind work).

These searches are trending on Google today:
{chr(10).join(lines) or "(none)"}

People are also typing these into YouTube search right now:
{chr(10).join("- " + s for s in searches) or "(none)"}

Pick up to 6 searches from EITHER list above that link NATURALLY to brain or mind science, and turn each into
one video idea (put the search, exactly as listed, in "trend"): an evergreen science question people would click while the trend is hot. Examples:
- "daylight saving time" -> "What losing one hour of sleep does to your brain"
- a big football final -> "Why your brain feels other people's wins and losses"
- "exam results" -> "Why your brain goes blank in an exam"

Rules:
- The idea must be about well-established brain or mind science that is true whatever happens in the news.
  It must not depend on a news fact, a rumour, or what a real person said or did.
- Skip deaths, accidents, disasters, crimes, war, illness outbreaks, politics, elections, religion and
  anything sad or scary about real people. No medical advice. No maths puzzles.
- No stereotypes about gender, race, religion, caste, region, nationality, age, body or disability.
- No idea already made, not even in other words (a different question in the same broad area is fine): {"; ".join(avoid) or "(none yet)"}.
- What wins on this channel: an everyday feeling the viewer has had themselves, or a famous myth, about
  THEIR OWN brain, body or mind, worded to "you" (for example "Why your brain goes blank in an exam").
  The idea is never the trend itself: "Geminid meteor shower" or "saving money" is not a brain video.
- The YouTube searches are already about the brain, so they almost always give at least one good idea:
  if no Google trend fits, use them.
- If nothing links naturally, return an empty list. A weak link is worse than none (score it 6 or less).
"""


def _ask(prompt: str, schema: type[BaseModel] = TrendIdeas):
    """A free AI only: Gemini first (Cloudflare's free allowance is kept for pictures), then Cloudflare."""
    from . import config
    from .script_writer import cloudflare_ask, gemini_ask
    errors = []
    for name, fn, ok in (("Gemini", gemini_ask, config.GEMINI_API_KEY),
                         ("Cloudflare", cloudflare_ask, config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN)):
        if not ok:
            continue
        try:
            return fn(prompt, schema, temperature=0.4)
        except Exception as e:
            errors.append(f"{name}: {str(e)[:150]}")
    raise RuntimeError("No free AI could answer (" + "; ".join(errors or ["none set up"]) + ")")


PERSONAL = {"you", "your", "you're", "we", "our", "brain", "brains", "mind", "minds"}


def about_you(idea: str) -> bool:
    """Brain videos that won views talk about the viewer's own brain, body or mind."""
    return bool(set(re.findall(r"[a-z']+", idea.lower())) & PERSONAL)


def brain_ideas(avoid: list[str] | None = None, limit: int = 3, geos=None) -> list[TrendIdea]:
    """Brain video ideas linked to today's Google trends or to what people search on YouTube right now,
    best first (empty if there is no good link). `avoid` lists the videos already made: their subjects are never
    offered again (K, 21 Dec 2026)."""
    made = [a for a in avoid or [] if a.strip()]
    trends = trending_now(tuple(geos) if geos else tuple(GEOS))
    searches: list[str] = []
    for seed in BRAIN_SEEDS:
        searches += [s for s in suggestions(seed) if s not in searches]
    LAST.update(trends=trends, searches=searches)
    if not trends and not searches:
        return []
    # Searches about a video already made are taken out first, so the AI spends its ideas on new subjects.
    old = [q for q in searches + [t["term"] for t in trends] if covered(q, made)]
    if old:
        print("Searches skipped, already made: " + "; ".join(old))
    trends = [t for t in trends if t["term"] not in old]
    # "psychology facts in telugu" names no subject, so it can't give an idea: leave the room for ones that do.
    searches = [q for q in searches if q not in old and _words(q) - VAGUE]
    if not trends and not searches:
        return []
    try:
        ideas = _ask(_ideas_prompt(trends[:150], searches[:60], made)).ideas
        if not ideas and searches:  # a long list of made videos can make the AI too careful: ask once more
            ideas = _ask(_ideas_prompt([], searches[:60], made) + "\nThese searches were already checked against the "
                         "videos made, so at least 3 of them can become a new idea. Give those.\n").ideas
    except Exception as e:
        print(f"Trend ideas: {e}")
        return []
    print("Trend ideas from the AI: " + ("; ".join(f"{i.trend} -> {i.idea} ({i.score})" for i in ideas) or "none"))
    known = {t["term"].lower() for t in trends} | {q.lower() for q in searches}
    good = [i for i in ideas if i.score >= MIN_SCORE and i.trend.lower() in known
            and i.idea.strip() and not already_made(i.idea, made) and about_you(i.idea)]
    good.sort(key=lambda i: -i.score)
    good = drop_repeats(good, made)
    LAST["ideas"] = good
    print("Trend ideas: " + ("; ".join(f"{i.trend} -> {i.idea} ({i.score})" for i in good) or "none today"))
    return good[:limit]


def where(trend: str) -> str:
    """ "India" etc.: where a trend from the last lookup was trending."""
    for t in LAST.get("trends", []):
        if t["term"].lower() == trend.lower():
            return GEOS.get(t["geo"]) or OTHER_GEOS.get(t["geo"], t["geo"])
    return ""


def is_youtube_search(trend: str) -> bool:
    return trend.lower() in {q.lower() for q in LAST.get("searches", [])} and not where(trend)
