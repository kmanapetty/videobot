"""Puzzle Shorts for the Brain channel: riddles with a countdown, trick questions and memory tests.

Claude writes the puzzle (with the brain science behind it), and the video shows it on screen: the question in
a big card, a ticking 5-second timer to think, then the answer. Memory tests flash a grid of 6 objects, then
show it again with one missing.
"""
from __future__ import annotations

import math
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import FONTS_DIR

KINDS = ("riddle", "trick", "memory")
THINK_SECONDS = 5

# Objects for memory tests. A fixed list, so every object has a picture (emoji) that is sure to draw.
ITEMS = {
    "apple": "🍎", "banana": "🍌", "grapes": "🍇", "strawberry": "🍓", "watermelon": "🍉", "pineapple": "🍍",
    "carrot": "🥕", "corn": "🌽", "pizza": "🍕", "cake": "🍰", "ice cream": "🍦", "doughnut": "🍩",
    "cat": "🐱", "dog": "🐶", "rabbit": "🐰", "frog": "🐸", "penguin": "🐧", "owl": "🦉", "fish": "🐟",
    "butterfly": "🦋", "snail": "🐌", "elephant": "🐘", "turtle": "🐢", "octopus": "🐙",
    "ball": "⚽", "kite": "🪁", "balloon": "🎈", "gift": "🎁", "guitar": "🎸", "drum": "🥁", "trumpet": "🎺",
    "key": "🔑", "clock": "⏰", "umbrella": "☂", "glasses": "👓", "hat": "🎩", "shoe": "👟", "book": "📚",
    "pencil": "✏", "scissors": "✂", "lamp": "💡", "bell": "🔔", "rocket": "🚀", "bicycle": "🚲", "car": "🚗",
    "train": "🚂", "boat": "⛵", "plane": "✈", "tree": "🌳", "flower": "🌻", "sun": "☀", "moon": "🌙",
    "star": "⭐", "rainbow": "🌈", "cactus": "🌵", "mushroom": "🍄", "anchor": "⚓", "magnet": "🧲",
    "teddy bear": "🧸", "crown": "👑", "trophy": "🏆", "camera": "📷", "telephone": "☎", "house": "🏠",
}

EMOJI_FONT_URL = "https://raw.githubusercontent.com/googlefonts/noto-emoji/main/fonts/NotoColorEmoji.ttf"
_EMOJI_PATHS = [Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"),
                Path("/usr/share/fonts/noto/NotoColorEmoji.ttf"), FONTS_DIR / "NotoColorEmoji.ttf"]

INK = (34, 30, 48)
CARD = (255, 253, 245)
ACCENT = (255, 196, 0)
GOOD = (46, 196, 120)


def item_name(name: str) -> str:
    return " ".join((name or "").lower().replace("_", " ").split())


def clean_items(names: list[str]) -> list[str]:
    """Keeps up to 6 different objects from the list above (unknown names are dropped)."""
    out = []
    for n in names or []:
        n = item_name(n)
        if n.endswith("s") and n not in ITEMS and n[:-1] in ITEMS:
            n = n[:-1]
        if n in ITEMS and n not in out:
            out.append(n)
    return out[:6]


@lru_cache(maxsize=1)
def emoji_font() -> ImageFont.FreeTypeFont | None:
    """The colour emoji font (it only comes in size 109). Downloaded once if the computer lacks it."""
    for p in _EMOJI_PATHS:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), 109)
            except OSError:
                pass
    try:
        import requests
        r = requests.get(EMOJI_FONT_URL, timeout=60)
        r.raise_for_status()
        _EMOJI_PATHS[-1].write_bytes(r.content)
        return ImageFont.truetype(str(_EMOJI_PATHS[-1]), 109)
    except Exception as e:  # noqa: BLE001 - the tiles then show the words instead
        print(f"No emoji font ({e}); memory tiles show words.")
        return None


@lru_cache(maxsize=16)
def _font(size: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONTS_DIR / "NotoSans.ttf"), size)
    try:
        font.set_variation_by_name("ExtraBold")
    except Exception:
        pass
    return font


@lru_cache(maxsize=128)
def _emoji(name: str, size: int) -> Image.Image | None:
    font = emoji_font()
    if font is None or name not in ITEMS:
        return None
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((80, 80), ITEMS[name], font=font, embedded_color=True, anchor="mm")
    box = im.getbbox()
    if not box:
        return None
    im = im.crop(box)
    scale = size / max(im.size)
    return im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)


def _wrap(text: str, font, max_w: float) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        if lines and font.getlength(lines[-1] + " " + word) <= max_w:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


