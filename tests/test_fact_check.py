import pytest

from videobot import claude_cli, editor, script_writer as sw


def _script():
    return sw.Script(title="The Girls Who Crashed the Rally", hook="Hundreds of girls crashed a rally!",
                     character="a girl", description="Hundreds of girls came. Subscribe for more!",
                     scenes=[sw.Scene(narration="Hundreds of girls crashed a rally!", visual="a crowd of girls"),
                             sw.Scene(narration="Subscribe for more!", visual="a campfire")])


def test_fact_check_applies_fixes(monkeypatch):
    monkeypatch.setattr(claude_cli, "available", lambda: True)
    seen = {}

    def ask(prompt, model, timeout=300, web=False):
        seen["web"] = web
        return sw.CheckedScript(
            claims=[sw.Claim(claim="hundreds of girls", verdict="disputed", fix="a group of girls")],
            title="The Girls Who Joined the Rally", hook="A group of girls joined a rally!",
            description="A group of girls came. Subscribe for more!",
            narrations=["A group of girls joined a rally!", "Subscribe for more!"],
            visuals=["a group of girls", "a campfire"])

    monkeypatch.setattr(claude_cli, "ask", ask)
    out = sw.fact_check(_script(), "1909 rally")
    assert seen["web"] is True
    assert "hundred" not in (out.title + out.hook + out.description + out.scenes[0].narration).lower()
    assert out.scenes[0].visual == "a group of girls" and out.scenes[1].visual == "a campfire"
    assert sw.LAST_FACT_CHECK[0].verdict == "disputed"


def test_no_script_without_a_fact_check(monkeypatch):
    monkeypatch.setattr(claude_cli, "available", lambda: True)

    def broken(*a, **k):
        raise claude_cli.ClaudeError("Claude took too long to answer.")

    monkeypatch.setattr(claude_cli, "ask", broken)
    with pytest.raises(sw.ScriptError, match="fact-check"):
        sw.fact_check(_script(), "1909 rally")
    monkeypatch.setattr(claude_cli, "available", lambda: False)
    with pytest.raises(sw.ScriptError, match="fact-check"):
        sw.fact_check(_script(), "1909 rally")


def test_wrong_scene_count_is_retried_then_refused(monkeypatch):
    monkeypatch.setattr(claude_cli, "available", lambda: True)
    calls = []
    monkeypatch.setattr(claude_cli, "ask", lambda *a, **k: calls.append(1) or sw.CheckedScript(
        claims=[sw.Claim(claim="c", verdict="true")], title="x", hook="x", description="x",
        narrations=["only one"], visuals=["v"]))
    with pytest.raises(sw.ScriptError):
        sw.fact_check(_script(), "1909 rally")
    assert len(calls) == 2


def test_every_path_is_fact_checked(monkeypatch):
    """New scripts (instant, daily, retry) and changed scripts all go through the fact check."""
    checked = []
    monkeypatch.setattr(sw, "fact_check", lambda s, topic, *a, **k: checked.append(topic) or s)
    monkeypatch.setattr(sw, "_claude", lambda prompt: _script())
    monkeypatch.setattr(claude_cli, "available", lambda: True)
    sw.write_script("1909 rally", 30, 2)
    current = {"topic": "1909 rally", "script": _script().model_dump()}
    monkeypatch.setattr(claude_cli, "ask", lambda *a, **k: editor.EditedVideo(
        script=_script(), language="English", gender="female", style="Anime-like", seconds=30, summary="ok"))
    editor.edit_video(current, "make it shorter")
    assert checked == ["1909 rally", "1909 rally"]


def test_web_tools_only_when_asked(monkeypatch):
    calls = []

    class R:
        stdout = '{"structured_output": {"claims": [], "title": "t", "hook": "h", "description": "d", "narrations": [], "visuals": []}}'
        stderr = ""

    monkeypatch.setattr(claude_cli.subprocess, "run", lambda cmd, **k: calls.append(cmd) or R())
    claude_cli._ask_once("p", sw.CheckedScript, 10, "m")
    claude_cli._ask_once("p", sw.CheckedScript, 10, "m", web=True)
    assert "WebSearch" in calls[0][calls[0].index("--disallowedTools") + 1]
    assert "WebSearch" not in calls[1][calls[1].index("--disallowedTools") + 1]
    assert "--allowedTools" in calls[1]
