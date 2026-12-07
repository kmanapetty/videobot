"""Checks the Claude Code call with a stand-in `claude` program (no account needed)."""
import json
import os
import stat
import sys
from pathlib import Path

FAKE = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
assert args[0] == "-p" and "--json-schema" in args and "--output-format" in args
assert os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") == "tok" and "ANTHROPIC_API_KEY" not in os.environ
schema = json.loads(args[args.index("--json-schema") + 1])
if "scenes" in schema["properties"]:
    out = {"title": "Cats!", "hook": "Why?", "scenes": [{"narration": "Hi", "visual": "a cat"}],
           "description": "About cats.", "hashtags": ["cats"]}
elif "claims" in schema["properties"]:
    assert "WebSearch" in args[args.index("--allowedTools") + 1]
    out = {"claims": [{"claim": "cats purr", "verdict": "true"}], "title": "Cats!", "hook": "Why?",
           "description": "About cats.", "narrations": ["Hi"], "visuals": ["a cat"]}
else:
    out = {"topic": "Why cats purr", "language": "Hindi", "gender": "female", "style": "3D", "seconds": 99}
print(json.dumps({"type": "result", "is_error": False, "result": "", "structured_output": out}))
"""


def test_claude_writes_script_and_plan(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text(FAKE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-be-removed")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from videobot import config, planner, script_writer
    monkeypatch.setattr(config, "CLAUDE_CODE_OAUTH_TOKEN", "tok")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")

    script = script_writer.write_script("cats", 30, 5, "English", "Cartoon")
    assert script.title == "Cats!" and script.hashtags == ["cats"]
    plan = planner.plan_video("why cats purr in hindi")
    assert plan.language == "Hindi" and plan.seconds == 55
