"""Looks up every real thing a video's pictures will show before anything is drawn (K, Dec 14: "this is basic for
any topic").

After the fact check, the free models list the real, specific things in the scene descriptions: logos, emblems,
badges, flags, uniforms, insignia, landmarks, buildings, vehicles, products. Each one is looked up on Wikipedia and
on its official website (found through Wikidata), and every scene description is rewritten with the real look
(colours, parts, layout). Nothing is guessed:

- A logo or emblem (official artwork) is never drawn by the picture maker. It is shown only from an official file
  in videobot/assets/official/ (see emblems.py), unchanged; with no official file it is left out of the pictures.
- Anything whose look couldn't be confirmed is left out of the pictures, or shown plainly without the detail.

Uses only free services (Gemini's free tier, then Cloudflare's free model), never the Claude plan. If it can't run,
ScriptError stops the video, like the fact check.
"""
from __future__ import annotations

import html
import re
from typing import Literal

import requests
from pydantic import BaseModel, Field

from . import config, emblems
from .script_writer import Script, ScriptError

KINDS = Literal["logo", "emblem", "badge", "flag", "uniform", "insignia", "landmark", "building", "vehicle",
                "product", "other"]
ARTWORK = {"logo", "emblem", "badge", "insignia"}  # official artwork: shown only from an official file
MAX_THINGS = 6
SITE_CHARS = 6000
WIKIDATA = "https://www.wikidata.org/w/api.php"


class Thing(BaseModel):
    name: str = Field(description="The real thing's proper name, for example \"World Trefoil\", \"Flag of India\", "
                                  "\"1910s Girl Guides uniform (UK)\", \"Crystal Palace (London)\".")
    kind: KINDS
    scenes: list[int] = Field(description="The scene numbers (from 1) whose descriptions show it.")
    search: str = Field(description="A short Wikipedia search that finds it.")


class Things(BaseModel):
    things: list[Thing]


class Look(BaseModel):
    name: str
    look: str = Field(description="Exactly how it looks according to the evidence (colours, parts, layout), or "
                                  "empty if the evidence doesn't say.")
    source: str = Field(default="", description="The page or site the look comes from.")
    shown: bool = Field(description="False when it was left out of the pictures (artwork with no official file, "
                                    "or a look the evidence doesn't confirm).")


class Looked(BaseModel):
    looks: list[Look]
    visuals: list[str] = Field(description="Every scene's description, rewritten, one per scene in the same order.")


LAST_LOOKS: list[Look] = []
LAST_KINDS: dict[str, str] = {}


def _official_site(title: str) -> str:
    """The official website of a Wikipedia page's subject (Wikidata P856), or ""."""
    from .fact_check import _wiki
    try:
        data = _wiki({"action": "query", "titles": title, "prop": "pageprops", "redirects": 1})
        item = next((p.get("pageprops", {}).get("wikibase_item") for p in data.get("query", {}).get("pages", {}).values()), "")
        if not item:
            return ""
        r = requests.get(WIKIDATA, params={"action": "wbgetclaims", "entity": item, "property": "P856",
                                           "format": "json"}, headers={"User-Agent": "videobot-lookup/1.0"}, timeout=20)
        claims = r.json().get("claims", {}).get("P856", [])
        return claims[0]["mainsnak"]["datavalue"]["value"] if claims else ""
    except Exception as e:
        print(f"Official site for {title!r}: not found ({str(e)[:100]})")
        return ""


def _page_text(url: str) -> str:
    """The readable words of a web page (no scripts or menus)."""
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (videobot visual lookup)"}, timeout=20)
        r.raise_for_status()
    except Exception as e:
        print(f"Official site {url}: couldn't read it ({str(e)[:100]})")
        return ""
    text = re.sub(r"(?is)<(script|style|nav|header|footer|noscript)\b.*?</\1>", " ", r.text)
    alts = " ".join(re.findall(r'(?i)alt="([^"]{4,120})"', text))  # picture descriptions say how things look
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", f"{text} {alts}").strip()[:SITE_CHARS]


def evidence(things: list[Thing]) -> dict[str, str]:
    """{source title: text} from Wikipedia and each thing's official website."""
    from .fact_check import wikipedia
    pages: dict[str, str] = {}
    for t in things:
        found = wikipedia([t.search or t.name])
        pages.update(found)
        for title in list(found)[:1]:
            site = _official_site(title)
            if site and site not in pages:
                text = _page_text(site)
                if text:
                    pages[f"Official website of {title}: {site}"] = text
    return pages


