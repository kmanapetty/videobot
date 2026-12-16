"""Quick check for the GitHub workflow: prints 1 if a daily video should be made now, else 0.
Usage: python3 scripts/schedule_due.py bot-state.zip   (standard library only, nothing to install)"""
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "videobot"))
import schedule as sch  # noqa: E402  (videobot/schedule.py, loaded on its own)


def main() -> None:
    try:
        with zipfile.ZipFile(sys.argv[1]) as z:
            names = z.namelist()
            sched = json.loads(z.read(sch.SCHEDULE)) if sch.SCHEDULE in names else {}
            done = json.loads(z.read(sch.DONE)) if sch.DONE in names else {}
    except Exception:
        print(0)
        return
    due = sch.due_slot(sched, done)
    series = sch.series_due(sched, done)  # series videos (Morse code): made the evening before, posted on the day
    print(1 if due or series else 0)
    if due:
        print(f"Daily video due: {due[0]} {due[1]}", file=sys.stderr)
    for what, name, day, _ in series:
        print(f"Series {name}: {what} the video for {day}", file=sys.stderr)


main()
