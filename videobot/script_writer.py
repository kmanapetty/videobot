"""Writes the Short's script and scene list with Claude (your Claude subscription), else Google Gemini."""
from __future__ import annotations

import json

from typing import Literal

from pydantic import BaseModel, Field

from . import config


class Scene(BaseModel):
    narration: str = Field(description="What the voice says in this scene, in the requested language.")
    visual: str = Field(description="English description of the picture for this scene, for an AI image generator: the main character (with their look) doing a specific action, the setting, and the camera shot.")


class Script(BaseModel):

    title: str = Field(description="Catchy YouTube Shorts title, under 70 characters, in the requested language.")
    hook: str = Field(description="The first sentence, which grabs attention in the first 3 seconds.")
    character: str = Field(default="", description="The story's main character and their fixed look, in English (for example: a curious red fox cub with a blue scarf).")
    scenes: list[Scene]
    description: str = Field(default="", description="YouTube description: 2 or 3 short sentences that make people want to watch, then one friendly line inviting them to subscribe for more on this topic, in the requested language, no hashtags.")
    hashtags: list[str] = Field(default_factory=list, description="5 to 8 relevant, popular YouTube hashtags without the # sign, no spaces inside a hashtag. Include Shorts.")
    mood: Literal["warm", "energetic", "playful", "calm", "mysterious", "dramatic"] = Field(default="energetic", description="How the narrator should sound for this script. Pick energetic unless the topic clearly needs another: energetic (exciting, surprising facts, the usual choice), warm (friendly, heartfelt), energetic (exciting, fast facts, sports), playful (funny, kids, animals), calm (wellness, gentle explainers), mysterious (secrets, mind tricks, the unknown), dramatic (history, big stories, suspense).")


WORDS_PER_SECOND = {"English": 2.5}  # other languages: about 2.0 words a second


LAST_WRITER = ["?"]  # which AI wrote the most recent script, for the logs


class ScriptError(RuntimeError):
    pass


def _prompt(topic: str, seconds: int, n_scenes: int, language: str, style: str, instructions: str = "") -> str:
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
{f"The creator also asked for this, and it comes first: {instructions}" + chr(10) if instructions else ""}{_reference(topic, instructions)}
Write a voiceover of about {words} words in total (about {seconds} seconds read aloud), split into exactly
{n_scenes} scenes. Short scenes keep the video moving, so each scene is only 1 or 2 short spoken sentences.

Story rules:
- Pick ONE main character who lives the story. If the topic is a thing (the brain, a volcano, sticky tape,
  the moon), that thing itself, brought to life, is the character, so the topic is on screen in every scene.
  Otherwise a person or an animal that the topic is about. Do not invent a separate mascot.
  Put its fixed look in "character": English, 6 to 12 words, simple shape and colours only, for example
  "a cute cartoon brain in natural pinkish-grey with big round eyes". Always use the thing's natural,
  real-life colours (a brain is pinkish-grey, the moon is grey, a carrot is orange). No shoes, clothes, hats or other accessories unless the
  story needs them, because picture makers draw those instead of the scene.
- Scene 1 is the hook: a shocking fact, a bold claim or a burning question, said in under 10 words, that makes
  people stop scrolling. Put that sentence in "hook" too.
- Then a story arc: the character faces a problem or a mystery, things escalate with concrete, surprising
  details (real numbers, vivid comparisons), there is a twist or "aha" moment, and a satisfying payoff.
- Speak like a great storyteller talking to one friend: present tense, short punchy sentences, emotion,
  no filler ("In this video", "Did you know" only if it truly hooks), no lists.
- It is read aloud by a computer voice, and punctuation is how it shows excitement: use "!" on surprising
  lines, "?" on real questions, and a dash or "..." for a short pause right before a reveal. Mix very short
  lines with normal ones. Never sound like a textbook.
- No stock phrases that make every video sound the same ("Wait.", "Here's the crazy part", "Did you know",
  "Let that sink in"): find fresh words that fit this topic.
- No stereotypes. Don't build the video on a stereotype about gender, race, religion, caste, region,
  nationality, age, body or disability, and don't repeat one as the hook or a line, even to debunk it
  (no "boys do X, girls do Y", no pink for girls and blue for boys). If the topic is a myth about a group,
  lead with the surprising science and say the myth only briefly and neutrally. Show people as varied
  individuals, never as types. This goes for the title, hook, description and hashtags too.
  Colour never stands for a group: no pink for girls or blue for boys in scenes or props, and never
  split scenes into "his" and "her" sides. The character keeps its natural colour.
- If they want a series, you may name it, but never say it is "back" or mention earlier episodes,
  because you can't know what came before. Never number an episode ("Part 4", "Episode 2"): each
  video must stand alone and make sense to a first-time viewer.
