"""Makes one picture per scene.

Providers, all free to start:
- "Cloudflare (FLUX, free daily)": needs CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN.
  Sharp FLUX pictures; the free allowance is about 100 pictures a day.
- "Hugging Face (FLUX)": needs HF_TOKEN. Best quality. Uses your free monthly Hugging Face credit.
- "Pollinations (no key)": no sign-up, but only one picture every ~45 seconds and a small logo.
- "Placeholder (fast test)": plain coloured backgrounds, no AI. Good for testing the rest of the app.
"""
from __future__ import annotations

import hashlib
import io
import re
import time
import urllib.parse
from pathlib import Path

from PIL import Image, ImageOps, ImageDraw, ImageFilter

from . import config
from .styles import NEGATIVE, STYLES, build_prompt

CLAUDE_ART = "Claude (drawn cartoon)"
CLOUDFLARE = "Cloudflare (FLUX, free daily)"
HF = "Hugging Face (FLUX)"
POLLINATIONS = "Pollinations (no key)"
PLACEHOLDER = "Placeholder (fast test)"
PROVIDERS = [CLAUDE_ART, CLOUDFLARE, HF, POLLINATIONS, PLACEHOLDER]

# Generated pictures are portrait (9:16) and later enlarged for the camera motion.
HF_SIZE = (576, 1024)
POLLINATIONS_SIZE = (576, 1024)  # Pollinations allows up to 768x768 pixels in area; this is the same area in 9:16

_last_pollinations_call = 0.0


def default_provider(style: str = "") -> str:
    """The picture maker for a whole video (one per video, so all its pictures look alike)."""
    from . import svg_art
    cf = config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN
    if style in config.IMAGE_MODEL_STYLES and cf and not CF_OUT[0] and cloudflare_has_pictures():
        return CLOUDFLARE
    if style in config.NO_DRAWN_BACKUP_STYLES and cf:
        # Storybook is never drawn by Claude (Dec 14: it looks like clip-art). When the free pictures are used
        # up, the video waits for them (Dec 19: Part 12 was drawn by Claude because they were out at the start).
        return CLOUDFLARE
    if svg_art.available():
        return CLAUDE_ART
    if config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN:
        return CLOUDFLARE
    return HF if config.HF_TOKEN else POLLINATIONS


def _cache_path(cache_dir: Path, provider: str, prompt: str, seed: int) -> Path:
    key = hashlib.sha1(f"{provider}|{prompt}|{seed}".encode()).hexdigest()[:16]
    return cache_dir / f"img_{key}.png"


CF_MODELS = [
    # FLUX.2 klein: good quality and about a third of the free daily allowance per picture of FLUX.1 schnell.
    "@cf/black-forest-labs/flux-2-klein-4b",
    "@cf/black-forest-labs/flux-1-schnell",
]


CF_OUT = [False]  # set once Cloudflare says today's free pictures are used up, so it isn't asked again


def use_backup(on: bool = True) -> None:
    """Skip Cloudflare for the rest of this run and use the free backup service instead."""
    CF_OUT[0] = on


def cloudflare_out() -> bool:
    return CF_OUT[0]


class QuotaUsedUp(RuntimeError):
    """Cloudflare's free daily allowance is used up. Cloudflare says it resets at midnight UTC, but in
    practice it often comes back only about a day after it ran out, so the bot checks instead of guessing."""


def cloudflare_has_pictures() -> bool:
    """Asks Cloudflare for one tiny picture (a few of the 10,000 free daily units) to see whether the
    free allowance is back. Any answer other than "used up" counts as yes, so the real job can decide."""
    import requests

    if not (config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN):
        return True
    base = f"https://api.cloudflare.com/client/v4/accounts/{config.CLOUDFLARE_ACCOUNT_ID}/ai/run/"
    headers = {"Authorization": f"Bearer {config.CLOUDFLARE_API_TOKEN}"}
    tries = [("@cf/black-forest-labs/flux-2-klein-4b", {"files": {"prompt": (None, "a red apple"),
                                                                 "width": (None, "256"), "height": (None, "256")}}),
             ("@cf/black-forest-labs/flux-1-schnell", {"json": {"prompt": "a red apple", "steps": 1}})]
    for model, body in tries:
        try:
            r = requests.post(base + model, headers=headers, timeout=60, **body)
            text = r.text
        except Exception:
            continue
        if "daily free allocation" in text:
            return False
        if r.status_code == 200:
            return True
    return True