def check_looks(script: Script, topic: str, instructions: str = "") -> Script:
    """The script with every scene description matching how the real things look (see the module notes)."""
    from .fact_check import _ask
    LAST_LOOKS.clear()
    LAST_KINDS.clear()
    n = len(script.scenes)
    if not n:
        return script
    if not (config.GEMINI_API_KEY or (config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN)):
        raise ScriptError("I couldn't check how the real things in the pictures look (no free checker is set up), "
                          "so I didn't make the video.")
    scenes = "\n".join(f"{i + 1}. {s.visual}" for i, s in enumerate(script.scenes))
    try:
        found = _ask(f"""These are the picture descriptions of a YouTube Shorts video about: {topic}
{scenes}

List the REAL, SPECIFIC things they show whose true look matters: logos, emblems, badges, flags, uniforms,
insignia, landmarks, named buildings, vehicles, products. Skip ordinary things (a tent, a table, a campfire,
a generic girl or boy) and imaginary ones. Return an empty list if there are none.""", Things)
        things = found.things[:MAX_THINGS]
        if not things:
            print("Visual lookup: no real things to look up")
            return script
        LAST_KINDS.update({t.name: t.kind for t in things})
        pages = evidence(things)
        from .script_writer import _reference
        notes = _reference(topic, instructions).strip()
        if notes:  # the checked reference notes (for example uniforms by year) count as evidence too
            pages["Checked reference notes"] = notes
        files = emblems.official_files()
        artwork = "\n".join(f"- {f['name']}: {f.get('description', '')} (official file available; shown by writing a "
                            f"close-up of the {f['keywords'][0]} with \"no people\")" for f in files) or "- none"
        listed = "\n".join(f"- {t.name} ({t.kind}), scenes {t.scenes}" for t in things)
        page_text = "\n\n".join(f"=== {k} ===\n{v[:9000 if k.startswith('Checked') else 6000]}" for k, v in pages.items()) or "(nothing found)"
        out = _ask(f"""You make sure a YouTube Shorts video shows real things EXACTLY as they really look.
Topic: {topic}. Creator's wishes: {instructions or "none"}

REAL THINGS IN THE PICTURES:
{listed}

EVIDENCE (Wikipedia and official websites; trust it over your memory):
{page_text}

OFFICIAL ARTWORK FILES THE VIDEO CAN USE (logos and emblems are shown only from these, unchanged):
{artwork}

THE SCENE DESCRIPTIONS:
{scenes}

Rewrite every scene description so that:
1. Each real thing is described exactly as the evidence says it looks (colours, parts, layout, era). Keep it
   short and concrete, for a picture maker.
2. LOGOS, EMBLEMS, BADGES AND INSIGNIA ARE NEVER DRAWN: an official mark is official artwork that must not be
   redrawn or changed. If it has an official file above, keep its scene as a close-up of it with no people in it
   (write "no people"). Otherwise take it out of the picture completely (no badge, no logo, plain flag cloth only
   if the flag itself isn't confirmed), and say what the picture shows instead.
3. Anything whose look the evidence doesn't confirm is shown plainly, without invented details, or left out.
4. Keep everything else (people, ages, skin and hair, places, actions, camera) word for word.
Return exactly {n} descriptions in scene order, and one entry in looks for every real thing.""", Looked,
                   lambda o: "" if len(o.visuals) == n else f"it had {len(o.visuals)} descriptions instead of {n}")
    except Exception as e:
        raise ScriptError(f"I couldn't check how the real things in the pictures look ({str(e)[:200]}), so I didn't "
                          "make the video. Please try again in a few minutes.")
    LAST_LOOKS.extend(out.looks)
    print(f"Visual lookup ({', '.join(pages) or 'no pages'}):")
    for lk in out.looks:
        print(f"  - {lk.name}: {'shown' if lk.shown else 'LEFT OUT'}; {lk.look[:160]} ({lk.source})")
    # A safety net under the model: marks are never left in a scene with people (Dec 14 live check: the model
    # kept the trefoil on a Guide's neckerchief and on a flag).
    # And a close-up of a mark that has an official file stays exactly as written (the same check dropped the
    # trefoil from every close-up once), so the official logo is shown there.
    def final(v: str, sc) -> str:
        return sc.visual if emblems.close_up(sc.visual) else emblems.strip_marks(v.strip() or sc.visual)

    return script.model_copy(update={"scenes": [sc.model_copy(update={"visual": final(v, sc)})
                                                for v, sc in zip(out.visuals, script.scenes)]})


def left_out() -> list[str]:
    """Names of real things the last check left out of the pictures (to tell the creator)."""
    return [lk.name for lk in LAST_LOOKS
            if not lk.shown and LAST_KINDS.get(lk.name, "logo") in ARTWORK | {"flag"}]
