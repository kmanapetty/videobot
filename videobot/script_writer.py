"""Writes the Short's script and scene list with Claude (your Claude subscription), else Google Gemini."""
from __future__ import annotations

import json
import re

from typing import Literal

from pydantic import BaseModel, Field

from . import config


class Scene(BaseModel):
    narration: str = Field(description="What the voice says in this scene, in the requested language.")
    visual: str = Field(description="English description of the picture for this scene, for an AI image generator: the main character (with their look) doing a specific action, the setting, and the camera shot.")
    # Puzzle videos only (riddles, trick questions, memory tests). Story videos leave these empty.
    screen_text: str = Field(default="", description="Puzzle videos only: big text shown on screen in this scene (the question, a dare or the answer). Empty for story videos.")
    countdown: int = Field(default=0, description="Puzzle videos and Morse quiz scenes only: seconds of silent thinking time with a ticking timer after the narration (usually 5). 0 for story videos.")
    show_items: Literal["", "all", "missing", "answer"] = Field(default="", description="Memory tests only: show the objects grid (all), the grid with one missing (missing), or the grid with the missing one revealed (answer). Empty otherwise.")
    is_answer: bool = Field(default=False, description="Puzzle videos only: true for the scene that reveals the answer.")
    # Morse code videos only: the bot draws and plays the real code for these letters (see videobot/morse.py).
    morse: str = Field(default="", description="Morse code videos only: the letters, word or short message (at most 14 characters) shown on screen as Morse code and played as beeps after the narration. Empty otherwise.")
    morse_quiz: bool = Field(default=False, description="Morse code videos only: true hides the letters so viewers decode the beeps during a countdown; the next scene reveals the answer.")


class Script(BaseModel):

    title: str = Field(description="Short, clean, curious YouTube Shorts title in plain words, in the requested language, with no hashtags or emojis.")
    hook: str = Field(description="The first sentence, which grabs attention in the first 3 seconds.")
    character: str = Field(default="", description="The story's main character and their fixed look, in English (for example: a curious red fox cub with a blue scarf).")
    scenes: list[Scene]
    description: str = Field(default="", description="YouTube description: 2 or 3 short sentences that make people want to watch, then one friendly line inviting them to subscribe for more on this topic, in the requested language, no hashtags.")
    hashtags: list[str] = Field(default_factory=list, description="5 to 8 relevant, popular YouTube hashtags without the # sign, no spaces inside a hashtag. Include Shorts.")
    puzzle: Literal["", "riddle", "trick", "memory"] = Field(default="", description="Puzzle videos only: the kind of puzzle. Empty for story videos.")
    items: list[str] = Field(default_factory=list, description="Memory tests only: the 6 objects to memorize. Empty otherwise.")
    missing: str = Field(default="", description="Memory tests only: the object that disappears. Empty otherwise.")
    mood: Literal["warm", "energetic", "playful", "calm", "mysterious", "dramatic"] = Field(default="energetic", description="How the narrator should sound for this script. Pick energetic unless the topic clearly needs another: energetic (exciting, surprising facts, the usual choice), warm (friendly, heartfelt), energetic (exciting, fast facts, sports), playful (funny, kids, animals), calm (wellness, gentle explainers), mysterious (secrets, mind tricks, the unknown), dramatic (history, big stories, suspense).")


WORDS_PER_SECOND = {"English": 2.5}  # other languages: about 2.0 words a second


LAST_WRITER = ["?"]  # which AI wrote the most recent script, for the logs


class ScriptError(RuntimeError):
    pass


