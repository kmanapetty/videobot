"""Checks every claim in a script before the video is made, using only free services.

1. Gemini (free tier) lists the script's claims and what to look up for each.
2. Wikipedia (free, no key) provides the evidence.
3. Gemini (or Cloudflare's free model when Gemini is busy) compares each claim with the evidence and fixes what is false, disputed, misleading or unverified.

No video is made without this check: if it can't run, ScriptError stops the video.
"""
from __future__ import annotations

import json
import re
import time
from typing import Literal

import requests
from pydantic import BaseModel, Field

from . import config
from .script_writer import Scene, Script, ScriptError, _reference, cloudflare_ask, gemini_ask

WIKI = "https://en.wikipedia.org/w/api.php"
HEADERS = {"User-Agent": "videobot-factcheck/1.0 (YouTube Shorts script checker)"}
MAX_PAGES = 8
PAGE_CHARS = 7000
EVIDENCE_CHARS = 50000  # all pages together, so the free models (Cloudflare reads about 24k tokens) can read them


class Lookup(BaseModel):
    claim: str = Field(description="One factual claim the script makes or implies, in English.")
    searches: list[str] = Field(description="1 or 2 short Wikipedia searches (English) that would confirm or "
                                            "refute it, for example a person, event or concept name.")


class Lookups(BaseModel):
    claims: list[Lookup]


class Claim(BaseModel):
    claim: str = Field(description="The claim, in English.")
    verdict: Literal["true", "false", "disputed", "misleading", "unverified", "storytelling"] = Field(
        description="true: the evidence supports it. false: the evidence contradicts it. disputed: sources "
                    "disagree. misleading: true words but a wrong impression. unverified: the evidence doesn't "
                    "cover it. storytelling: clearly a dramatised moment, not a factual claim.")
    source: str = Field(default="", description="The Wikipedia page title that supports the verdict (or 'reference "
                                                "notes' when the checked notes above support it), or empty.")
    fix: str = Field(default="", description="For false, disputed, misleading or unverified claims: what the "
                                             "script now says instead.")


class CheckedScript(BaseModel):
    claims: list[Claim]
    title: str
    hook: str
    description: str
    narrations: list[str] = Field(description="Every scene's narration, corrected, one per scene in the same order.")
    visuals: list[str] = Field(description="Every scene's visual, one per scene in the same order. Copy each one "
                                           "exactly unless it shows something false.")


LAST_FACT_CHECK: list[Claim] = []

PUZZLE_NOTE = """
4. This is a PUZZLE video (a riddle, trick question or memory test). The puzzle itself, its question, its
   answer and the countdown lines are a game, not factual claims: keep them word for word (verdict
   storytelling). Check only the facts about the brain and any study it names. Never reveal the answer
   before the reveal scene."""


def _script_json(script: Script) -> str:
    return json.dumps({"title": script.title, "hook": script.hook, "description": script.description,
                       "scenes": [{"narration": s.narration, "visual": s.visual} for s in script.scenes]},
                      ensure_ascii=False, indent=1)


def _ask(prompt: str, schema, check=None):
    """Gemini, then Cloudflare's free model, with patient retries because the free tiers are sometimes busy.
    `check(answer)` returns what is wrong with an answer (or "" if it is fine); a wrong answer is retried,
    with the problem pointed out, on the other model."""
    last = None
    note = ""
    for wait in (0, 20, 60, 120, 240):
        time.sleep(wait)
        for name, fn in (("Gemini", gemini_ask), ("Cloudflare", cloudflare_ask)):
            try:
                out = fn(prompt + note, schema, temperature=0.2)
            except ScriptError as e:
                print(f"{name} fact check failed: {str(e)[:150]}")
                last = e
                continue
            problem = check(out) if check else ""
            if not problem:
                return out
            print(f"{name} fact check answer was incomplete: {problem}")
            last = ScriptError(f"the fact check returned an incomplete answer ({problem})")
            note = f"\n\nIMPORTANT: a previous answer was rejected because {problem}. Follow the format exactly."
    raise last


def _short(claim: str) -> str:
    """A claim's main words, short enough to search Wikipedia with."""
    words = re.sub(r"[^\w\s-]", " ", re.sub(r"[’']s\b", "", claim)).split()
    skip = {"the", "a", "an", "is", "are", "was", "were", "your", "you", "it", "its", "of", "to", "and", "that",
            "about", "around", "when", "while", "this", "they", "their", "can", "does", "do", "be", "by", "in", "on"}
    return " ".join(w for w in words if w.lower() not in skip)[:80]


