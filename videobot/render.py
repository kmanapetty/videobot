"""Puts pictures, camera motion, voice and captions together into a 9:16 MP4."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .captions import CaptionTrack
from .voice import SpokenScene, Word

FPS = 30
FADE = 0.3  # seconds of cross-fade between scenes
GAP = 0.25  # short pause after each scene's narration
TAIL = 0.8  # extra time at the end of the video
OVERSCAN = 1.25  # pictures are enlarged so the camera has room to move

MOTIONS = ["zoom_in", "pan_left", "zoom_out", "pan_up", "pan_right", "pan_down"]
TRANSITIONS = ["whip", "zoom", "fade", "flash"]  # how one scene changes to the next

RESOLUTIONS = {"720p (faster)": (720, 1280), "1080p (sharper)": (1080, 1920)}


@dataclass
class SceneClip:
    image: Path
    spoken: SpokenScene
    start: float = 0.0
    duration: float = 0.0
    motion: str = "zoom_in"
    cutout: Image.Image | None = None  # main subject cut out (RGBA), for moving layers
    image2: Path | None = None  # optional second camera shot, shown from `cut` seconds into the scene
    cutout2: Image.Image | None = None
    cut: float = 0.0
    video: Path | None = None  # optional AI-animated clip of this scene (replaces the camera moves)
    extras: dict | None = None  # puzzle videos: text card, memory grid, countdown (see puzzles.scene_extras)

    @property
    def countdown(self) -> float:
        return float((self.extras or {}).get("countdown", 0))

    @property
    def beeps(self) -> float:
        """Morse videos: seconds of Morse beeps played after the narration (see videobot/morse.py)."""
        return float((self.extras or {}).get("beeps", 0))


def loudness(audio_path: Path, rate: int = 50) -> np.ndarray:
    """How loud the voice is, 0..1, sampled `rate` times a second (drives the talking motion)."""
    try:
        from moviepy import AudioFileClip

        clip = AudioFileClip(str(audio_path))
        sound = clip.to_soundarray(fps=8000)
        clip.close()
        if sound.ndim > 1:
            sound = sound.mean(axis=1)
        step = 8000 // rate
        n = len(sound) // step
        rms = np.sqrt((sound[: n * step].reshape(n, step) ** 2).mean(axis=1))
        rms = np.convolve(rms, np.ones(3) / 3, mode="same")
        top = np.percentile(rms, 95) if n else 0
        return np.clip(rms / top, 0, 1) if top > 0 else np.zeros(max(n, 1))
    except Exception:
        return np.zeros(1)


def emphasis_times(words: list[Word]) -> list[float]:
    """Moments to make the character hop or gesture: long or exciting words, at most one per 1.2 seconds."""
    out: list[float] = []
    for wd in words:
        text = wd.text.strip()
        strong = len(text.strip(".,!?;:\"'")) >= 7 or text.endswith(("!", "?")) or any(c.isdigit() for c in text)
        if strong and (not out or wd.start - out[-1] > 1.2):
            out.append(wd.start)
    return out


def _hop(x: float, length: float = 0.32) -> float:
    return math.sin(math.pi * x / length) if 0 <= x <= length else 0.0


def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    """Resize and centre-crop so the picture fills w x h."""
    scale = max(w / img.width, h / img.height)
    img = img.resize((math.ceil(img.width * scale), math.ceil(img.height * scale)), Image.LANCZOS)
    left = (img.width - w) // 2
    top = (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def _ease(p: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * min(max(p, 0.0), 1.0))


def _crop_box(motion: str, p: float, bw: int, bh: int, w: int, h: int):
    """Camera window inside the enlarged picture (bw x bh) at progress p (0..1)."""
    p = _ease(p)
    full_w, full_h = bw, bh
    tight_w, tight_h = bw / 1.2, bh / 1.2
    if motion in ("zoom_in", "zoom_out"):
        if motion == "zoom_out":
            p = 1 - p
        cw = full_w + (tight_w - full_w) * p
        ch = full_h + (tight_h - full_h) * p
        x0 = (bw - cw) / 2
        y0 = (bh - ch) / 2
    else:
        cw, ch = bw / OVERSCAN * 1.04, bh / OVERSCAN * 1.04
        span_x, span_y = bw - cw, bh - ch
        x0, y0 = span_x / 2, span_y / 2
        if motion == "pan_left":
            x0 = span_x * (1 - p)
        elif motion == "pan_right":
            x0 = span_x * p
        elif motion == "pan_up":
            y0 = span_y * (1 - p)
        elif motion == "pan_down":
            y0 = span_y * p
    return (x0, y0, x0 + cw, y0 + ch)


def _handheld(box, t: float, since: float, bw: int, bh: int):
    """Adds a gentle handheld wobble and a quick punch-in at the start of each scene."""
    x0, y0, x1, y1 = box
    cw, ch = x1 - x0, y1 - y0
    punch = 1 - 0.07 * max(0.0, 1 - since / 0.35) ** 2  # starts 7% closer, settles fast
    cw2, ch2 = cw * punch, ch * punch
    jx = 0.004 * bw * (math.sin(t * 1.7) + 0.5 * math.sin(t * 3.9 + 1.3))
    jy = 0.004 * bh * (math.sin(t * 1.3 + 0.7) + 0.5 * math.sin(t * 4.3))
    nx0 = min(max(x0 + (cw - cw2) / 2 + jx, 0), bw - cw2)
    ny0 = min(max(y0 + (ch - ch2) / 2 + jy, 0), bh - ch2)
    return (nx0, ny0, nx0 + cw2, ny0 + ch2)


def _puppet(fg: Image.Image, talk: float, hop: float, since: float, h: int) -> Image.Image:
    """Makes the cut-out character look alive: it bounces as it talks, sways, and hops on key words."""
    box = fg.getchannel("A").getbbox()
    if not box:
        return fg
    pivot = ((box[0] + box[2]) / 2, box[3])  # feet / bottom of the character
    sway = math.radians(2.2 * math.sin(2 * math.pi * since / 1.9) * (0.4 + talk) + 3.5 * hop)
    sy = 1 + 0.045 * talk + 0.05 * hop  # stretch up while speaking and hopping
    sx = 1 - 0.02 * talk - 0.025 * hop
    lift = -0.035 * h * hop
    cos, sin = math.cos(sway), math.sin(sway)
    # Inverse affine map (output -> input) around the pivot: scale, rotate, then lift.
    px, py = pivot
    a, b = cos / sx, sin / sx
    d, e = -sin / sy, cos / sy
    ox, oy = px, py + lift
    c = px - a * ox - b * oy
    f = py - d * ox - e * oy
    return fg.transform(fg.size, Image.AFFINE, (a, b, c, d, e, f), resample=Image.BILINEAR)


def _ease_out_back(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def _fill_behind(base: Image.Image, alpha: Image.Image) -> Image.Image:
    """Paints over the subject in the background with nearby colours, so it leaves no ghost when it moves."""
    small = (max(1, base.width // 8), max(1, base.height // 8))
    mask = np.asarray(alpha.filter(ImageFilter.MaxFilter(9)), dtype=np.float32)[..., None] / 255
    img = np.asarray(base, dtype=np.float32)
    keep = 1 - mask
    radius = max(8, base.width // 40)

    def blur(a: np.ndarray) -> np.ndarray:
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8).squeeze())
        im = im.resize(small, Image.BILINEAR).filter(ImageFilter.GaussianBlur(radius))
        return np.asarray(im.resize(base.size, Image.BILINEAR), dtype=np.float32).reshape(a.shape)

    num = blur(img * keep)
    den = blur(keep * 255) / 255
    fill = num / np.maximum(den, 1e-3)
    out = img * keep + fill * mask
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


PAD = 0.2  # transparent margin around the cut-out so the camera never leaves it


class Layers:
    """Background, main subject and its shadow for one scene, ready for animation."""

    ENTRANCES = ["pop", "left", "up", "right"]

    def __init__(self, base: Image.Image, cutout: Image.Image, entrance: str = "pop"):
        self.entrance = entrance
        bw, bh = base.size
        self.size = (bw, bh)
        # Soft-focus background makes the sharp subject stand out (like a real camera).
        fg = _cover(cutout, bw, bh)
        self.bg = _fill_behind(base, fg.getchannel("A")).filter(ImageFilter.GaussianBlur(radius=max(2, bw // 160)))
        self.pad = (int(bw * PAD), int(bh * PAD))
        canvas = Image.new("RGBA", (bw + 2 * self.pad[0], bh + 2 * self.pad[1]), (0, 0, 0, 0))
        canvas.paste(fg, self.pad)
        self.fg = canvas
        shadow_alpha = canvas.getchannel("A").point(lambda a: int(a * 0.45)).filter(
            ImageFilter.GaussianBlur(radius=max(4, bw // 60)))
        self.shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        self.shadow.putalpha(shadow_alpha)
        box = fg.getchannel("A").getbbox() or (0, 0, bw, bh)
        self.center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)

    def frame(self, box, since: float, w: int, h: int, talk: float = 0.0, hop: float = 0.0) -> Image.Image:
        bw, bh = self.size
        out = self.bg.resize((w, h), Image.BILINEAR, box=box).convert("RGBA")
        # Pop in, then breathe and bob gently; move a little more than the background (parallax).
        scale = (0.88 + 0.12 * _ease_out_back(since / 0.5)) * (1 + 0.018 * math.sin(2 * math.pi * since / 3.0))
        bob = 0.012 * bh * math.sin(2 * math.pi * since / 2.4)
        bcx, bcy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        shift_x = 0.35 * (bcx - bw / 2)
        shift_y = 0.35 * (bcy - bh / 2) - bob
        # The character arrives: slides in from a side or from below, or pops up in place.
        arrive = 1 - _ease_out_back(since / 0.55)
        slide = {"left": (-0.8 * w * arrive, 0), "right": (0.8 * w * arrive, 0),
                 "up": (0, 0.7 * h * arrive)}.get(self.entrance, (0, 0))
        slide = (int(slide[0]), int(slide[1]))
        cx, cy = self.center
        px, py = self.pad

        def fg_box(dx=0.0, dy=0.0):
            return tuple(
                (c + (v + sh - c) / scale) + p + d
                for v, sh, c, p, d in (
                    (box[0], shift_x, cx, px, dx), (box[1], shift_y, cy, py, dy),
                    (box[2], shift_x, cx, px, dx), (box[3], shift_y, cy, py, dy),
                )
            )

        off = bw * 0.012
        shadow = self.shadow.resize((w, h), Image.BILINEAR, box=fg_box(-off, -off * 1.6))
        fg = self.fg.resize((w, h), Image.BILINEAR, box=fg_box())
        if talk or hop:
            fg = _puppet(fg, talk, hop, since, h)
            shadow = _puppet(shadow, talk, 0.0, since, h)
        if slide != (0, 0):
            moved_shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            moved_shadow.paste(shadow, slide)
            moved_fg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            moved_fg.paste(fg, slide)
            shadow, fg = moved_shadow, moved_fg
        out.alpha_composite(shadow)
        out.alpha_composite(fg)
        return out.convert("RGB")


class Sparkles:
    """A few soft floating specks of light, for a lively feel."""

    def __init__(self, w: int, h: int, n: int = 14, seed: int = 7):
        rng = np.random.default_rng(seed)
        self.w, self.h = w, h
        self.p = [(rng.uniform(0, w), rng.uniform(0, h), rng.uniform(15, 45), rng.uniform(2, 6),
                   rng.uniform(0, 6.28)) for _ in range(n)]

    def draw(self, frame: Image.Image, t: float) -> Image.Image:
        layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for x, y, speed, r, phase in self.p:
            yy = (y - speed * t) % self.h
            xx = x + 12 * math.sin(t * 0.8 + phase)
            a = int(110 + 70 * math.sin(t * 2 + phase))
            d.ellipse([xx - r, yy - r, xx + r, yy + r], fill=(255, 255, 240, max(0, a)))
        layer = layer.filter(ImageFilter.GaussianBlur(1.5))
        out = frame.convert("RGBA")
        out.alpha_composite(layer)
        return out.convert("RGB")


def transition(kind: str, old: Image.Image, new: Image.Image, p: float) -> Image.Image:
    """Blends from the old scene to the new one. p goes from 0 to 1."""
    w, h = new.size
    e = _ease(p)
    if kind == "whip":  # fast sideways swipe with motion blur
        out = Image.new("RGB", (w, h))
        x = int(-w * e)
        out.paste(old, (x, 0))
        out.paste(new, (x + w, 0))
        strength = math.sin(math.pi * p)
        if strength > 0.05:
            out = out.filter(ImageFilter.BoxBlur(int(2 + 18 * strength)))
        return out
    if kind == "zoom":  # the new scene rushes in from slightly closer
        z = 1 + 0.25 * (1 - e)
        cw, ch = w / z, h / z
        zoomed = new.resize((w, h), Image.BILINEAR, box=((w - cw) / 2, (h - ch) / 2, (w + cw) / 2, (h + ch) / 2))
        return Image.blend(old, zoomed, e)
    if kind == "flash":  # quick bright flash
        white = Image.new("RGB", (w, h), (255, 255, 255))
        if p < 0.5:
            return Image.blend(old, white, p * 1.4)
        return Image.blend(white, new, min(1.0, (p - 0.5) * 2 + 0.3))
    return Image.blend(old, new, e)


def _clip_frames(path: Path, w: int, h: int) -> tuple[list[Image.Image], float]:
    """The frames of an AI clip, sized to the video, and the clip's frame rate."""
    from moviepy import VideoFileClip

    clip = VideoFileClip(str(path), audio=False)
    try:
        fps = clip.fps or 16
        frames = [_cover(Image.fromarray(f).convert("RGB"), w, h) for f in clip.iter_frames()]
    finally:
        clip.close()
    return frames, fps