def _cloudflare(prompt: str, seed: int) -> Image.Image:
    if not (config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN):
        raise RuntimeError("Cloudflare keys are not set (see the README).")
    models = [config.CLOUDFLARE_IMAGE_MODEL] if config.CLOUDFLARE_IMAGE_MODEL else []
    errors = []
    for model in dict.fromkeys(models + CF_MODELS):
        try:
            return _cloudflare_model(model, prompt)
        except QuotaUsedUp:
            CF_OUT[0] = True
            raise
        except RuntimeError as e:
            errors.append(str(e))
    raise RuntimeError(" / ".join(errors))


def _cloudflare_model(model: str, prompt: str) -> Image.Image:
    import base64

    import requests

    url = f"https://api.cloudflare.com/client/v4/accounts/{config.CLOUDFLARE_ACCOUNT_ID}/ai/run/{model}"
    headers = {"Authorization": f"Bearer {config.CLOUDFLARE_API_TOKEN}"}
    multipart = "flux-2" in model
    w, h = HF_SIZE
    payload = {"prompt": prompt[:2000], "width": str(w), "height": str(h)} if multipart else \
        {"prompt": prompt[:2000], "steps": 4}
    last = ""
    for attempt in range(4):
        if multipart:
            r = requests.post(url, headers=headers, timeout=120,
                              files={k: (None, v) for k, v in payload.items()})
        else:
            r = requests.post(url, headers=headers, json=payload, timeout=120)
        try:
            data = r.json()
        except ValueError:
            data = {}
        image = (data.get("result") or {}).get("image")
        if r.status_code == 200 and image:
            return Image.open(io.BytesIO(base64.b64decode(image))).convert("RGB")
        last = "; ".join(e.get("message", "") for e in data.get("errors", [])) or f"HTTP {r.status_code}"
        if "daily free allocation" in last:
            raise QuotaUsedUp(f"Today's free Cloudflare pictures are used up ({model.split('/')[-1]}: {last[:200]})")
        # Cloudflare sometimes stops accepting a setting for a model. Drop it and try again.
        rejected = [k for k in ("seed", "steps", "width", "height") if k in payload and f"/{k}" in last]
        if rejected:
            for k in rejected:
                payload.pop(k)
            continue
        if r.status_code in (400, 401, 403, 404):
            break
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Cloudflare {model.split('/')[-1]}: {last}")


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
    last = ""
    for attempt in range(8):
        wait = 46 - (time.time() - _last_pollinations_call)
        if wait > 0:
            log(f"Waiting {int(wait)}s for the next free Pollinations picture...")
            time.sleep(wait)
        _last_pollinations_call = time.time()
        try:
            r = requests.get(url, timeout=180)
        except requests.RequestException as e:
            last = str(e)[:100]
            continue
        ctype = r.headers.get("content-type", "")
        if r.status_code == 200 and ctype.startswith("image/"):
            return _without_logo(Image.open(io.BytesIO(r.content)).convert("RGB"))
        last = f"Pollinations answered {r.status_code}"
        if r.status_code in (402, 429):
            retry = int(float(r.headers.get("Retry-After", "46") or 46))
            _last_pollinations_call = time.time() + max(0, retry - 46)
            continue
        if r.status_code >= 500:  # busy for a moment: wait and try again
            continue
        raise RuntimeError(last)
    raise RuntimeError(f"Pollinations is busy ({last}). Try again later.")


def _without_logo(img: Image.Image) -> Image.Image:
    """Free Pollinations pictures have a small logo in the bottom corner. Trim the bottom strip and
    scale back up, so the logo is gone and the picture keeps its size."""
    w, h = img.size
    return img.crop((0, 0, w, int(h * 0.92))).resize((w, h), Image.LANCZOS)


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


def _plan_limit(e: Exception) -> bool:
    """True if Claude stopped because the plan's usage limit was reached."""
    text = str(e).lower()
    return "hit your" in text and "limit" in text


class PictureError(RuntimeError):
    quota_used_up = False


def available_providers() -> list[str]:
    """AI picture services that can be used right now, best first."""
    from . import svg_art
    out = [CLAUDE_ART] if svg_art.available() else []
    if config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN and not CF_OUT[0]:
        out.append(CLOUDFLARE)
    if config.HF_TOKEN:
        out.append(HF)
    if config.BACKUP_PICTURES or not out:
        out.append(POLLINATIONS)
    return out


