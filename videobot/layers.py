"""Cuts the main subject out of a picture so it can move in front of the background.

Uses rembg (a free background-removal model that runs on the computer). If rembg isn't
installed or the cut-out looks wrong, the scene simply uses the normal camera motion.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

MODEL = "isnet-general-use"


@lru_cache(maxsize=1)
def _session():
    from rembg import new_session

    return new_session(MODEL)


def cut_subject(path: Path, log=print) -> Image.Image | None:
    """Returns the picture as RGBA with only the main subject visible, or None."""
    cache = path.with_name(path.stem + "_cut.png")
    try:
        if cache.exists():
            cut = Image.open(cache).convert("RGBA")
        else:
            from rembg import remove

            cut = remove(Image.open(path).convert("RGB"), session=_session()).convert("RGBA")
            cut.save(cache)
    except Exception as e:  # rembg missing or failed
        log(f"Moving layers off for this scene ({e.__class__.__name__}).")
        return None
    alpha = np.asarray(cut.getchannel("A"), dtype=np.float32) / 255
    coverage = float((alpha > 0.5).mean())
    if not 0.04 <= coverage <= 0.75:  # nothing found, or the "subject" is the whole picture
        return None
    # Soften the edge a little so it blends in.
    a = cut.getchannel("A").filter(ImageFilter.GaussianBlur(1.2))
    cut.putalpha(a)
    return cut
