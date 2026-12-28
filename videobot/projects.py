"""Keeps each video's script, settings and pictures, so it can be changed later without starting over.

On GitHub Actions each video is saved as a zip file in a private release called "video-projects"
in your repository (needs BOT_STORE_TOKEN and GITHUB_REPOSITORY, set by the workflow).
On your own computer it is saved in a folder instead.
"""
from __future__ import annotations

import io
import json
import shutil
import time
import zipfile
from pathlib import Path

import requests

from . import config

RELEASE_TAG = "video-projects"
KEEP = 40  # how many recent videos to keep
API = "https://api.github.com"


class ProjectError(RuntimeError):
    pass


def new_id() -> str:
    return f"{int(time.time() * 1000) % (36 ** 8):x}"


def _github() -> tuple[str, dict] | None:
    token, repo = config.get("BOT_STORE_TOKEN"), config.get("GITHUB_REPOSITORY")
    if not (token and repo):
        return None
    return repo, {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                  "X-GitHub-Api-Version": "2022-11-28"}


def _local_dir() -> Path:
    return Path(config.get("BOT_STATE_DIR", str(config.ROOT / ".bot"))) / "videos"


def _zip(data: dict, images: dict[str, Path]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json", json.dumps(data, ensure_ascii=False, indent=1))
        for name, path in images.items():
            z.write(path, f"images/{name}")
    return buf.getvalue()


RETRY_WAITS = (0, 2, 5, 10, 20)


def _release(repo: str, headers: dict) -> dict:
    """The release that holds the saved videos (made if there isn't one yet). GitHub sometimes fails to find it
    for a moment and then refuses to make it again ("already_exists"), so it is looked up again."""
    last = ""
    for wait in RETRY_WAITS:
        if wait:
            time.sleep(wait)
        r = requests.get(f"{API}/repos/{repo}/releases/tags/{RELEASE_TAG}", headers=headers, timeout=60)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 404:
            r = requests.post(f"{API}/repos/{repo}/releases", headers=headers, timeout=60, json={
                "tag_name": RELEASE_TAG, "name": "Saved videos (used by the bot to make changes)",
                "body": "The Telegram bot keeps each video's script and pictures here so you can ask for changes. "
                        "Safe to ignore.", "prerelease": True,
            })
            if r.status_code < 300:
                return r.json()
        last = f"GitHub answered {r.status_code}: {r.text[:200]}"
        if r.status_code not in (422, 429) and r.status_code < 500:
            break
    raise ProjectError(last)


def _replace_asset(repo: str, headers: dict, rel: dict, name: str, blob: bytes, timeout: int) -> None:
    """Uploads `name`, replacing any copy already there. GitHub sometimes fails a delete (500) and then
    refuses the upload ("already_exists"), so the old copy is looked up again, deleted and re-uploaded."""
    last = ""
    for attempt, wait in enumerate(RETRY_WAITS):
        if wait:
            time.sleep(wait)
        if attempt:  # look again: the first delete may not have happened
            r = requests.get(f"{API}/repos/{repo}/releases/{rel['id']}", headers=headers, timeout=60)
            if r.status_code == 200:
                rel = r.json()
        for same in [a for a in rel.get("assets", []) if a["name"] == name]:
            requests.delete(f"{API}/repos/{repo}/releases/assets/{same['id']}", headers=headers, timeout=60)
        upload = rel["upload_url"].split("{")[0]
        try:
            r = requests.post(f"{upload}?name={name}", data=blob, timeout=timeout,
                              headers=dict(headers, **{"Content-Type": "application/zip"}))
        except requests.RequestException as e:
            last = str(e)
            continue
        if r.status_code < 300:
            return
        last = f"GitHub answered {r.status_code}: {r.text[:200]}"
        if r.status_code not in (422, 429) and r.status_code < 500:
            break
    raise ProjectError(last)


def save(vid: str, data: dict, images: list[Path], frames: list[Path] | None = None) -> None:
    """Saves the project. `data` must be JSON; images are stored by file name.
    `frames` are a few stills from the finished video, kept so the result can be checked later."""
    frames = [Path(f) for f in frames or [] if f and Path(f).exists()]
    named = {p.name: p for p in list(images) + frames if p and Path(p).exists()}
    data = dict(data, id=vid, images=[Path(p).name for p in images], frames=[f.name for f in frames])
    blob = _zip(data, named)
    gh = _github()
    if not gh:
        folder = _local_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{vid}.zip").write_bytes(blob)
        for old in sorted(folder.glob("*.zip"), key=lambda p: p.stat().st_mtime)[:-KEEP]:
            old.unlink()
        return
    repo, headers = gh
    rel = _release(repo, headers)
    _replace_asset(repo, headers, rel, f"{vid}.zip", blob, timeout=300)
    rel["assets"] = [a for a in rel.get("assets", []) if a["name"] != f"{vid}.zip"]
    assets = sorted([a for a in rel.get("assets", []) if not a["name"].startswith("bot-")],
                    key=lambda a: a["created_at"])
    for old in assets[:max(0, len(assets) + 1 - KEEP)]:
        requests.delete(f"{API}/repos/{repo}/releases/assets/{old['id']}", headers=headers, timeout=60)


def load(vid: str, into: Path) -> dict:
    """Unpacks the project into the folder `into` and returns its data, with image paths filled in."""
    gh = _github()
    if not gh:
        path = _local_dir() / f"{vid}.zip"
        if not path.exists():
            raise ProjectError("not found")
        blob = path.read_bytes()
    else:
        repo, headers = gh
        r = requests.get(f"{API}/repos/{repo}/releases/tags/{RELEASE_TAG}", headers=headers, timeout=60)
        asset = next((a for a in (r.json().get("assets", []) if r.ok else []) if a["name"] == f"{vid}.zip"), None)
        if not asset:
            raise ProjectError("not found")
        r = requests.get(f"{API}/repos/{repo}/releases/assets/{asset['id']}", timeout=300,
                         headers=dict(headers, Accept="application/octet-stream"))
        r.raise_for_status()
        blob = r.content
    if into.exists():
        shutil.rmtree(into)
    into.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        z.extractall(into)
    data = json.loads((into / "project.json").read_text())
    data["image_paths"] = [str(into / "images" / name) for name in data.get("images", [])]
    return data


STATE_ASSET = config.get("BOT_STATE_ASSET", "bot-state.zip")  # changed only by the self-test


def _find_asset(name: str):
    gh = _github()
    if not gh:
        return None, None, None
    repo, headers = gh
    rel = _release(repo, headers)
    asset = next((a for a in rel.get("assets", []) if a["name"] == name), None)
    return rel, asset, gh


SHARED_NOTES = {"schedule_done.json", "posted.json", "parts.json", "playlists.json", "signins.json"}
_SYNCED: dict[str, bytes] = {}  # each file as it was when this run last loaded or saved the memory


def _merge_notes(name: str, mine: bytes, theirs: bytes) -> bytes:
    """Both this run and another one changed these notes: keep both changes."""
    from .schedule import merge
    try:
        base = json.loads(_SYNCED.get(name) or b"{}")
        return json.dumps(merge(base, json.loads(mine), json.loads(theirs)), ensure_ascii=False, indent=1).encode()
    except ValueError:
        return mine


_LOADED_AT = [0.0]  # when this run loaded the memory; files changed after that are this run's changes


def _download_state() -> dict[str, bytes] | None:
    rel, asset, gh = _find_asset(STATE_ASSET)
    if not asset:
        return None
    repo, headers = gh
    r = requests.get(f"{API}/repos/{repo}/releases/assets/{asset['id']}", timeout=60,
                     headers=dict(headers, Accept="application/octet-stream"))
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return {n: z.read(n) for n in z.namelist() if "/" not in n and not n.startswith(".")}


def saved_state_file(name: str) -> bytes | None:
    """The newest saved copy of one memory file (another run may have saved it since this run started)."""
    try:
        return (_download_state() or {}).get(name)
    except Exception as e:
        print(f"Could not read {name} from the bot's memory: {e}")
        return None


def load_state(folder: Path) -> bool:
    """Gets the bot's memory (owner, encrypted YouTube sign-in) from GitHub. Returns False if there is none."""
    try:
        files = _download_state()
        _LOADED_AT[0] = time.time()
        if files is None:
            return False
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (folder / name).write_bytes(data)
        _SYNCED.clear()
        _SYNCED.update(files)
        _LOADED_AT[0] = time.time() + 0.01
        return True
    except Exception as e:
        print(f"Could not load the bot's memory from GitHub: {e}")
        return False


def save_state(folder: Path) -> None:
    """Saves the bot's memory to GitHub. Other runs may have saved in the meantime (for example a
    YouTube sign-in), so only the files this run changed replace the saved ones; the rest are kept."""
    try:
        rel, asset, gh = _find_asset(STATE_ASSET)
        if not gh:
            return
        repo, headers = gh
        merged = (_download_state() or {}) if asset else {}
        for f in folder.glob("*"):
            if f.is_file() and (f.stat().st_mtime > _LOADED_AT[0] or f.name not in merged):
                mine = f.read_bytes()
                if f.name in SHARED_NOTES and f.name in merged:
                    mine = _merge_notes(f.name, mine, merged[f.name])
                merged[f.name] = mine
        for name, data in merged.items():  # keep the local copy up to date too
            (folder / name).write_bytes(data)
        _SYNCED.clear()
        _SYNCED.update(merged)
        _LOADED_AT[0] = time.time() + 0.01
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name in sorted(merged):
                z.writestr(name, merged[name])
        _replace_asset(repo, headers, rel, STATE_ASSET, buf.getvalue(), timeout=60)
    except Exception as e:
        print(f"Could not save the bot's memory to GitHub: {e}")


def claim_day(lineup: str, day: str) -> bool:
    """Reserves a go-live day for one line-up ("brain", "morse", ...) so two runs never schedule two videos for
    the same day (K, Dec 21: two Publish taps 9 seconds apart both got Tue 22 Dec). GitHub refuses a second
    release file with the same name, so only one run can claim a day. Returns False if it was already taken."""
    gh = _github()
    if not gh:
        return True
    repo, headers = gh
    try:
        rel = _release(repo, headers)
        name = f"bot-claim-{lineup}-{day}.txt"
        if any(a["name"] == name for a in rel.get("assets", [])):
            return False
        upload = rel["upload_url"].split("{")[0]
        r = requests.post(f"{upload}?name={name}", data=day.encode(), timeout=60,
                          headers=dict(headers, **{"Content-Type": "text/plain"}))
        if r.status_code == 422 and "already_exists" in r.text:
            return False
        if r.status_code >= 300:
            print(f"Could not reserve {day} for {lineup}: GitHub answered {r.status_code}")
        return True
    except Exception as e:  # GitHub trouble shouldn't stop the upload; the saved memory still has the day
        print(f"Could not reserve {day} for {lineup}: {e}")
        return True


def unclaim_day(lineup: str, day: str) -> None:
    """Frees a day reserved by claim_day (the upload failed), and clears claims for days that have passed."""
    gh = _github()
    if not gh:
        return
    repo, headers = gh
    try:
        rel = _release(repo, headers)
        today = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
        for a in rel.get("assets", []):
            n = a["name"]
            if n.startswith("bot-claim-") and (n == f"bot-claim-{lineup}-{day}.txt" or n[-14:-4] < today):
                requests.delete(f"{API}/repos/{repo}/releases/assets/{a['id']}", headers=headers, timeout=60)
    except Exception as e:
        print(f"Could not free {day} for {lineup}: {e}")


def recent(limit: int = 5) -> list[str]:
    """Names (ids) of the most recent saved videos, newest first."""
    gh = _github()
    if not gh:
        folder = _local_dir()
        files = sorted(folder.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True) if folder.exists() else []
        return [f.stem for f in files[:limit]]
    rel, _, _ = _find_asset("")
    assets = [a for a in rel.get("assets", []) if a["name"].endswith(".zip")
              and not a["name"].startswith(("bot-", "selftest"))]
    assets.sort(key=lambda a: a["created_at"], reverse=True)
    return [a["name"].removesuffix(".zip") for a in assets[:limit]]
