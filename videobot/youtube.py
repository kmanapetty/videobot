"""Uploads finished videos to the user's YouTube channel (YouTube Data API v3).

Sign-in uses Google's "TV and limited-input device" flow: the bot shows a short code,
the user types it at google.com/device, and the bot keeps a refresh token (encrypted)
so later uploads need no sign-in.

Needs YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET (an OAuth client of type
"TVs and Limited Input devices" in Google Cloud).
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from pathlib import Path

import requests

from . import config

SCOPE = "https://www.googleapis.com/auth/youtube"
CLIENT_ID = config.get("YOUTUBE_CLIENT_ID")
CLIENT_SECRET = config.get("YOUTUBE_CLIENT_SECRET")
PRIVACY = config.get("YOUTUBE_PRIVACY", "public")  # public, unlisted or private


class SignInExpired(RuntimeError):
    """Google stopped accepting the saved sign-in (it does this after 7 days while the app is in Testing)."""


class YouTubeError(RuntimeError):
    pass


def configured() -> bool:
    return bool(CLIENT_ID and CLIENT_SECRET)


def _fernet(secret: str):
    from cryptography.fernet import Fernet

    key = base64.urlsafe_b64encode(hashlib.sha256(("videobot-yt|" + secret).encode()).digest())
    return Fernet(key)


def save_refresh_token(path: Path, token: str, secret: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_fernet(secret).encrypt(token.encode()))


def load_refresh_token(path: Path, secret: str) -> str | None:
    if not path.exists():
        return None
    try:
        return _fernet(secret).decrypt(path.read_bytes()).decode()
    except Exception:
        return None


def start_sign_in() -> dict:
    r = requests.post("https://oauth2.googleapis.com/device/code",
                      data={"client_id": CLIENT_ID, "scope": SCOPE}, timeout=30)
    data = r.json()
    if "device_code" not in data:
        raise YouTubeError(f"Google refused the sign-in: {data.get('error_description') or data.get('error')}")
    return data  # device_code, user_code, verification_url, expires_in, interval


def wait_for_sign_in(device: dict, max_wait: float = 600) -> str:
    """Polls until the user approves. Returns the refresh token."""
    interval = int(device.get("interval", 5))
    deadline = time.time() + min(max_wait, int(device.get("expires_in", 1800)))
    while time.time() < deadline:
        time.sleep(interval)
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "device_code": device["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        }, timeout=30)
        data = r.json()
        if "refresh_token" in data:
            return data["refresh_token"]
        err = data.get("error")
        if err == "slow_down":
            interval += 5
        elif err != "authorization_pending":
            raise YouTubeError(f"Sign-in failed: {data.get('error_description') or err}")
    raise YouTubeError("Sign-in timed out. Send /youtube to try again.")


def _access_token(refresh_token: str) -> str:
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
        "refresh_token": refresh_token, "grant_type": "refresh_token",
    }, timeout=30)
    data = r.json()
    if "access_token" not in data:
        raise SignInExpired("YouTube sign-in expired.")
    return data["access_token"]


def build_metadata(title: str, description: str, hashtags: list[str], publish_at: str | None = None) -> dict:
    """publish_at: a UTC time like "2026-12-06T12:30:00Z". The video is uploaded private and YouTube makes
    it public at that time by itself."""
    tags = []
    for h in hashtags:
        h = h.strip().lstrip("#").replace(" ", "")
        if any(app in h.lower() for app in ("tiktok", "instagram", "reels", "fyp")):
            continue  # hashtags about other apps don't belong on YouTube
        if h and h.lower() not in {t.lower() for t in tags}:
            tags.append(h)
    if "shorts" not in {t.lower() for t in tags}:
        tags.append("Shorts")
    desc = (description.strip() + "\n\n" + " ".join("#" + t for t in tags)).strip()
    meta = {
        "snippet": {
            "title": title.strip()[:100] or "Short",
            "description": desc[:4900],
            "tags": tags[:15],
            "categoryId": "27",  # Education
        },
        "status": {
            "privacyStatus": PRIVACY,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,  # AI-made pictures and voice
        },
    }
    if publish_at:
        meta["status"].update(privacyStatus="private", publishAt=publish_at)
    return meta


def upload(video: Path, metadata: dict, refresh_token: str) -> str:
    """Uploads the video. Returns its YouTube link."""
    token = _access_token(refresh_token)
    size = video.stat().st_size
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
        data=json.dumps(metadata), timeout=60,
    )
    if r.status_code != 200 or "Location" not in r.headers:
        raise YouTubeError(_explain(r))
    up = _send_file(r.headers["Location"], video, size, token)
    if up.status_code not in (200, 201):
        raise YouTubeError(_explain(up))
    return f"https://youtube.com/shorts/{up.json()['id']}"


RETRY_WAITS = (0, 3, 10, 30, 60)


def _send_file(location: str, video: Path, size: int, token: str) -> requests.Response:
    """Sends the video to the upload session. If the connection drops (or YouTube answers 5xx), asks
    YouTube how much arrived and sends the rest, as Google's resumable upload guide says."""
    auth = {"Authorization": f"Bearer {token}"}
    start, last = 0, None
    for wait in RETRY_WAITS:
        if wait:
            time.sleep(wait)
            try:  # how much did YouTube get?
                q = requests.put(location, headers=dict(auth, **{"Content-Range": f"bytes */{size}"}), timeout=60)
            except requests.RequestException as e:
                last = e
                continue
            if q.status_code in (200, 201):
                return q
            if q.status_code != 308:
                return q
            got = q.headers.get("Range", "")
            start = int(got.rsplit("-", 1)[1]) + 1 if got else 0
        try:
            with open(video, "rb") as f:
                f.seek(start)
                headers = dict(auth, **{"Content-Type": "video/mp4"})
                if start:
                    headers["Content-Range"] = f"bytes {start}-{size - 1}/{size}"
                up = requests.put(location, data=f, headers=headers, timeout=600)
        except requests.RequestException as e:
            print(f"YouTube upload interrupted ({e}); trying again")
            last = e
            continue
        if up.status_code < 500:
            return up
        last = up
    if isinstance(last, requests.Response):
        return last
    raise YouTubeError(f"The connection to YouTube kept dropping, so the video wasn't posted ({last}). "
                       "Please tap the button again in a few minutes.")


