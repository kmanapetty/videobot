"""Looks at every picture before it goes into a video, and says what is wrong with it.

Gemini's free tier looks first (no Claude plan used); if it is busy, Claude's smallest model (Haiku) looks.
The drawing is then redrawn with the problems pointed out (see svg_art.scene), so broken arms and legs,
broken faces, floating people and similar mistakes don't reach a video.
"""
from __future__ import annotations

import io
import json
import tempfile
from pathlib import Path

from PIL import Image
from pydantic import BaseModel, Field

from . import config


class Verdict(BaseModel):
    hands: str = Field(default="", description="Count first: for EACH person, how many hands and arms you can "
                                               "see, and whose they are (for example \"girl: 2 hands; boy: 2 "
                                               "hands; 1 extra hand near the lamp\"). A hand that belongs to "
                                               "nobody, or a third hand, is a serious problem.")
    problems: list[str] = Field(description="Every serious problem you can see, each as a short instruction for "
                                            "the artist (for example \"the girl's left arm is detached from her "
                                            "shoulder: join it\"). Empty if the picture is good.")
    score: int = Field(description="Overall quality from 1 (unusable) to 10 (a polished, finished frame).")


import re  # noqa: E402

EXTRA_HAND = re.compile(r"(?<!no )(?<!not )(?<!without )\b(extra|third|3 hands|three hands|loose|floating|nobody'?s|unattached|detached)\b", re.I)

LAST_CHECKS: list[str] = []  # what the checks said during this run (for the logs)


def _prompt(description: str, style: str, sheet: bool) -> str:
    what = ("a character sheet: the SAME character drawn in several poses, side by side" if sheet else
            f"one frame of a YouTube Shorts cartoon. The frame should show: {description}")
    return f"""You are a strict art director checking {what}
Art style asked for: {style}.

First COUNT the hands: go person by person and count the hands and arms that belong to each one, then
count every hand in the picture. Every person has at most two; a third hand, a hand joined to nobody, or
more hands in the picture than the people can have is always a serious problem (score it 5 or lower).
List every SERIOUS problem you can see. Look closely at every person and animal:
- Arms, hands, legs or feet that are missing, detached, floating, broken, bent the wrong way, too many, or
  coming out of the wrong place. A limb hidden behind something is fine.
- Faces: missing, misplaced, doubled or broken eyes, nose or mouth; features outside the head; a scary,
  doll-like or blank stare.
- A body made of disconnected pieces; a head not joined to the body.
- People or animals floating in the air when they should stand, standing inside fire, walls or furniture,
  or cut through by other objects; a figure pasted on top with no sense of being in the place.
- An object in place of a person's head or face, or covering it or their body; a body with the wrong head; a
  giant floating object pasted in front of people.
- More or fewer people than the description says; people or children who aren't in the description at all.
- A gesture or piece of uniform that isn't the one described (a two-finger V sign or thumbs up instead of the three-finger Scout sign, a tie
  instead of a neckerchief).
- The same person drawn twice in one frame by mistake; a person who is far too big or tiny for the scene.
- A plain, empty or broken background; shapes that make no sense; a cluttered mess that doesn't read.
- Anything that doesn't match the description (wrong action, wrong era, modern things in a historical scene).
- The wrong people or the wrong place: a person whose ethnicity, age or gender is not the one described, or a
  country, landmark or building that is wrong (for example Mount Fuji or Japanese buildings in a scene set in
  Kenya or England, or British or Indian people drawn with generic anime faces). This is always a serious
  problem: score it 5 or lower.
- Clothes that aren't modest, or anything suggestive; stereotypes.
Small style choices are NOT problems. If the picture is fine, return no problems.
Score it from 1 to 10 for how polished and appealing it is as a finished frame."""


def _jpeg(img: Image.Image) -> bytes:
    small = img.convert("RGB").copy()
    small.thumbnail((720, 1280))
    buf = io.BytesIO()
    small.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _gemini(img: Image.Image, prompt: str) -> Verdict:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(
        timeout=120_000, retry_options=types.HttpRetryOptions(attempts=1)))  # never hang; the callers retry
    cfg = types.GenerateContentConfig(response_mime_type="application/json", response_schema=Verdict,
                                      temperature=0.1)
    last = None
    for model in dict.fromkeys([config.GEMINI_MODEL, config.GEMINI_FALLBACK_MODEL]):
        try:
            resp = client.models.generate_content(
                model=model, config=cfg,
                contents=[types.Part.from_bytes(data=_jpeg(img), mime_type="image/jpeg"), prompt])
            return resp.parsed if isinstance(resp.parsed, Verdict) else Verdict(**json.loads(resp.text))
        except Exception as e:
            last = e
    raise RuntimeError(f"Gemini couldn't look at the picture: {str(last)[:150]}")


def _claude(img: Image.Image, prompt: str) -> Verdict:
    from .claude_cli import ask

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "picture.jpg"
        path.write_bytes(_jpeg(img))
        return ask(f"Look at the picture {path} (open it with the Read tool), then answer.\n\n{prompt}",
                   Verdict, timeout=180, light=True, read_dir=folder)


def check(img: Image.Image, description: str, style: str, sheet: bool = False) -> Verdict | None:
    """What is wrong with the picture, or None if no checker could look at it right now."""
    prompt = _prompt(description, style, sheet)
    tries = []
    if config.GEMINI_API_KEY:
        tries.append(("Gemini", _gemini))
    from .claude_cli import available
    if available():
        tries.append(("Claude", _claude))
    for name, fn in tries:
        try:
            v = fn(img, prompt)
            v.problems = [p.strip() for p in v.problems if p.strip()][:8]
            if EXTRA_HAND.search(v.hands or "") and not any("hand" in p.lower() for p in v.problems):
                v.problems.append(f"extra or loose hand ({v.hands.strip()[:120]}): every person has two hands, "
                                  "joined to their arms")  # the count found it even if the list forgot it
                v.score = min(v.score, 5)
            LAST_CHECKS.append(f"{name}: score {v.score}, " + ("; ".join(v.problems) or "no problems"))
            return v
        except Exception as e:
            print(f"Picture check with {name} failed: {str(e)[:150]}")
    return None


def good(v: Verdict | None) -> bool:
    return v is None or (not v.problems and v.score >= config.PICTURE_MIN_SCORE)
