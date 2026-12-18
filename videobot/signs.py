"""Hand signs drawn by code, so what the viewer sees always matches what the narration says.

K, Dec 18: the picture maker can't draw hands. In the three-finger video the narration said "three fingers up,
thumb over the little finger" while the pictures showed something else, and in the left handshake video every
picture showed an ordinary right-hand shake. Like the Morse dots and dashes, these signs are now drawn by the
bot's own code on a card over the picture, in every scene whose narration describes them:

- the Scout and Guide sign: right hand, index, middle and ring fingers straight up, the thumb holding down the
  little finger (scouting.md);
- the left handshake: an open LEFT hand, with "LEFT" written under it (the picture itself is a real left-hand
  shake: see images.left_handshake, which mirrors a right-hand shake).
"""
from __future__ import annotations

import re

from PIL import Image, ImageDraw

SKIN = (236, 188, 150)
LINE = (120, 72, 48)
SLEEVE = (176, 150, 96)  # khaki uniform sleeve
CARD = (255, 252, 244)
ACCENT = (255, 176, 32)
INK = (32, 28, 48)

# What the narration has to say for the card to show (the sign itself, not a passing mention of Scouts).
SCOUT_SIGN = re.compile(r"\b(scout|guide)(?:'s)?\s+(sign|salute)\b|\bthree[- ]finger(?:ed)?\s+(sign|salute)\b|"
                        r"\bthree fingers\b|\blittle finger\b|\bthumb (?:holds?|over|on|covers?|presses?)\b", re.I)
LEFT_SHAKE = re.compile(r"\bleft[- ]?hand(?:ed)?[- ]?(?:hand)?(?:shake|shaking|clasp)|\bleft[- ]handshakes?\b|"
                        r"\bshak\w*\s+(?:\w+\s+){0,3}left hands?\b|\bleft hands?\s+(?:\w+\s+){0,4}shak\w*", re.I)
MAX_INSETS = 2  # K, Dec 18: only where it helps, not in every scene
CUB_SIGN = re.compile(r"\b(cub|brownie)s?\s+(sign|salute)\b|\btwo fingers\b", re.I)


def kind_for(narration: str) -> str:
    """Which sign a scene's narration describes: "scout_sign" (also the Guide sign), "left_handshake" or ""."""
    if LEFT_SHAKE.search(narration or ""):
        return "left_handshake"
    if SCOUT_SIGN.search(narration or "") and not CUB_SIGN.search(narration or ""):
        return "scout_sign"
    return ""


def _finger(d: ImageDraw.ImageDraw, x0: float, x1: float, top: float, bottom: float, s: float) -> None:
    r = (x1 - x0) / 2
    d.rounded_rectangle([x0, top, x1, bottom], radius=r, fill=SKIN, outline=LINE, width=max(2, int(6 * s)))
    for k in (0.42, 0.66):  # knuckle creases
        y = top + (bottom - top) * k
        d.line([x0 + r * 0.5, y, x1 - r * 0.5, y], fill=LINE, width=max(1, int(3 * s)))


def _thumb(im: Image.Image, length: int, width: int, angle: float, at: tuple[int, int], s: float) -> None:
    """A rounded thumb, turned by `angle` degrees (counter-clockwise from pointing up), its base centre at `at`."""
    t = Image.new("RGBA", (width + 8, length + 8), (0, 0, 0, 0))
    td = ImageDraw.Draw(t)
    td.rounded_rectangle([4, 4, width + 3, length + 3], radius=width // 2, fill=SKIN, outline=LINE,
                         width=max(2, int(6 * s)))
    td.line([width * 0.3 + 4, length * 0.45, width * 0.7 + 4, length * 0.45], fill=LINE, width=max(1, int(3 * s)))
    t = t.rotate(angle, expand=True, resample=Image.BICUBIC)
    import math
    a = math.radians(angle)
    # the base (bottom centre before turning) moves with the turn; place it at `at`
    cx, cy = t.width / 2, t.height / 2
    bx, by = 0, (length + 8) / 2  # base offset from the centre, before turning
    rx, ry = bx * math.cos(a) + by * math.sin(a), -bx * math.sin(a) + by * math.cos(a)
    im.alpha_composite(t, (int(at[0] - cx - rx), int(at[1] - cy - ry)))


