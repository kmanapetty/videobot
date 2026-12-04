"""Step-by-step: pictures, voice, then the final video."""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import config
from .images import make_image
from .render import RESOLUTIONS, SceneClip, render_video
from .voice import speak_scene
from .voices import voice_id


def clean_rows(rows) -> list[tuple[str, str]]:
    """Turn the scene table into (narration, picture) pairs, skipping empty rows."""
    out = []
    for row in rows or []:
        row = list(row) + ["", ""]
        narration = str(row[0] or "").strip()
        visual = str(row[1] or "").strip()
        if narration:
            out.append((narration, visual or narration))
    return out


def slug(text: str) -> str:
    s = re.sub(r"[^\w]+", "-", text.lower(), flags=re.UNICODE).strip("-")
    return s[:40] or "short"


def make_pictures(rows, style: str, provider: str, seed: int = 1, log=print, progress=None,
                  strict: bool = False) -> list[Path]:
    scenes = clean_rows(rows)
    if not scenes:
        raise ValueError("The scene table is empty. Write a script first, or type your scenes in.")
    cache = config.OUTPUT_DIR / "work" / "images"
    paths = []
    for i, (_, visual) in enumerate(scenes):
        if progress:
            progress(i / len(scenes), desc=f"Picture {i + 1} of {len(scenes)}")
        path, _note = make_image(visual, style, provider, i, cache, seed=seed, log=log, strict=strict)
        paths.append(path)
    return paths


def make_video(rows, title: str, style: str, voice_label: str, provider: str, resolution: str,
               speed: str = "+0%", seed: int = 1, log=print, progress=None, strict: bool = False) -> Path:
    scenes = clean_rows(rows)
    if not scenes:
        raise ValueError("The scene table is empty. Write a script first, or type your scenes in.")

    def step(frac, desc):
        if progress:
            progress(frac, desc=desc)
        log(desc)

    images = make_pictures(
        rows, style, provider, seed=seed, log=log, strict=strict,
        progress=(lambda f, desc: step(0.4 * f, desc)) if progress else None,
    )

    run_dir = config.OUTPUT_DIR / "work" / time.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    clips = []
    for i, (narration, _) in enumerate(scenes):
        step(0.4 + 0.2 * i / len(scenes), f"Voice for scene {i + 1} of {len(scenes)}")
        spoken = speak_scene(narration, voice_id(voice_label), run_dir / f"voice_{i:02d}.mp3", rate=speed)
        clips.append(SceneClip(image=images[i], spoken=spoken))

    if config.LAYERS:
        from .layers import cut_subject

        for i, clip in enumerate(clips):
            step(0.55 + 0.05 * i / len(clips), f"Cutting out the main subject {i + 1} of {len(clips)}")
            clip.cutout = cut_subject(clip.image, log=log)

    out = config.OUTPUT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_{slug(title or scenes[0][0])}.mp4"
    step(0.6, "Putting the video together...")
    render_video(
        clips, out, size=RESOLUTIONS.get(resolution, (720, 1280)),
        progress=(lambda f: progress(0.6 + 0.4 * f, desc="Rendering video")) if progress else None,
    )
    return out
