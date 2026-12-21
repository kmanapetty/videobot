"""Prints public numbers for both YouTube channels (views, likes, comments per video).

Read-only: uses the saved sign-ins in bot-state.zip. Run by .github/workflows/channel-stats.yml.
"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videobot import youtube  # noqa: E402

API = "https://www.googleapis.com/youtube/v3"
STATE = Path(os.environ.get("STATE_DIR", "state"))
SECRET = "".join(os.environ["TELEGRAM_BOT_TOKEN"].split())


def get(path, token, **params):
    r = requests.get(f"{API}/{path}", params=params, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code != 200:
        print(f"  ({path} -> {r.status_code}: {r.text[:300]})")
        return {}
    return r.json()


def report(name, file):
    print(f"\n===== {name} =====")
    refresh = youtube.load_refresh_token(STATE / file, SECRET)
    if not refresh:
        print("  no saved sign-in")
        return
    try:
        tok = youtube._access_token(refresh)
    except Exception as e:  # noqa: BLE001
        print(f"  sign-in expired: {e}")
        return
    ch = get("channels", tok, part="snippet,statistics,contentDetails", mine="true").get("items", [])
    if not ch:
        return
    ch = ch[0]
    print(json.dumps({"title": ch["snippet"]["title"], "created": ch["snippet"].get("publishedAt"),
                      **ch["statistics"]}))
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while True:
        d = get("playlistItems", tok, part="contentDetails", playlistId=uploads, maxResults=50,
                **({"pageToken": page} if page else {}))
        ids += [i["contentDetails"]["videoId"] for i in d.get("items", [])]
        page = d.get("nextPageToken")
        if not page:
            break
    rows, health = [], []
    for i in range(0, len(ids), 50):
        d = get("videos", tok, part="snippet,statistics,contentDetails,status,processingDetails", id=",".join(ids[i:i + 50]))
        for v in d.get("items", []):
            s = v["statistics"]
            rows.append({"id": v["id"], "published": v["snippet"]["publishedAt"], "title": v["snippet"]["title"],
                         "duration": v["contentDetails"]["duration"], "privacy": v["status"]["privacyStatus"],
                         "views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                         "comments": int(s.get("commentCount", 0)), "tags": v["snippet"].get("tags", [])[:8],
                         "description": v["snippet"].get("description", "")[:160]})
            # Anything here that differs between a video that gets views and one that doesn't is worth a look.
            health.append({"id": v["id"], "published": v["snippet"]["publishedAt"], "status": v["status"],
                           "processing": v.get("processingDetails", {}).get("processingStatus"),
                           "blocked": v["contentDetails"].get("regionRestriction"),
                           "rating": v["contentDetails"].get("contentRating"),
                           "language": v["snippet"].get("defaultAudioLanguage"),
                           "category": v["snippet"].get("categoryId")})
    rows.sort(key=lambda r: r["published"])
    for r in rows:
        print("VIDEO " + json.dumps(r, ensure_ascii=False))
    for h in sorted(health, key=lambda h: h["published"])[-12:]:
        print("HEALTH " + json.dumps(h, ensure_ascii=False))
    # YouTube Analytics (watch time, retention, traffic). Needs the API turned on; skipped if refused.
    end = dt.date.today().isoformat()
    start = (dt.date.today() - dt.timedelta(days=60)).isoformat()
    for dims, metrics, extra in [
        ("video", "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,shares",
         {"sort": "-views", "maxResults": 50}),
        ("insightTrafficSourceType", "views,estimatedMinutesWatched", {}),
        ("country", "views", {"sort": "-views", "maxResults": 10}),
        ("day", "views,subscribersGained", {}),
    ]:
        r = requests.get("https://youtubeanalytics.googleapis.com/v2/reports", headers={"Authorization": f"Bearer {tok}"},
                         params={"ids": "channel==MINE", "startDate": start, "endDate": end, "dimensions": dims,
                                 "metrics": metrics, **extra}, timeout=30)
        if r.status_code != 200:
            print(f"ANALYTICS {dims} refused {r.status_code}: {r.text[:200]}")
            continue
        d = r.json()
        print(f"ANALYTICS {dims} " + json.dumps({"cols": [c["name"] for c in d.get("columnHeaders", [])],
                                                 "rows": d.get("rows", [])}))


report("BRAIN", "youtube-brain.token")
report("SCOUT", "youtube.token")
