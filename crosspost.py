"""
Two-way auto cross-poster: YouTube <-> Instagram.

  YouTube new video  -> Instagram Story ("new video is live" card)
                        + Instagram Reel if the video is a Short (vertical, <= MAX_REEL_SECONDS)
  Instagram new Reel -> YouTube Short

Runs once per invocation (GitHub Actions calls it every 15 minutes).
Remembers what it has handled in state.json so nothing is posted twice.

First run only records what already exists (no posting), so your back
catalogue is not re-posted. Use DRY_RUN=1 to log actions without posting.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

STATE_FILE = Path(__file__).with_name("state.json")
GRAPH = f"https://graph.facebook.com/{os.environ.get('GRAPH_VERSION', 'v27.0')}"

YT_CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "")
IG_TOKEN = os.environ.get("IG_ACCESS_TOKEN", "")
IG_USER_ID = os.environ.get("IG_USER_ID", "")
YT_PRIVACY = os.environ.get("YT_PRIVACY", "public")  # public | unlisted | private
MAX_REEL_SECONDS = int(os.environ.get("MAX_REEL_SECONDS", "90"))
DRY_RUN = os.environ.get("DRY_RUN", "1") != "0"  # fail closed unless explicitly set to 0
COOKIES = os.environ.get("YT_COOKIES_FILE", "")  # optional, helps yt-dlp on CI


def log(msg):
    print(msg, flush=True)


# ----------------------------------------------------------------- state
def load_state():
    state = {"initialized": False, "yt_seen": [], "ig_seen": []}
    if STATE_FILE.exists():
        state.update(json.loads(STATE_FILE.read_text()))
    state.setdefault("history", [])
    state.setdefault("last_run", None)
    return state


def save_state(state):
    if DRY_RUN:
        return  # previews must never consume queued items or initialize persisted state
    STATE_FILE.write_text(json.dumps(state, indent=2))


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def record(state, direction, kind, title, ext_id, status, error=""):
    """Append an entry shown on the dashboard (keeps the latest 50)."""
    state["history"].append(
        {
            "time": now_iso(),
            "direction": direction,
            "kind": kind,
            "title": (title or "")[:120],
            "id": ext_id,
            "status": status,
            "error": str(error)[:200],
        }
    )
    state["history"] = state["history"][-50:]


# --------------------------------------------------------------- YouTube
def yt_latest_videos():
    """Public RSS feed: no API key, no quota. Returns oldest-first."""
    r = requests.get(
        "https://www.youtube.com/feeds/videos.xml",
        params={"channel_id": YT_CHANNEL_ID},
        timeout=30,
    )
    r.raise_for_status()
    ns = {
        "a": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
    }
    out = []
    for e in ET.fromstring(r.text).findall("a:entry", ns):
        out.append(
            {
                "id": e.find("yt:videoId", ns).text,
                "title": e.find("a:title", ns).text or "",
            }
        )
    return list(reversed(out))


def _ytdlp(*args):
    cmd = ["yt-dlp", "--no-playlist"]
    if COOKIES:
        cmd += ["--cookies", COOKIES]
    return cmd + list(args)


def yt_video_meta(video_id):
    out = subprocess.check_output(
        _ytdlp("--dump-json", "--no-download", f"https://www.youtube.com/watch?v={video_id}"),
        text=True,
    )
    return json.loads(out)


def yt_download(video_id, out_path):
    subprocess.check_call(
        _ytdlp(
            "-f", "mp4[height<=1920]/best[ext=mp4]/best",
            "--merge-output-format", "mp4",
            "-o", str(out_path),
            f"https://www.youtube.com/watch?v={video_id}",
        )
    )


def yt_thumbnail(video_id, out_path):
    for name in ("maxresdefault", "hqdefault"):
        r = requests.get(f"https://i.ytimg.com/vi/{video_id}/{name}.jpg", timeout=30)
        if r.status_code == 200 and len(r.content) > 5000:
            Path(out_path).write_bytes(r.content)
            return
    raise RuntimeError("no thumbnail available")


def yt_upload_short(path, caption):
    if DRY_RUN:
        raise RuntimeError("Publishing forbidden in dry-run mode")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)

    first_line = re.sub(r"#\w+", "", (caption or "").split("\n")[0]).strip()
    title = (first_line or "New Short")[:90] + " #Shorts"
    body = {
        "snippet": {
            "title": title,
            "description": (caption or "") + "\n\n#Shorts",
            "categoryId": "22",
        },
        "status": {"privacyStatus": YT_PRIVACY, "selfDeclaredMadeForKids": False},
    }
    req = yt.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(str(path), chunksize=-1, resumable=True),
    )
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


# ------------------------------------------------------------- Instagram
def ig_recent_media():
    r = requests.get(
        f"{GRAPH}/{IG_USER_ID}/media",
        params={
            "fields": "id,media_type,media_product_type,media_url,caption,timestamp",
            "limit": 15,
            "access_token": IG_TOKEN,
        },
        timeout=30,
    )
    r.raise_for_status()
    return list(reversed(r.json().get("data", [])))


def ig_publish_video(path, media_type, caption=""):
    """media_type: REELS or STORIES. Uses resumable upload, so no public host needed."""
    if DRY_RUN:
        raise RuntimeError("Publishing forbidden in dry-run mode")
    size = os.path.getsize(path)
    data = {"media_type": media_type, "upload_type": "resumable", "access_token": IG_TOKEN}
    if caption:
        data["caption"] = caption
    r = requests.post(f"{GRAPH}/{IG_USER_ID}/media", data=data, timeout=60)
    r.raise_for_status()
    container = r.json()
    cid, uri = container["id"], container["uri"]

    with open(path, "rb") as f:
        up = requests.post(
            uri,
            headers={
                "Authorization": f"OAuth {IG_TOKEN}",
                "offset": "0",
                "file_size": str(size),
            },
            data=f,
            timeout=600,
        )
    up.raise_for_status()

    for _ in range(60):  # up to ~5 min
        s = requests.get(
            f"{GRAPH}/{cid}",
            params={"fields": "status_code,status", "access_token": IG_TOKEN},
            timeout=30,
        ).json()
        code = s.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {s}")
        time.sleep(5)
    else:
        raise RuntimeError("Instagram processing timed out")

    p = requests.post(
        f"{GRAPH}/{IG_USER_ID}/media_publish",
        data={"creation_id": cid, "access_token": IG_TOKEN},
        timeout=60,
    )
    p.raise_for_status()
    return p.json()["id"]


def make_story_video(thumb_path, out_path, seconds=6):
    """1080x1920 video: blurred thumbnail background, sharp thumbnail centred."""
    vf = (
        "split[a][b];"
        "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:5[bg];"
        "[b]scale=1080:-2[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
    )
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-loop", "1", "-i", str(thumb_path),
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", str(seconds), "-vf", vf, "-r", "30",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(out_path),
        ]
    )


# ------------------------------------------------------------------ main
def youtube_to_instagram(state, tmp):
    for v in yt_latest_videos():
        if v["id"] in state["yt_seen"]:
            continue
        state["yt_seen"].append(v["id"])  # mark first: never double-post
        log(f"[YT->IG] new video {v['id']}: {v['title']}")
        if DRY_RUN:
            continue
        try:
            meta = yt_video_meta(v["id"])
            vertical = (meta.get("height") or 0) >= (meta.get("width") or 1)
            is_short = vertical and (meta.get("duration") or 9999) <= MAX_REEL_SECONDS

            if is_short:
                mp4 = Path(tmp) / f"{v['id']}.mp4"
                yt_download(v["id"], mp4)
                caption = f"{v['title']}\n\nFull channel on YouTube"
                ig_id = ig_publish_video(mp4, "REELS", caption)
                state["ig_seen"].append(ig_id)  # so we don't mirror it back
                log(f"  posted Reel {ig_id}")
                record(state, "YouTube → Instagram", "Reel", v["title"], ig_id, "ok")

            thumb = Path(tmp) / f"{v['id']}.jpg"
            story = Path(tmp) / f"{v['id']}_story.mp4"
            yt_thumbnail(v["id"], thumb)
            make_story_video(thumb, story)
            sid = ig_publish_video(story, "STORIES")
            state["ig_seen"].append(sid)
            log(f"  posted Story {sid}")
            record(state, "YouTube → Instagram", "Story", v["title"], sid, "ok")
        except Exception as e:  # keep going; one failure shouldn't block the rest
            log(f"  FAILED: {type(e).__name__}")
            record(state, "YouTube → Instagram", "Reel/Story", v["title"], v["id"], "failed", type(e).__name__)
        save_state(state)


def instagram_to_youtube(state, tmp):
    for m in ig_recent_media():
        if m["id"] in state["ig_seen"]:
            continue
        state["ig_seen"].append(m["id"])
        if m.get("media_product_type") != "REELS" or m.get("media_type") != "VIDEO":
            continue
        log(f"[IG->YT] new Reel {m['id']}")
        if DRY_RUN:
            continue
        try:
            mp4 = Path(tmp) / f"{m['id']}.mp4"
            r = requests.get(m["media_url"], timeout=600)
            r.raise_for_status()
            mp4.write_bytes(r.content)
            yt_id = yt_upload_short(mp4, m.get("caption", ""))
            state["yt_seen"].append(yt_id)  # so we don't mirror it back
            log(f"  uploaded Short {yt_id} ({YT_PRIVACY})")
            record(state, "Instagram → YouTube", "Short", m.get("caption", "Reel"), yt_id, "ok")
        except Exception as e:
            log(f"  FAILED: {type(e).__name__}")
            record(state, "Instagram → YouTube", "Short", m.get("caption", "Reel"), m["id"], "failed", type(e).__name__)
        save_state(state)


def main():
    required = (
        "YT_CHANNEL_ID", "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN",
        "IG_ACCESS_TOKEN", "IG_USER_ID",
    )
    missing = [key for key in required if not os.environ.get(key, "").strip()]
    if missing:
        sys.exit(f"BLOCKED: Missing required credentials: {', '.join(missing)}. "
                 "No uploads or state changes performed.")
    log("Mode: DRY RUN (no publishing or state changes)" if DRY_RUN else "Mode: LIVE")
    if DRY_RUN:
        # Check upload OAuth credentials without uploading anything. Never log
        # OAuth error response bodies, URLs, or tokens.
        try:
            response = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "grant_type": "refresh_token",
                    "client_id": os.environ["YT_CLIENT_ID"],
                    "client_secret": os.environ["YT_CLIENT_SECRET"],
                    "refresh_token": os.environ["YT_REFRESH_TOKEN"],
                },
                timeout=30,
            )
            if not response.ok or not response.json().get("access_token"):
                sys.exit("BLOCKED: YouTube OAuth refresh rejected. Reconnect YouTube.")
        except (requests.RequestException, ValueError):
            sys.exit("BLOCKED: YouTube OAuth refresh could not be verified.")

    state = load_state()

    if not state["initialized"]:
        state["yt_seen"] = [v["id"] for v in yt_latest_videos()]
        state["ig_seen"] = [m["id"] for m in ig_recent_media()]
        state["initialized"] = True
        state["last_run"] = now_iso()
        save_state(state)
        log(f"{'Dry run: would record' if DRY_RUN else 'First run: recorded'} {len(state['yt_seen'])} YouTube videos and "
            f"{len(state['ig_seen'])} Instagram posts. Nothing posted.")
        return

    with tempfile.TemporaryDirectory() as tmp:
        youtube_to_instagram(state, tmp)
        instagram_to_youtube(state, tmp)
    state["last_run"] = now_iso()
    save_state(state)
    log("Dry run complete; no uploads or state changes." if DRY_RUN else "Done.")


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException:
        # Request exceptions can contain credential-bearing API URLs.
        sys.exit("BLOCKED: Provider request failed. Check account connection and permissions.")