def channel_name(refresh_token: str) -> str:
    """The name of the YouTube channel this sign-in posts to."""
    token = _access_token(refresh_token)
    r = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code != 200:
        raise YouTubeError(_explain(r))
    items = r.json().get("items") or []
    if not items:
        raise YouTubeError("This Google account has no YouTube channel yet. Create one on youtube.com first.")
    return items[0]["snippet"]["title"]


def recent_uploads(refresh_token: str, limit: int = 50) -> dict[str, str]:
    """Title -> link for the channel's latest uploads (to avoid posting the same video twice)."""
    token = _access_token(refresh_token)
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "contentDetails", "mine": "true"},
                     headers=headers, timeout=30)
    items = r.json().get("items") or [] if r.status_code == 200 else []
    if not items:
        return {}
    playlist = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    r = requests.get("https://www.googleapis.com/youtube/v3/playlistItems", headers=headers, timeout=30,
                     params={"part": "snippet", "playlistId": playlist, "maxResults": min(50, limit)})
    if r.status_code != 200:
        return {}
    return {i["snippet"]["title"]: f"https://youtube.com/shorts/{i['snippet']['resourceId']['videoId']}"
            for i in r.json().get("items", [])}


def video_count(refresh_token: str) -> int:
    """How many videos the channel has published."""
    token = _access_token(refresh_token)
    r = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "statistics", "mine": "true"},
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code != 200:
        raise YouTubeError(_explain(r))
    items = r.json().get("items") or []
    return int(items[0]["statistics"].get("videoCount", 0)) if items else 0


API = "https://www.googleapis.com/youtube/v3"


def _pages(url: str, params: dict, token: str, max_pages: int = 20):
    """Every item of a YouTube list, page by page."""
    params = dict(params, maxResults=50)
    for _ in range(max_pages):
        r = requests.get(url, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=30)
        if r.status_code != 200:
            raise YouTubeError(_explain(r))
        data = r.json()
        yield from data.get("items", [])
        if not data.get("nextPageToken"):
            return
        params["pageToken"] = data["nextPageToken"]


