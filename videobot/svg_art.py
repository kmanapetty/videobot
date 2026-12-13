"""Pictures drawn by Claude: each scene is a flat cartoon drawn as SVG code, then turned into a PNG.

Uses your Claude subscription (through Claude Code), so there is no daily picture limit like Cloudflare's.
The main character is drawn once per video in a few poses and placed into the scenes that need it, so it
looks the same every time. Every drawing is looked at (picture_check) and redrawn if arms, legs or faces are
broken or anything else is wrong.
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
    "Anime-like": ("polished anime-style illustration like a TV anime frame: clean confident line art with "
                   "varied line weight, cel shading with two tones of shadow and a soft highlight on skin, hair "
                   "drawn as layered locks with a shine band, expressive natural-sized eyes with a catch-light, "
                   "small simple nose and mouth, softly painted gradient skies and detailed painted backgrounds "
                   "with atmospheric depth and warm rim light. Anime is a DRAWING TECHNIQUE, not an ethnicity: "
                   "people still look like they come from the "
                   "place and era in the description (British Edwardians have European features and period clothes; "
                   "Indian characters have South Asian features; modern Americans look contemporary American). "
                   "Never use generic large-eyed East-Asian anime faces when the setting is a different culture. "
                   "Never flat clip-art."),
    "Storybook": ("classic children's storybook illustration: ink outlines with soft watercolour-like fills "
                  "and gentle gradients, warm rich period colours, true-to-life proportions and faces with natural "
                  "skin tones that match the place and era, detailed painted backgrounds, never flat clip-art"),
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


POSES = {
    "stand": "standing relaxed, weight on one leg, one hand gesturing as if talking",
    "wave": "waving with one raised hand, a big smile",
    "point": "pointing ahead with one arm, looking curious",
    "walk": "walking, side-on three-quarter view, one leg forward, arms swinging",
}


class Hero(BaseModel):
    svg: str = Field(description="The character drawn once in EACH pose: one SVG <g id=\"hero-POSE\">...</g> "
                                 "element per pose, all inside one <g>. Each has its feet at (0,0) and the body "
                                 "going up to about y=-300, centred on x=0. No <svg> wrapper.")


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


def _best(tries: list[tuple[object, object]]):
    """The drawing whose check found the fewest problems (then the best score)."""
    def rank(item):
        v = item[1]
        return (0, 0) if v is None else (-len(v.problems), v.score)
    return max(tries, key=rank)[0]


def _feedback(v) -> str:
    if not v or not v.problems:
        return ""
    return ("\n\nYOUR PREVIOUS DRAWING WAS REJECTED by the art director. Fix every one of these problems "
            "this time:\n" + "\n".join(f"- {p}" for p in v.problems) + "\n")


def hero_sheet(hero_svg: str, poses: list[str]) -> Image.Image:
    """All the poses side by side, so they can be checked together."""
    uses = "".join(f'<use href="#hero-{p}" transform="translate({150 + 300 * i},420)"/>' for i, p in enumerate(poses))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {300 * len(poses)} 480">'
           f'<rect width="100%" height="100%" fill="#f4f1ea"/><defs>{hero_svg}</defs>{uses}</svg>')
    return render(svg, size=(300 * len(poses), 480))


def hero_poses(hero_svg: str) -> list[str]:
    return [p for p in POSES if f'id="hero-{p}"' in hero_svg]


def hero(character: str, style: str) -> str:
    """The character's drawing in a few poses (SVG groups hero-stand, hero-wave...), made once per video and
    reused in the scenes. Checked, and redrawn if an arm, a leg or the face is broken."""
    from . import picture_check

    key = f"{style}|{character}"
    with _LOCK:
        if key in _HEROES:
            return _HEROES[key]
        pose_list = "\n".join(f'  <g id="hero-{p}">: {d}' for p, d in POSES.items())
        tries, verdict = [], None
        for attempt in range(max(1, config.PICTURE_TRIES if config.PICTURE_CHECK else 1)):
            h = _ask(f"""Draw this cartoon character as SVG code: {character}

Art style: {_style(style)}.{_context()}
Rules:
- Return one <g> element (no <svg> wrapper) that holds the SAME character drawn in each of these poses:
{pose_list}
  Every pose has its feet or base at (0,0), is centred on x=0, about 300 units tall (from y=0 up to about
  y=-300) and at most 260 wide. Same face, hair, colours and clothes in every pose.
