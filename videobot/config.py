"""Settings read from the .env file (or from Hugging Face Space secrets)."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # python-dotenv is optional
    pass

ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT / "fonts"
OUTPUT_DIR = Path(os.getenv("VIDEOBOT_OUTPUT_DIR", ROOT / "output"))


def get(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


# Claude writes the scripts using your Claude subscription (token from `claude setup-token`).
CLAUDE_CODE_OAUTH_TOKEN = get("CLAUDE_CODE_OAUTH_TOKEN")
# Sonnet writes scripts and draws pictures: good quality for much less of your plan than Opus.
CLAUDE_MODEL = get("CLAUDE_MODEL", "claude-sonnet-5-5")
# If a model hits its usage limit (or is busy), the next one is tried. Comma-separated.
CLAUDE_FALLBACK_MODELS = [m.strip() for m in get("CLAUDE_FALLBACK_MODELS", "claude-haiku-5-5").split(",")
                          if m.strip()]
# Small jobs (understanding your messages) use the smallest model, the lightest on your plan.
CLAUDE_LIGHT_MODEL = get("CLAUDE_LIGHT_MODEL", "claude-haiku-5-5")
# Scripts are one request per video but decide most of its quality, so they use the strongest model
# (Sonnet wrote thin scripts, Dec 9). Drawings, the many requests, stay on CLAUDE_MODEL.
CLAUDE_SCRIPT_MODEL = get("CLAUDE_SCRIPT_MODEL", "claude-opus-5-5")
GEMINI_API_KEY = get("GEMINI_API_KEY") or get("GOOGLE_API_KEY")
GEMINI_MODEL = get("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK_MODEL = get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
HF_TOKEN = get("HF_TOKEN")
HF_IMAGE_MODEL = get("HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
CLOUDFLARE_ACCOUNT_ID = get("CLOUDFLARE_ACCOUNT_ID")
CLOUDFLARE_API_TOKEN = get("CLOUDFLARE_API_TOKEN")
CLOUDFLARE_IMAGE_MODEL = get("CLOUDFLARE_IMAGE_MODEL")  # empty: FLUX.2 klein, then FLUX.1 schnell
# Free backup writer when Claude can't answer (Cloudflare Workers AI, JSON mode).
CLOUDFLARE_TEXT_MODEL = get("CLOUDFLARE_TEXT_MODEL", "@cf/meta/llama-3.3-70b-instruct-fp8-fast")
# Moving layers: the main subject is cut out and animated in front of the background.
# Cut the main subject out and move it in front of the background. Off by default: the cut-out often loses
# arms, legs or tails (the background copy is painted over), which looks like moving stickers.
LAYERS = get("VIDEOBOT_LAYERS", "0") not in ("0", "false", "no", "off")
# Longer scenes get a second camera shot (close-up or wide), like a real cartoon cuts between angles.
SECOND_SHOTS = get("VIDEOBOT_SECOND_SHOTS", "1") not in ("0", "false", "no", "off")
# "classic": the calm style of the sticky-tape video (gentle camera moves, characters slide in, soft fades).
# "lively": the bouncier style (talking/hopping characters, handheld camera, whip and flash cuts, second shots).
# Background music under the voice (made by code, so it is free and copyright-safe). VIDEOBOT_MUSIC=0 turns it off.
MUSIC = get("VIDEOBOT_MUSIC", "1") not in ("0", "false", "no", "off")
MOTION = get("VIDEOBOT_MOTION", "classic").strip().lower()
# The free Pollinations pictures are much worse than Cloudflare's, so the bot doesn't use them unless this is "1".
# Claude draws the pictures as cartoon vector art, using your Claude subscription (no daily limit).
# Every picture is checked (Gemini's free tier, else Claude Haiku) and redrawn if arms, legs or faces are broken.
PICTURE_CHECK = get("VIDEOBOT_PICTURE_CHECK", "1") not in ("0", "false", "no", "off")
PICTURE_TRIES = int(get("VIDEOBOT_PICTURE_TRIES", "3"))  # drawings per scene at most (the best one is kept)
PICTURE_MIN_SCORE = int(get("VIDEOBOT_PICTURE_MIN_SCORE", "7"))
# Styles drawn by an image model (Cloudflare's free FLUX) instead of Claude's SVG drawings, because picture
# code can't look like real anime or paintings (K chose this on Dec 9). Claude draws them if Cloudflare is out.
IMAGE_MODEL_STYLES = {s.strip() for s in get("VIDEOBOT_IMAGE_MODEL_STYLES", "Anime-like,Realistic,Minimal,Cartoon,3D,Storybook").split(",") if s.strip()}
CLAUDE_PICTURES = get("VIDEOBOT_CLAUDE_PICTURES", "1") not in ("0", "false", "no", "off")
CLAUDE_PICTURE_THREADS = int(get("VIDEOBOT_CLAUDE_PICTURE_THREADS", "4"))
# Real AI motion for the opening scene from a free Hugging Face app (about 5 free GPU minutes a day).
# When that time is used up, the usual animation is used. VIDEOBOT_AI_MOTION=0 turns it off.
AI_MOTION = get("VIDEOBOT_AI_MOTION", "1") not in ("0", "false", "no", "off")
BACKUP_PICTURES = get("VIDEOBOT_BACKUP_PICTURES", "0") in ("1", "true", "yes", "on")

# Styles that never switch to Claude's drawings when Cloudflare runs out mid-video: the drawings look like crude
# clip-art next to them (K: the Dec 14 Storybook trefoil remake "looks awful"). The video waits for the free
# pictures instead.
NO_DRAWN_BACKUP_STYLES = {s.strip() for s in get("VIDEOBOT_NO_DRAWN_BACKUP_STYLES", "Storybook").split(",")
                          if s.strip()}