def text_card(text: str, w: int, answer: bool = False) -> Image.Image:
    """The question (or answer) in a big rounded card, sized to fit the width of the video."""
    pad = int(w * 0.05)
    max_w = w * 0.84 - 2 * pad
    size = int(w * 0.085)
    while True:
        font = _font(size)
        lines = _wrap(text, font, max_w)
        if (len(lines) <= 5 and all(font.getlength(x) <= max_w for x in lines)) or size <= int(w * 0.045):
            break
        size -= 2
    asc, desc = font.getmetrics()
    line_h = int((asc + desc) * 1.1)
    label = "ANSWER" if answer else ""
    label_h = int(w * 0.06) if label else 0
    cw = int(w * 0.88)
    ch = pad * 2 + line_h * len(lines) + label_h
    card = Image.new("RGBA", (cw, ch + 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([6, 12, cw - 1, ch + 11], radius=int(w * 0.05), fill=(0, 0, 0, 90))  # shadow
    d.rounded_rectangle([0, 0, cw - 6, ch], radius=int(w * 0.05), fill=CARD,
                        outline=GOOD if answer else ACCENT, width=max(4, w // 120))
    y = pad
    if label:
        lf = _font(int(w * 0.042))
        d.text(((cw - 6) / 2, y + label_h / 2 - 4), label, font=lf, fill=GOOD, anchor="mm")
        y += label_h
    for line in lines:
        d.text(((cw - 6) / 2, y + line_h / 2), line, font=font, fill=INK, anchor="mm")
        y += line_h
    return card


def grid(items: list[str], w: int, hide: int | None = None, highlight: int | None = None) -> Image.Image:
    """A 3 x 2 grid of object tiles. `hide` shows a "?" in that tile; `highlight` rings that tile in green."""
    cols, rows = 3, 2
    gap = int(w * 0.03)
    tile = int((w * 0.88 - (cols - 1) * gap) / cols)
    edge = max(8, w // 60)  # room for the rings at the outer edges
    gw, gh = cols * tile + (cols - 1) * gap + 2 * edge, rows * tile + (rows - 1) * gap + 2 * edge
    out = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    for k, name in enumerate(items[:cols * rows]):
        x, y = edge + (k % cols) * (tile + gap), edge + (k // cols) * (tile + gap)
        ring = GOOD if k == highlight else (255, 255, 255)
        d.rounded_rectangle([x, y, x + tile, y + tile], radius=tile // 6, fill=CARD, outline=ring,
                            width=max(6, w // 70) if k == highlight else max(3, w // 200))
        if k == hide:
            d.text((x + tile / 2, y + tile / 2), "?", font=_font(int(tile * 0.6)), fill=(200, 60, 80), anchor="mm")
            continue
        pic = _emoji(name, int(tile * 0.62))
        if pic is not None:
            out.alpha_composite(pic, (x + (tile - pic.width) // 2, y + int(tile * 0.1)))
            label_y = y + tile * 0.86
        else:
            label_y = y + tile / 2
        f = _font(int(tile * (0.12 if pic is not None else 0.16)))
        d.text((x + tile / 2, label_y), name, font=f, fill=INK, anchor="mm")
    return out


def timer(w: int, left: float, total: float) -> Image.Image:
    """A round countdown: the seconds left in the middle, the ring running down."""
    s = int(w * 0.3)
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = max(6, s // 18)
    d.ellipse([4, 4, s - 4, s - 4], fill=(20, 18, 30, 210))
    frac = max(0.0, min(1.0, left / total)) if total else 0
    colour = ACCENT if left > 1.5 else (240, 70, 80)
    d.ellipse([m, m, s - m, s - m], outline=(255, 255, 255, 60), width=m)
    if frac > 0:
        d.arc([m, m, s - m, s - m], start=-90, end=-90 + 360 * frac, fill=colour, width=m)
    n = max(1, math.ceil(left - 1e-6))
    d.text((s / 2, s / 2), str(n), font=_font(int(s * 0.45)), fill=(255, 255, 255), anchor="mm")
    return im


def ticks(seconds: int, out: Path, sr: int = 44100) -> Path:
    """A soft clock tick every second, then a bright "ding" when time is up."""
    n = int(sr * (seconds + 0.8))
    audio = np.zeros(n)
    t = np.arange(int(sr * 0.06)) / sr
    tick = np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 90) * 0.35
    tock = np.sin(2 * np.pi * 1400 * t) * np.exp(-t * 90) * 0.35
    for k in range(seconds):
        s = int(k * sr)
        snd = tick if k % 2 == 0 else tock
        audio[s:s + len(snd)] += snd
    t2 = np.arange(int(sr * 0.8)) / sr
    ding = (np.sin(2 * np.pi * 1320 * t2) + 0.5 * np.sin(2 * np.pi * 1980 * t2)) * np.exp(-t2 * 5) * 0.3
    s = int(seconds * sr)
    audio[s:s + len(ding)] += ding[: n - s]
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(pcm.tobytes())
    return out


def scene_extras(script) -> list[dict]:
    """What each scene shows on top of its picture: a text card, a memory grid and/or a countdown."""
    items = clean_items(getattr(script, "items", []) or [])
    missing = item_name(getattr(script, "missing", "") or "")
    hide = items.index(missing) if missing in items else (len(items) - 1 if items else None)
    out = []
    for sc in script.scenes:
        ex: dict = {}
        if getattr(sc, "screen_text", ""):
            ex["text"] = sc.screen_text.strip()
            ex["answer"] = getattr(sc, "show_items", "") == "answer" or getattr(sc, "is_answer", False)
        show = getattr(sc, "show_items", "")
        if show and items:
            ex["items"] = items
            if show == "missing":
                ex["hide"] = hide
            elif show == "answer":
                ex["highlight"] = hide
        if getattr(sc, "countdown", 0):
            ex["countdown"] = max(3, min(8, int(sc.countdown)))
        out.append(ex)
    return out


def is_puzzle(script) -> bool:
    return getattr(script, "puzzle", "") in KINDS


GUIDE = {
    "riddle": f"""A RIDDLE WITH A COUNTDOWN.
- Pick a fair, clever riddle with ONE clear answer that a viewer can get in 5 seconds (wordplay or lateral
  thinking, for example "What has keys but can't open locks?"). Prefer a fresh one over the most famous ones.
- Scenes, exactly 5 or 6:
  1. Hook (under 10 words) that dares the viewer to solve it. screen_text: a short dare ("Can you solve it?").
  2. Read the riddle. screen_text: the riddle word for word. countdown: {THINK_SECONDS}. End the narration
     with "Five seconds... go!" or similar.
  3. The reveal. Narration starts with the answer. screen_text: the answer only, short. is_answer: true.
  4. (and 5) WHY it is hard: the real brain science behind it, for example how the brain jumps to the
     usual meaning of a word (priming, mental sets, functional fixedness). Real, checkable science only.
  Last. The subscribe line.""",
    "trick": f"""A TRICK QUESTION, where the gut answer is wrong.
- Use a well-known WORD or LOGIC question that fools the fast, automatic brain, never a maths one: for
  example "How many of each animal did Moses take on the ark?" (none: it was Noah), "Say 'white' five times.
  What do cows drink?" (water), "Sam's mother has four children: Spring, Summer, Autumn and...?" (Sam), or
  "Where do they bury the survivors of a plane crash?" (nowhere). The answer must be certain.
- Scenes, exactly 5 or 6:
  1. Hook (under 10 words) that makes the viewer sure they'll get it. screen_text: a short dare.
  2. Ask the question. screen_text: the question word for word. countdown: {THINK_SECONDS}.
  3. "Most people say X..." then the right answer. screen_text: the right answer only. is_answer: true.
  4. (and 5) WHY the brain falls for it: fast and slow thinking (System 1 and System 2), the Moses
     illusion, priming. Real, checkable science only; name studies only if you're sure.
  Last. The subscribe line.""",
    "memory": f"""A 5-SECOND MEMORY TEST.
- Choose 6 different objects from this list (copy the names exactly) into "items":
  {", ".join(ITEMS)}.
  Put the one that will disappear in "missing" (one of the 6, not the first).
- Scenes, exactly 6:
  1. Hook (under 10 words) that challenges the viewer's memory. screen_text: a short dare.
  2. "Memorize these six things..." show_items: all. countdown: {THINK_SECONDS}. screen_text: "Memorize!".
  3. "One of them vanished. Which one is missing?" show_items: missing. countdown: {THINK_SECONDS}.
     screen_text: "Which one is missing?".
  4. Reveal the missing object. show_items: answer. screen_text: the object, for example "The kite!".
     is_answer: true.
  5. The brain science: short-term (working) memory holds only a few things at once, about 4 (Cowan) or
     "7 plus or minus 2" (Miller), and chunking or making a little story helps. Real, checkable science only.
  6. The subscribe line.""",
}


def prompt(kind: str, topic: str, seconds: int, language: str, style: str, instructions: str = "",
           avoid: str = "") -> str:
    kind = kind if kind in KINDS else "riddle"
    from .titles import BRAIN_TITLE_RULES
    talk = max(18, seconds - THINK_SECONDS * (2 if kind == "memory" else 1) - 3)
    words = int(talk * (2.5 if language == "English" else 2.0))
    return f"""You make PUZZLE YouTube Shorts for a brain-facts channel. Viewers play along, comment and
share, so the puzzle must be fair, fun and quick.

Puzzle type: {GUIDE[kind]}

Theme or wish from the creator: {topic}
{f"The creator also asked for this, and it comes first: {instructions}" + chr(10) if instructions else ""}{f"Don't reuse these recent puzzles: {avoid}" + chr(10) if avoid else ""}
Rules:
- Set "puzzle" to "{kind}". About {words} spoken words in total (the thinking time is added on top).
  The whole video must stay under 55 seconds.
- Speak to one friend, playful and warm: short punchy lines, "!" on exciting lines, a dash or "..." before
  the reveal. Never give the answer before the reveal scene (not in the title, hook, screen_text or
  description either).
- NO MATHS: no sums, prices, money, ages, speeds or number puzzles (like the bat-and-ball or lily-pad
  puzzles). Use words, pictures, memory and logic instead.
- No made-up statistics ("only 1 in 100 get this") and no exaggerations. Say "most people" only for
  puzzles where studies show most people get it wrong (like the Moses illusion).
- No stereotypes about any group, and words that fit every viewer.
- Never write a part or episode number. Each video makes sense on its own.
- The LAST scene invites viewers, warmly and briefly, to subscribe for more brain puzzles. Only that one call
  to action, but it may ask them to say in the comments how fast they got it.
- screen_text is short (under 20 words), written exactly as it should appear on screen, with no emojis.
- Language of the title, narration and screen_text: {language}. Simple words.
- "visual" (English, one sentence) is the background picture behind the text: a bright, playful scene that
  fits the puzzle (for example a curious cartoon owl thinking under a starry sky, a cosy puzzle room, a giant
  ticking clock). Keep the middle simple, because the question card and timer cover it. Same main character
  in each scene ("character"), and a cute cartoon brain in its natural pinkish-grey colour in most scenes
  (K wants a brain in every Brain channel video). Art style "{style}"; no text, letters or logos in the picture.
{BRAIN_TITLE_RULES}- No answer in the title. Description: 2 short sentences plus one line
  inviting viewers to subscribe for more brain puzzles. Hashtags: 5 to 8, include Shorts and puzzle tags.
- mood: playful (or mysterious for a riddle that is spooky).
"""


def write_puzzle(kind: str, topic: str, seconds: int = 40, language: str = "English", style: str = "Minimal",
                 instructions: str = "", avoid: str = ""):
    """Writes a checked puzzle script (Claude, else the free backup), then fact-checks the science part."""
    from .claude_cli import available
    from .script_writer import LAST_WRITER, ScriptError, _claude, _ensure_subscribe, _gemini, has_backup

    kind = kind if kind in KINDS else "riddle"
    text = prompt(kind, topic, seconds, language, style, instructions, avoid)
    script = None
    if available():
        try:
            script = _claude(text)
            LAST_WRITER[0] = "Claude"
        except Exception as e:  # noqa: BLE001
            if not has_backup():
                raise ScriptError(f"Claude could not write the puzzle: {e}")
            print(f"Claude failed ({e}); using the free backup instead.")
    if script is None:
        script = _gemini(text)
        from .script_writer import LAST_BACKUP
        LAST_WRITER[0] = LAST_BACKUP[0]
    script = fix(script, kind)
    from .fact_check import fact_check
    from .visual_refs import check_looks
    checked = check_looks(fact_check(script, topic, instructions, language), topic, instructions)
    return _ensure_subscribe(checked, "brain puzzles", language)


def fix(script, kind: str):
    """Makes sure the puzzle can be played: a countdown after the question, and for memory tests a full grid."""
    script.puzzle = kind
    scenes = script.scenes
    if kind == "memory":
        script.items = clean_items(script.items)
        pool = [n for n in ITEMS if n not in script.items]
        while len(script.items) < 6:
            script.items.append(pool.pop(len(pool) // 2))
        if item_name(script.missing) not in script.items:
            script.missing = script.items[3]
        if not any(s.show_items == "all" for s in scenes) and len(scenes) > 1:
            scenes[1].show_items = "all"
        if not any(s.show_items == "missing" for s in scenes) and len(scenes) > 2:
            scenes[2].show_items = "missing"
        if not any(s.show_items == "answer" for s in scenes) and len(scenes) > 3:
            scenes[3].show_items = "answer"
        for s in scenes:
            if s.show_items in ("all", "missing") and not s.countdown:
                s.countdown = THINK_SECONDS
    else:
        script.items, script.missing = [], ""
        for s in scenes:
            s.show_items = ""
        if not any(s.countdown for s in scenes) and len(scenes) > 1:
            scenes[1].countdown = THINK_SECONDS
    return script


def strip(script):
    """Story videos never show puzzle cards, even if a model filled the fields in by mistake."""
    script.puzzle, script.items, script.missing = "", [], ""
    for s in script.scenes:
        s.screen_text, s.show_items, s.is_answer = "", "", False
        if not getattr(s, "morse_quiz", False):  # a Morse quiz keeps its thinking time
            s.countdown = 0
    return script