def _generate(provider: str, prompt: str, style: str, seed: int, index: int, log=print,
              visual: str = "") -> Image.Image:
    from . import emblems

    mark = emblems.close_up(visual or prompt) if provider != PLACEHOLDER else None
    if mark:  # official logos are never drawn: the close-up shows the official file, unchanged
        log(f"Scene {index + 1}: the official {mark['name']} from its official file")
        return emblems.close_up_picture(mark)
    return _generate_one(provider, prompt, style, seed, index, log, visual)


_LEFT_SHAKE = re.compile(r"\bleft[- ]?hand(?:ed)?[- ]?(?:hand)?(?:shake|shaking|clasp)|\bleft[- ]handshakes?\b|\bleft handshakes?\b|"
                         r"\bshak\w*\s+(?:\w+\s+){0,3}left hands?\b|\bleft hands?\s+(?:\w+\s+){0,3}shak\w*", re.I)


def left_handshake(visual: str) -> bool:
    """True if the scene shows the Scout and Guide left handshake."""
    return bool(_LEFT_SHAKE.search(visual or ""))


def to_right(text: str) -> str:
    """The same scene as an ordinary right-hand shake (it is mirrored afterwards). Only "left" and "right"
    swap, so a person on the left ends up on the right after the mirror, as it should."""
    return re.sub(r"\b(left|right)\b", lambda m: {"left": "right", "right": "left"}[m.group(1).lower()], text,
                  flags=re.I)


def _generate_one(provider: str, prompt: str, style: str, seed: int, index: int, log=print,
                  visual: str = "") -> Image.Image:
    from . import signs
    if signs.shows_gesture(visual or prompt) and provider in (CLAUDE_ART, CLOUDFLARE):
        # Dec 19 (Part 13): no picture maker draws the Scout sign right, so the picture leaves it out and the
        # exact sign or salute is drawn by code in the corner inset (signs.py).
        log(f"Scene {index + 1}: the sign is left out of the picture and drawn in the corner instead")
        visual = signs.without_gesture(visual or prompt)
        prompt = build_prompt(visual, style)
    if provider == CLAUDE_ART and left_handshake(visual or prompt):
        # The same mirror trick as for Cloudflare: Claude's drawings showed right-hand shakes too (Part 12 remake).
        log(f"Scene {index + 1}: left handshake, drawn as a right-hand shake and mirrored")
        return ImageOps.mirror(_generate_one(provider, to_right(prompt), style, seed, index, log, to_right(visual or prompt)))
    if provider == CLAUDE_ART:
        from . import svg_art
        scene_text, character = svg_art.split_character(visual or prompt)
        try:
            return svg_art.scene(scene_text, character, style)
        except Exception as e:  # one more try before falling back to another picture source
            log(f"Scene {index + 1}: Claude's drawing failed ({e}), drawing it again")
            return svg_art.scene(scene_text, character, style)
    if provider == CLOUDFLARE:
        if left_handshake(visual or prompt):
            # K, Dec 18 (Part 12): the picture maker always draws an ordinary right-hand shake, even when asked
            # for a left one. So it draws a right-hand shake and the picture is mirrored, which makes it a
            # true left-hand shake (pictures with words or emblems are never handshake scenes).
            log(f"Scene {index + 1}: left handshake, drawn as a right-hand shake and mirrored")
            img = _checked_cloudflare(to_right(prompt), style, seed, to_right(visual or prompt), log)
            return ImageOps.mirror(img)
        return _checked_cloudflare(prompt, style, seed, visual or prompt, log)
    if provider == HF:
        return _huggingface(prompt + f". Avoid: {NEGATIVE}", seed)
    if provider == POLLINATIONS:
        return _pollinations(prompt, seed, log=log)
    return placeholder(style, index)


