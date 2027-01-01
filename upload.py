```python
#!/usr/bin/env python3
"""
Automated YouTube Shorts uploader for output.mp4.

Authenticates via OAuth 2.0 refresh token using environment variables:
  - YT_CLIENT_ID
  - YT_CLIENT_SECRET
  - YT_REFRESH_TOKEN
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
RETRIABLE_STATUS_CODES = {500, 502, 503, 504}
MAX_RETRIES = 5

VIDEO_PATH = Path(os.environ.get("VIDEO_PATH", "output.mp4"))
META_PATH = Path(os.environ.get("META_PATH", "video_meta.json"))
PRIVACY_STATUS = os.environ.get("YT_PRIVACY_STATUS", "public")

VIRAL_HASHTAGS = "#satisfying #physics #asmr #shorts"
DEFAULT_TAGS: List[str] = [
    "satisfying",
    "physics",
    "asmr",
    "shorts",
    "oddlysatisfying",
    "physicssimulation",
    "neon",
    "music",
    "bouncingball",
    "relaxing",
]


def get_env_required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise EnvironmentError(f"Missing required environment variable: {name}")
    return value


def build_youtube_client():
    """Create an authenticated YouTube Data API v3 client from env vars."""
    client_id = get_env_required("YT_CLIENT_ID")
    client_secret = get_env_required("YT_CLIENT_SECRET")
    refresh_token = get_env_required("YT_REFRESH_TOKEN")

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def load_video_metadata() -> Dict[str, object]:
    """Load optional sidecar metadata written by generate_short.py."""
    if META_PATH.exists():
        try:
            return json.loads(META_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def build_snippet(meta: Dict[str, object]) -> Dict[str, object]:
    """Build YouTube Shorts title, description, tags, and category."""
    melody = str(meta.get("melody", "Classical Piano")).strip()
    title = f"Will it escape all 5 rings? 👀 ({melody}) {VIRAL_HASHTAGS}"
    # YouTube title limit is 100 characters
    if len(title) > 100:
        title = f"Will it escape all 5 rings? 👀 {VIRAL_HASHTAGS}"

    description = (
        f"Will the glowing neon ball escape all 5 rotating rings before {melody} ends? 👀\n\n"
        "Every bounce plays the next note in frame-exact sync with custom physics and stereo audio.\n"
        "Comment if you recognized the melody before ring 3!\n\n"
        f"{VIRAL_HASHTAGS} #oddlysatisfying #physicssimulation #neon"
    )

    tags = list(DEFAULT_TAGS)
    melody_tag = melody.lower().replace(" ", "")
    if melody_tag and melody_tag not in tags:
        tags.append(melody_tag)

    return {
        "title": title,
        "description": description,
        "tags": tags,
        "categoryId": "24",  # Entertainment
    }


def upload_short(video_path: Path = VIDEO_PATH) -> str:
    """Upload the MP4 video to YouTube Shorts with resumable retries."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    youtube = build_youtube_client()
    meta = load_video_metadata()

    body = {
        "snippet": build_snippet(meta),
        "status": {
            "privacyStatus": PRIVACY_STATUS,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=4 * 1024 * 1024,
        resumable=True,
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    print(f"[upload] Uploading {video_path} ({video_path.stat().st_size / (1024 * 1024):.2f} MB)...")
    response = None
    retry = 0

    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"[upload] Progress: {int(status.progress() * 100)}%")
        except HttpError as err:
            if err.resp.status in RETRIABLE_STATUS_CODES and retry < MAX_RETRIES:
                retry += 1
                wait = 2 ** retry
                print(f"[upload] Transient HTTP {err.resp.status}; retrying in {wait}s ({retry}/{MAX_RETRIES})...")
                time.sleep(wait)
            else:
                raise
        except OSError as err:
            if retry < MAX_RETRIES:
                retry += 1
                wait = 2 ** retry
                print(f"[upload] Network error ({err}); retrying in {wait}s ({retry}/{MAX_RETRIES})...")
                time.sleep(wait)
            else:
                raise

    video_id = response["id"]
    print(f"[upload] Uploaded successfully! https://youtube.com/shorts/{video_id}")
    return video_id


if __name__ == "__main__":
    try:
        upload_short()
    except Exception as exc:
        print(f"[upload] ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
```