- A friendly, appealing design with expressive eyes and a clear face. Draw every arm, hand, leg and foot
  fully and JOINED to the body at the right place (shoulders, hips), bending the natural way. Build each
  limb as one connected shape, not loose pieces. Simple bold shapes, outlines, highlights and shading.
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
- No text, no <image>, no <script>, no external links.{_feedback(verdict)}""", Hero).svg
            h = _clean(h)
            if not hero_poses(h) and 'id="hero"' in h:  # drew only one pose: use it as the standing pose
                h = h.replace('id="hero"', 'id="hero-stand"', 1)
            if "<g" not in h or not hero_poses(h):
                verdict = None
                continue
            if not config.PICTURE_CHECK:
                tries.append((h, None))
                break
            verdict = picture_check.check(hero_sheet(h, hero_poses(h)), character, style, sheet=True)
            print(f"Main character, drawing {attempt + 1}: " + _describe(verdict))
            tries.append((h, verdict))
            if picture_check.good(verdict):
                break
        if not tries:
            raise DrawError("Claude didn't draw the character.")
        h = _best(tries)
        _HEROES[key] = h
        return h


def shows_character(visual: str, character: str) -> bool:
    """Whether the scene's description includes the main character (by the first words of their look)."""
    name = re.sub(r"^(a|an|the)\s+", "", character.split(",")[0].strip().lower())
    words = name.split()[:3]
    return bool(words) and " ".join(words) in visual.lower()


def _describe(v) -> str:
    if v is None:
        return "not checked (no checker free right now)"
    return f"score {v.score}" + (", problems: " + "; ".join(v.problems) if v.problems else ", no problems")


def scene(visual: str, character: str, style: str) -> Image.Image:
    """Draws one scene, checks it, and redraws it (up to PICTURE_TRIES times) until it is good."""
    from . import picture_check

    hero_svg = hero(character, style) if character else ""
    poses = hero_poses(hero_svg)
    hero_note = (f"""- The main character ({character}) is already drawn for you, in these poses:
  {", ".join(f"#hero-{p} ({POSES[p].split(',')[0]})" for p in poses)}
  (feet at 0,0, about 300 units tall). Include the main character ONLY if this scene's description shows
  them; leave them out of scenes about other people, places or events they weren't part of.
  When they are in it, place ONE pose that fits the action with
  <use href="#hero-POSE" transform="translate(X,Y) scale(S)"/> (S between 0.5 and 2.2; a negative x scale
  mirrors it, so they can face the other way). They must stand firmly ON the ground or a surface at the right
  depth (feet on the floor line, a soft shadow under the feet, never floating, never inside fire, walls or
  furniture). Usually large enough to be the star, but small (S 0.5 to 0.8) in a huge wide shot.
  Keep their face in the upper-middle of the picture (between 25% and 60% of the height), because captions
  appear at about 74% of the height. Furniture and props go beside or behind them, never through their body.
  Never draw a second, different version of the main character, and don't draw extra hands or arms on them.
  Do not define anything with an id starting with "hero"."""
                 if hero_svg else "- Draw the main subject large and clear in the middle.")
    tries, verdict = [], None
    attempts = max(1, config.PICTURE_TRIES if config.PICTURE_CHECK else 1)
    for attempt in range(attempts):
        art = _ask(f"""Draw this scene of a YouTube Shorts cartoon as one SVG picture:

{visual}

Art style: {_style(style)}.{_context()}
{SCENE_RULES.format(W=W, H=H, hero_note=hero_note)}{_feedback(verdict)}""", SceneArt).svg
        svg = _clean(art)
        m = re.search(r"<svg\b[^>]*>", svg)
        if not m:
            continue
        placed = "#hero-" in svg
        if hero_svg and placed:
            svg = svg[:m.end()] + "<defs>" + hero_svg + "</defs>" + svg[m.end():]
        try:
            img = render(svg)
        except DrawError as e:
            print(f"Scene drawing {attempt + 1} couldn't be rendered: {e}")
            continue
        if not config.PICTURE_CHECK:
            return img
        if hero_svg and not placed and shows_character(visual, character):
            # It drew its own (different, often broken) version of the main character instead of the real one.
            verdict = picture_check.Verdict(score=1, problems=[
                "the main character is in this scene, so place them with <use href=\"#hero-POSE\" .../> "
                "instead of drawing them yourself"])
        else:
            verdict = picture_check.check(img, visual, style)
        print(f"Scene drawing {attempt + 1} ({visual[:50]}...): " + _describe(verdict))
        tries.append((img, verdict))
        if picture_check.good(verdict):
            break
    if not tries:
        raise DrawError("Claude's drawing isn't an SVG picture.")
    return _best(tries)


SCENE_RULES = """Rules:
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
- People and animals: every arm, hand, leg and foot whole and JOINED to the body, bending the natural way;
  every face with both eyes, a nose and a mouth in the right places.
- Keep it under about 14,000 characters."""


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
