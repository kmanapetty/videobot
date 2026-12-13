"""Video titles: K's rule for Brain titles, and the clean-up every title gets."""
from __future__ import annotations

import re

# K's rule for Brain titles (Dec 13): short, clean, curious, in plain words, with no hashtags in the title.
BRAIN_TITLE_RULES = """- TITLE (Brain channel): short, clean and curious, in plain everyday words, under 50 characters.
  One clear idea that makes people need the answer, said the way a friend would say it. No hashtags, no
  emojis, no "Part" numbers, no brackets or second half after a colon or dash, no ALL CAPS, and don't give
  the answer away. The hashtags go in "hashtags" only. These are the creator's own examples
  (before -> after):
  "Why Your Baby Memories Vanished | Part 12 #brain #memory" -> "Why You Can't Remember Being a Baby"
  "Your Brain Takes Out the Trash While You Sleep! #sleepsolution" -> "Your Brain Literally Washes Itself at Night"
  "Why Hunger Turns You Into a Grump" -> "Why Being Hungry Makes You Snap at People"
  "5-Second Memory Test: Can You Spot What Vanished? #MemoryTest" -> "5-Second Memory Test: What Vanished?"
  (a puzzle title may name its game before a colon, like the last example).
"""


def is_brain(*texts: str) -> bool:
    from .knowledge import find
    return not any(p.name == "scouting" for p in find(*texts))


def title_rules(topic: str, instructions: str = "") -> str:
    return BRAIN_TITLE_RULES if is_brain(topic, instructions) else ""


HASHTAG_RE = re.compile(r"#\w*")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


def clean_title(title: str, brain: bool = True) -> str:
    """Takes hashtags and emojis out of a title. Brain titles also lose a "(...)" or "| ..." tail."""
    t = EMOJI_RE.sub("", HASHTAG_RE.sub("", title or ""))
    if brain:
        t = re.sub(r"\s*\|.*$", "", t)  # "Title | Part 12" or "Title | Brain facts"
        t = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*$", "", t)  # "Title (It Thinks Future You Is a Stranger)"
    t = re.sub(r"\s{2,}", " ", t).strip(" -–—:|,")
    return t or (title or "").strip()
