"""Publishes vertical short-form clips to YouTube Shorts and Instagram Reels."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import List, Optional

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger("auto_clip_bot.publisher")

YOUTUBE_UPLOAD_SCOPE = ["https://www.googleapis.com/auth/youtube.upload"]
GRAPH_API_BASE = "https://graph.facebook.com/v21.0"


def _get_youtube_service(client_secrets_file: str, token_file: str = "token.json"):
    creds: Optional[Credentials] = None
    token_path = Path(token_file)
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), YOUTUBE_UPLOAD_SCOPE)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not Path(client_secrets_file).exists():
                raise FileNotFoundError(
                    f"YouTube OAuth फ़ाइल नहीं मिली: {client_secrets_file}. Google Cloud Console से डाउनलोड करके यहाँ रखें।"
                )
            flow = InstalledAppFlow.from_client_secrets_file(client_secrets_file, YOUTUBE_UPLOAD_SCOPE)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def upload_youtube_short(
    video_path: Path,
    title: str,
    description: str,
    tags: List[str],
    category_id: str = "20",
    privacy_status: str = "private",
    client_secrets_file: str = "client_secret.json",
) -> str:
    youtube = _get_youtube_service(client_secrets_file)

    safe_title = title.strip()
    if "#shorts" not in safe_title.lower():
        safe_title = f"{safe_title[:90]} #Shorts"
    else:
        safe_title = safe_title[:100]

    body = {
        "snippet": {
            "title": safe_title,
            "description": description[:4900],
            "tags": [t.lstrip("#") for t in tags[:15]],
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    logger.info("YouTube Short uploaded: https://youtube.com/shorts/%s", video_id)
    return video_id


def publish_instagram_reel(
    public_video_url: str,
    caption: str,
    timeout_seconds: int = 300,
) -> str:
    ig_user_id = os.getenv("IG_USER_ID", "").strip()
    access_token = os.getenv("IG_ACCESS_TOKEN", "").strip()
    if not ig_user_id or not access_token:
        raise RuntimeError("IG_USER_ID या IG_ACCESS_TOKEN .env फ़ाइल में सेट नहीं है।")

    # Step 1: Create REELS media container
    create_resp = requests.post(
        f"{GRAPH_API_BASE}/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": public_video_url,
            "caption": caption[:2200],
            "access_token": access_token,
        },
        timeout=60,
    )
    create_resp.raise_for_status()
    creation_id = create_resp.json()["id"]
    logger.info("Instagram Reel container created: %s", creation_id)

    # Step 2: Poll container status until FINISHED
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        time.sleep(10)
        status_resp = requests.get(
            f"{GRAPH_API_BASE}/{creation_id}",
            params={"fields": "status_code", "access_token": access_token},
            timeout=30,
        )
        status_resp.raise_for_status()
        status_code = status_resp.json().get("status_code")
        if status_code == "FINISHED":
            break
        if status_code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram container failed with status: {status_code}")

    # Step 3: Publish the container
    pub_resp = requests.post(
        f"{GRAPH_API_BASE}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=60,
    )
    pub_resp.raise_for_status()
    media_id = pub_resp.json()["id"]
    logger.info("Instagram Reel published: %s", media_id)
    return media_id
