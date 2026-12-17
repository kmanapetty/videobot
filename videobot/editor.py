"""Changes an existing video's script and settings from a plain request like "make scene 3 funnier"."""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import config
from .planner import Language, Style
from .script_writer import Script, ScriptError


class EditedVideo(BaseModel):
    script: Script = Field(description="The full updated script.")
    language: Language = Field(description="Language of the video.")
    gender: Literal["male", "female"] = Field(description="Narrator voice.")
    other_voice: bool = Field(default=False, description="True only if they asked for a different voice or narrator.")
    style: Style = Field(description="Picture style.")
    seconds: int = Field(description="Length in seconds, 20 to 55 (YouTube Shorts must be under 60).")
    summary: str = Field(description="One short sentence, in English, saying what you changed.")


LAST_EDITOR = ["?"]


def _prompt(current: dict, request: str) -> str:
    return f"""You made this YouTube Shorts video. Here are its settings and script as JSON:

{json.dumps(current, ensure_ascii=False, indent=1)}

The creator asks for this change:
\"\"\"{request}\"\"\"

Return the updated video. Rules:
- Change ONLY what the creator asked for. Keep everything else exactly as it is.
- Each scene's "visual" decides its picture. Copy a scene's "visual" character for character when its picture
  should stay the same, so the old picture is reused. Write a new "visual" only for scenes whose picture
  must change (for example a new scene, or a change to what the scene shows).
- Scenes are numbered from 1. "Scene 3" means the third scene.
- If they want it shorter or longer, remove or add scenes (about 4 to 5 seconds per scene) and set "seconds".
- If they want another voice, language or style, change only that setting. A new language means translating
  the narration, title and description, but keeping every "visual" the same. A new style keeps the visuals too.
- When a scene's narration changes what it is about, write a new "visual" that matches the new narration. A
  picture must never show something the narration has moved away from (the Dec 17 edit kept a Crystal Palace
  rally picture under narration about the Scout sign). Don't number the visuals.
- Keep the story good: a hook in scene 1, a clear arc, and a payoff at the end.
- "visual" is always English. Narration, title and description are in the video's language.
"""


def edit_video(current: dict, request: str) -> EditedVideo:
    from .claude_cli import ask, available

    prompt = _prompt(current, request)
    if available():
        try:
            out = ask(prompt, EditedVideo, timeout=420, best=True)
            LAST_EDITOR[0] = "Claude"
            return _clean(out, current, request)
        except Exception as e:
            from .script_writer import has_backup
            if not has_backup():
                raise ScriptError(f"Claude could not make the change: {e}")
            print(f"Claude failed ({e}); using the free backup instead.")
    from .script_writer import LAST_BACKUP, backup_ask, has_backup
    if not has_backup():
        raise ScriptError("No script writer is set up, so I can't make changes.")

    out = backup_ask(prompt, EditedVideo, temperature=0.4)
    LAST_EDITOR[0] = LAST_BACKUP[0]
    return _clean(out, current, request)


def _clean(out: EditedVideo, current: dict, request: str) -> EditedVideo:
    if not out.script.scenes:
        raise ScriptError("The AI returned no scenes.")
    out.seconds = min(55, max(20, int(out.seconds)))
    for sc in out.script.scenes:  # "3. A wide shot..." -> "A wide shot..." (a number would also stop old pictures being reused)
        sc.visual = re.sub(r"^\s*\d+[.)]\s+", "", sc.visual)
    from .fact_check import fact_check
    topic = current.get("topic") or out.script.title
    wishes = "\n".join(x for x in (current.get("creator_wishes", ""), request) if x)
    from .knowledge import find
    from .morse import tidy
    from .visual_refs import check_looks
    out.script = tidy(out.script, any(p.name == "morse" for p in find(topic, wishes)))  # real Morse cards only
    out.script = check_looks(fact_check(out.script, topic, wishes, out.language), topic, wishes)  # every changed script is checked too
    return out
