"""Word-by-word captions: big bold text, the word being spoken is highlighted."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from .config import FONTS_DIR
from .voice import Word

HIGHLIGHT = (255, 214, 0)
TEXT = (255, 255, 255)
STROKE = (0, 0, 0)

# Unicode block -> font file
_SCRIPTS = [
    ((0x0900, 0x097F), "NotoSansDevanagari.ttf"),  # Hindi, Marathi
    ((0x0D00, 0x0D7F), "NotoSansMalayalam.ttf"),
    ((0x0B80, 0x0BFF), "NotoSansTamil.ttf"),
    ((0x0C00, 0x0C7F), "NotoSansTelugu.ttf"),
]


def font_file_for(text: str) -> str:
    for ch in text:
        cp = ord(ch)
        for (lo, hi), name in _SCRIPTS:
            if lo <= cp <= hi:
                return name
    return "NotoSans.ttf"


@lru_cache(maxsize=32)
def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONTS_DIR / name), size)
    try:
        font.set_variation_by_name("ExtraBold")
    except Exception:
        pass
    return font


@dataclass
class CaptionGroup:
    words: list[Word]  # timings are global (seconds from the start of the video)
    start: float
    end: float


def group_words(words: list[Word], max_words: int = 3, max_chars: int = 18) -> list[CaptionGroup]:
    groups: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        chars = sum(len(x.text) + 1 for x in cur) + len(w.text)
        if cur and (len(cur) >= max_words or chars > max_chars):
            groups.append(cur)
            cur = []
        cur.append(w)
        if w.text.rstrip()[-1:] in ".!?,;:।":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        end = groups[i + 1][0].start if i + 1 < len(groups) else g[-1].end + 0.4
        end = min(end, g[-1].end + 0.6)
        out.append(CaptionGroup(g, g[0].start, end))
    return out


def render_group(group: CaptionGroup, active: int, width: int) -> Image.Image:
    """Draw one caption state (group with word `active` highlighted) as a transparent image."""
    texts = [w.text for w in group.words]
    size = int(width * 0.095)
    font = load_font(font_file_for(" ".join(texts)), size)
    stroke = max(3, size // 9)
    space = font.getlength(" ")
    max_w = width * 0.88

    # Lay words out on lines.
    lines: list[list[int]] = [[]]
    line_w = 0.0
    widths = [font.getlength(t) for t in texts]
    for i, wdt in enumerate(widths):
        extra = wdt + (space if lines[-1] else 0)
        if lines[-1] and line_w + extra > max_w:
            lines.append([])
            line_w = 0.0
            extra = wdt
        lines[-1].append(i)
        line_w += extra

    asc, desc = font.getmetrics()
    line_h = int((asc + desc) * 1.15)
    img_h = line_h * len(lines) + stroke * 4
    img = Image.new("RGBA", (width, img_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    y = stroke * 2
    for line in lines:
        total = sum(widths[i] for i in line) + space * (len(line) - 1)
        x = (width - total) / 2
        for i in line:
            color = HIGHLIGHT if i == active else TEXT
            draw.text((x, y), texts[i], font=font, fill=color, stroke_width=stroke, stroke_fill=STROKE)
            x += widths[i] + space
        y += line_h
    return img


class CaptionTrack:
    def __init__(self, words: list[Word], width: int):
        self.groups = group_words(words)
        self.width = width
        self._cache: dict[tuple[int, int], Image.Image] = {}

    def image_at(self, t: float) -> Image.Image | None:
        for gi, g in enumerate(self.groups):
            if g.start <= t < g.end:
                active = 0
                for wi, w in enumerate(g.words):
                    if t >= w.start:
                        active = wi
                key = (gi, active)
                if key not in self._cache:
                    self._cache[key] = render_group(g, active, self.width)
                return self._cache[key]
        return None