def hand(kind: str, size: int) -> Image.Image:
    """A hand drawn on a transparent square (size x size). "scout_sign": a RIGHT hand, palm towards the viewer,
    index, middle and ring fingers up, the thumb across the palm holding the little finger down. "open_left": an
    open LEFT hand, palm towards the viewer."""
    S = 600
    s = size / S
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w = max(2, int(6 * s))
    # Sleeve and wrist
    d.rounded_rectangle([205, 500, 395, 640], radius=30, fill=SLEEVE, outline=LINE, width=w)
    d.rectangle([228, 470, 372, 512], fill=SKIN, outline=LINE, width=w)
    if kind == "scout_sign":
        # Seen palm-on, a right hand has its little finger on the viewer's left and its thumb on the right.
        _finger(d, 214, 270, 130, 330, s)   # ring
        _finger(d, 274, 330, 95, 330, s)    # middle
        _finger(d, 334, 390, 125, 330, s)   # index
        d.rounded_rectangle([170, 250, 410, 500], radius=70, fill=SKIN, outline=LINE, width=w)  # palm
        # The little finger, folded down onto the palm
        d.rounded_rectangle([168, 262, 226, 372], radius=28, fill=(226, 174, 136), outline=LINE, width=w)
        # The thumb, across the palm from its base on the right, its tip pressing on the little finger
        _thumb(im, 230, 62, 62, (392, 430), s)
    else:  # an open left hand: seen palm-on, its thumb is on the viewer's LEFT
        _finger(d, 230, 278, 150, 330, s)   # index
        _finger(d, 282, 330, 110, 330, s)   # middle
        _finger(d, 334, 382, 128, 330, s)   # ring
        _finger(d, 386, 428, 185, 340, s)   # little
        _thumb(im, 190, 60, 40, (262, 440), s)  # behind the palm, so it grows out of it
        d.rounded_rectangle([200, 260, 430, 500], radius=70, fill=SKIN, outline=LINE, width=w)  # palm
        d.line([(250, 360), (330, 400)], fill=LINE, width=max(1, int(3 * s)))  # palm crease
    return im.resize((size, size), Image.LANCZOS)


def scout_offering_left(size: int) -> Image.Image:
    """A Scout seen from the front holding out the LEFT hand to shake (K, Dec 18: a hand alone can't show left
    or right). Seen from the front, a person's left hand is on the viewer's RIGHT; the right arm hangs down."""
    S = 600
    s = size / S
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w = max(2, int(6 * s))
    # Right arm (viewer's left), hanging down
    d.rounded_rectangle([150, 300, 205, 500], radius=26, fill=SLEEVE, outline=LINE, width=w)
    d.ellipse([148, 480, 208, 540], fill=SKIN, outline=LINE, width=w)
    # Body: khaki shirt, neckerchief
    d.rounded_rectangle([190, 280, 370, 600], radius=50, fill=SLEEVE, outline=LINE, width=w)
    d.polygon([(220, 285), (340, 285), (280, 380)], fill=(200, 60, 80), outline=LINE)
    # Left arm (viewer's right), held out to shake
    d.polygon([(350, 300), (400, 290), (520, 360), (500, 400)], fill=SLEEVE, outline=LINE)
    d.line([(350, 300), (400, 290), (520, 360), (500, 400), (350, 300)], fill=LINE, width=w, joint="curve")
    d.rounded_rectangle([495, 330, 585, 395], radius=30, fill=SKIN, outline=LINE, width=w)  # open hand, side on
    d.rounded_rectangle([500, 312, 538, 350], radius=18, fill=SKIN, outline=LINE, width=w)  # thumb up
    # Head and hat
    d.ellipse([220, 150, 340, 280], fill=SKIN, outline=LINE, width=w)
    d.ellipse([250, 200, 262, 214], fill=LINE)
    d.ellipse([298, 200, 310, 214], fill=LINE)
    d.arc([255, 220, 305, 255], 20, 160, fill=LINE, width=w)
    d.ellipse([180, 140, 380, 180], fill=(150, 110, 60), outline=LINE, width=w)  # brim
    d.polygon([(235, 160), (280, 80), (325, 160)], fill=(150, 110, 60), outline=LINE)
    return im.resize((size, size), Image.LANCZOS)


def card(kind: str, w: int) -> Image.Image:
    """A small inset with the sign, for a corner of the picture (K, Dec 18: the storybook picture stays full
    screen; the inset only makes the gesture exact, with no words on it)."""
    cw = int(w * 0.32)
    pad = int(w * 0.015)
    art = cw - 2 * pad
    ch = pad + art + pad
    im = Image.new("RGBA", (cw + 4, ch + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([4, 8, cw + 3, ch + 7], radius=int(w * 0.03), fill=(0, 0, 0, 80))  # shadow
    d.rounded_rectangle([0, 0, cw - 1, ch], radius=int(w * 0.03), fill=CARD + (235,), outline=ACCENT,
                        width=max(3, w // 200))
    art_img = scout_offering_left(art) if kind == "left_handshake" else hand("scout_sign", art)
    im.alpha_composite(art_img, (pad, pad))
    return im


def scene_extras(script) -> list[dict]:
    """Each scene's sign inset ({"sign": kind}), or {}: only in scenes whose narration describes the sign itself,
    and in at most MAX_INSETS scenes, so it shows where it helps and not everywhere."""
    out, used = [], 0
    for sc in script.scenes:
        k = kind_for(getattr(sc, "narration", ""))
        if k and used < MAX_INSETS:
            out.append({"sign": k})
            used += 1
        else:
            out.append({})
    return out