def all_uploads(refresh_token: str) -> list[dict]:
    """Every video on the channel, newest first: [{"id", "title", "description"}]."""
    token = _access_token(refresh_token)
    r = requests.get(f"{API}/channels", params={"part": "contentDetails", "mine": "true"},
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code != 200:
        raise YouTubeError(_explain(r))
    items = r.json().get("items") or []
    if not items:
        return []
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    return [{"id": i["snippet"]["resourceId"]["videoId"], "title": i["snippet"].get("title", ""),
             "description": i["snippet"].get("description", "")}
            for i in _pages(f"{API}/playlistItems", {"part": "snippet", "playlistId": uploads}, token)]


def scheduled(refresh_token: str, limit: int = 50) -> list[dict]:
    """The channel's videos waiting to go live, oldest upload first: [{"id", "title", "publish_at"}]
    (publish_at is the UTC time as YouTube writes it, like 2026-12-22T14:00:00Z)."""
    token = _access_token(refresh_token)
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get(f"{API}/channels", params={"part": "contentDetails", "mine": "true"}, headers=headers, timeout=30)
    if r.status_code != 200:
        raise YouTubeError(_explain(r))
    items = r.json().get("items") or []
    if not items:
        return []
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    r = requests.get(f"{API}/playlistItems", headers=headers, timeout=30,
                     params={"part": "contentDetails", "playlistId": uploads, "maxResults": min(50, limit)})
    if r.status_code != 200:
        raise YouTubeError(_explain(r))
    ids = [i["contentDetails"]["videoId"] for i in r.json().get("items", [])]
    if not ids:
        return []
    r = requests.get(f"{API}/videos", headers=headers, timeout=30,
                     params={"part": "status,snippet", "id": ",".join(ids)})
    if r.status_code != 200:
        raise YouTubeError(_explain(r))
    out = [{"id": v["id"], "title": v["snippet"].get("title", ""), "publish_at": v["status"]["publishAt"],
            "uploaded": v["snippet"].get("publishedAt", "")}
           for v in r.json().get("items", [])
           if v["status"].get("privacyStatus") == "private" and v["status"].get("publishAt")]
    return sorted(out, key=lambda v: v["uploaded"])


def reschedule(refresh_token: str, video_id: str, publish_at: str | None) -> None:
    """Moves a scheduled video to another go-live time (UTC, like 2026-12-23T14:00:00Z), keeping its other
    settings (made for kids, licence and so on) as they are. None: it stays private and never goes live by itself."""
    token = _access_token(refresh_token)
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get(f"{API}/videos", headers=headers, timeout=30, params={"part": "status", "id": video_id})
    if r.status_code != 200 or not r.json().get("items"):
        raise YouTubeError(_explain(r) if r.status_code != 200 else "That video isn't on the channel.")
    old = r.json()["items"][0]["status"]
    keep = ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids", "containsSyntheticMedia")
    status = {k: old[k] for k in keep if k in old}
    status["privacyStatus"] = "private"
    if publish_at:
        status["publishAt"] = publish_at
    r = requests.put(f"{API}/videos", params={"part": "status"}, headers=headers, timeout=30,
                     json={"id": video_id, "status": status})
    if r.status_code != 200:
        raise YouTubeError(_explain(r))


def unschedule(refresh_token: str, video_id: str) -> None:
    """Keeps a scheduled video private, so it doesn't go live by itself. Nothing is deleted."""
    reschedule(refresh_token, video_id, None)


def playlist_id(refresh_token: str, title: str, description: str = "") -> str:
    """The id of the channel's playlist with this title. Makes a public playlist if there isn't one yet."""
    token = _access_token(refresh_token)
    for p in _pages(f"{API}/playlists", {"part": "snippet", "mine": "true"}, token):
        if p["snippet"].get("title", "").strip().lower() == title.strip().lower():
            return p["id"]
    r = requests.post(f"{API}/playlists", params={"part": "snippet,status"}, timeout=30,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                      data=json.dumps({"snippet": {"title": title, "description": description},
                                       "status": {"privacyStatus": "public"}}))
    if r.status_code not in (200, 201):
        raise YouTubeError(_explain(r))
    return r.json()["id"]


# A playlist YouTube has only just made answers "cannot be found" for a little while (K, Dec 15).
NEW_PLAYLIST_WAITS = (5, 15, 30, 60)


def playlist_videos(refresh_token: str, playlist: str) -> set[str]:
    """The ids of the videos already in a playlist (none yet if YouTube doesn't know the new playlist yet)."""
    token = _access_token(refresh_token)
    try:
        return {i["contentDetails"]["videoId"]
                for i in _pages(f"{API}/playlistItems", {"part": "contentDetails", "playlistId": playlist}, token)}
    except YouTubeError as e:
        if "cannot be found" in str(e) or "playlistNotFound" in str(e):
            return set()
        raise


def add_to_playlist(refresh_token: str, playlist: str, video_id: str) -> None:
    token = _access_token(refresh_token)
    for wait in (0,) + NEW_PLAYLIST_WAITS:
        time.sleep(wait)
        r = requests.post(f"{API}/playlistItems", params={"part": "snippet"}, timeout=30,
                          headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                          data=json.dumps({"snippet": {"playlistId": playlist,
                                                       "resourceId": {"kind": "youtube#video", "videoId": video_id}}}))
        if r.status_code in (200, 201):
            return
        if r.status_code != 404:
            break
        print(f"YouTube doesn't know playlist {playlist} yet; trying again")
    raise YouTubeError(_explain(r))


def video_id(link: str) -> str:
    return (link or "").rstrip("/").split("/")[-1].split("?v=")[-1]


def _explain(r: requests.Response) -> str:
    try:
        err = r.json().get("error", {})
        reason = (err.get("errors") or [{}])[0].get("reason", "")
        msg = err.get("message", "")
    except Exception:
        reason, msg = "", r.text[:200]
    if reason in ("quotaExceeded", "uploadLimitExceeded"):
        return "YouTube's daily upload limit is reached. Try again tomorrow."
    if reason == "youtubeSignupRequired":
        return "This Google account has no YouTube channel yet. Create one on youtube.com first."
    return f"YouTube said: {msg or r.status_code}"
