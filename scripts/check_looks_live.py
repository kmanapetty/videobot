"""Live check of the real-things lookup (free Gemini/Cloudflare + Wikipedia + official websites, no Claude plan,
no pictures): runs it on the Dec 14 trefoil script and fails if a trefoil is still left to the picture maker."""
import json
import sys
from pathlib import Path

from videobot import emblems, visual_refs
from videobot.script_writer import Script

data = json.loads(Path("tests/fixtures/trefoil-script.json").read_text())
script = Script(**data["script"])
out = visual_refs.check_looks(script, data["topic"], data["instructions"])
bad = []
for i, (a, b) in enumerate(zip(script.scenes, out.scenes), 1):
    print(f"\nScene {i}\n  before: {a.visual}\n  after:  {b.visual}")
    if "trefoil" in b.visual.lower() and not emblems.close_up(b.visual):
        bad.append(i)
print("\nLeft out:", visual_refs.left_out())
logos = [i for i, sc in enumerate(out.scenes, 1) if emblems.close_up(sc.visual)]
print("Scenes showing the official logo:", logos)
if not logos:
    bad.append("no scene shows the official logo")
if bad:
    sys.exit(f"Scenes {bad} still ask the picture maker to draw the trefoil")
print("OK: no official mark is left to the picture maker")