def _wiki(params: dict) -> dict:
    """One polite Wikipedia request: spaced out, and waits and retries when Wikipedia is busy."""
    for wait in (5, 15, 30, 60, None):
        time.sleep(1)
        r = requests.get(WIKI, params={**params, "format": "json"}, headers=HEADERS, timeout=20)
        busy = r.status_code in (429, 503)
        if not busy:
            r.raise_for_status()
            data = r.json()
            if "error" not in data:
                return data
            busy = True  # an API error (for example "too busy"): wait and try again
        if wait is None:
            raise ScriptError(f"Wikipedia is busy right now ({r.status_code})")
        retry = r.headers.get("Retry-After", "")
        time.sleep(min(120, int(retry)) if retry.isdigit() else wait)
    return {}


def relevant(search: str, title: str, text: str) -> bool:
    """Whether a page is really about the search: at least half its main words appear in the page's title or
    opening. (On Dec 14 a search for the Guide trefoil returned "Brussels Town Hall", and the check passed
    against it.)"""
    words = {w.lower() for w in _short(search).split() if len(w) >= 4 and w.lower() not in _VAGUE}
    if not words:
        return True
    head = f"{title} {text[:3000]}".lower()
    return sum(1 for w in words if re.search(rf"\b{re.escape(w)}", head)) * 2 >= len(words)


_VAGUE = {"what", "why", "how", "who", "which", "where", "stand", "stands", "really", "with", "from", "into",
          "first", "made", "make", "means", "mean", "meaning", "today", "story", "history", "behind", "there"}


def wikipedia(searches: list[str]) -> dict[str, str]:
    """Plain text of the best Wikipedia page for each search: {title: text}. One request per search."""
    pages: dict[str, str] = {}
    for q in searches:
        data = _wiki({"action": "query", "generator": "search", "gsrsearch": q, "gsrlimit": 1,
                      "prop": "extracts", "explaintext": 1, "redirects": 1})
        if not data.get("query"):  # nothing found: try again with plain words only
            plain = " ".join(re.sub(r"[^\w\s-]", " ", q).split()[:5])
            if plain and plain != q:
                data = _wiki({"action": "query", "generator": "search", "gsrsearch": plain, "gsrlimit": 1,
                              "prop": "extracts", "explaintext": 1, "redirects": 1})
        print(f"Wikipedia search {q!r}: {[p.get('title') for p in data.get('query', {}).get('pages', {}).values()]}")
        for page in data.get("query", {}).get("pages", {}).values():
            text = (page.get("extract") or "").strip()
            if text and not relevant(q, page.get("title", ""), text):
                print(f"  (skipped {page.get('title')!r}: it isn't about {q!r})")
                continue
            if text and page.get("title") not in pages:
                pages[page["title"]] = text[:PAGE_CHARS]
        if len(pages) >= MAX_PAGES:
            break
    return pages


def _cited(source: str, pages: dict[str, str]) -> bool:
    """Whether a verdict names one of the pages that were read (or the checked reference notes)."""
    src = (source or "").lower()
    return bool(src) and (any(t.lower() in src or src in t.lower() for t in pages) or "reference" in src
                          or "notes" in src)


