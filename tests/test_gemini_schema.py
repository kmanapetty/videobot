"""Dec 15: Gemini answered 400 "enum[0]: cannot be empty" for every backup script (Script.puzzle has "")."""
import json

from videobot import script_writer
from videobot.script_writer import Script


def _enums(node, found):
    if isinstance(node, dict):
        if "enum" in node:
            found.append(node["enum"])
        for v in node.values():
            _enums(v, found)
    elif isinstance(node, list):
        for v in node:
            _enums(v, found)
    return found


def test_no_empty_choices_reach_gemini_and_they_come_back_empty():
    schema, blank = script_writer._gemini_schema(Script)
    assert all("" not in e for e in _enums(schema, []))
    assert "$ref" not in json.dumps(schema) and {"puzzle", "show_items"} <= blank
    answer = {"title": "t", "hook": "h", "puzzle": "none",
              "scenes": [{"narration": "n", "visual": "v", "show_items": "none"}]}
    data = script_writer._unblank(answer, blank)
    assert data["puzzle"] == "" and data["scenes"][0]["show_items"] == ""
    assert data["title"] == "t"
