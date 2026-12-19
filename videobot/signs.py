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
MAX_INSETS = 4  # K, Dec 18: only where it helps, not in every scene
SALUTE = re.compile(r"\bsalut(?:e|es|ing|ed)\b[^.;]*\b(forehead|brim|cap|hat|brow|temple)\b|"
                    r"\b(forehead|brim|brow|temple)\b[^.;]*\bsalut|\b(scout|guide)(?:'s)?\s+salute\b|\bsaluting\b", re.I)
CUB_SIGN = re.compile(r"\b(cub|brownie)s?\s+(sign|salute)\b|\btwo fingers\b", re.I)


def kind_for(narration: str) -> str:
    """Which sign a scene's narration (or picture description) shows: "scout_sign" (also the Guide sign),
    "scout_salute" (the sign raised to the forehead), "left_handshake" or ""."""
    if LEFT_SHAKE.search(narration or ""):
        return "left_handshake"
    if SALUTE.search(narration or "") and not CUB_SIGN.search(narration or ""):
        return "scout_salute"
    if SCOUT_SIGN.search(narration or "") and not CUB_SIGN.search(narration or ""):
        return "scout_sign"
    return ""


# Picture makers can't draw the Scout sign (Dec 19, Part 13: V signs, one finger, four fingers, in nearly every
# try, even with three redraws). So a picture never tries: the gesture is taken out of its description, people
# stand with their arms at rest, and the exact sign or salute is drawn by code in the corner inset.
_GESTURE = re.compile(
    r"\b(?:(?:is\s+|are\s+)?(?:raising|raises|raised|making|makes|giving|gives|holding up|holds up|holding|shows?|showing|"
    r"doing|does|forming|forms|with|in|flashing|flashes)\s+)?(?:(?:the|a|an|his|her|their|one)\s+)?(?:right\s+hand\s+)?"
    r"(?:(?:in|up in)\s+(?:the|a)\s+)?(?:proper\s+|correct\s+)?(?:three[- ]finger(?:ed)?\s+)?(?:Scout|Guide)?(?:'s)?\s*"
    r"(?:sign|salute)\b(?:(?!\s(?:at|in|inside|by|on|near|beside|under|before)\s)[^,.;])*|"
    r"\bsalut(?:e|es|ing)\b(?:(?!\s(?:at|in|inside|by|on|near|beside|under|before)\s)[^,.;])*|\bthree fingers\b[^,.;]*|\bthumb\b[^,.;]*\blittle finger\b[^,.;]*|"
    r"\b(?:two|three|four)[- ]finger(?:ed)?\b[^,.;]*|\bV[- ]sign\b[^,.;]*", re.I)
_HAND_CLOSE_UP = re.compile(r"\b(?:close[- ]?up|extreme close)\b[^.;]{0,40}\b(hand|hands|fingers?|thumb)\b", re.I)
REST = ("Every person stands naturally with both arms relaxed at their sides and hands simple and still: no hand "
        "signs, no salutes, no raised hands.")


def shows_gesture(visual: str) -> bool:
    return bool(kind_for(visual) in ("scout_sign", "scout_salute") or _HAND_CLOSE_UP.search(visual or "")
                and re.search(r"\b(sign|salute|fingers?)\b", visual or "", re.I))


def without_gesture(visual: str) -> str:
    """The picture description with the Scout sign or salute taken out (it is drawn in the inset instead)."""
    if _HAND_CLOSE_UP.search(visual or ""):
        place = re.search(r"\b(?:at|in|inside|by|on)\s+(?:an?|the)\s+[^,.;]*\b(camp|tent|field|hall|clearing|"
                          r"village|park|island|forest|campfire)\b[^,.;]*", visual, re.I)
        return (f"A peaceful wide view {place.group(0) if place else 'of the Scout camp'}, with tents and a flag; "
                "no hands or close-ups of people.")
    out = _GESTURE.sub("standing with both arms relaxed at the sides", visual or "")
    out = re.sub(r"(standing with both arms relaxed at the sides[\s,]*)+", "standing with both arms relaxed at the sides ",
                 out)
    out = re.sub(r"\s+([;,.])", r"\1", out).strip()
    return f"{out.rstrip(' ,;.')}. {REST}"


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