- Facts must be true, and so must the hook: no exaggerations like "secretly" or "nobody knows" unless they
  are literally true. If sources disagree on a number or detail, don't state it (say "a group", not a guess).
  Don't change what happened to make a better story (if the answer was "no", don't imply "yes").
  End with a one-line payoff.
- The LAST scene warmly invites viewers to subscribe for more videos on this same topic, naming it in the
  narration language (for example "Subscribe for more brain facts like this!" or "Hit subscribe for more
  Scout and Guide stories!"). Friendly and short, never pushy or begging, and word it freshly each time.
  A comment question may come just before it.
- Language of the title, hook and narration: {script_lang}. Simple words, no emojis, no hashtags,
  no stage directions, no speaker labels.

Picture rules ("visual", ALWAYS in English, one sentence):
- Start each visual with what happens and where (the action and the setting), then the main character with
  the SAME short look each time, DOING one specific thing (running, gasping, pointing, climbing, holding
  something) with a clear emotion. Keep it to one simple idea a picture can show; no small details.
- Change the place and camera shot from scene to scene (close-up, wide shot, low angle, from above) so the
  video feels like a moving story.
- The art style will be "{style}", so do not describe a different art style. No text, letters or logos.
- Show the topic itself. If the story is set in the past, name the era and place in EVERY visual (for example
  "a 1900s Edwardian London street with horse carriages and people in long coats"), so nothing looks modern.
- When the narration names a real person doing something, show that person (simple, respectful, period
  clothes) doing it, next to the main character.
- People in the scene must look like they belong to the geographical setting and historical period: a story
  set in Edwardian Britain shows British people of that era; a story set in India shows Indian people; a
  story in modern USA shows Americans. Match skin tone, facial features, hair and clothing to the real
  place and time — never use a generic face that ignores geography.

Also write a catchy "title" (under 70 characters), a YouTube "description" (2 or 3 short sentences, same
language as the narration) and 5 to 8 YouTube "hashtags" people really search for (without the # sign;
never name other apps such as TikTok, Instagram or Reels).
"""


def _claude(prompt: str) -> Script:
    from .claude_cli import ask

    script = ask(prompt, Script)
    if not script.scenes:
        raise ScriptError("Claude returned no scenes.")
    return script


def _reference(topic: str, instructions: str) -> str:
    from .knowledge import notes_for
    notes = notes_for(topic, instructions)
    return notes + "\n" if notes else ""


def gemini_ask(prompt: str, schema: type[BaseModel] = None, temperature: float = 0.9):
    """Asks Gemini for an answer shaped like `schema` (default: a Script)."""
    from google import genai
    from google.genai import types

    schema = schema or Script
    client = genai.Client(api_key=config.GEMINI_API_KEY)
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema,
        temperature=temperature,
    )
    last_err: Exception | None = None
    for model in dict.fromkeys([config.GEMINI_MODEL, config.GEMINI_FALLBACK_MODEL]):
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=cfg)
            return resp.parsed if isinstance(resp.parsed, schema) else schema(**json.loads(resp.text))
        except Exception as e:  # try the fallback model
            last_err = e
    raise ScriptError(f"Gemini could not answer: {last_err}")


def _gemini(prompt: str) -> Script:
    script = gemini_ask(prompt)
    if not script.scenes:
        raise ScriptError("The AI returned no scenes.")
    return script


def write_script(topic: str, seconds: int = 45, n_scenes: int = 7, language: str = "English",
                 style: str = "Cartoon", instructions: str = "") -> Script:
    topic = (topic or "").strip()
    if not topic:
        raise ScriptError("Please type a topic first.")
    from .claude_cli import available as claude_available

    use_claude = claude_available()
    if not (use_claude or config.GEMINI_API_KEY):
        raise ScriptError(
            "No script writer is set up. Add CLAUDE_CODE_OAUTH_TOKEN (Claude) or GEMINI_API_KEY to your "
            ".env file or GitHub secrets (see the README), or type your own scenes into the table."
        )
    prompt = _prompt(topic, seconds, n_scenes, language, style, instructions)
    if use_claude:
        try:
            script = _claude(prompt)
            LAST_WRITER[0] = "Claude"
            return _ensure_subscribe(fact_check(script, topic, instructions, language), topic, language)
        except Exception as e:
            if not config.GEMINI_API_KEY:
                raise ScriptError(f"Claude could not write the script: {e}")
            print(f"Claude failed ({e}); using Gemini instead.")
    script = _gemini(prompt)
    LAST_WRITER[0] = "Gemini"
    return _ensure_subscribe(fact_check(script, topic, instructions, language), topic, language)


class Claim(BaseModel):
    claim: str = Field(description="One factual claim the script makes or implies, in English.")
    verdict: Literal["true", "false", "disputed", "misleading", "storytelling"] = Field(
        description="true: reliable sources agree. false: wrong. disputed: sources disagree or it can't be checked. "
                    "misleading: true words but a wrong impression. storytelling: clearly a dramatised moment, "
                    "not a factual claim.")
    source: str = Field(default="", description="The source you checked (site name and URL), or empty.")
    fix: str = Field(default="", description="For false, disputed or misleading claims: what the script now says.")


class CheckedScript(BaseModel):
    claims: list[Claim]
    title: str
    hook: str
    description: str
    narrations: list[str] = Field(description="Every scene's narration, corrected, one per scene in the same order.")
    visuals: list[str] = Field(description="Every scene's visual, one per scene in the same order. Copy each one "
                                           "exactly unless it shows something false.")


LAST_FACT_CHECK: list[Claim] = []


def fact_check(script: Script, topic: str, instructions: str = "", language: str = "English") -> Script:
    """Claude checks every claim in the script against reliable sources on the web and fixes what's wrong.

    No script is used without this check: if it can't run, ScriptError stops the video."""
    LAST_FACT_CHECK.clear()
    from .claude_cli import ask, available
    if not available():
        raise ScriptError("I couldn't fact-check the script (Claude isn't set up), so I didn't make the video.")
    if not script.scenes:
        raise ScriptError("The script has no scenes.")
    scenes = [{"narration": sc.narration, "visual": sc.visual} for sc in script.scenes]
    prompt = f"""You are a strict fact-checker for a YouTube Shorts video. Topic: {topic}
{_reference(topic, instructions)}
The script (JSON):
{json.dumps({"title": script.title, "hook": script.hook, "description": script.description, "scenes": scenes},
            ensure_ascii=False, indent=1)}

1. List every factual claim the script makes OR IMPLIES: names, dates, places, numbers, who did what, how a
   story ended, and words like "crashed", "secretly", "first", "only", "hundreds", "everyone".
2. Check each one with web searches against reliable sources (encyclopaedias, official organisations,
   museums, universities, peer-reviewed science). Don't trust a single unsourced web page.
3. Fix every false, disputed or misleading claim, changing as few words as possible:
   - A number or detail that sources disagree on: leave it out ("a group of girls", not "hundreds").
   - A wrong impression is false too: if the answer was "no" or "something else", don't imply "yes".
   - Keep the story, the hook's energy, the length of each narration (about the same number of words), the
     subscribe line at the end, and the language ({language}).
   - Dramatised moments (what a character felt or did in a scene) are fine if they could have happened and
     the facts around them stay true. Don't give invented names to real but unnamed people.
4. Return the corrected title, hook, description, exactly {len(scenes)} narrations and exactly {len(scenes)}
   visuals, in scene order (copy visuals exactly unless one shows something false). The hook must match
   scene 1's narration.
"""
    out, problem = None, ""
    for _ in range(2):  # one retry if the check fails or returns the wrong number of scenes
        try:
            out = ask(prompt, CheckedScript, timeout=600, web=True)
        except Exception as e:
            problem, out = str(e)[:200], None
            continue
        if len(out.narrations) == len(script.scenes) and out.claims:
            break
        problem, out = "the fact check returned an incomplete answer", None
    if out is None:
        raise ScriptError(f"I couldn't fact-check the script ({problem}), so I didn't make the video. "
                          "Please try again in a few minutes.")
    LAST_FACT_CHECK.extend(out.claims)
    bad = [c for c in out.claims if c.verdict in ("false", "disputed", "misleading")]
    print(f"Fact check: {len(out.claims)} claims, {len(bad)} fixed.")
    for c in bad:
        print(f"  - {c.verdict}: {c.claim} -> {c.fix} ({c.source})")
    visuals = out.visuals if len(out.visuals) == len(script.scenes) else [sc.visual for sc in script.scenes]
    return script.model_copy(update={
        "title": out.title.strip() or script.title,
        "hook": out.hook.strip() or script.hook,
        "description": out.description.strip() or script.description,
        "scenes": [Scene(narration=n.strip() or sc.narration, visual=v.strip() or sc.visual)
                   for n, v, sc in zip(out.narrations, visuals, script.scenes)],
    })


def _ensure_subscribe(script: Script, topic: str, language: str) -> Script:
    """Guarantees the last scene ends with a subscribe invitation."""
    if not script.scenes:
        return script
    last = script.scenes[-1]
    if "subscri" not in last.narration.lower():
        label = topic.split("\n")[0].strip()[:40]
        cta = f"Subscribe for more {label} facts!" if language == "English" else "Subscribe for more!"
        script.scenes[-1] = Scene(narration=last.narration + f" {cta}", visual=last.visual)
    if "subscri" not in script.description.lower():
        script.description += f" Subscribe for more on {topic.split(chr(10))[0].strip()[:40]}."
    return script
