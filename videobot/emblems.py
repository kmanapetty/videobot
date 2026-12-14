"""The official Scout and Guide emblems, drawn exactly by code.

Picture AIs can't draw these right: the Guide trefoil came out as a four or five petal clover, heart-shaped
leaves or a flower in every scene of the Dec 14 trefoil video, even after three tries each. K asked for official
symbols, used properly. So a close-up of an emblem gets its background from the picture maker (with nothing in
the middle) and the emblem itself is drawn here and placed on top.

- World Trefoil (WAGGGS): a gold trefoil. The three leaves are the three parts of the Promise, the two stars the
  Promise and the Law, the vein up the middle a compass needle, and the base of the stalk the flame of the love
  of humanity. Shown gold on bright blue.
- World Scout Emblem (WOSM): a white fleur-de-lis with two five-pointed stars and a band, on purple, inside a
  white rope circle tied at the bottom with a reef knot.
"""
from __future__ import annotations

import math
import re

from PIL import Image, ImageFilter

TREFOIL, SCOUT = "trefoil", "scout emblem"

_TREFOIL_WORDS = re.compile(r"\btrefoil\b", re.I)
_SCOUT_WORDS = re.compile(r"fleur[- ]de[- ]l[iy]s|world scout emblem|scout (?:badge|emblem)", re.I)
_NO_PEOPLE = re.compile(r"\bno (?:people|person|one|humans?)\b", re.I)


def which(text: str) -> str:
    """Which official emblem a description mentions ("" if none)."""
    if _TREFOIL_WORDS.search(text or ""):
        return TREFOIL
    if _SCOUT_WORDS.search(text or ""):
        return SCOUT
    return ""


def close_up(visual: str) -> str:
    """The emblem a scene is ABOUT: a scene that shows an emblem and no people. "" for any other scene."""
    scene = re.sub(r"\s*\bThe main character is .+$", "", visual or "", flags=re.S)
    return which(scene) if _NO_PEOPLE.search(scene) else ""


def background_prompt(visual: str) -> str:
    """The picture maker's part of an emblem close-up: the place and light only, with the middle left empty."""
    text = re.sub(r"\s*\bThe main character is .+$", "", visual or "", flags=re.S)
    text = re.sub(r"(?:the main character,\s*)?\b(?:an?|the)\s[^,.]*?(?:trefoil|fleur[- ]de[- ]l[iy]s|emblem|badge)"
                  r"(?:\s+badge)?(?:,?\s*with no face)?", "an empty spot", text, flags=re.I)
    text = re.sub(r"\b(?:gleaming|shining|glowing)?\s*as it (rests|lies|sits)\b", r"\1", text, flags=re.I)
    text = re.sub(r",?\s*as its\b[^,.]*", "", text, flags=re.I)  # "as its three leaves light up..."
    text = re.sub(r"\b(?:gleaming|shining|glowing|shiny)\b,?\s*", "", text, flags=re.I)
    return (f"Background only: {text.strip(' ,.')}. The centre of the picture is an empty, plain, uncluttered "
            "surface with nothing on it, no objects, no badge, no symbol, no people")


def _star(cx: float, cy: float, r: float, rot: float = 0.0) -> str:
    pts = []
    for k in range(10):
        a = math.radians(rot - 90 + 36 * k)
        rr = r if k % 2 == 0 else r * 0.42
        pts.append(f"{cx + rr * math.cos(a):.1f},{cy + rr * math.sin(a):.1f}")
    return "M" + " L".join(pts) + " Z"


_LEAF = ("M 0,0 C -40,-40 -190,-110 -190,-230 C -190,-310 -100,-350 -30,-332 C -15,-328 -5,-342 0,-360 "
         "C 5,-342 15,-328 30,-332 C 100,-350 190,-310 190,-230 C 190,-110 40,-40 0,0 Z")


def trefoil_svg(size: int = 1000) -> str:
    """The World Trefoil in gold (transparent around it)."""
    gold = "url(#gold)"
    edge = "#8a5a00"
    detail = "#9c6b00"
    leaves = "".join(f'<path d="{_LEAF}" transform="rotate({a}) translate(0,-14) scale({k})" fill="{gold}" stroke="{edge}" stroke-width="10"/>'
                     for a, k in ((-62, 0.88), (62, 0.88), (0, 1)))
    # The compass needle runs up the middle leaf; the stars sit in the side leaves.
    needle = ('<path d="M 0,-345 L 26,-185 L 0,-40 L -26,-185 Z" fill="none" stroke="{d}" stroke-width="9"/>'
              '<path d="M 0,-345 L 26,-185 L -26,-185 Z" fill="{d}"/>').format(d=detail)
    sx, sy = 200 * math.sin(math.radians(62)) * 1.02, -200 * math.cos(math.radians(86)) * 1.0
    stars = (f'<path d="{_star(-sx, sy - 30, 58, -4)}" fill="{detail}"/>'
             f'<path d="{_star(sx, sy - 30, 58, 4)}" fill="{detail}"/>')
    # The stalk, ending in a flame at its base.
    stalk = ('<path d="M -24,-60 C -24,80 -20,170 -16,235 C -70,265 -78,330 -40,372 C -44,338 -26,318 -12,312 '
             'C -26,350 -10,392 0,410 C 10,392 26,350 12,312 C 26,318 44,338 40,372 C 78,330 70,265 16,235 '
             'C 20,170 24,80 24,-60 Z" transform="scale(0.95,0.72)" fill="{g}" stroke="{e}" stroke-width="10"/>').format(g=gold, e=edge)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="-500 -545 1000 1000">
