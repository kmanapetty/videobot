"""Every real thing in the pictures is looked up before it's drawn (K, Dec 14: basic for any topic)."""
import pytest

from videobot import config, emblems, script_writer as sw, visual_refs as vr

pytestmark = pytest.mark.real_looks


def _script():
    return sw.Script(title="t", hook="h", character="", description="d", scenes=[
        sw.Scene(narration="Their badge? A trefoil.", visual="Close-up of a gold trefoil badge on blue cloth, no people."),
        sw.Scene(narration="Guides today.", visual="Five Guides around a flagpole with the WAGGGS World Flag.")])


@pytest.fixture
def free(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    monkeypatch.setattr(vr, "evidence", lambda things: {"World Association of Girl Guides and Girl Scouts":
                                                        "The World Trefoil is gold on bright blue..."})
    prompts = []

    def ask(prompt, schema, temperature=0.9):
        prompts.append(prompt)
        if schema is vr.Things:
            return vr.Things(things=[vr.Thing(name="World Trefoil", kind="emblem", scenes=[1], search="World Trefoil"),
                                     vr.Thing(name="WAGGGS World Flag", kind="flag", scenes=[2], search="WAGGGS flag")])
        return vr.Looked(looks=[vr.Look(name="World Trefoil", look="gold trefoil", source="WAGGGS", shown=False),
                                vr.Look(name="WAGGGS World Flag", look="gold trefoil on blue, three gold blocks, white "
                                        "blaze", source="WAGGGS", shown=True)],
                         visuals=["Close-up of folded blue cloth on a table, no people.",
                                  "Five Guides around a flagpole with a blue flag: gold trefoil, three gold blocks, "
                                  "white blaze."])

    from videobot import fact_check
    monkeypatch.setattr(fact_check, "gemini_ask", ask)
    return prompts


def test_real_things_are_looked_up_and_marks_without_a_file_are_left_out(free, monkeypatch, tmp_path):
    monkeypatch.setattr(emblems, "FOLDER", tmp_path)  # no official files
    out = vr.check_looks(_script(), "The Guide trefoil")
    assert "trefoil" not in out.scenes[0].visual.lower()
    assert "white blaze" in out.scenes[1].visual
    assert vr.left_out() == ["World Trefoil"]
    assert "never drawn" in free[1].lower().replace("are never drawn", "never drawn")
    assert "OFFICIAL ARTWORK FILES" in free[1] and "- none" in free[1]


def test_nothing_real_means_no_change(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    from videobot import fact_check
    monkeypatch.setattr(fact_check, "gemini_ask", lambda p, schema, temperature=0.9: vr.Things(things=[]))
    s = _script()
    assert vr.check_looks(s, "brain facts") == s


def test_no_lookup_no_video(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "CLOUDFLARE_ACCOUNT_ID", "")
    with pytest.raises(sw.ScriptError, match="real things"):
        vr.check_looks(_script(), "x")


def test_official_files_are_used_unchanged(tmp_path, monkeypatch):
    from PIL import Image
    mark = Image.new("RGBA", (100, 50), (0, 0, 0, 0))
    mark.paste((200, 160, 0, 255), (10, 10, 90, 40))
    mark.save(tmp_path / "mark.png")
    (tmp_path / "index.json").write_text('[{"name": "Test Mark", "file": "mark.png", "keywords": ["test mark"]}]')
    monkeypatch.setattr(emblems, "FOLDER", tmp_path)
    assert emblems.close_up("A close-up of the Test Mark on cloth, no people")["name"] == "Test Mark"
    assert emblems.close_up("A girl wearing the Test Mark") is None
    pic = emblems.close_up_picture(emblems.official_files()[0])
    assert pic.getpixel((576, int(2048 * 0.46))) == (200, 160, 0)  # the file's own colour, unchanged


def test_the_two_official_logos_are_ready():
    names = [e["name"] for e in emblems.official_files()]
    assert any("Trefoil" in n for n in names) and any("Scout Emblem" in n for n in names)
    assert emblems.close_up("Close-up of a white fleur-de-lis, no people")["file"] == "world-scout-emblem.png"
    assert emblems.close_up("Close-up of the World Trefoil, no people")["file"] == "wagggs-trefoil.png"


def test_marks_never_stay_in_scenes_with_people():
    """Live check, Dec 14: the model kept the trefoil on a Guide's neckerchief and on a flag."""
    s = emblems.strip_marks("A Guide of about 12 in a dark blue blouse and neckerchief with a small gold trefoil "
                            "badge, making the Guide sign, exactly 1 person.")
    assert "trefoil" not in s and "neckerchief" in s and "Guide sign" in s
    s = emblems.strip_marks("Five Guides around a flagpole flying a bright blue flag with a gold three-leaf trefoil, "
                            "exactly 5 people.")
    assert "trefoil" not in s and "flagpole" in s and "5 people" in s
    close = "Close-up of the gold trefoil on blue cloth, no people."
    assert emblems.strip_marks(close) == close


def test_logo_close_ups_keep_the_official_logo(monkeypatch):
    """Live check, Dec 14: the model once rewrote every trefoil close-up into a plain blue cloth."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    monkeypatch.setattr(vr, "evidence", lambda things: {"WAGGGS": "x"})
    from videobot import fact_check

    def ask(prompt, schema, temperature=0.9):
        if schema is vr.Things:
            return vr.Things(things=[vr.Thing(name="World Trefoil", kind="emblem", scenes=[1], search="x")])
        return vr.Looked(looks=[], visuals=["A plain blue cloth, no people.", "Five Guides around a flagpole."])

    monkeypatch.setattr(fact_check, "gemini_ask", ask)
    out = vr.check_looks(_script(), "The Guide trefoil")
    assert emblems.close_up(out.scenes[0].visual)["file"] == "wagggs-trefoil.png"
