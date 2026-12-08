"""Pictures drawn by Claude: each scene is a flat cartoon drawn as SVG code, then turned into a PNG.

Uses your Claude subscription (through Claude Code), so there is no daily picture limit like Cloudflare's.
The main character is drawn once per video and placed into every scene, so it looks the same every time
and is never missing arms or legs.
"""
from __future__ import annotations

import io
import re
import threading

from PIL import Image
from pydantic import BaseModel, Field

from . import config

W, H = 576, 1024  # the drawing's own size (9:16); it is rendered larger so the camera can move
RENDER = (1152, 2048)

STYLE_NOTES = {
    "Cartoon": "bright flat 2D cartoon, bold dark outlines, cheerful saturated colours, soft shading",
    "Anime-like": ("anime-inspired flat illustration, cel shading, dramatic sky gradients, expressive faces. "
                   "Anime is a DRAWING TECHNIQUE, not an ethnicity: people still look like they come from the "
                   "place and era in the description (British Edwardians have European features and period clothes; "
                   "Indian characters have South Asian features; modern Americans look contemporary American). "
                   "Never use generic large-eyed East-Asian anime faces when the setting is a different culture."),
    "Minimal": ("minimalist flat vector, simple geometric shapes, clean space, and a BOLD, saturated colour "
                "palette with strong contrast (never washed-out pastels, beige or grey)"),
    "Whiteboard": "hand-drawn whiteboard doodle look: black marker lines on white, a few accent colours",
    "3D": "glossy pseudo-3D vector look with gradients and highlights, like a toy, soft shadows",
    "Realistic": ("detailed semi-realistic illustration: true human proportions, natural skin tones, realistic "
                  "fabric folds and lighting, painterly shading, rich accurate background detail, no big cartoon eyes"),
}


# Bright colour schemes; each video gets one (by its title), so videos don't all look the same.
PALETTES = [
    "deep navy night sky, electric teal, hot coral and sunny yellow highlights",
    "vivid purple and magenta, with lime green and warm orange accents",
    "bright sky blue and grass green, with tomato red and golden yellow accents",
    "rich teal and turquoise, with tangerine orange and bright pink accents",
    "warm sunset orange and red, with deep violet and gold accents",
    "emerald green and cobalt blue, with lemon yellow and coral accents",
]
# The styles that use these bright schemes (history styles keep the real colours of their era).
BRIGHT_STYLES = {"Minimal", "Cartoon", "3D"}
PALETTE = [""]


def set_palette(seed: str) -> None:
    import hashlib
    PALETTE[0] = PALETTES[int(hashlib.md5(seed.encode()).hexdigest(), 16) % len(PALETTES)] if seed else ""


def _style(style: str) -> str:
    note = STYLE_NOTES.get(style, STYLE_NOTES["Cartoon"])
    if style in BRIGHT_STYLES and PALETTE[0]:
        note += f". Colour scheme for this whole video: {PALETTE[0]} (the main character keeps its natural colour)"
    return note


# Reference notes for the video being drawn (uniforms, people, era), set by set_context().
CONTEXT = [""]


def set_context(notes: str) -> None:
    CONTEXT[0] = notes or ""


def _context() -> str:
    return ("\n\n" + CONTEXT[0] + "\nDraw people, uniforms, badges and places exactly as these notes say, choosing "
            "the year, age group and country that the scene describes.\n") if CONTEXT[0] else ""


class Hero(BaseModel):
    svg: str = Field(description="One SVG <g id=\"hero\">...</g> element drawing the character, with its feet at "
                                 "(0,0) and its body going up to about y=-300, centred on x=0. No <svg> wrapper.")


class SceneArt(BaseModel):
    svg: str = Field(description="A complete <svg> document, viewBox 0 0 576 1024.")


class DrawError(RuntimeError):
    pass


_HEROES: dict[str, str] = {}
_LOCK = threading.Lock()


