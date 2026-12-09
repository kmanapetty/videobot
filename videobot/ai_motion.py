"""Real AI motion for the opening scene, free, from a public Hugging Face app (Wan 2.2 image-to-video).

Hugging Face gives every free account about 5 minutes a day of free GPU time ("ZeroGPU"). One clip
uses about a minute of it, so a few videos a day get a moving opening scene. When the free time is
used up, the app is busy or broken, or anything else goes wrong, `animate()` returns None and the
video simply uses the bot's usual animation for that scene. A video never fails because of this.
"""
from __future__ import annotations

import concurrent.futures as cf
import shutil
import time
from pathlib import Path

from . import config

# Public Wan 2.2 apps on Hugging Face, best first. Both make 480x832 portrait clips of up to 5 seconds.
SPACES = [s.strip() for s in config.get(
    "VIDEOBOT_AI_MOTION_SPACES", "zerogpu-aoti/wan2-2-fp8da-aoti-faster,r3gm/wan2-2-fp8da-aoti-preview",
).split(",") if s.strip()]
TIMEOUT = float(config.get("VIDEOBOT_AI_MOTION_TIMEOUT", "300"))  # seconds to wait, queue included
MAX_SECONDS = 5.0  # the model's longest clip

NEGATIVE = ("text, words, letters, captions, watermark, logo, blurry, low quality, distorted face, "
            "extra limbs, missing limbs, deformed hands, morphing, flicker, static image, still frame")

OUT = [False]  # set when the free GPU time is used up, so the rest of this run doesn't ask again
LAST_ERROR = [""]


def _used_up(msg: str) -> bool:
    m = msg.lower()
    return "quota" in m or ("exceeded" in m and "gpu" in m)


def motion_prompt(visual: str, style: str) -> str:
    return (f"{visual.strip().rstrip('.')}. {style} cartoon animation. The main character moves naturally "
            "and expressively, small lively gestures, the background gently comes alive, smooth slow camera "
            "push-in. Keep the same drawing style, colours and characters as the picture.")


def _call(space: str, image: Path, prompt: str, seconds: float) -> str:
    from gradio_client import Client, handle_file

    client = Client(space, token=config.HF_TOKEN or None, verbose=False)
    args = dict(input_image=handle_file(str(image)), prompt=prompt, steps=4, negative_prompt=NEGATIVE,
                duration_seconds=seconds, guidance_scale=1, guidance_scale_2=1, seed=42, randomize_seed=True)
    job = client.submit(**args, api_name="/generate_video")
    out = job.result(timeout=TIMEOUT)
    video = out[0] if isinstance(out, (list, tuple)) else out
    if isinstance(video, dict):  # newer apps return {"video": path, "subtitles": None}
        video = video.get("video") or video.get("path")
    if not video or not Path(str(video)).exists():
        raise RuntimeError(f"no video came back ({out!r:.200})")
    return str(video)


def animate(image: Path, visual: str, style: str, seconds: float, out_path: Path, log=print) -> Path | None:
    """Turns one picture into a short moving clip. Returns None (never raises) if it can't."""
    if not config.AI_MOTION or OUT[0]:
        return None
    prompt = motion_prompt(visual, style)
    seconds = round(min(MAX_SECONDS, max(2.0, seconds)), 1)
    for space in SPACES:
        started = time.time()
        log(f"AI motion: asking {space} to animate the opening scene ({seconds}s)...")
        try:
            pool = cf.ThreadPoolExecutor(1)  # a hard stop, even if the app hangs
            try:
                path = pool.submit(_call, space, image, prompt, seconds).result(timeout=TIMEOUT + 60)
            finally:
                pool.shutdown(wait=False, cancel_futures=True)
        except Exception as e:  # noqa: BLE001 - anything at all: fall back to the usual animation
            msg = f"{type(e).__name__}: {e}"
            LAST_ERROR[0] = msg
            log(f"AI motion: {space} didn't work ({msg[:300]})")
            if _used_up(msg):
                OUT[0] = True
                log("AI motion: today's free Hugging Face GPU time is used up; using the usual animation.")
                return None
            continue
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out_path)
        log(f"AI motion: done in {time.time() - started:.0f}s")
        return out_path
    log("AI motion: no free app could animate it; using the usual animation.")
    return None
