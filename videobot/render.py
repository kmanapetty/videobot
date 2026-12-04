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

RESOLUTIONS = {"720p (faster)": (720, 1280), "1080p (sharper)": (1080, 1920)}


@dataclass
class SceneClip:
    image: Path
    spoken: SpokenScene
    start: float = 0.0
    duration: float = 0.0
    motion: str = "zoom_in"
    cutout: Image.Image | None = None  # main subject cut out (RGBA), for moving layers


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

    def frame(self, box, since: float, w: int, h: int) -> Image.Image:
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


def render_video(scenes: list[SceneClip], out_path: Path, size=(720, 1280), progress=None) -> Path:
    from moviepy import AudioFileClip, CompositeAudioClip, VideoClip

    w, h = size
    bw, bh = int(w * OVERSCAN), int(h * OVERSCAN)

    # Timeline
    t = 0.0
    all_words: list[Word] = []
    for i, sc in enumerate(scenes):
        sc.start = t
        sc.duration = sc.spoken.duration + GAP + (TAIL if i == len(scenes) - 1 else 0)
        sc.motion = MOTIONS[i % len(MOTIONS)]
        all_words += [Word(wd.text, t + wd.start, t + wd.end) for wd in sc.spoken.words]
        t += sc.duration
    total = t

    bases = [_cover(Image.open(sc.image).convert("RGB"), bw, bh) for sc in scenes]
    layers = [Layers(b, sc.cutout, Layers.ENTRANCES[i % len(Layers.ENTRANCES)]) if sc.cutout is not None else None
              for i, (b, sc) in enumerate(zip(bases, scenes))]
    sparkles = Sparkles(w, h) if any(layers) else None
    captions = CaptionTrack(all_words, w)
    caption_y = int(h * 0.62)

    def scene_frame(i: int, t: float) -> Image.Image:
        sc = scenes[i]
        p = (t - sc.start) / (sc.duration + FADE)
        box = _crop_box(sc.motion, p, bw, bh, w, h)
        if layers[i] is not None:
            return layers[i].frame(box, t - sc.start, w, h)
        return bases[i].resize((w, h), Image.BILINEAR, box=box)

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
            frame = Image.blend(scene_frame(i - 1, t), frame, since / FADE)
        if sparkles is not None:
            frame = sparkles.draw(frame, t)
        cap = captions.image_at(t)
        if cap is not None:
            frame.paste(cap, (0, caption_y - cap.height // 2), cap)
        if progress is not None and int(t * FPS) % 15 == 0:
            progress(min(t / total, 1.0))
        return np.asarray(frame)

    video = VideoClip(make_frame, duration=total)
    audio_clips = [AudioFileClip(str(sc.spoken.audio_path)).with_start(sc.start) for sc in scenes]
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