def _prompt(topic: str, seconds: int, n_scenes: int, language: str, style: str, instructions: str = "",
            hints: list[str] | None = None, channel: str = "") -> str:
    from .brain_playbook import prompt_note as brain_note
    from .trends import prompt_note
    wps = WORDS_PER_SECOND.get(language, 2.0)
    # Leave room for the short pauses between scenes, so the video stays under 60 seconds.
    words = int(max(10, seconds - n_scenes * 0.25 - 1.5) * wps)
    script_lang = (
        f"{language}, written in its native script (for Hindi use Devanagari)"
        if language != "English"
        else "English"
    )
    return f"""You are a top YouTube Shorts storyteller. Your Shorts get millions of views because they tell a
gripping little STORY, not a list of facts.

Topic: {topic}
{f"The creator also asked for this, and it comes first: {instructions}" + chr(10) if instructions else ""}{_reference(topic, instructions)}{prompt_note(hints or [])}
Write a voiceover of about {words} words in total (about {seconds} seconds read aloud), split into exactly
{n_scenes} scenes. Short scenes keep the video moving, so each scene is only 1 or 2 short spoken sentences.

Story rules:
- Pick ONE main character who lives the story, the one that tells THIS story best. It can be a person, an
  animal, an everyday object brought to life (a phone battery, a lunchbox, an alarm clock) or the topic itself
  (a volcano, sticky tape, the moon). A brain topic does NOT need a brain character: use a brain only when the
  story happens inside the head. "Why you get hangry" works better as a hungry kid, a grumpy bear or an empty
  lunchbox; "why we yawn" as a sleepy cat. Vary it from video to video.
  Put its fixed look in "character": English, 6 to 12 words, simple shape and colours only, for example
  "a cute cartoon brown bear cub with big round eyes". Always use the thing's natural,
  real-life colours (a brain is pinkish-grey, the moon is grey, a carrot is orange). Animals and objects get
  no shoes, clothes, hats or other accessories unless the story needs them. People, including babies, always
  wear simple, modest everyday clothes (for example "a baby in a yellow onesie"), named in "character".
- Scene 1 is the hook: a shocking fact, a bold claim or a burning question, said in under 10 words, that makes
  people stop scrolling. Put that sentence in "hook" too.
- Then a story arc: the character faces a problem or a mystery, things escalate with concrete, surprising
  details (real numbers, vivid comparisons), there is a twist or "aha" moment, and a satisfying payoff.
- If the title asks a question ("why...", "how..."), ANSWER IT plainly by the middle of the video, naming the
  real thing (for example "your hippocampus, the brain's memory maker, isn't finished until about age 3"),
  so the viewer learns the real answer, not only a metaphor for it.
- Stay on the title's question from start to end (K, Dec 17: the three-finger video drifted into the 1909
  Crystal Palace girls and the Guides' founding instead of explaining the sign). For a "what does it mean" or
  "why" topic, most scenes explain the meaning, piece by piece. Side history only if it directly answers it.
- When the topic is a sign, badge, symbol or gesture, several scenes show it clearly and correctly, and each
  part of it is explained (for the Scout sign: what each of the three fingers stands for, and why the thumb
  covers the little finger).
- Every scene adds something new: no two scenes with the same idea or the same image.
- Speak like a great storyteller talking to one friend: present tense, short punchy sentences, emotion,
  no filler ("In this video", "Did you know" only if it truly hooks), no lists.
- It is read aloud by a computer voice, and punctuation is how it shows excitement: use "!" on surprising
  lines, "?" on real questions, and a dash or "..." for a short pause right before a reveal. Mix very short
  lines with normal ones. Never sound like a textbook.
- No stock phrases that make every video sound the same ("Wait.", "Here's the crazy part", "Here's the
  twist", "Did you know", "Let that sink in"): find fresh words that fit this topic.
- Words that fit every viewer's life: "your family" or "the people who cared for you", not "your mum and
  dad"; don't assume anyone's family, home or body.
- No stereotypes. Don't build the video on a stereotype about gender, race, religion, caste, region,
  nationality, age, body or disability, and don't repeat one as the hook or a line, even to debunk it
  (no "boys do X, girls do Y", no pink for girls and blue for boys). If the topic is a myth about a group,
  lead with the surprising science and say the myth only briefly and neutrally. Show people as varied
  individuals, never as types. This goes for the title, hook, description and hashtags too.
  Colour never stands for a group: no pink for girls or blue for boys in scenes or props, and never
  split scenes into "his" and "her" sides. The character keeps its natural colour.
- If they want a series, you may name it, but never say it is "back" or mention earlier episodes,
  because you can't know what came before. Don't write a part or episode number yourself (the bot adds
  one only for Scout and Guide videos), and each video must make sense to a first-time viewer.
- Facts must be true, and so must the hook: no exaggerations like "secretly" or "nobody knows" unless they
  are literally true. If sources disagree on a number or detail, don't state it (say "a group", not a guess).
  Don't change what happened to make a better story (if the answer was "no", don't imply "yes").
  End with a one-line payoff.
- The LAST scene warmly invites viewers to subscribe for more videos on this same topic, naming it in the
  narration language (for example "Subscribe for more brain facts like this!" or "Hit subscribe for more
  Scout and Guide stories!"). Friendly and short, never pushy or begging, and word it freshly each time.
  Only ONE call to action in the whole video: that subscribe line (no separate "comment below" scene),
  unless the creator asked for more.
- Language of the title, hook and narration: {script_lang}. Simple words, no emojis, no hashtags,
  no stage directions, no speaker labels.
{brain_note(seconds) if channel == "brain" else ""}{title_rules(topic, instructions)}
Picture rules ("visual", ALWAYS in English, one sentence):
- Start each visual with what happens and where (the action and the setting), then (when they are in the
  scene) the main character with the SAME short look each time, DOING one specific thing (running, gasping, pointing, climbing, holding
  something) with a clear emotion. Keep it to one simple idea a picture can show; no small details.
- Change the place and camera shot from scene to scene (close-up, wide shot, low angle, from above) so the
  video feels like a moving story.
- FACT and SCIENCE topics (anything that is not a true story from the past): tell it with VISUAL METAPHORS,
  like a great explainer animation. Turn each fact into one vivid, imaginative image instead of an ordinary
  room: the brain at night is a city whose cleaning crew sprays rivers of fluid down the streets; memories
  are glowing film reels in a huge archive; nerves are alarm bells and wires; a habit is a well-worn path
  through a jungle; low blood sugar is a phone flashing 1% battery. Real-life objects, cartoon animals and
  everyday scenes make great metaphors too. Invent fresh metaphors that fit THIS topic, and give the video one bold imaginary world
  so it looks different from other videos. The character walks, rides, climbs or flies through that world,
  sometimes tiny in a huge wide shot, sometimes in a close-up. Mix in a few scenes that zoom into the real
  thing (cells, waves, the inside of the body) drawn in the same playful way. Avoid plain kitchens, hallways,
  bedrooms, offices and living rooms unless the fact is really about that place, and never repeat one
  gimmick in every scene (like the character on a sticky note, a poster or a screen each time).
- HISTORY topics (a true story from the past): show the real places, people and events instead of metaphors.
  The main character appears only in scenes where they really were; scenes of other people or events
  (a rally they didn't attend, someone else's office) don't mention or show them.
- The art style will be "{style}", so do not describe a different art style. No text, letters or logos.
- Show the topic itself. If the story is set in the past, name the era and place in EVERY visual (for example
  "a 1900s Edwardian London street with horse carriages and people in long coats"), so nothing looks modern.
- When the narration names a real person doing something, show that person (simple, respectful, period
  clothes) doing it, next to the main character.
- People in the scene must look like they belong to the geographical setting and historical period: a story
  set in Edwardian Britain shows British people of that era; a story set in India shows Indian people; a
  story in modern USA shows Americans. Match skin tone, facial features, hair and clothing to the real
  place and time — never use a generic face that ignores geography. Picture AIs only draw what is written,
  so in EVERY visual give EVERY person their age, skin tone and hair (for example "a White British boy of
  about 12 with fair skin and light-brown hair"), crowds included.
- Never move a story to a country it isn't about. A topic that names no country (a world symbol, a shared
  idea, a world organisation) is shown where it really began, in its real era, or as children from many
  countries together; never set in one country by default (not India, not the US). Don't add festival or
  religious props (oil lamps, diyas, rangoli, temple bells, Christmas trees) the topic isn't about.
- Vary the people: not the same child in the same pose in every scene. Mix close-ups, wide shots, groups,
  places and objects.
- Say exactly how many people are in the scene and show exactly that many. Don't add people the story doesn't
  need (no unexplained bystanders); a scene with no people says "no people".
- Gestures and uniforms are named exactly (for example "the Scout sign: three middle fingers raised, thumb
  holding down the little finger"; "a neckerchief, not a tie").
- HISTORY topics: the main character is a real person from the story, or a real object drawn as a real object
  with no face. Never a talking or face-wearing mascot (it changes shape from picture to picture and got drawn
  in place of a Scout's head). Never put an object on or in front of a person's head.

Also write a catchy "title" (under 70 characters), a YouTube "description" (2 or 3 short sentences, same
language as the narration) and 5 to 8 YouTube "hashtags" people really search for (without the # sign;
never name other apps such as TikTok, Instagram or Reels).
"""