<defs><linearGradient id="gold" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#fff1b0"/><stop offset="0.35" stop-color="#ffd54f"/>
<stop offset="0.7" stop-color="#f2b01e"/><stop offset="1" stop-color="#c88a00"/></linearGradient></defs>
{stalk}{leaves}{needle}{stars}
</svg>"""


def scout_svg(size: int = 1000) -> str:
    """The World Scout Emblem: white fleur-de-lis on purple in a white rope circle with a reef knot."""
    purple, white = "#622599", "#ffffff"
    centre = "M 0,-330 C 85,-245 112,-140 58,-20 L 58,45 L -58,45 L -58,-20 C -112,-140 -85,-245 0,-330 Z"
    side = ("M 62,45 C 70,-40 125,-125 205,-132 C 268,-137 300,-88 284,-36 C 272,2 232,8 214,-16 "
            "C 238,-26 244,-64 216,-80 C 172,-104 118,-38 104,45 Z")
    tails = ("M -46,95 C -62,150 -118,178 -170,168 C -128,150 -104,124 -96,95 Z "
             "M 46,95 C 62,150 118,178 170,168 C 128,150 104,124 96,95 Z "
             "M -34,95 L 0,205 L 34,95 Z")
    band = '<rect x="-140" y="40" width="280" height="55" rx="10" fill="{w}"/>'.format(w=white)
    lis = (f'<path d="{centre}" fill="{white}"/><path d="{side}" fill="{white}"/>'
           f'<path d="{side}" transform="scale(-1,1)" fill="{white}"/><path d="{tails}" fill="{white}"/>{band}'
           f'<path d="{_star(236, -96, 20)}" fill="{purple}"/><path d="{_star(-236, -96, 20)}" fill="{purple}"/>')
    # Rope: a twisted white ring, then a reef knot at the bottom.
    rope = (f'<circle r="400" fill="none" stroke="{white}" stroke-width="34"/>'
            f'<circle r="400" fill="none" stroke="{purple}" stroke-width="5" stroke-dasharray="6 26" '
            f'transform="rotate(10)" opacity="0.55"/>')
    knot = (f'<g transform="translate(0,400)">'
            f'<rect x="-90" y="-38" width="180" height="76" rx="38" fill="{purple}"/>'
            f'<path d="M -95,-18 C -40,-60 40,-60 95,-18" fill="none" stroke="{white}" stroke-width="26" '
            f'stroke-linecap="round"/>'
            f'<path d="M -95,18 C -40,60 40,60 95,18" fill="none" stroke="{white}" stroke-width="26" '
            f'stroke-linecap="round"/>'
            f'<path d="M -40,-38 C -15,-5 15,5 40,38 M 40,-38 C 15,-5 -15,5 -40,38" fill="none" '
            f'stroke="{white}" stroke-width="22" stroke-linecap="round"/></g>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="-500 -500 1000 1000">
<circle r="420" fill="{purple}"/>{lis}{rope}{knot}
</svg>"""


def render(name: str, size: int = 1000) -> Image.Image:
    import io

    import resvg_py

    svg = trefoil_svg(size) if name == TREFOIL else scout_svg(size)
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg))
    return Image.open(io.BytesIO(png)).convert("RGBA")


def backdrop(name: str, size=(1152, 2048)) -> Image.Image:
    """A soft, lit backdrop in the emblem's own colours: bright blue for the trefoil, warm khaki for the Scout
    emblem (its purple is in the emblem itself)."""
    import random

    w, h = size
    inner, outer = ((90, 175, 255), (10, 70, 180)) if name == TREFOIL else ((236, 222, 190), (150, 125, 85))
    small = Image.new("RGB", (64, 114))
    cx, cy = 32, 114 * 0.44
    px = small.load()
    for y in range(114):
        for x in range(64):
            d = min(1.0, (((x - cx) / 40) ** 2 + ((y - cy) / 70) ** 2) ** 0.5)
            px[x, y] = tuple(int(a + (b - a) * d) for a, b in zip(inner, outer))
    img = small.resize(size, Image.BICUBIC)
    rnd = random.Random(7)  # a faint cloth-like grain, the same every time
    grain = Image.new("L", (w // 8, h // 8))
    grain.putdata([rnd.randint(118, 138) for _ in range(grain.width * grain.height)])
    grain = grain.resize(size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(2))
    return Image.blend(img, Image.merge("RGB", (grain, grain, grain)), 0.06)


def close_up_picture(name: str, size=(1152, 2048)) -> Image.Image:
    return place(backdrop(name, size), name)


def place(background: Image.Image, name: str, width_share: float = 0.62) -> Image.Image:
    """Puts the emblem in the middle of a background picture, with a soft shadow so it sits on the surface."""
    bg = background.convert("RGBA")
    w = int(bg.width * width_share)
    mark = render(name, 1000)
    mark = mark.crop(mark.getchannel("A").getbbox())  # the emblem itself, without the empty margin
    mark = mark.resize((w, int(w * mark.height / mark.width)), Image.LANCZOS)
    x, y = (bg.width - w) // 2, int(bg.height * 0.46 - mark.height / 2)
    shadow = Image.new("RGBA", mark.size, (0, 0, 0, 0))  # noqa: E501
    shadow.putalpha(mark.getchannel("A").point(lambda a: int(a * 0.45)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(w // 40))
    off = max(4, w // 45)
    bg.alpha_composite(shadow, (x + off, y + off))
    bg.alpha_composite(mark, (x, y))
    return bg.convert("RGB")
