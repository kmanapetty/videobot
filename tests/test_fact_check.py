import pytest

from videobot import claude_cli, config, editor, fact_check as fc, script_writer as sw


def _script():
    return sw.Script(title="The Girls Who Crashed the Rally", hook="Hundreds of girls crashed a rally!",
                     character="a girl", description="Hundreds of girls came. Subscribe for more!",
                     scenes=[sw.Scene(narration="Hundreds of girls crashed a rally!", visual="a crowd of girls"),
                             sw.Scene(narration="Subscribe for more!", visual="a campfire")])


def _checked(narrations=("A group of girls joined a rally!", "Subscribe for more!")):
    return fc.CheckedScript(
        claims=[fc.Claim(claim="hundreds of girls", verdict="disputed", fix="a group of girls")],
        title="The Girls Who Joined the Rally", hook="A group of girls joined a rally!",
        description="A group of girls came. Subscribe for more!",
        narrations=list(narrations), visuals=["a group of girls", "a campfire"][:len(narrations)])


@pytest.fixture
def free(monkeypatch):
    """Gemini and Wikipedia stand-ins (no keys, no network)."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    monkeypatch.setattr(fc.time, "sleep", lambda s: None)
    searched = []
    monkeypatch.setattr(fc, "wikipedia", lambda qs: searched.extend(qs) or {"1909 Crystal Palace Scout Rally": "text"})
    answers = {"checked": _checked()}

    def ask(prompt, schema, temperature=0.9):
        if schema is fc.Lookups:
            return fc.Lookups(claims=[fc.Lookup(claim="hundreds of girls", searches=["Crystal Palace Scout Rally"])])
        assert "EVIDENCE" in prompt and "1909 Crystal Palace Scout Rally" in prompt
        return answers["checked"]

    monkeypatch.setattr(fc, "gemini_ask", ask)
    return {"searched": searched, "answers": answers}


def test_fact_check_uses_wikipedia_and_applies_fixes(free):
    out = fc.fact_check(_script(), "1909 rally")
    assert free["searched"] == ["Crystal Palace Scout Rally", "1909 rally"]  # the topic is always searched too
    assert "hundred" not in (out.title + out.hook + out.description + out.scenes[0].narration).lower()
    assert out.scenes[0].visual == "a group of girls" and out.scenes[1].visual == "a campfire"
    assert fc.LAST_FACT_CHECK[0].verdict == "disputed"


def test_no_script_without_a_fact_check(free, monkeypatch):
    def busy(*a, **k):
        raise sw.ScriptError("Gemini could not answer: 503 UNAVAILABLE")

    monkeypatch.setattr(fc, "gemini_ask", busy)
    with pytest.raises(sw.ScriptError, match="fact-check"):
        fc.fact_check(_script(), "1909 rally")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(sw.ScriptError, match="fact-check"):
        fc.fact_check(_script(), "1909 rally")


def test_wrong_scene_count_is_refused(free):
    free["answers"]["checked"] = _checked(narrations=["only one"])
    with pytest.raises(sw.ScriptError, match="fact-check"):
        fc.fact_check(_script(), "1909 rally")


def test_claude_plan_is_not_used(free, monkeypatch):
    monkeypatch.setattr(claude_cli, "ask", lambda *a, **k: pytest.fail("the fact check must not use Claude"))
    fc.fact_check(_script(), "1909 rally")


def test_every_path_is_fact_checked(monkeypatch):
    """New scripts (instant, daily, retry) and changed scripts all go through the fact check."""
    checked = []
    monkeypatch.setattr(fc, "fact_check", lambda s, topic, *a, **k: checked.append(topic) or s)
    monkeypatch.setattr(sw, "_claude", lambda prompt: _script())
    monkeypatch.setattr(claude_cli, "available", lambda: True)
    sw.write_script("1909 rally", 30, 2)
    current = {"topic": "1909 rally", "script": _script().model_dump()}
    monkeypatch.setattr(claude_cli, "ask", lambda *a, **k: editor.EditedVideo(
        script=_script(), language="English", gender="female", style="Anime-like", seconds=30, summary="ok"))
    editor.edit_video(current, "make it shorter")
    assert checked == ["1909 rally", "1909 rally"]


def test_wikipedia_waits_when_busy(monkeypatch):
    waits = []
    monkeypatch.setattr(fc.time, "sleep", waits.append)
    replies = [(429, {}), (200, {"error": {"code": "ratelimited"}}),
               (200, {"query": {"pages": {"1": {"title": "Agnes Baden-Powell", "extract": "Agnes was his sister."}}}})]

    class R:
        def __init__(self, code, data):
            self.status_code, self._data, self.headers = code, data, {"Retry-After": "7"}

        def raise_for_status(self):
            assert self.status_code == 200

        def json(self):
            return self._data

    monkeypatch.setattr(fc.requests, "get", lambda *a, **k: R(*replies.pop(0)))
    assert fc.wikipedia(["Agnes Baden-Powell"]) == {"Agnes Baden-Powell": "Agnes was his sister."}
    assert waits.count(7) == 2


def test_cloudflare_backup_writer(monkeypatch):
    sent = {}

    class R:
        def json(self):
            return {"success": True, "result": {"response": {
                "title": "Cats!", "hook": "Why?", "scenes": [{"narration": "Hi", "visual": "a cat"}]}}}

    def post(url, headers, json, timeout):
        sent.update(url=url, schema=json["response_format"]["json_schema"], max_tokens=json["max_tokens"])
        return R()

    monkeypatch.setattr(config, "CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setattr(config, "CLOUDFLARE_API_TOKEN", "tok")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    import requests
    monkeypatch.setattr(requests, "post", post)
    script = sw.backup_ask("write it")
    assert script.title == "Cats!" and sw.LAST_BACKUP[0] == "Cloudflare"
    assert "llama" in sent["url"] and sent["max_tokens"] >= 2000
    assert "$ref" not in str(sent["schema"]) and "$defs" not in str(sent["schema"])  # nested scenes written out


def test_claude_models_lightest_first_for_small_jobs(monkeypatch):
    claude_cli._SKIP.clear()
    assert claude_cli.models() == ["claude-sonnet-5-5", "claude-haiku-5-5"]  # no Opus: much lighter on the plan
    assert claude_cli.models(light=True) == ["claude-haiku-5-5", "claude-sonnet-5-5"]


def test_backup_planner_chat_offering_video_becomes_yes_button():
    from videobot import planner
    p = planner.Plan(intent="chat", reply="Would you like a video about octopuses?", topic="", language="English", gender="female", style="Minimal", seconds=45)
    assert planner._backup_fix(planner._clean(p, "why octopuses are so smart"), "why octopuses are so smart").intent == "unclear"
    p = planner.Plan(intent="chat", reply="Hi! Send me a topic.", topic="", language="English", gender="female", style="Minimal", seconds=45)
    assert planner._backup_fix(p, "hello there friend").intent == "chat"


def test_incomplete_answer_is_retried_on_the_other_model(free, monkeypatch):
    free["answers"]["checked"] = _checked(narrations=["only one"])  # Gemini keeps getting the count wrong
    prompts = []
    monkeypatch.setattr(fc, "cloudflare_ask", lambda prompt, schema, temperature=0.7: prompts.append(prompt) or _checked())
    out = fc.fact_check(_script(), "1909 rally")
    assert out.scenes[0].narration == "A group of girls joined a rally!"
    assert "1 narrations instead of exactly 2" in prompts[0]  # the problem is pointed out


def test_all_true_answer_with_wrong_count_keeps_the_script(free):
    ok = _checked(narrations=["only one"])
    ok.claims = [fc.Claim(claim="girls came to a rally", verdict="true", source="1909 Crystal Palace Scout Rally")]
    free["answers"]["checked"] = ok
    out = fc.fact_check(_script(), "1909 rally")
    assert [s.narration for s in out.scenes] == [s.narration for s in _script().scenes]


def test_all_true_with_no_page_behind_it_is_not_a_fact_check(free):
    """Dec 14 trefoil video: the free checker found the wrong page and still called every claim true."""
    ok = _checked(narrations=["only one"])
    ok.claims = [fc.Claim(claim="girls came to a rally", verdict="true", source="Brussels Town Hall")]
    free["answers"]["checked"] = ok
    with pytest.raises(sw.ScriptError, match="fact-check"):
        fc.fact_check(_script(), "1909 rally")


def test_pages_that_are_not_about_the_search_are_skipped():
    assert not fc.relevant("The Guide trefoil and what its three leaves stand for", "Brussels Town Hall",
                           "The Brussels Town Hall is a Gothic building in the Grand-Place of Brussels.")
    assert fc.relevant("Guide trefoil", "World Association of Girl Guides and Girl Scouts",
                       "The World Trefoil is the emblem of the Girl Guides ...")
    assert fc._short("The Guide trefoil and what its three leaves stand for").startswith("Guide trefoil")


def test_too_few_claims_are_asked_for_again(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    monkeypatch.setattr(fc.time, "sleep", lambda s: None)
    script = _script().model_copy(update={"scenes": _script().scenes * 5})
    asked = []

    def ask(prompt, schema, temperature=0.9):
        if schema is fc.Lookups:
            asked.append(prompt)
            n = 0 if len(asked) == 1 else 3
            return fc.Lookups(claims=[fc.Lookup(claim=f"c{i}", searches=["Crystal Palace"]) for i in range(n)])
        raise sw.ScriptError("stop here")

    monkeypatch.setattr(fc, "gemini_ask", ask)
    monkeypatch.setattr(fc, "cloudflare_ask", ask)
    monkeypatch.setattr(fc, "wikipedia", lambda qs: {"Crystal Palace": "text"})
    with pytest.raises(sw.ScriptError):
        fc.fact_check(script, "1909 rally")
    assert len(asked) == 2 and "listed only 0 claims" in asked[1]


def test_unchecked_claims_are_looked_up_by_their_own_words(free, monkeypatch):
    """The "hangry" video: the searches were empty and the topic found a Pokémon list, so true facts were cut."""
    looked = []

    def wiki(qs):
        looked.append(list(qs))
        return {"Brain": "The brain uses about 20% of the body's energy."} if len(looked) > 1 else {"Pokémon list": "x"}

    monkeypatch.setattr(fc, "wikipedia", wiki)
    weak = _checked()
    weak.claims = [fc.Claim(claim="The brain uses a fifth of the body's energy.", verdict="unverified"),
                   fc.Claim(claim="Glucose is the brain's main fuel.", verdict="unverified")]
    answers = [weak, _checked()]
    prompts = []

    def ask(prompt, schema, temperature=0.9):
        if schema is fc.Lookups:
            return fc.Lookups(claims=[fc.Lookup(claim="The brain uses a fifth of the body's energy.", searches=[])])
        prompts.append(prompt)
        return answers.pop(0)

    monkeypatch.setattr(fc, "gemini_ask", ask)
    fc.fact_check(_script(), "Why you get hangry")
    assert looked[0][0] == "brain uses fifth body energy"  # a claim with no searches uses its own words
    assert looked[1] == ["brain uses fifth body energy", "Glucose brain main fuel"]
    assert "=== Wikipedia: Brain ===" in prompts[1]  # judged again with the new page


def test_scripts_use_the_strongest_model_first(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_SCRIPT_MODEL", "opus")
    monkeypatch.setattr(config, "CLAUDE_MODEL", "sonnet")
    monkeypatch.setattr(config, "CLAUDE_FALLBACK_MODELS", ["haiku"])
    claude_cli._SKIP.clear()
    assert claude_cli.models(best=True) == ["opus", "sonnet", "haiku"]
    assert claude_cli.models() == ["sonnet", "haiku"]  # drawings stay on Sonnet


def test_all_true_with_no_page_named_is_asked_again(free, monkeypatch):
    """Dec 18, Part 12 (left handshake): good pages were read, but no source named one, so the video stopped.
    The checker is now asked again for the page titles before giving up."""
    bad = _checked(narrations=["only one"])
    bad.claims = [fc.Claim(claim="girls came to a rally", verdict="true", source="the evidence")]
    good = _checked(narrations=["only one"])
    good.claims = [fc.Claim(claim="girls came to a rally", verdict="true", source="1909 Crystal Palace Scout Rally")]
    free["answers"]["checked"] = bad
    prompts = []
    monkeypatch.setattr(fc, "cloudflare_ask", lambda prompt, schema, temperature=0.7: prompts.append(prompt) or good)
    out = fc.fact_check(_script(), "1909 rally")
    assert [s.narration for s in out.scenes] == [s.narration for s in _script().scenes]
    assert "exact page title" in prompts[0]


@pytest.mark.parametrize("sizes, asks, passes", [([1, 0, 2], 3, True), ([0] * 10, 10, False)])
def test_a_simple_script_with_few_facts_is_still_checked(monkeypatch, sizes, asks, passes):
    """Dec 27: the R Morse Short holds only 1 or 2 facts, so every answer was refused and it was never made."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    monkeypatch.setattr(fc.time, "sleep", lambda s: None)
    script = _script().model_copy(update={"scenes": _script().scenes * 4})
    asked, judged = [], []

    def ask(prompt, schema, temperature=0.9):
        if schema is fc.Lookups:
            asked.append(prompt)
            return fc.Lookups(claims=[fc.Lookup(claim="R is dot dash dot", searches=["Morse code"])]
                              * sizes[len(asked) - 1])
        judged.append(prompt)
        return _checked(narrations=("A group of girls joined a rally!", "Subscribe for more!") * 4)

    monkeypatch.setattr(fc, "gemini_ask", ask)
    monkeypatch.setattr(fc, "cloudflare_ask", ask)
    monkeypatch.setattr(fc, "wikipedia", lambda qs: {"Morse code": "text"})
    if passes:
        fc.fact_check(script, "R in Morse")
        assert judged  # still judged against Wikipedia
    else:
        with pytest.raises(sw.ScriptError, match="listed only 0 claims"):
            fc.fact_check(script, "R in Morse")
        assert not judged
    assert len(asked) == asks