def _claude(prompt: str) -> Script:
    from .claude_cli import ask

    script = ask(prompt, Script, timeout=420, best=True)
    if not script.scenes:
        raise ScriptError("Claude returned no scenes.")
    return script


from .titles import BRAIN_TITLE_RULES, clean_title, is_brain, title_rules  # noqa: E402,F401


def _reference(topic: str, instructions: str) -> str:
    from .knowledge import notes_for
    notes = notes_for(topic, instructions)
    return notes + "\n" if notes else ""


def gemini_ask(prompt: str, schema: type[BaseModel] = None, temperature: float = 0.9):
    """Asks Gemini for an answer shaped like `schema` (default: a Script)."""
    from google import genai
    from google.genai import types

    schema = schema or Script
    client = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(
        timeout=120_000, retry_options=types.HttpRetryOptions(attempts=1)))  # never hang; the callers retry
    json_schema, blank_fields = _gemini_schema(schema)
    if blank_fields:  # only schemas with an empty choice need the renamed copy; the rest stay as they were
        cfg = types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=json_schema,
                                          temperature=temperature)
    else:
        cfg = types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema,
                                          temperature=temperature)
    last_err: Exception | None = None
    for model in dict.fromkeys([config.GEMINI_MODEL, config.GEMINI_FALLBACK_MODEL]):
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=cfg)
            return schema(**_unblank(json.loads(resp.text), blank_fields))
        except Exception as e:  # try the fallback model
            last_err = e
    raise ScriptError(f"Gemini could not answer: {last_err}")