def _checked_cloudflare(prompt: str, style: str, seed: int, visual: str, log=print) -> Image.Image:
    """A Cloudflare picture that the picture check has looked at; redrawn (new seed, problems named) if
    arms, hands or faces are broken. The best one is kept."""
    from . import picture_check

    tries, fixes = [], ""
    attempts = max(1, config.PICTURE_TRIES if config.PICTURE_CHECK else 1)
    for attempt in range(attempts):
        # The fixes go FIRST: the image model pays most attention to the start of the prompt.
        img = _cloudflare(fixes + prompt + f". Avoid: {NEGATIVE}", seed + 1000 * attempt)
        if not config.PICTURE_CHECK:
            return img
        v = picture_check.check(img, visual, style)
        log(f"Picture check, try {attempt + 1}: " + ("not checked" if v is None else
            f"score {v.score}" + (", " + "; ".join(v.problems) if v.problems else ", no problems")))
        tries.append((img, v))
        if picture_check.good(v):
            break
        fixes = ("Make sure: " + "; ".join(v.problems)[:400] + ". ") if v and v.problems else fixes

    def rank(t):
        v = t[1]
        return (0, 0, 0) if v is None else (-broken_body(v), -len(v.problems), v.score)

    best = max(tries, key=rank)
    if best[1] is None or not broken_body(best[1]):
        return best[0]
    # Every try still had broken or extra arms, hands or fingers (a girl with six arms reached a video,
    # Dec 15, because the "best" of three bad tries was kept). Picture makers can't draw hands reliably,
    # so the last tries hide them instead: arms at rest, then a wide shot where people are small and
    # seen from behind. A wrong hand never reaches the video; the narration still tells the story.
    for n, safe in enumerate(SAFE_POSES):
        img = _cloudflare(safe + prompt + f". Avoid: {NEGATIVE}", seed + 7000 + 1000 * n)
        v = picture_check.check(img, visual, style)
        log(f"Picture check, safe pose {n + 1}: " + ("not checked" if v is None else
            f"score {v.score}" + (", " + "; ".join(v.problems) if v.problems else ", no problems")))
        tries.append((img, v))
        if v is None or not broken_body(v):
            return img
    return max(tries, key=rank)[0]


SAFE_POSES = [
    "Both arms relaxed and resting at the sides, hands simple and partly hidden, NO raised hands, no hand "
    "signs, no gestures, every person with exactly two arms. ",
    "VERY WIDE SHOT: the people are small, far away and seen from behind, so no hands or faces can be seen; "
    "the place fills the picture. ",
]

_BODY = re.compile(r"\b(arms?|hands?|fingers?|thumbs?|limbs?|legs?|feet|foot|sign|salute)\b", re.I)


def broken_body(v) -> bool:
    """True if the picture check found a problem with arms, hands, fingers or legs (or a wrong hand sign)."""
    return bool(v and any(_BODY.search(p) for p in v.problems))


def make_image(visual: str, style: str, provider: str, index: int, cache_dir: Path,
               seed: int = 1, log=print, strict: bool = False) -> tuple[Path, str]:
    """Returns (path to picture, note).

    strict=False: falls back to a plain placeholder background if the AI service fails.
    strict=True: tries the other AI services instead, and raises PictureError if all of them fail.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(visual, style)
    path = _cache_path(cache_dir, provider, prompt + style, seed + index)
    if path.exists():
        return path, "reused"
    if strict:
        # When Claude SVG is the primary, never fall back to image-generator services (Cloudflare,
        # HF, Pollinations): they look completely different from SVG art and would break visual
        # consistency across scenes. Only Claude SVG → retry → raise is the right path.
        if provider in (CLAUDE_ART, CLOUDFLARE):  # one look per video: no mixing picture makers
            order = [provider]
        else:
            order = [provider] + [p for p in available_providers() if p != provider]
        errors = []
        quota = False
        for p in order:
            if p == PLACEHOLDER or (p == CLOUDFLARE and CF_OUT[0]):
                continue
            try:
                # Anime/Realistic: one seed for the whole video, so the same person keeps a closer face.
                same = p == CLOUDFLARE and style in config.IMAGE_MODEL_STYLES
                img = _generate(p, prompt, style, seed if same else seed + index, index, log=log, visual=visual)
                img.convert("RGB").save(path)
                if p != provider:
                    log(f"Scene {index + 1}: used {p} because {provider} failed.")
                return path, "ok"
            except Exception as e:
                errors.append(f"{p}: {e}")
                # Cloudflare's free pictures or the Claude plan's 5-hour limit ran out: offer to make it later.
                quota = quota or isinstance(e, QuotaUsedUp) or _plan_limit(e)
                log(f"Scene {index + 1}: {p} failed ({e}).")
        err = PictureError("Couldn't make the pictures. " + " | ".join(errors[-3:]))
        err.quota_used_up = quota or CF_OUT[0]
        raise err
    note = "ok"
    try:
        img = _generate(provider, prompt, style, seed + index, index, log=log, visual=visual)
    except Exception as e:
        log(f"Scene {index + 1}: picture service failed ({e}). Using a plain background instead.")
        img = placeholder(style, index)
        note = f"placeholder ({e})"
        path = path.with_name(path.stem + "_fallback.png")
    img.convert("RGB").save(path)
    return path, note
