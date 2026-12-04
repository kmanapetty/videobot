"""Writes the Short's script and scene list with Claude (if ANTHROPIC_API_KEY is set), else Google Gemini."""
from __future__ import annotations

import json

from pydantic import BaseModel, Field

from . import config


class Scene(BaseModel):
    narration: str = Field(description="What the voice says in this scene, in the requested language.")
    visual: str = Field(description="English description of the picture for this scene, for an AI image generator.")


class Script(BaseModel):
    title: str = Field(description="Catchy YouTube Shorts title, under 70 characters, in the requested language.")
    hook: str = Field(description="The first sentence, which grabs attention in the first 3 seconds.")
    scenes: list[Scene]
    description: str = Field(default="", description="YouTube description: 2 or 3 short sentences that make people want to watch, in the requested language, no hashtags.")
    hashtags: list[str] = Field(default_factory=list, description="5 to 8 relevant, popular YouTube hashtags without the # sign, no spaces inside a hashtag. Include Shorts.")


WORDS_PER_SECOND = {"English": 2.5}  # other languages: about 2.0 words a second


class ScriptError(RuntimeError):
    pass


def _prompt(topic: str, seconds: int, n_scenes: int, language: str, style: str) -> str:
    wps = WORDS_PER_SECOND.get(language, 2.0)
    words = int(seconds * wps)
    script_lang = (
        f"{language}, written in its native script (for Hindi use Devanagari)"
        if language != "English"
        else "English"
    )
    return f"""You write scripts for viral YouTube Shorts (vertical videos).

Topic: {topic}

Write a voiceover script of about {words} words in total (about {seconds} seconds when read aloud),
split into exactly {n_scenes} scenes.

Rules:
- Language of the title, hook and narration: {script_lang}.
- Scene 1 narration starts with the hook: one punchy sentence that makes viewers stop scrolling
  (a surprising fact, a question, or a bold claim). Put that same sentence in "hook".
- Each scene's narration is 1 to 3 short spoken sentences. Simple words, no emojis, no hashtags,
  no stage directions, no speaker labels.
- End with a satisfying payoff or a short call to action (for example, "Follow for more").
- "visual" is ALWAYS in English: one sentence describing a single clear picture for the scene
  (subject, action, setting). The art style will be "{style}", so do not describe a different art style.
  No text, letters or logos in the picture.
- Also write a YouTube "description" (2 or 3 short sentences, same language as the narration) and
  5 to 8 "hashtags" that people really search for on this topic (without the # sign).
"""


def _claude(prompt: str) -> Script:
    import anthropic

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.parse(
        model=config.CLAUDE_MODEL,
        max_tokens=16000,
        output_config={"effort": "medium"},
        messages=[{"role": "user", "content": prompt}],
        output_format=Script,
    )
    if response.stop_reason == "refusal":
        raise ScriptError("Claude declined this topic.")
    script = response.parsed_output
    if script is None or not script.scenes:
        raise ScriptError("Claude returned no scenes.")
    return script


def _gemini(prompt: str) -> Script:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=Script,
        temperature=0.9,
    )
    last_err: Exception | None = None
    for model in dict.fromkeys([config.GEMINI_MODEL, config.GEMINI_FALLBACK_MODEL]):
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=cfg)
            script = resp.parsed if isinstance(resp.parsed, Script) else Script(**json.loads(resp.text))
            if not script.scenes:
                raise ScriptError("The AI returned no scenes.")
            return script
        except Exception as e:  # try the fallback model
            last_err = e
    raise ScriptError(f"Gemini could not write the script: {last_err}")


def write_script(topic: str, seconds: int = 45, n_scenes: int = 7, language: str = "English",
                 style: str = "Cartoon") -> Script:
    topic = (topic or "").strip()
    if not topic:
        raise ScriptError("Please type a topic first.")
    if not (config.ANTHROPIC_API_KEY or config.GEMINI_API_KEY):
        raise ScriptError(
            "No script-writer key found. Add ANTHROPIC_API_KEY (Claude) or GEMINI_API_KEY to your "
            ".env file or GitHub secrets (see the README), or type your own scenes into the table."
        )
    prompt = _prompt(topic, seconds, n_scenes, language, style)
    if config.ANTHROPIC_API_KEY:
        try:
            return _claude(prompt)
        except Exception as e:
            if not config.GEMINI_API_KEY:
                raise ScriptError(f"Claude could not write the script: {e}")
            print(f"Claude failed ({e}); using Gemini instead.")
    return _gemini(prompt)