NONE = "none"  # Gemini refuses an empty choice (""), so it picks "none" and we turn it back into ""


def _gemini_schema(schema: type[BaseModel]) -> tuple[dict, set[str]]:
    """The schema as JSON Schema for Gemini, with every empty choice ("") renamed "none" (Dec 15: Gemini
    answered 400 "enum[0]: cannot be empty" for Script.puzzle, so every Gemini backup script failed).
    Also returns the names of the fields that had an empty choice."""
    blank: set[str] = set()

    def fix(node, name=""):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if k == "enum" and "" in v:
                    blank.add(name)
                    v = [NONE if x == "" else x for x in v]
                elif k == "default" and v == "" and "" in node.get("enum", []):
                    v = NONE
                elif k == "properties":
                    v = {field: fix(sub, field) for field, sub in v.items()}
                    out[k] = v
                    continue
                out[k] = fix(v, name)
            return out
        if isinstance(node, list):
            return [fix(v, name) for v in node]
        return node

    return fix(_inline_refs(schema.model_json_schema())), blank


def _unblank(data, fields: set[str]):
    if isinstance(data, dict):
        return {k: ("" if k in fields and v == NONE else _unblank(v, fields)) for k, v in data.items()}
    if isinstance(data, list):
        return [_unblank(v, fields) for v in data]
    return data


