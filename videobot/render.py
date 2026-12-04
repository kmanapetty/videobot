"""Puts pictures, camera motion, voice and captions together into a 9:16 MP4."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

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
    captions = CaptionTrack(all_words, w)
    caption_y = int(h * 0.62)

    def scene_frame(i: int, t: float) -> Image.Image:
        sc = scenes[i]
        p = (t - sc.start) / (sc.duration + FADE)
        box = _crop_box(sc.motion, p, bw, bh, w, h)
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
