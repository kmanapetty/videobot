"""Step-by-step: pictures, voice, then the final video."""
from __future__ import annotations

import math
import re
import time
from pathlib import Path

from . import config
from .images import PLACEHOLDER, make_image
from .render import FADE, GAP, RESOLUTIONS, TAIL, SceneClip, render_video
from .voice import speak_scene
from .voices import louder, voice_id


MAX_SECONDS = 58  # YouTube Shorts must be under 60 seconds
MAX_SPEEDUP = 35  # never speak more than 35% faster than normal


def video_overhead(n_scenes: int) -> float:
    """Seconds the video adds on top of the voice (pauses between scenes and the ending)."""
    return n_scenes * GAP + TAIL + FADE


def _percent(rate: str) -> int:
    try:
        return int(rate.strip().rstrip("%"))
    except ValueError:
        return 0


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


def reuse_key(style: str, visual: str) -> str:
    return f"{style}|{visual.strip()}"


SHOTS = [
    "Close-up shot of the main character's face showing strong emotion",
    "Wide shot showing the whole place and what is happening",
]


MAX_SECOND_SHOTS = 3  # the free picture service allows about 50 pictures a day, so use extra ones sparingly


def add_second_shots(clips, visuals, style, provider, seed, log=print, min_seconds: float = 3.2,
                     limit: int = MAX_SECOND_SHOTS) -> None:
    """Gives the longest scenes a second picture from another angle, cut in on a word in the middle.
    If a second picture can't be made, the scene simply keeps one shot."""
    from .images import PictureError

    cache = config.OUTPUT_DIR / "work" / "images"
    longest = sorted(range(len(clips)), key=lambda k: -clips[k].spoken.duration)[:limit]
    for i, (clip, visual) in enumerate(zip(clips, visuals)):
        if i not in longest or clip.spoken.duration < min_seconds:
            continue
        prompt = f"{SHOTS[i % len(SHOTS)]}: {visual}"
        try:
            path, _ = make_image(prompt, style, provider, 100 + i, cache, seed=seed, log=log, strict=True)
        except PictureError as e:
            log(f"Scene {i + 1}: no second shot ({e}).")
            continue
        words = clip.spoken.words
        middle = clip.spoken.duration / 2
        cut = min((w.start for w in words), key=lambda s: abs(s - middle)) if words else middle
        if 1.2 <= cut <= clip.spoken.duration - 1.0:
            clip.image2, clip.cut = path, cut


def _draw_ahead(scenes, style, provider, cache, seed, log, strict, reuse) -> None:
    """Makes the pictures that aren't kept from before, a few at a time. Results land in the picture cache,
    so the normal loop below then just picks them up. Failures are left for that loop to retry or report."""
    from concurrent.futures import ThreadPoolExecutor

    from . import svg_art

    todo = [(i, v) for i, (_, v) in enumerate(scenes)
            if not ((reuse or {}).get(reuse_key(style, v)) and Path(reuse[reuse_key(style, v)]).exists())]
    if not todo:
        return
    _, character = svg_art.split_character(todo[0][1])
    if character:
        try:
            svg_art.hero(character, style)
            log("Drew the main character")
        except Exception as e:
            log(f"Couldn't draw the main character first ({e})")

    def one(item):
        i, v = item
        try:
            make_image(v, style, provider, i, cache, seed=seed, log=log, strict=strict)
        except Exception as e:
            log(f"Picture {i + 1}: {e}")

    with ThreadPoolExecutor(max_workers=max(1, config.CLAUDE_PICTURE_THREADS)) as pool:
        list(pool.map(one, todo))


def make_pictures(rows, style: str, provider: str, seed: int = 1, log=print, progress=None,
                  strict: bool = False, reuse: dict[str, Path] | None = None) -> list[Path]:
    """Makes one picture per scene. `reuse` maps reuse_key(style, visual) to a picture made before.
    If Cloudflare's free pictures run out part-way, Claude draws the whole video instead (one look per video)."""
    from . import svg_art
    from .images import CLOUDFLARE, CLAUDE_ART, PictureError
    try:
        return _make_pictures(rows, style, provider, seed, log, progress, strict, reuse)
    except PictureError as e:
        if not (provider == CLOUDFLARE and e.quota_used_up and svg_art.available()):
            raise
        if style in config.NO_DRAWN_BACKUP_STYLES:  # Claude's drawings look like clip-art next to these (Dec 14):
            raise  # the bot offers to make the video when the free pictures are back instead
        log("Cloudflare's free pictures ran out, so Claude is drawing this video's pictures instead")
        return _make_pictures(rows, style, CLAUDE_ART, seed, log, progress, strict, reuse)