def _scout(d: ImageDraw.ImageDraw, w: int) -> None:
    """A Scout's body, neckerchief, head and hat, seen from the front (arms are drawn by the caller)."""
    d.rounded_rectangle([190, 280, 370, 600], radius=50, fill=SLEEVE, outline=LINE, width=w)
    d.polygon([(220, 285), (340, 285), (280, 380)], fill=(200, 60, 80), outline=LINE)
    d.ellipse([220, 150, 340, 280], fill=SKIN, outline=LINE, width=w)
    d.ellipse([250, 200, 262, 214], fill=LINE)
    d.ellipse([298, 200, 310, 214], fill=LINE)
    d.arc([255, 220, 305, 255], 20, 160, fill=LINE, width=w)
    d.ellipse([180, 140, 380, 180], fill=(150, 110, 60), outline=LINE, width=w)  # brim
    d.polygon([(235, 160), (280, 80), (325, 160)], fill=(150, 110, 60), outline=LINE)


def scout_offering_left(size: int) -> Image.Image:
    """A Scout seen from the front holding out the LEFT hand to shake (K, Dec 18: a hand alone can't show left
    or right). Seen from the front, a person's left hand is on the viewer's RIGHT; the right arm hangs down."""
    S = 600
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w = max(2, int(6 * size / S))
    d.rounded_rectangle([150, 300, 205, 500], radius=26, fill=SLEEVE, outline=LINE, width=w)  # right arm, down
    d.ellipse([148, 480, 208, 540], fill=SKIN, outline=LINE, width=w)
    _scout(d, w)
    d.polygon([(350, 300), (400, 290), (520, 360), (500, 400)], fill=SLEEVE, outline=LINE)  # left arm, held out
    d.line([(350, 300), (400, 290), (520, 360), (500, 400), (350, 300)], fill=LINE, width=w, joint="curve")
    d.rounded_rectangle([495, 330, 585, 395], radius=30, fill=SKIN, outline=LINE, width=w)  # open hand, side on
    d.rounded_rectangle([500, 312, 538, 350], radius=18, fill=SKIN, outline=LINE, width=w)  # thumb up
    return im.resize((size, size), Image.LANCZOS)


def scout_saluting(size: int) -> Image.Image:
    """A Scout seen from the front giving the Scout salute: the right hand, in the three-finger sign, raised to
    the hat brim (seen from the front, a person's right hand is on the viewer's LEFT)."""
    S = 600
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w = max(2, int(6 * size / S))
    d.rounded_rectangle([355, 300, 408, 500], radius=26, fill=SLEEVE, outline=LINE, width=w)  # left arm, down
    d.ellipse([353, 480, 411, 538], fill=SKIN, outline=LINE, width=w)
    # right arm: upper arm out to the side, forearm up to the brim
    for poly in ([(205, 300), (215, 350), (120, 340), (108, 295)], [(108, 295), (150, 310), (215, 205), (180, 185)]):
        d.polygon(poly, fill=SLEEVE, outline=LINE)
        d.line(poly + [poly[0]], fill=LINE, width=w, joint="curve")
    _scout(d, w)
    im.alpha_composite(hand("scout_sign", 130), (150, 80))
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
    art_img = scout_offering_left(art) if kind == "left_handshake" else scout_saluting(art) \
        if kind == "scout_salute" else hand("scout_sign", art)
    im.alpha_composite(art_img, (pad, pad))
    return im


def scene_extras(script) -> list[dict]:
    """Each scene's sign inset ({"sign": kind}), or {}: only in scenes whose narration describes the sign itself,
    and in at most MAX_INSETS scenes, so it shows where it helps and not everywhere."""
    out, used = [], 0
    for sc in script.scenes:
        # the picture never draws the sign (without_gesture), so the inset shows it wherever the scene does
        k = kind_for(getattr(sc, "visual", "")) or kind_for(getattr(sc, "narration", ""))
        if k and used < MAX_INSETS:
            out.append({"sign": k})
            used += 1
        else:
            out.append({})
    return out
