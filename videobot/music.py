"""Background music, made by code for each video, so it is free and has no copyright claims.

Each mood gets its own tempo, key and instruments: a soft pad, a bass line, a plucked arpeggio and
(for upbeat moods) a light beat. The music sits quietly under the voice and gets a little louder in the
gaps between scenes.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100

# Notes as semitones from A4 (440 Hz).
_NOTE = {"C": -9, "C#": -8, "D": -7, "D#": -6, "E": -5, "F": -4, "F#": -3, "G": -2, "G#": -1, "A": 0,
         "A#": 1, "B": 2}


def _hz(semi: float) -> float:
    return 440.0 * 2 ** (semi / 12)


def _chord(name: str) -> list[int]:
    """'C', 'Am', 'Fmaj7', 'Em7' -> semitones (around the octave below middle C)."""
    root = name[:2] if len(name) > 1 and name[1] == "#" else name[:1]
    rest = name[len(root):]
    r = _NOTE[root] - 12
    if rest.startswith("m") and not rest.startswith("maj"):
        notes = [r, r + 3, r + 7]
        if rest.endswith("7"):
            notes.append(r + 10)
    else:
        notes = [r, r + 4, r + 7]
        if rest == "maj7":
            notes.append(r + 11)
        elif rest == "7":
            notes.append(r + 10)
    return notes


# mood -> (beats per minute, chords (one per bar), beat style, arpeggio notes per beat)
STYLES = {
    "energetic": (116, ["C", "G", "Am", "F"], "four", 2),
    "warm": (96, ["G", "Em", "C", "D"], "soft", 2),
    "playful": (124, ["F", "C", "Dm", "C"], "bounce", 2),
    "calm": (78, ["Fmaj7", "Cmaj7", "Am7", "Gm7"], "none", 1),
    "mysterious": (88, ["Am", "F", "Dm", "E"], "none", 2),
    "dramatic": (100, ["Dm", "A#", "F", "C"], "toms", 1),
}


def _env(n: int, attack: float, release: float) -> np.ndarray:
    e = np.ones(n)
    a, r = max(1, int(attack * SR)), max(1, int(release * SR))
    a, r = min(a, n // 2), min(r, n // 2)
    e[:a] = np.linspace(0, 1, a)
    e[n - r:] *= np.linspace(1, 0, r)
    return e


def _lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    """Gentle one-pole low-pass filter, to keep the music soft under the voice."""
    from scipy.signal import lfilter

    a = np.exp(-2 * np.pi * cutoff / SR)
    return lfilter([1 - a], [1, -a], x)


def _pad(freqs: list[float], n: int) -> np.ndarray:
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f in freqs:
        for detune in (-0.12, 0.0, 0.12):  # three slightly detuned voices make it warm and wide
            ph = 2 * np.pi * (f + detune) * t
            out += np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.08 * np.sin(3 * ph)
    return out * _env(n, 0.35, 0.4) / (len(freqs) * 3)


def _pluck(f: float, n: int) -> np.ndarray:
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t) + 0.1 * np.sin(6 * np.pi * f * t)
    return tone * np.exp(-t * 9) * _env(n, 0.004, 0.02)


def _bass(f: float, n: int) -> np.ndarray:
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * t) + 0.2 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 2.5) * _env(n, 0.01, 0.05)


def _kick(n: int) -> np.ndarray:
    t = np.arange(n) / SR
    freq = 45 + 75 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 11)


def _hat(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    noise = noise - _lowpass(noise, 6000)  # keep only the hiss
    return noise * np.exp(-t * 45)


def _tom(n: int) -> np.ndarray:
    t = np.arange(n) / SR
    freq = 70 + 40 * np.exp(-t * 12)
    return np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 5)


def compose(mood: str, seconds: float, seed: int = 1) -> np.ndarray:
    """A mono music track (float, -1..1) of `seconds` for the mood."""
    bpm, chords, beat, arp_per_beat = STYLES.get((mood or "").lower(), STYLES["energetic"])
    rng = np.random.default_rng(seed)
    beat_len = 60.0 / bpm
    bar_len = 4 * beat_len
    total = int((seconds + 1) * SR)
    pad, bass, arp, drums = (np.zeros(total) for _ in range(4))

    def add(track: np.ndarray, sound: np.ndarray, at: float) -> None:
        i = int(at * SR)
        if i >= total:
            return
        j = min(total, i + len(sound))
        track[i:j] += sound[: j - i]

    bar = 0
    while bar * bar_len < seconds + 1:
        notes = _chord(chords[bar % len(chords)])
        start = bar * bar_len
        add(pad, _pad([_hz(s) for s in notes], int(bar_len * SR * 1.05)), start)
        # Bass: the chord's root on beats 1 and 3, with a passing fifth on 4 in upbeat moods.
        for b, semi in ((0, notes[0]), (2, notes[0]), (3, notes[2] if beat in ("four", "bounce") else None)):
            if semi is not None:
                add(bass, _bass(_hz(semi - 12), int(beat_len * SR * 1.6)), start + b * beat_len)
        # Arpeggio: the chord's notes one octave up, rising and falling.
        pattern = notes + notes[-2:0:-1]
        steps = 4 * arp_per_beat
        for k in range(steps):
            semi = pattern[k % len(pattern)] + 12
            add(arp, _pluck(_hz(semi), int(beat_len / arp_per_beat * SR * 2)), start + k * beat_len / arp_per_beat)
        # Beat.
        for b in range(4):
            at = start + b * beat_len
            if beat == "four" or (beat == "bounce" and b % 2 == 0) or (beat == "soft" and b in (0, 2)):
                add(drums, _kick(int(0.4 * SR)) * (0.8 if beat == "soft" else 1.0), at)
            if beat in ("four", "bounce"):
                add(drums, _hat(int(0.08 * SR), rng) * 0.2, at + beat_len / 2)
            if beat == "toms" and b in (0, 3):
                add(drums, _tom(int(0.6 * SR)), at)
        bar += 1

    mix = (0.55 * _lowpass(pad, 2200) + 0.7 * _lowpass(bass, 400) + 0.32 * _lowpass(arp, 3500)
           + 0.45 * drums)
    mix = mix[: int(seconds * SR)]
    peak = np.max(np.abs(mix)) or 1.0
    mix = mix / peak
    mix *= _env(len(mix), 0.8, 1.5)  # fade in and out
    return mix


def bed(mood: str, seconds: float, speech: list[tuple[float, float]], out: Path, seed: int = 1,
        under_voice: float = 0.11, alone: float = 0.24) -> Path:
    """Writes the background music as a WAV file: quiet while someone speaks, louder in the gaps.

    `speech` is a list of (start, end) times in seconds when the narrator talks.
    """
    music = compose(mood, seconds, seed)
    level = np.full(len(music), alone)
    for start, end in speech:
        level[int(max(0, start) * SR): int(max(0, end) * SR)] = under_voice
    level = _lowpass(_lowpass(level, 3.0), 3.0)  # glide between levels instead of jumping
    pcm = np.clip(music * level, -1, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((pcm * 32767).astype("<i2").tobytes())
    return out