def _ask(prompt: str, model):
    from .claude_cli import ask
    return ask(prompt, model, timeout=420)


def _clean(svg: str) -> str:
    svg = svg.strip()
    svg = re.sub(r"^```(?:svg|xml)?|```$", "", svg).strip()
    # Nothing that could run or fetch anything.
    svg = re.sub(r"<script.*?</script>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"<(foreignObject|image)\b.*?(/>|</\1>)", "", svg, flags=re.S | re.I)
    svg = re.sub(r"\son\w+=\"[^\"]*\"", "", svg)
    return svg


def hero(character: str, style: str) -> str:
    """The character's drawing (an SVG group), made once and reused in every scene."""
    key = f"{style}|{character}"
    with _LOCK:
        if key in _HEROES:
            return _HEROES[key]
        h = _ask(f"""Draw this cartoon character as SVG code: {character}

Art style: {_style(style)}.{_context()}
Rules:
- Return ONE <g id="hero"> element (no <svg> wrapper). Coordinates: feet or base at (0,0), centred on x=0,
  about 300 units tall (from y=0 up to about y=-300) and at most 260 wide.
- A friendly, appealing design with expressive eyes and a clear face. If it has arms or legs, draw every one
  of them fully. Simple bold shapes, outlines, highlights and a little shading.
- A person must look like a lively, warm real kid or adult, never like a doll or puppet: natural-sized eyes
  with a gentle sparkle, a real open smile, rosy but natural skin, relaxed shoulders and a casual pose (one
  arm doing something, weight on one leg). No staring wide eyes, no pale porcelain face, no stiff
  arms-at-sides pose, no frilly doll dress — nothing creepy or uncanny.
- ALL characters must be fully clothed in age-appropriate, modest attire: full top, trousers/skirt to the knee
  or longer (or uniform as described). No bare skin below the neck except hands and feet. No tight, revealing
  or form-fitting clothing. Children look like children; adults look like ordinary people.
- Body proportions must be natural and realistic for a cartoon: a simple head-to-body ratio (head about 1/5
  to 1/6 of total height). NO exaggerated curves, NO hourglass waist, NO oversized chest or hips. Female
  characters have the same plain cartoon proportions as male characters — a simple torso, no curves emphasised.
- Never draw anything that could be read as sexual, suggestive or adult content. Keep the design friendly and
  suitable for all ages.
- Any gradients go in a <defs> inside the group, with ids starting with "hero".
- No text, no <image>, no <script>, no external links.""", Hero).svg
        h = _clean(h)
        if "<g" not in h:
            raise DrawError("Claude didn't draw the character.")
        _HEROES[key] = h
        return h


def scene(visual: str, character: str, style: str) -> Image.Image:
    """Draws one scene and returns it as a picture."""
    hero_svg = hero(character, style) if character else ""
    hero_note = (f"""- The main character ({character}) is already drawn and will be added for you as <g id="hero">
  (feet at 0,0, about 300 units tall, facing the viewer). Place it with
  <use href="#hero" transform="translate(X,Y) scale(S)"/> (S between 0.5 and 2.2; a negative x scale mirrors it).
  Put it where the scene needs it, standing on the ground, a surface or riding/flying in the scene. Usually
  large enough to be the star, but small (S 0.5 to 0.8) in a huge wide shot of an imaginary world.
  Keep its face in the upper-middle of the picture (between 25% and 60% of the height), because captions
  appear at about 74% of the height. Furniture and props go beside or behind it, never through its body
  (it sits ON a bench, it doesn't overlap the bench's legs).
  Its face must always show (never seen from behind), and don't draw extra hands, arms or balls on it:
  show the action with props and the scene around it instead.
  Never draw a second, different version of the main character: the <use href="#hero"> is the only one.
  Do not draw the character yourself and do not define anything with id="hero"."""
                 if hero_svg else "- Draw the main subject large and clear in the middle.")
    art = _ask(f"""Draw this scene of a YouTube Shorts cartoon as one SVG picture:

{visual}

Art style: {_style(style)}.{_context()}
Rules:
- A complete <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}"> document (portrait 9:16).
- Fill the WHOLE canvas with a detailed background that shows the place (sky, room, landscape, inside the
  body...), with depth: a far layer, a middle layer and a near layer. Never a plain or empty background.
- Show what happens in the scene with clear props and objects. Keep the important things in the middle 80%,
  because the edges may be cropped.
- Use vivid, saturated colours with strong contrast and a clear light source (glows, rim light, bright sky),
  so the frame pops on a phone. Never a dull, washed-out, beige or grey picture.
- If the description is a metaphor (a city, a river, an archive, a machine), draw that imaginary world
  boldly and big, with a sense of scale and depth.
{hero_note}
- No stereotypes in the picture: people of varied looks, never shown as types or caricatures, and no
  pink-for-girls / blue-for-boys colour coding. Draw people whole (never floating arms or hands).
- ALL people in the scene must be fully clothed in age-appropriate, modest attire (no bare skin below the
  neck except hands and feet). Never draw anything suggestive, revealing or adult. Keep everything
  family-friendly and suitable for all ages.
- Body proportions for all people must be natural cartoon proportions: NO exaggerated curves, NO hourglass
  waist, NO oversized chest or hips. Female characters have the same plain cartoon body shape as male
  characters — simple torso, no curves emphasised.
- Match the era and place in the description: a scene "in 1900s England" has period buildings, clothes and
  objects, nothing modern.
- People's appearance must match the geographical and cultural setting: Edwardian British characters have
  European features and 1900s British clothing; Indian characters have South Asian features and appropriate
  Indian clothing; Japanese characters look Japanese. Never draw culturally mismatched faces (for example,
  do not give British historical characters East-Asian anime facial features).
- Bold shapes, outlines, gradients, highlights and soft shadows, so it looks like a finished cartoon frame.
- No text or letters (numbers only if the scene is about a number), no <image>, no <script>, no external links.
- Keep it under about 14,000 characters.""", SceneArt).svg
    svg = _clean(art)
    if hero_svg:
        if "#hero" not in svg:
            raise DrawError("Claude left the main character out of the scene.")
        m = re.search(r"<svg\b[^>]*>", svg)
        if not m:
            raise DrawError("Claude's drawing isn't an SVG picture.")
        svg = svg[:m.end()] + "<defs>" + hero_svg + "</defs>" + svg[m.end():]
    return render(svg)


def render(svg: str, size=RENDER) -> Image.Image:
    """Turns SVG code into a picture."""
    w, h = size
    errors = []
    try:
        import resvg_py

        data = resvg_py.svg_to_bytes(svg_string=svg, width=w, height=h)
        img = Image.open(io.BytesIO(bytes(data))).convert("RGB")
        if img.size != size:
            img = img.resize(size, Image.LANCZOS)
        return img
    except Exception as e:
        errors.append(f"resvg: {e}")
    try:
        import cairosvg

        data = cairosvg.svg2png(bytestring=svg.encode(), output_width=w, output_height=h)
        return Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as e:
        errors.append(f"cairosvg: {e}")
    raise DrawError("Couldn't turn the drawing into a picture (" + "; ".join(errors)[:300] + ")")


def available() -> bool:
    from .claude_cli import available as claude_ready
    return config.CLAUDE_PICTURES and claude_ready()


def split_character(prompt_visual: str) -> tuple[str, str]:
    """The bot adds "The main character is ..." to each picture description; split it back out."""
    m = re.search(r"\.?\s*The main character is (.+)$", prompt_visual, flags=re.S)
    if m:
        return prompt_visual[:m.start()].strip(), m.group(1).strip().rstrip(".")
    return prompt_visual.strip(), ""
