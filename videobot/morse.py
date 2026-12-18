"""Morse code drawn and played by code, so what the viewer sees and hears is always right.

Picture AIs can't draw dots and dashes correctly, and a script can get a code wrong. So in a Morse video a scene
only names the letters (Scene.morse); this file looks up the real code (International Morse Code, ITU-R M.1677-1),
draws it as round dots and long bars on a card, plays it as beeps, and lights up each dot or dash as it sounds.
A "quiz" scene shows only the dots and dashes with "?" for the letters, then a countdown; a later scene shows
the answer.
"""
from __future__ import annotations

import re
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

CODE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
    "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
    "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.", "0": "-----", ".": ".-.-.-", ",": "--..--", "?": "..--..", "/": "-..-.",
}
SOS = "SOS"  # sent as one unbroken signal (no letter gaps), as the knowledge pack says
MAX_CHARS = 14  # longer texts don't fit on the card or in a Short
TONE_HZ = 650
MAX_BEEPS = 7.0  # seconds of beeps at most in one scene

INK = (32, 28, 48)
CARD = (255, 252, 244)
ACCENT = (255, 176, 32)
LIT = (255, 92, 60)


def clean(text: str) -> str:
    """Upper case, only characters Morse code has, single spaces, at most MAX_CHARS."""
    text = re.sub(r"\s+", " ", (text or "").upper()).strip()
    text = "".join(ch for ch in text if ch in CODE or ch == " ")
    return re.sub(r"\s+", " ", text).strip()[:MAX_CHARS].strip()


def encode(text: str) -> str:
    """ "SOS" -> "... --- ..." (letters split by spaces, words by " / ")."""
    return " / ".join(" ".join(CODE[ch] for ch in word) for word in clean(text).split())


def timeline(text: str, unit: float) -> list[tuple[int, int, float, float]]:
    """Each dot or dash as (letter index, element index, start, end) in seconds. Standard timing: a dash is
    3 units, the gap inside a letter 1, between letters 3, between words 7. SOS has no letter gaps."""
    text = clean(text)
    out = []
    t = 0.0
    joined = text == SOS
    k = -1
    for w, word in enumerate(text.split()):
        if w:
            t += 4 * unit  # 3 after the letter + 4 = 7
        for j, ch in enumerate(word):
            k += 1
            if j:
                t += (1 if joined else 3) * unit
            for e, sym in enumerate(CODE[ch]):
                if e:
                    t += unit
                length = (3 if sym == "-" else 1) * unit
                out.append((k, e, t, t + length))
                t += length
    return out


def unit_for(text: str) -> float:
    """Slow enough to follow (about 12 words a minute), faster for long texts so the beeps stay short."""
    units = timeline(text, 1.0)
    total = units[-1][3] if units else 0
    return max(0.06, min(0.1, MAX_BEEPS / total)) if total else 0.1


def beeps_seconds(text: str) -> float:
    tl = timeline(text, unit_for(text))
    return (tl[-1][3] + 0.4) if tl else 0.0


def beeps(text: str, out: Path, sr: int = 44100) -> Path:
    """The text as Morse beeps (a soft sine tone with gentle edges, so it doesn't click)."""
    unit = unit_for(text)
    tl = timeline(text, unit)
    n = int(sr * beeps_seconds(text))
    audio = np.zeros(max(n, 1))
    ramp = int(sr * 0.006)
    for _, _, a, b in tl:
        s, e = int(a * sr), int(b * sr)
        t = np.arange(e - s) / sr
        tone = np.sin(2 * np.pi * TONE_HZ * t) * 0.45
        env = np.ones(e - s)
        if len(env) > 2 * ramp:
            env[:ramp] = np.linspace(0, 1, ramp)
            env[-ramp:] = np.linspace(1, 0, ramp)
        audio[s:e] += tone * env
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(pcm.tobytes())
    return out