def _make_pictures(rows, style: str, provider: str, seed: int = 1, log=print, progress=None,
                   strict: bool = False, reuse: dict[str, Path] | None = None) -> list[Path]:
    scenes = clean_rows(rows)
    if not scenes:
        raise ValueError("The scene table is empty. Write a script first, or type your scenes in.")
    cache = config.OUTPUT_DIR / "work" / "images"
    from .images import CLAUDE_ART
    if provider == CLAUDE_ART:  # Claude draws several scenes at once, so it takes minutes, not a quarter hour
        _draw_ahead(scenes, style, provider, cache, seed, log, strict, reuse)
    paths = []
    for i, (_, visual) in enumerate(scenes):
        if progress:
            progress(i / len(scenes), desc=f"Picture {i + 1} of {len(scenes)}")
        old = (reuse or {}).get(reuse_key(style, visual))
        from . import emblems
        if emblems.close_up(visual):  # an official logo is always rebuilt from today's official file (free):
            old = None  # an older video's logo picture may be an earlier, wrong drawing (Dec 15)
        if old and Path(old).exists():
            log(f"Picture {i + 1}: kept from before")
            paths.append(Path(old))
            continue
        path, _note = make_image(visual, style, provider, i, cache, seed=seed, log=log, strict=strict)
        paths.append(path)
    return paths


def make_video(rows, title: str, style: str, voice_label: str, provider: str, resolution: str,
               speed: str = "+0%", seed: int = 1, log=print, progress=None, strict: bool = False,
               reuse: dict[str, Path] | None = None, used: list | None = None,
               max_seconds: float = MAX_SECONDS, pitch: str = "+0Hz",
               mood: str | None = None, extras: list[dict] | None = None) -> Path:
    """Makes the video. Pictures in `reuse` are kept; the pictures used are added to `used`.
    `extras` (puzzle videos) gives each scene its question card, memory grid and countdown."""
    scenes = clean_rows(rows)
    if not scenes:
        raise ValueError("The scene table is empty. Write a script first, or type your scenes in.")

    def step(frac, desc):
        if progress:
            progress(frac, desc=desc)
        log(desc)

    images = make_pictures(
        rows, style, provider, seed=seed, log=log, strict=strict, reuse=reuse,
        progress=(lambda f, desc: step(0.4 * f, desc)) if progress else None,
    )

    if used is not None:
        used.extend(images)
    run_dir = config.OUTPUT_DIR / "work" / time.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    def speak_all(rate: str) -> list:
        out = []
        for i, (narration, _) in enumerate(scenes):
            step(0.4 + 0.2 * i / len(scenes), f"Voice for scene {i + 1} of {len(scenes)}")
            # The hook (scene 1) is said with extra punch to stop people scrolling.
            r, p = louder(rate, pitch) if i == 0 and len(scenes) > 1 else (rate, pitch)
            out.append(speak_scene(narration, voice_id(voice_label), run_dir / f"voice_{i:02d}.mp3", rate=r,
                                   pitch=p))
        return out

    extras = list(extras or []) + [{}] * len(scenes)
    thinking = sum(float(e.get("countdown", 0)) + float(e.get("beeps", 0)) for e in extras[:len(scenes)])
    max_seconds -= thinking  # the countdowns (and Morse beeps) are time on top of the voice
    spoken = speak_all(speed)
    # YouTube Shorts must stay under 60 seconds. If the voice runs long, speak a little faster.
    speech = sum(s.duration for s in spoken)
    room = max_seconds - video_overhead(len(spoken))
    if speech > room:
        faster = min(MAX_SPEEDUP, math.ceil((speech / room - 1) * 100) + 3 + _percent(speed))
        log(f"Voice is {speech:.1f}s, too long for {max_seconds}s; speaking {faster}% faster.")
        spoken = speak_all(f"+{faster}%")
    # Still too long: leave out middle scenes (keeping the hook and the ending) until it fits.
    keep = list(range(len(spoken)))
    puzzle = any(extras[:len(scenes)])  # every puzzle scene is needed, so none is left out
    while not puzzle and len(keep) > 2 and sum(spoken[i].duration for i in keep) > max_seconds - video_overhead(len(keep)):
        dropped = keep.pop(len(keep) // 2)
        log(f"Still too long, so scene {dropped + 1} is left out.")
    clips = [SceneClip(image=images[i], spoken=spoken[i], extras=extras[i] or None) for i in keep]

    from .images import cloudflare_out
    if not puzzle and config.SECOND_SHOTS and config.MOTION == "lively" and provider != PLACEHOLDER and not cloudflare_out():  # backup pictures are slow
        add_second_shots(clips, [scenes[i][1] for i in keep], style, provider, seed, log)

    if config.LAYERS:
        from .layers import cut_subject

        for i, clip in enumerate(clips):
            step(0.55 + 0.05 * i / len(clips), f"Cutting out the main subject {i + 1} of {len(clips)}")
            clip.cutout = cut_subject(clip.image, log=log)
            if clip.image2 is not None:
                clip.cutout2 = cut_subject(clip.image2, log=log)

    # Real AI motion for the opening scene (free Hugging Face time); the usual animation if it's used up.
    if config.AI_MOTION and provider != PLACEHOLDER and len(clips) > 1:
        from .ai_motion import animate

        step(0.58, "Animating the opening scene...")
        first = clips[0]
        first.video = animate(first.image, scenes[keep[0]][1], style, first.spoken.duration + 0.5,
                              run_dir / "motion_00.mp4", log=log)

    out = config.OUTPUT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_{slug(title or scenes[0][0])}.mp4"
    step(0.6, "Putting the video together...")
    render_video(
        clips, out, size=RESOLUTIONS.get(resolution, (720, 1280)),
        progress=(lambda f: progress(0.6 + 0.4 * f, desc="Rendering video")) if progress else None,
        mood=mood,
    )
    return out
