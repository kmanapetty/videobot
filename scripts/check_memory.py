"""Self-test (run by the "Test bot" workflow): two bot runs at the same time must not wipe each
other's saved memory. Uses a separate test file in the release, never the real bot memory."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["BOT_STATE_ASSET"] = "selftest-state.zip"
from videobot import projects  # noqa: E402

step = sys.argv[1] if len(sys.argv) > 1 else "main"
folder = Path(sys.argv[2]) if len(sys.argv) > 2 else None

if step == "first":  # run A: loads, waits while run B saves a sign-in, then saves its own change
    projects.load_state(folder)
    time.sleep(8)
    (folder / "history.json").write_text("[1]")
    projects.save_state(folder)
elif step == "second":  # run B: loads, saves a YouTube sign-in
    time.sleep(2)
    projects.load_state(folder)
    (folder / "youtube.token").write_text("token")
    projects.save_state(folder)
else:
    projects.save_state(Path(tempfile.mkdtemp()))  # start from an empty memory
    a, b = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    pa = subprocess.Popen([sys.executable, __file__, "first", str(a)])
    pb = subprocess.Popen([sys.executable, __file__, "second", str(b)])
    pa.wait(), pb.wait()
    c = Path(tempfile.mkdtemp())
    assert projects.load_state(c)
    names = sorted(p.name for p in c.iterdir())
    print("Saved memory has:", names)
    assert "youtube.token" in names and "history.json" in names, "one run wiped the other's change"
    print("Memory check OK: two runs at once keep both changes.")
