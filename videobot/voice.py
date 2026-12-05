"""Voiceover with free Microsoft Edge voices (edge-tts), plus word timings for captions."""
from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Word:
    text: str
    start: float  # seconds from the start of this scene's audio
    end: float


@dataclass
class SpokenScene:
    audio_path: Path
    duration: float
    words: list[Word]


async def _speak(text: str, voice: str, rate: str, out: Path, pitch: str = "+0Hz") -> list[Word]:
    import edge_tts

    proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary", proxy=proxy)
    words: list[Word] = []
    with open(out, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append(Word(chunk["text"], start, start + chunk["duration"] / 1e7))
    return words


def audio_duration(path: Path) -> float:
    from moviepy import AudioFileClip

    clip = AudioFileClip(str(path))
    try:
        return float(clip.duration)
    finally:
        clip.close()


def spread_words(text: str, duration: float, lead: float = 0.1) -> list[Word]:
    """Estimate word timings when the voice service gives none: longer words take longer."""
    tokens = text.split()
    if not tokens:
        return []
    weights = [len(t) + 2 for t in tokens]
    total = sum(weights)
    span = max(duration - lead - 0.2, 0.5)
    t, out = lead, []
    for tok, wgt in zip(tokens, weights):
        d = span * wgt / total
        out.append(Word(tok, t, t + d))
        t += d
    return out


def attach_punctuation(words: list[Word], text: str) -> list[Word]:
    """edge-tts word timings drop punctuation; put it back so captions read naturally."""
    tokens = text.split()
    if len(tokens) == len(words):
        return [Word(tok, w.start, w.end) for tok, w in zip(tokens, words)]
    # Different counts (e.g. numbers read as several words): keep the spoken words as they are.
    return words


def speak_scene(text: str, voice: str, out: Path, rate: str = "+0%", pitch: str = "+0Hz") -> SpokenScene:
    text = re.sub(r"\s+", " ", text).strip()
    try:
        words = asyncio.run(_speak(text, voice, rate, out, pitch))
        if not out.exists() or out.stat().st_size == 0:
            raise RuntimeError("no audio returned")
    except Exception as e:
        raise RuntimeError(
            f"The free voice service could not be reached ({e}). "
            "Check your internet connection and try again in a minute."
        ) from e
    duration = audio_duration(out)
    words = attach_punctuation(words, text) if words else spread_words(text, duration)
    return SpokenScene(out, duration, words)
