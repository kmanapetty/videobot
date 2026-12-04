"""Makes one picture per scene.

Providers, all free to start:
- "Hugging Face (FLUX)": needs HF_TOKEN. Best quality. Uses your free monthly Hugging Face credit.
- "Pollinations (no key)": no sign-up, but only one picture every ~45 seconds and a small logo.
- "Placeholder (fast test)": plain coloured backgrounds, no AI. Good for testing the rest of the app.
"""
from __future__ import annotations

import hashlib
import io
import time
import urllib.parse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import config
from .styles import NEGATIVE, STYLES, build_prompt

HF = "Hugging Face (FLUX)"
POLLINATIONS = "Pollinations (no key)"
PLACEHOLDER = "Placeholder (fast test)"
PROVIDERS = [HF, POLLINATIONS, PLACEHOLDER]

# Generated pictures are portrait (9:16) and later enlarged for the camera motion.
HF_SIZE = (576, 1024)
POLLINATIONS_SIZE = (432, 768)  # Pollinations' free limit is 768x768 pixels in area

_last_pollinations_call = 0.0


def default_provider() -> str:
    return HF if config.HF_TOKEN else POLLINATIONS


def _cache_path(cache_dir: Path, provider: str, prompt: str, seed: int) -> Path:
    key = hashlib.sha1(f"{provider}|{prompt}|{seed}".encode()).hexdigest()[:16]
    return cache_dir / f"img_{key}.png"


def _huggingface(prompt: str, seed: int) -> Image.Image:
    if not config.HF_TOKEN:
        raise RuntimeError("HF_TOKEN is not set (see the README).")
    from huggingface_hub import InferenceClient

    client = InferenceClient(api_key=config.HF_TOKEN)
    w, h = HF_SIZE
    return client.text_to_image(
        prompt, model=config.HF_IMAGE_MODEL, width=w, height=h, seed=seed,
    )


def _pollinations(prompt: str, seed: int, log=print) -> Image.Image:
    import requests

    global _last_pollinations_call
    w, h = POLLINATIONS_SIZE
    url = (
        "https://image.pollinations.ai/prompt/"
        + urllib.parse.quote(prompt[:900])
        + f"?width={w}&height={h}&seed={seed}"
    )
    for attempt in range(6):
        wait = 46 - (time.time() - _last_pollinations_call)
        if wait > 0:
            log(f"Waiting {int(wait)}s for the next free Pollinations picture...")
            time.sleep(wait)
        _last_pollinations_call = time.time()
        r = requests.get(url, timeout=180)
        ctype = r.headers.get("content-type", "")
        if r.status_code == 200 and ctype.startswith("image/"):
            return Image.open(io.BytesIO(r.content)).convert("RGB")
        if r.status_code in (402, 429):
            retry = int(float(r.headers.get("Retry-After", "46") or 46))
            _last_pollinations_call = time.time() + max(0, retry - 46)
            continue
        raise RuntimeError(f"Pollinations answered {r.status_code}")
    raise RuntimeError("Pollinations is busy. Try again later or use another picture source.")


def placeholder(style: str, index: int, size=(720, 1280)) -> Image.Image:
    """A soft gradient with gentle shapes, coloured to match the style."""
    c1, c2 = STYLES.get(style, STYLES["Cartoon"])["colors"]
    w, h = size
    img = Image.new("RGB", size, c1)
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        draw.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(c1, c2)))
    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    rnd = (index * 7919) % 1000
    for k in range(5):
        r = 120 + (rnd * (k + 3)) % 260
        cx = (rnd * (k + 1) * 37) % w
        cy = (rnd * (k + 2) * 53) % h
        od.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 40))
    overlay = overlay.filter(ImageFilter.GaussianBlur(30))
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def make_image(visual: str, style: str, provider: str, index: int, cache_dir: Path,
               seed: int = 1, log=print) -> tuple[Path, str]:
    """Returns (path to picture, note). Falls back to a placeholder if the AI service fails."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(visual, style)
    path = _cache_path(cache_dir, provider, prompt + style, seed + index)
    if path.exists():
        return path, "reused"
    note = "ok"
    try:
        if provider == HF:
            img = _huggingface(prompt + f". Avoid: {NEGATIVE}", seed + index)
        elif provider == POLLINATIONS:
            img = _pollinations(prompt, seed + index, log=log)
        else:
            img = placeholder(style, index)
    except Exception as e:
        log(f"Scene {index + 1}: picture service failed ({e}). Using a plain background instead.")
        img = placeholder(style, index)
        note = f"placeholder ({e})"
        path = path.with_name(path.stem + "_fallback.png")
    img.convert("RGB").save(path)
    return path, note
