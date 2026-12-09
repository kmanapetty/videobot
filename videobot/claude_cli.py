"""Asks Claude for structured answers through Claude Code (`claude -p`), using your Claude subscription.

Needs Claude Code installed (`npm install -g @anthropic-ai/claude-code`) and the
CLAUDE_CODE_OAUTH_TOKEN setting, made once with `claude setup-token`.
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import tempfile

from pydantic import BaseModel

from . import config


class ClaudeError(RuntimeError):
    pass


# Errors that mean "this model can't answer right now", so another model should be tried.
LIMIT = re.compile(r"\blimits?\b|quota|overloaded|capacity|\b429\b|\b529\b|too many requests|"
                   r"model.{0,40}(not available|not found|does not exist|invalid)|unknown model|not_found_error", re.I)
# Models that hit a limit during this run are skipped for the rest of it.
_SKIP: set[str] = set()
LAST_MODEL = [""]


def models(light: bool = False, best: bool = False) -> list[str]:
    first = [config.CLAUDE_LIGHT_MODEL] if light else [config.CLAUDE_SCRIPT_MODEL] if best else []
    out = []
    for m in [*first, config.CLAUDE_MODEL, *config.CLAUDE_FALLBACK_MODELS]:
        if m and m not in out and m not in _SKIP:
            out.append(m)
    return out or [config.CLAUDE_FALLBACK_MODELS[-1] if config.CLAUDE_FALLBACK_MODELS else config.CLAUDE_MODEL]


def available() -> bool:
    return bool(config.CLAUDE_CODE_OAUTH_TOKEN and shutil.which("claude"))


def ask(prompt: str, model: type[BaseModel], timeout: int = 300, light: bool = False,
        read_dir: str = "", best: bool = False) -> BaseModel:
    """Sends the prompt and returns Claude's answer as an instance of `model`.

    If the model has hit its usage limit, the next Claude model is tried (Sonnet, then Haiku).
    light=True starts with the smallest model, for quick jobs like understanding a message.
    read_dir lets Claude open files in that folder (for example a picture to check).
    best=True starts with the strongest model (CLAUDE_SCRIPT_MODEL), for writing scripts."""
    if not available():
        raise ClaudeError("Claude Code or CLAUDE_CODE_OAUTH_TOKEN is not set up.")
    tried = models(light, best)
    for i, name in enumerate(tried):
        try:
            out = _ask_once(prompt, model, timeout, name, read_dir)
            LAST_MODEL[0] = name
            return out
        except ClaudeError as e:
            if i + 1 < len(tried) and LIMIT.search(str(e)):
                print(f"Claude model {name} can't answer right now ({str(e)[:120]}); trying {tried[i + 1]}.")
                _SKIP.add(name)
                continue
            raise


def _ask_once(prompt: str, model: type[BaseModel], timeout: int, model_name: str, read_dir: str = "") -> BaseModel:
    env = dict(os.environ, CLAUDE_CODE_OAUTH_TOKEN=config.CLAUDE_CODE_OAUTH_TOKEN)
    env.pop("ANTHROPIC_API_KEY", None)  # make sure the subscription is used, not an API key
    cmd = [
        "claude", "-p", prompt,
        "--output-format", "json",
        "--json-schema", json.dumps(model.model_json_schema()),
        "--model", model_name,
        "--permission-mode", "dontAsk",
        "--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent",
    ]
    if read_dir:
        cmd += ["--add-dir", read_dir, "--allowedTools", "Read"]
    with tempfile.TemporaryDirectory() as empty_dir:  # run outside the repo so nothing else is loaded
        try:
            proc = subprocess.run(cmd, cwd=empty_dir, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ClaudeError("Claude took too long to answer.")
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        raise ClaudeError(f"Claude Code failed: {(proc.stderr or proc.stdout)[-300:]}")
    if data.get("is_error") or "structured_output" not in data:
        raise ClaudeError(f"Claude didn't return an answer: {str(data.get('result') or proc.stderr)[-300:]}")
    return model.model_validate(data["structured_output"])
