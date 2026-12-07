"""Checked reference notes for topics K makes videos about (facts, how people and uniforms look, and the
picture style to use). Each topic is a Markdown file in this folder with a small header:

    ---
    keywords: scout, guide, baden-powell
    style: Anime-like
    voice: English (US) - Ava, female
    ---
    ...notes...

Add a new file to teach the bot a new topic.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).parent


@dataclass
class Pack:
    name: str
    keywords: list[str]
    style: str
    notes: str
    voice: str = ""


@lru_cache(maxsize=1)
def packs() -> list[Pack]:
    out = []
    for path in sorted(FOLDER.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
        if not m:
            continue
        head = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
        out.append(Pack(
            name=path.stem,
            keywords=[k.strip().lower() for k in head.get("keywords", "").split(",") if k.strip()],
            style=head.get("style", "").strip(),
            notes=m.group(2).strip(),
            voice=head.get("voice", "").strip(),
        ))
    return out


def find(*texts: str) -> list[Pack]:
    """The packs whose keywords appear (as whole words) in any of the texts."""
    text = " ".join(t for t in texts if t).lower()
    return [p for p in packs()
            if any(re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", text) for k in p.keywords)]


def notes_for(*texts: str) -> str:
    """Reference notes to add to a prompt, or "" when no topic matches."""
    found = find(*texts)
    if not found:
        return ""
    return "\n\n".join(f"Reference notes on {p.name} (checked facts and looks; follow them):\n{p.notes}"
                       for p in found)


def style_for(*texts: str) -> str | None:
    """The picture style this topic should use when the creator didn't name one."""
    return next((p.style for p in find(*texts) if p.style), None)


def voice_for(*texts: str) -> str | None:
    """The narrator this topic should use (for English videos) when the creator didn't pick one."""
    return next((p.voice for p in find(*texts) if p.voice), None)