def card(text: str, w: int, quiz: bool = False, lit: tuple[int, int] | None = None) -> Image.Image:
    """The letters (or "?" in a quiz) big on a card, each with its dots and dashes underneath. `lit` lights up
    one element (letter index, element index) while it sounds."""
    from .puzzles import _font

    text = clean(text)
    words = text.split()
    letters = [ch for wd in words for ch in wd]
    if not letters:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    pad = int(w * 0.04)
    cw = int(w * 0.9)
    inner = cw - 2 * pad
    # Rows: whole words per row, at most 5 letters per row so the dots and dashes stay big.
    rows: list[list[tuple[int, str]]] = [[]]
    k = 0
    for wd in words:
        if rows[-1] and len(rows[-1]) + len(wd) > 5:
            rows.append([])
        for ch in wd:
            if len(rows[-1]) == 5:  # a long word carries on in the next row
                rows.append([])
            rows[-1].append((k, ch))
            k += 1
    per = max(len(r) for r in rows)
    cell = min(inner / per, w * 0.28)
    letter_size = int(cell * 0.62)
    dot = max(8, int(cell * 0.1))
    dash = dot * 3
    gap = max(3, int(dot * 0.7))
    row_h = int(letter_size * 1.25 + dot * 3.2)
    ch_ = pad * 2 + row_h * len(rows)
    im = Image.new("RGBA", (cw, ch_ + 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([6, 12, cw - 1, ch_ + 11], radius=int(w * 0.05), fill=(0, 0, 0, 90))  # shadow
    d.rounded_rectangle([0, 0, cw - 6, ch_], radius=int(w * 0.05), fill=CARD, outline=ACCENT, width=max(4, w // 120))
    font = _font(letter_size)
    for r, row in enumerate(rows):
        y0 = pad + r * row_h
        x0 = (cw - 6 - cell * len(row)) / 2
        for c, (idx, ch) in enumerate(row):
            cx = x0 + cell * (c + 0.5)
            d.text((cx, y0 + letter_size * 0.6), "?" if quiz else ch, font=font,
                   fill=(200, 60, 80) if quiz else INK, anchor="mm")
            code = CODE[ch]
            width = sum(dash if s == "-" else dot for s in code) + gap * (len(code) - 1)
            scale = min(1.0, cell * 0.92 / width)
            x = cx - width * scale / 2
            yc = y0 + letter_size * 1.25 + dot
            for e, s in enumerate(code):
                colour = LIT if lit == (idx, e) else INK
                ln = (dash if s == "-" else dot) * scale
                hd = dot * scale / 2 if s == "." else dot * 0.45 * scale
                if s == ".":
                    d.ellipse([x, yc - hd, x + ln, yc + hd], fill=colour)
                else:
                    d.rounded_rectangle([x, yc - hd, x + ln, yc + hd], radius=hd, fill=colour)
                x += ln + gap * scale
    return im


def is_lesson(script) -> bool:
    return any(clean(getattr(s, "morse", "")) for s in getattr(script, "scenes", []))


def tidy(script, morse_topic: bool):
    """Cleans the Morse fields; a video that isn't about Morse code never shows Morse cards."""
    for s in script.scenes:
        s.morse = clean(getattr(s, "morse", "")) if morse_topic else ""
        if not s.morse:
            s.morse_quiz = False
        if s.morse_quiz and not s.countdown:
            s.countdown = 4
        elif s.morse and not s.morse_quiz:
            s.countdown = 0  # thinking time only for a quiz
    if morse_topic:
        _code_first(script.scenes)
    return script


def _code_first(scenes) -> None:
    """K, Dec 18: the Short that did best showed Morse code on screen in its very first scene, and that is what
    holds viewers. So the first scene always shows dots and dashes from second 1. If the writer left it out, the
    first code the video teaches (never a quiz answer) is shown there."""
    if not scenes or scenes[0].morse:
        return
    shown = next((s.morse for s in scenes[1:] if s.morse and not s.morse_quiz), "")
    first = scenes[0]
    first.morse = shown or "E"
    first.morse_quiz = False
    first.countdown = 0


def scene_extras(script) -> list[dict]:
    out = []
    for s in script.scenes:
        text = clean(getattr(s, "morse", ""))
        ex: dict = {}
        if text:
            ex = {"morse": text, "quiz": bool(getattr(s, "morse_quiz", False)), "beeps": round(beeps_seconds(text), 2)}
            if ex["quiz"]:
                ex["countdown"] = max(3, min(6, int(getattr(s, "countdown", 0) or 4)))
        out.append(ex)
    return out

