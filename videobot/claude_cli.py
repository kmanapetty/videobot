"""Asks Claude for structured answers through Claude Code (`claude -p`), using your Claude subscription.

Needs Claude Code installed (`npm install -g @anthropic-ai/claude-code`) and the
CLAUDE_CODE_OAUTH_TOKEN setting, made once with `claude setup-token`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

from pydantic import BaseModel

from . import config


class ClaudeError(RuntimeError):
    pass


def available() -> bool:
    return bool(config.CLAUDE_CODE_OAUTH_TOKEN and shutil.which("claude"))


def ask(prompt: str, model: type[BaseModel], timeout: int = 300) -> BaseModel:
    """Sends the prompt and returns Claude's answer as an instance of `model`."""
    if not available():
        raise ClaudeError("Claude Code or CLAUDE_CODE_OAUTH_TOKEN is not set up.")
    env = dict(os.environ, CLAUDE_CODE_OAUTH_TOKEN=config.CLAUDE_CODE_OAUTH_TOKEN)
    env.pop("ANTHROPIC_API_KEY", None)  # make sure the subscription is used, not an API key
    cmd = [
        "claude", "-p", prompt,
        "--output-format", "json",
        "--json-schema", json.dumps(model.model_json_schema()),
        "--model", config.CLAUDE_MODEL,
        "--permission-mode", "dontAsk",
        "--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent",
    ]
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