def fact_check(script: Script, topic: str, instructions: str = "", language: str = "English") -> Script:
    LAST_FACT_CHECK.clear()
    if not script.scenes:
        raise ScriptError("The script has no scenes.")
    if not (config.GEMINI_API_KEY or (config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN)):
        raise ScriptError("I couldn't fact-check the script (no free checker is set up), so I didn't make the video.")
    enough = min(3, max(1, len(script.scenes) // 2))
    short_lists = []

    def too_few(out: Lookups) -> str:
        """A short list is asked for again once. A simple Morse script can really hold only 1 or 2 facts (Dec 27:
        the R Short was never made because of this), so a second short list is believed; an empty one never is.
        Every claim in the script is still judged against Wikipedia below."""
        if len(out.claims) >= enough or (out.claims and short_lists):
            return ""
        if out.claims:
            short_lists.append(out)
        return f"it listed only {len(out.claims)} claims; list every one"

    try:
        found = _ask(f"""List every factual claim this YouTube Shorts script makes OR IMPLIES: names, dates,
places, numbers, who did what, how a story ended, and words like "crashed", "secretly", "first", "only",
"hundreds", "everyone". Skip pure feelings and the subscribe line. For each, give 1 or 2 Wikipedia searches.
Topic: {topic}

{_script_json(script)}""", Lookups, too_few)
        searches = []
        for c in found.claims:  # a claim with no searches is looked up by its own words
            searches += [q.strip() for q in c.searches[:2] if q.strip()] or [_short(c.claim)]
        searches = [q for q in dict.fromkeys(searches) if q][:MAX_PAGES]
        if len(searches) < 3 and _short(topic):  # the topic's own words, not a whole question (Dec 14)
            searches.append(_short(topic))
        pages = wikipedia(searches)
        if not pages:
            raise ScriptError("Wikipedia found nothing to check the script against")
        n = len(script.scenes)

        def judge(pages: dict[str, str]) -> CheckedScript:
            per_page = max(2000, EVIDENCE_CHARS // len(pages))
            evidence = "\n\n".join(f"=== Wikipedia: {t} ===\n{text[:per_page]}" for t, text in pages.items())
            prompt = f"""You are a strict fact-checker for a YouTube Shorts video. Topic: {topic}
{_reference(topic, instructions)}
EVIDENCE (Wikipedia pages; trust these over your memory):
{evidence}

THE SCRIPT (JSON):
{_script_json(script)}

1. Judge every factual claim the script makes or implies against the evidence.
2. Fix every false, disputed, misleading or unverified claim, changing as few words as possible:
   - A number or detail that sources disagree on, or that the evidence doesn't confirm: leave it out
     ("a group of girls", not "hundreds"). A well-known general fact may stay only if the evidence agrees.
   - A wrong impression is false too: if the answer was "no" or "something else", don't imply "yes".
   - Keep the story, the hook's energy, about the same number of words per narration, the subscribe line at
     the end, and the language ({language}).
   - Dramatised moments (what a character felt or did) are fine if they could have happened and the facts
     around them stay true. Don't give invented names to real but unnamed people.
3. Return the corrected title, hook, description, exactly {n} narrations and exactly {n} visuals in scene
   order (copy visuals exactly unless one shows something false). The hook must match scene 1's narration.{PUZZLE_NOTE if script.puzzle else ""}"""

            def problem(out: CheckedScript) -> str:
                if not out.claims:
                    return "it listed no claims"
                facts = [c for c in out.claims if c.verdict != "storytelling"]
                if facts and all(c.verdict == "true" for c in facts) and not any(_cited(c.source, pages) for c in facts) \
                        and not script.puzzle:
                    # Dec 18 (Part 12, left handshake): every fact called true, but no source named a page that was
                    # read, so the whole video was stopped. Ask again for the page titles before giving up.
                    return ("no claim's source named the EVIDENCE page it came from: write the exact page title, "
                            "like \"" + next(iter(pages)) + "\"")
                if len(out.narrations) != n:
                    if all(c.verdict in ("true", "storytelling") for c in out.claims):
                        return ""  # nothing to fix: the original narrations are kept
                    return f"it had {len(out.narrations)} narrations instead of exactly {n}"
                return ""

            out = _ask(prompt, CheckedScript, problem)
            if len(out.narrations) != n:  # every claim was true: keep the script as it was
                out.narrations = [sc.narration for sc in script.scenes]
            return out

        out = judge(pages)
        weak = [c.claim for c in out.claims if c.verdict == "unverified"]
        if len(weak) >= 2:  # the first pages missed: look each unchecked claim up by its own words, then judge again
            more = {t: x for t, x in wikipedia([_short(c) for c in weak][:6]).items() if t not in pages}
            if more:
                print(f"Fact check: {len(weak)} claims unchecked, looked up {len(more)} more pages")
                pages.update(more)
                out = judge(pages)
    except Exception as e:
        raise ScriptError(f"I couldn't fact-check the script ({str(e)[:200]}), so I didn't make the video. "
                          "Please try again in a few minutes.")
    facts = [c for c in out.claims if c.verdict != "storytelling"]
    # Every fact called true, yet none of them backed by a page that was read: nothing was really checked.
    if facts and all(c.verdict == "true" for c in facts) and not any(_cited(c.source, pages) for c in facts) \
            and not script.puzzle:
        raise ScriptError("I couldn't fact-check the script (the pages found didn't back up any of its facts), "
                          "so I didn't make the video. Please try again in a few minutes.")
    LAST_FACT_CHECK.extend(out.claims)
    bad = [c for c in out.claims if c.verdict in ("false", "disputed", "misleading", "unverified")]
    print(f"Fact check (Gemini + Wikipedia: {', '.join(pages)}): {len(out.claims)} claims, {len(bad)} fixed.")
    for c in bad:
        print(f"  - {c.verdict}: {c.claim} -> {c.fix} ({c.source})")
    visuals = out.visuals if len(out.visuals) == n else [sc.visual for sc in script.scenes]
    return script.model_copy(update={
        "title": out.title.strip() or script.title,
        "hook": out.hook.strip() or script.hook,
        "description": out.description.strip() or script.description,
        "scenes": [sc.model_copy(update={"narration": t.strip() or sc.narration, "visual": v.strip() or sc.visual})
                   for t, v, sc in zip(out.narrations, visuals, script.scenes)],
    })