def _clip_index(since: float, n: int, fps: float, length: float) -> int:
    """Which clip frame to show `since` seconds into a scene that lasts `length` seconds.
    The clip is slowed a little to fill the scene; if it is still too short it plays back and forth."""
    if n <= 1:
        return 0
    natural = n / fps
    speed = max(0.6, min(1.0, natural / max(length, 0.1)))
    k = int(since * fps * speed)
    period = 2 * (n - 1)
    k %= period
    return k if k < n else period - k


class PuzzleOverlay:
    """Draws a puzzle scene's question card, memory grid and countdown timer on top of the picture."""

    def __init__(self, extras: dict, w: int, h: int, countdown_at: float):
        from . import puzzles

        self.w, self.h = w, h
        self.card = puzzles.text_card(extras["text"], w, extras.get("answer", False)) if extras.get("text") else None
        self.grid = puzzles.grid(extras["items"], w, extras.get("hide"), extras.get("highlight")) \
            if extras.get("items") else None
        self.countdown = float(extras.get("countdown", 0))
        self.countdown_at = countdown_at
        # Morse videos: the code on a card; each dot and dash lights up while its beep plays.
        self.morse = extras.get("morse", "")
        self.quiz = bool(extras.get("quiz"))
        self.beeps_at = countdown_at - float(extras.get("beeps", 0))
        self._cards: dict = {}
        # Hand signs (the Scout sign, the left handshake) drawn by code, so they match the narration (K, Dec 18).
        self.sign = None
        if extras.get("sign"):
            from . import signs
            self.sign = signs.card(extras["sign"], w)
        if self.morse:
            from . import morse
            self.timeline = morse.timeline(self.morse, morse.unit_for(self.morse))

    def _morse_card(self, since: float) -> Image.Image:
        from . import morse
        t = since - self.beeps_at
        lit = next(((k, e) for k, e, a, b in self.timeline if a <= t < b), None)
        if lit not in self._cards:
            self._cards[lit] = morse.card(self.morse, self.w, self.quiz, lit)
        return self._cards[lit]

    def _pop(self, img: Image.Image, since: float) -> Image.Image:
        s = 0.8 + 0.2 * _ease_out_back(since / 0.4)
        if s >= 0.999:
            return img
        return img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.BILINEAR)

    def draw(self, frame: Image.Image, since: float) -> Image.Image:
        from . import puzzles

        out = frame.convert("RGBA")
        w, h = self.w, self.h
        top = int(h * 0.09)
        if self.card is not None:
            card = self._pop(self.card, since)
            out.alpha_composite(card, ((w - card.width) // 2, top + (self.card.height - card.height) // 2))
            top += self.card.height + int(h * 0.03)
        if self.morse:
            full = self._morse_card(since)
            mc = self._pop(full, since)
            out.alpha_composite(mc, ((w - mc.width) // 2, top + (full.height - mc.height) // 2))
            top += full.height + int(h * 0.03)
        if self.sign is not None:  # a small inset in the top-right corner; the picture stays full screen
            sg = self._pop(self.sign, since - 0.3)
            out.alpha_composite(sg, (w - int(w * 0.03) - sg.width, int(h * 0.06)))
        if self.grid is not None:
            grid = self._pop(self.grid, since - 0.1)
            gy = max(top, int(h * 0.32))  # the same place in every scene when it fits
            out.alpha_composite(grid, ((w - grid.width) // 2, gy + (self.grid.height - grid.height) // 2))
        left = self.countdown - (since - self.countdown_at)
        if self.countdown and since >= self.countdown_at and left > 0:
            clock = puzzles.timer(w, left, self.countdown)
            out.alpha_composite(clock, ((w - clock.width) // 2, int(h * 0.74) - clock.height // 2))
        return out.convert("RGB")


def render_video(scenes: list[SceneClip], out_path: Path, size=(720, 1280), progress=None,
                 mood: str | None = None) -> Path:
    from . import config
    lively = config.MOTION == "lively"
    from moviepy import AudioFileClip, CompositeAudioClip, VideoClip

    w, h = size
    bw, bh = int(w * OVERSCAN), int(h * OVERSCAN)

    # Timeline
    t = 0.0
    all_words: list[Word] = []
    for i, sc in enumerate(scenes):
        sc.start = t
        sc.duration = sc.spoken.duration + GAP + sc.beeps + sc.countdown + (TAIL if i == len(scenes) - 1 else 0)
        sc.motion = MOTIONS[i % len(MOTIONS)]
        all_words += [Word(wd.text, t + wd.start, t + wd.end) for wd in sc.spoken.words]
        t += sc.duration
    total = t

    bases = [_cover(Image.open(sc.image).convert("RGB"), bw, bh) for sc in scenes]
    from PIL import ImageEnhance
    # Puzzle scenes: the picture is a little darker so the question card and timer stand out.
    bases = [ImageEnhance.Brightness(b).enhance(0.72) if sc.extras and set(sc.extras) != {"sign"} else b
             for b, sc in zip(bases, scenes)]
    overlays = [PuzzleOverlay(sc.extras, w, h, sc.spoken.duration + 0.1 + sc.beeps) if sc.extras else None
                for sc in scenes]
    layers = [Layers(b, sc.cutout, Layers.ENTRANCES[i % len(Layers.ENTRANCES)]) if sc.cutout is not None else None
              for i, (b, sc) in enumerate(zip(bases, scenes))]
    bases2 = [_cover(Image.open(sc.image2).convert("RGB"), bw, bh) if sc.image2 else None for sc in scenes]
    layers2 = [Layers(b2, sc.cutout2, "pop") if b2 is not None and sc.cutout2 is not None else None
               for b2, sc in zip(bases2, scenes)]
    clips = [None] * len(scenes)
    for i, sc in enumerate(scenes):
        if sc.video is not None:
            try:
                clips[i] = _clip_frames(sc.video, w, h)
            except Exception as e:  # noqa: BLE001 - a broken clip falls back to the usual animation
                print(f"AI clip for scene {i + 1} couldn't be read ({e}); using the usual animation.")
    sparkles = Sparkles(w, h) if any(layers) else None
    louds = [loudness(sc.spoken.audio_path) if lively else np.zeros(1) for sc in scenes]
    hops = [emphasis_times(sc.spoken.words) if lively else [] for sc in scenes]
    captions = CaptionTrack(all_words, w)
    caption_y = int(h * 0.74)  # under the character, above YouTube's buttons and title

    def scene_frame(i: int, t: float) -> Image.Image:
        sc = scenes[i]
        since = t - sc.start
        if clips[i] is not None:
            frames, fps = clips[i]
            return frames[_clip_index(since, len(frames), fps, sc.duration)].copy()
        base, layer, motion, shot_since, length = bases[i], layers[i], sc.motion, since, sc.duration
        if bases2[i] is not None and since >= sc.cut:  # cut to the second camera angle
            base, layer = bases2[i], layers2[i]
            motion = MOTIONS[(i + 3) % len(MOTIONS)]
            shot_since, length = since - sc.cut, sc.duration - sc.cut
        elif bases2[i] is not None:
            length = sc.cut
        p = shot_since / (length + FADE)
        box = _crop_box(motion, p, bw, bh, w, h)
        if not lively:
            return layer.frame(box, shot_since, w, h) if layer is not None else \
                base.resize((w, h), Image.BILINEAR, box=box)
        box = _handheld(box, t, shot_since, bw, bh)
        if layer is not None:
            env = louds[i]
            k = int(since * 50)
            talk = float(env[k]) if 0 <= k < len(env) else 0.0
            hop = max((_hop(since - ht) for ht in hops[i]), default=0.0)
            return layer.frame(box, shot_since, w, h, talk=talk, hop=hop)
        return base.resize((w, h), Image.BILINEAR, box=box)

    def find_scene(t: float) -> int:
        for i in range(len(scenes) - 1, -1, -1):
            if t >= scenes[i].start:
                return i
        return 0

    def make_frame(t: float):
        i = find_scene(t)
        frame = scene_frame(i, t)
        since = t - scenes[i].start
        if i > 0 and since < FADE:
            kind = TRANSITIONS[i % len(TRANSITIONS)] if lively else "fade"
            frame = transition(kind, scene_frame(i - 1, t), frame, since / FADE)
        if sparkles is not None:
            frame = sparkles.draw(frame, t)
        if overlays[i] is not None:
            frame = overlays[i].draw(frame, since)
        cap = captions.image_at(t)
        if cap is not None:
            frame.paste(cap, (0, caption_y - cap.height // 2), cap)
        if progress is not None and int(t * FPS) % 15 == 0:
            progress(min(t / total, 1.0))
        return np.asarray(frame)

    video = VideoClip(make_frame, duration=total)
    audio_clips = [AudioFileClip(str(sc.spoken.audio_path)).with_start(sc.start) for sc in scenes]
    for k, sc in enumerate(scenes):  # the countdown ticks while the viewer thinks
        if sc.countdown:
            from .puzzles import ticks
            tick = ticks(int(sc.countdown), out_path.with_name(f"{out_path.stem}.ticks{k}.wav"))
            audio_clips.append(AudioFileClip(str(tick)).with_start(sc.start + sc.spoken.duration + 0.1 + sc.beeps))
    for k, sc in enumerate(scenes):  # Morse videos: the real code as beeps, right after the narration
        if (sc.extras or {}).get("morse"):
            from .morse import beeps
            tone = beeps(sc.extras["morse"], out_path.with_name(f"{out_path.stem}.morse{k}.wav"))
            audio_clips.append(AudioFileClip(str(tone)).with_start(sc.start + sc.spoken.duration + 0.1))
    if mood is not None and config.MUSIC:
        # Background music made by code for this video (free, no copyright claims), quiet under the voice.
        from .music import bed

        speech = [(sc.start, sc.start + sc.spoken.duration) for sc in scenes]
        track = bed(mood, total, speech, out_path.with_suffix(".music.wav"))
        audio_clips.insert(0, AudioFileClip(str(track)))
    audio = CompositeAudioClip(audio_clips).with_duration(total)
    video = video.with_audio(audio)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        video.write_videofile(
            str(out_path), fps=FPS, codec="libx264", audio_codec="aac", audio_bitrate="160k",
            preset="medium", ffmpeg_params=["-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart"],
            threads=4, logger=None,
        )
    finally:
        video.close()
        for c in audio_clips:
            c.close()
    return out_path
