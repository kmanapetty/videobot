"""Official logos and emblems, shown only from their official files, never drawn or changed.

Picture AIs can't draw them (the Guide trefoil came out as a clover or a flower in the Dec 14 video), and the
organisations don't allow redrawing either: WOSM says its emblem artwork "should never be reproduced or adapted".
So a close-up of a mark (a scene with no people in it) is made from the official file in assets/official/, placed
unchanged on a plain backdrop. With no official file, visual_refs takes the mark out of the pictures.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from PIL import Image, ImageFilter

FOLDER = Path(__file__).parent / "assets" / "official"
_NO_PEOPLE = re.compile(r"\bno (?:people|person|one|humans?)\b", re.I)


def official_files() -> list[dict]:
    """The official artwork files that can be used: [{name, file, keywords, backdrop, source}]."""
    try:
        entries = json.loads((FOLDER / "index.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    return [e for e in entries if (FOLDER / e.get("file", "")).is_file()]


def which(text: str) -> dict | None:
    """The official file a description is about, if any."""
    low = (text or "").lower()
    return next((e for e in official_files()
                 if any(re.search(rf"(?<![a-z]){re.escape(k.lower())}(?![a-z])", low) for k in e.get("keywords", []))),
                None)


def strip_marks(visual: str) -> str:
    """A scene with people can't show an official mark (a picture maker paints it wrong on a badge or flag), so
    the parts of the description that mention one are taken out. Close-ups ("no people") are left as they are."""
    if close_up(visual) or not which(visual):
        return visual
    keys = [k.lower() for e in official_files() for k in e.get("keywords", [])]
    for k in keys:  # first just the phrase: "... neckerchief with a small gold trefoil badge" keeps the neckerchief
        visual = re.sub(rf"\s*\b(?:with|wearing|bearing|showing)\s+(?:an?|the)\s+[^,;:]*?(?<![a-z]){re.escape(k)}(?![a-z])"
                        r"(?:\s+(?:badge|emblem|logo|symbol|pin))?", "", visual, flags=re.I)
    parts = re.split(r"(,\s*|;\s*|:\s*)", visual)
    kept = []
    for part in parts:
        low = part.lower()
        if any(re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", low) for k in keys):
            if kept and re.fullmatch(r",\s*|;\s*|:\s*", kept[-1]):
                kept.pop()  # its comma goes too
            continue
        kept.append(part)
    return "".join(kept).strip(" ,;:")


def close_up(visual: str) -> dict | None:
    """The official mark a scene is ABOUT: a scene that names one and has no people in it."""
    scene = re.sub(r"\s*\bThe main character is .+$", "", visual or "", flags=re.S)
    return which(scene) if _NO_PEOPLE.search(scene) else None


def backdrop(colour=(30, 110, 220), size=(1152, 2048)) -> Image.Image:
    """A soft, lit backdrop in one colour: lighter in the middle, darker at the edges."""
    import random

    w, h = size
    inner = tuple(min(255, int(c * 1.35) + 30) for c in colour)
    outer = tuple(int(c * 0.6) for c in colour)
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


def close_up_picture(entry: dict, size=(1152, 2048)) -> Image.Image:
    mark = Image.open(FOLDER / entry["file"]).convert("RGBA")
    return place(backdrop(tuple(entry.get("backdrop") or (30, 110, 220)), size), mark)


def place(background: Image.Image, mark: Image.Image, width_share: float = 0.62) -> Image.Image:
    """Puts the official mark, unchanged (only scaled), in the middle of a background picture, with a soft shadow so it sits on the surface."""
    bg = background.convert("RGBA")
    w = int(bg.width * width_share)
    mark = mark.crop(mark.getchannel("A").getbbox())  # the emblem itself, without the empty margin
    mark = mark.resize((w, int(w * mark.height / mark.width)), Image.LANCZOS)
    x, y = (bg.width - w) // 2, int(bg.height * 0.46 - mark.height / 2)
    shadow = Image.new("RGBA", mark.size, (0, 0, 0, 0))
    shadow.putalpha(mark.getchannel("A").point(lambda a: int(a * 0.45)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(w // 40))
    off = max(4, w // 45)
    bg.alpha_composite(shadow, (x + off, y + off))
    bg.alpha_composite(mark, (x, y))
    return bg.convert("RGB")
