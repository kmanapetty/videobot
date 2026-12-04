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


def _release(repo: str, headers: dict) -> dict:
    r = requests.get(f"{API}/repos/{repo}/releases/tags/{RELEASE_TAG}", headers=headers, timeout=60)
    if r.status_code == 200:
        return r.json()
    r = requests.post(f"{API}/repos/{repo}/releases", headers=headers, timeout=60, json={
        "tag_name": RELEASE_TAG, "name": "Saved videos (used by the bot to make changes)",
        "body": "The Telegram bot keeps each video's script and pictures here so you can ask for changes. "
                "Safe to ignore.", "prerelease": True,
    })
    if r.status_code >= 300:
        raise ProjectError(f"GitHub answered {r.status_code}: {r.text[:200]}")
    return r.json()


def save(vid: str, data: dict, images: list[Path]) -> None:
    """Saves the project. `data` must be JSON; images are stored by file name."""
    named = {p.name: p for p in images if p and Path(p).exists()}
    data = dict(data, id=vid, images=[Path(p).name for p in images])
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
    for same in [a for a in rel.get("assets", []) if a["name"] == f"{vid}.zip"]:  # replace, don't clash
        requests.delete(f"{API}/repos/{repo}/releases/assets/{same['id']}", headers=headers, timeout=60)
    rel["assets"] = [a for a in rel.get("assets", []) if a["name"] != f"{vid}.zip"]
    upload = rel["upload_url"].split("{")[0]
    r = requests.post(f"{upload}?name={vid}.zip", data=blob, timeout=300,
                      headers=dict(headers, **{"Content-Type": "application/zip"}))
    if r.status_code >= 300:
        raise ProjectError(f"GitHub answered {r.status_code}: {r.text[:200]}")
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


STATE_ASSET = "bot-state.zip"


def _find_asset(name: str):
    gh = _github()
    if not gh:
        return None, None, None
    repo, headers = gh
    rel = _release(repo, headers)
    asset = next((a for a in rel.get("assets", []) if a["name"] == name), None)
    return rel, asset, gh


def load_state(folder: Path) -> bool:
    """Gets the bot's memory (owner, encrypted YouTube sign-in) from GitHub. Returns False if there is none."""
    try:
        rel, asset, gh = _find_asset(STATE_ASSET)
        if not asset:
            return False
        repo, headers = gh
        r = requests.get(f"{API}/repos/{repo}/releases/assets/{asset['id']}", timeout=60,
                         headers=dict(headers, Accept="application/octet-stream"))
        r.raise_for_status()
        folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            for name in z.namelist():
                if "/" not in name and not name.startswith("."):
                    (folder / name).write_bytes(z.read(name))
        return True
    except Exception as e:
        print(f"Could not load the bot's memory from GitHub: {e}")
        return False


def save_state(folder: Path) -> None:
    """Saves the bot's memory files (only the top-level files in `folder`) to GitHub."""
    try:
        rel, asset, gh = _find_asset(STATE_ASSET)
        if not gh:
            return
        repo, headers = gh
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for f in sorted(folder.glob("*")):
                if f.is_file():
                    z.write(f, f.name)
        if asset:
            requests.delete(f"{API}/repos/{repo}/releases/assets/{asset['id']}", headers=headers, timeout=60)
        upload = rel["upload_url"].split("{")[0]
        r = requests.post(f"{upload}?name={STATE_ASSET}", data=buf.getvalue(), timeout=60,
                          headers=dict(headers, **{"Content-Type": "application/zip"}))
        if r.status_code >= 300:
            raise ProjectError(f"GitHub answered {r.status_code}")
    except Exception as e:
        print(f"Could not save the bot's memory to GitHub: {e}")


def recent(limit: int = 5) -> list[str]:
    """Names (ids) of the most recent saved videos, newest first."""
    gh = _github()
    if not gh:
        folder = _local_dir()
        files = sorted(folder.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True) if folder.exists() else []
        return [f.stem for f in files[:limit]]
    rel, _, _ = _find_asset("")
    assets = [a for a in rel.get("assets", []) if not a["name"].startswith(("bot-", "selftest"))]
    assets.sort(key=lambda a: a["created_at"], reverse=True)
    return [a["name"].removesuffix(".zip") for a in assets[:limit]]