def _inline_refs(schema: dict) -> dict:
    """Pydantic puts nested models in $defs; Cloudflare's JSON mode needs them written out in place."""
    defs = schema.get("$defs", {})

    def fix(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return fix(defs[node["$ref"].split("/")[-1]])
            return {k: fix(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [fix(v) for v in node]
        return node

    return fix(schema)


def cloudflare_ask(prompt: str, schema: type[BaseModel] = None, temperature: float = 0.7):
    """Asks Cloudflare's free Workers AI text model for an answer shaped like `schema` (default: a Script)."""
    import requests

    schema = schema or Script
    if not (config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN):
        raise ScriptError("Cloudflare isn't set up.")
    url = (f"https://api.cloudflare.com/client/v4/accounts/{config.CLOUDFLARE_ACCOUNT_ID}/ai/run/"
           f"{config.CLOUDFLARE_TEXT_MODEL}")
    body = {"messages": [{"role": "system", "content": "Answer only with JSON that matches the schema."},
                         {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": _inline_refs(schema.model_json_schema())},
            "max_tokens": 4096, "temperature": temperature}
    last = None
    for _ in range(2):
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {config.CLOUDFLARE_API_TOKEN}"},
                              json=body, timeout=180)
            data = r.json()
            if not data.get("success"):
                raise ScriptError(str(data.get("errors") or r.text)[:300])
            out = data["result"]["response"]
            return schema.model_validate(json.loads(out) if isinstance(out, str) else out)
        except Exception as e:
            last = e
    raise ScriptError(f"Cloudflare could not answer: {last}")


def has_backup() -> bool:
    return bool((config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN) or config.GEMINI_API_KEY)


def backup_ask(prompt: str, schema: type[BaseModel] = None, temperature: float = 0.7):
    """When Claude can't answer: Cloudflare's free model first, then Gemini."""
    errors = []
    for name, fn in (("Cloudflare", cloudflare_ask), ("Gemini", gemini_ask)):
        if name == "Gemini" and not config.GEMINI_API_KEY:
            continue
        if name == "Cloudflare" and not (config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN):
            continue
        try:
            out = fn(prompt, schema, temperature=temperature)
            LAST_BACKUP[0] = name
            return out
        except Exception as e:
            print(f"{name} failed: {str(e)[:200]}")
            errors.append(f"{name}: {str(e)[:150]}")
    raise ScriptError("The backup writers could not answer (" + "; ".join(errors or ["none set up"]) + ")")


LAST_BACKUP = [""]


def _gemini(prompt: str) -> Script:
    script = backup_ask(prompt)
    if not script.scenes:
        raise ScriptError("The AI returned no scenes.")
    return script


def write_script(topic: str, seconds: int = 45, n_scenes: int = 7, language: str = "English",
                 style: str = "Cartoon", instructions: str = "", hints: list[str] | None = None,
                 channel: str = "") -> Script:
    topic = (topic or "").strip()
    if not topic:
        raise ScriptError("Please type a topic first.")
    from .claude_cli import available as claude_available

    use_claude = claude_available()
    if not (use_claude or has_backup()):
        raise ScriptError(
            "No script writer is set up. Add CLAUDE_CODE_OAUTH_TOKEN (Claude), Cloudflare or GEMINI_API_KEY to "
            "your .env file or GitHub secrets (see the README), or type your own scenes into the table."
        )
    prompt = _prompt(topic, seconds, n_scenes, language, style, instructions, hints, channel)
    script = None
    if use_claude:
        try:
            script = _claude(prompt)
            LAST_WRITER[0] = "Claude"
        except Exception as e:
            if not has_backup():
                raise ScriptError(f"Claude could not write the script: {e}")
            print(f"Claude failed ({e}); using the free backup instead.")
    if script is None:
        script = _gemini(prompt)
        LAST_WRITER[0] = LAST_BACKUP[0]
    from .fact_check import fact_check
    from .puzzles import strip
    from .visual_refs import check_looks
    from .knowledge import find
    from .morse import tidy
    script = tidy(strip(script), any(p.name == "morse" for p in find(topic, instructions)))
    checked = check_looks(fact_check(script, topic, instructions, language), topic, instructions)
    return _ensure_subscribe(checked, topic, language)


def _ensure_subscribe(script: Script, topic: str, language: str) -> Script:
    """Guarantees the last scene ends with a subscribe invitation."""
    if not script.scenes:
        return script
    last = script.scenes[-1]
    if "subscri" not in last.narration.lower():
        label = topic.split("\n")[0].strip()[:40]
        cta = f"Subscribe for more {label}{'' if label.endswith('puzzles') else ' facts'}!" if language == "English" else "Subscribe for more!"
        script.scenes[-1] = last.model_copy(update={"narration": last.narration + f" {cta}"})
    if "subscri" not in script.description.lower():
        script.description += f" Subscribe for more on {topic.split(chr(10))[0].strip()[:40]}."
    return script
