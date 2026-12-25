"""AI clipping integration supporting OpusClip and Klap APIs."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Dict, List

import requests

logger = logging.getLogger("auto_clip_bot.clipper")


def download_file(url: str, dest_path: Path) -> Path:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=120) as resp:
        resp.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
    return dest_path


def _clip_with_opusclip(
    video_url: str,
    title: str,
    keywords: List[str],
    max_clips: int,
    poll_seconds: int,
    timeout_minutes: int,
) -> List[Dict[str, str]]:
    api_key = os.getenv("OPUSCLIP_API_KEY", "").strip()
    org_id = os.getenv("OPUSCLIP_ORG_ID", "").strip()
    if not api_key:
        raise RuntimeError("OPUSCLIP_API_KEY .env फ़ाइल में सेट नहीं है।")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if org_id:
        headers["x-opus-org-id"] = org_id

    payload = {
        "videoUrl": video_url,
        "uploadedVideoAttr": {"title": title},
        "curationPref": {
            "model": "ClipBasic",
            "clipDurations": [[0, 60]],
            "genre": "Auto",
            "topicKeywords": keywords[:5] if keywords else ["GTA"],
        },
    }

    create_resp = requests.post(
        "https://api.opus.pro/api/clip-projects",
        headers=headers,
        json=payload,
        timeout=60,
    )
    create_resp.raise_for_status()
    project = create_resp.json()
    project_id = project.get("projectId") or project.get("id")
    if not project_id:
        raise RuntimeError(f"OpusClip project ID नहीं मिला: {project}")

    logger.info("OpusClip project created: %s", project_id)
    deadline = time.time() + timeout_minutes * 60

    while time.time() < deadline:
        time.sleep(poll_seconds)
        resp = requests.get(
            "https://api.opus.pro/api/exportable-clips",
            headers=headers,
            params={"q": "findByProjectId", "projectId": project_id, "pageNum": 1, "pageSize": max_clips},
            timeout=60,
        )
        if not resp.ok:
            logger.warning("OpusClip poll HTTP %s: %s", resp.status_code, resp.text[:200])
            continue
        data = resp.json()
        items = data.get("data") if isinstance(data, dict) else data
        if not items:
            logger.info("OpusClip project %s still processing...", project_id)
            continue

        clips: List[Dict[str, str]] = []
        for item in items[:max_clips]:
            export_url = item.get("uriForExport") or item.get("uriForPreview")
            if not export_url:
                continue
            clips.append(
                {
                    "clip_id": str(item.get("id")),
                    "title": item.get("title") or title,
                    "description": item.get("description") or "",
                    "hashtags": item.get("hashtags") or "",
                    "video_url": export_url,
                }
            )
        if clips:
            return clips

    raise TimeoutError(f"OpusClip project {project_id} समय सीमा में पूरा नहीं हुआ।")


def _clip_with_klap(
    video_url: str,
    title: str,
    max_clips: int,
    poll_seconds: int,
    timeout_minutes: int,
) -> List[Dict[str, str]]:
    api_key = os.getenv("KLAP_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("KLAP_API_KEY .env फ़ाइल में सेट नहीं है।")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    base_url = "https://api.klap.app/v2"

    task_resp = requests.post(
        f"{base_url}/tasks/video-to-shorts",
        headers=headers,
        json={
            "source_video_url": video_url,
            "max_duration": 60,
            "max_clip_count": max_clips,
        },
        timeout=60,
    )
    task_resp.raise_for_status()
    task_id = task_resp.json()["id"]
    logger.info("Klap task created: %s", task_id)

    deadline = time.time() + timeout_minutes * 60
    folder_id = None
    while time.time() < deadline:
        time.sleep(poll_seconds)
        status_resp = requests.get(f"{base_url}/tasks/{task_id}", headers=headers, timeout=60)
        status_resp.raise_for_status()
        task = status_resp.json()
        if task.get("status") == "ready":
            folder_id = task.get("output_id")
            break
        if task.get("status") == "error":
            raise RuntimeError(f"Klap task failed: {task}")

    if not folder_id:
        raise TimeoutError(f"Klap task {task_id} समय सीमा में पूरा नहीं हुआ।")

    projects_resp = requests.get(f"{base_url}/projects/{folder_id}", headers=headers, timeout=60)
    projects_resp.raise_for_status()
    projects = projects_resp.json()[:max_clips]

    clips: List[Dict[str, str]] = []
    for proj in projects:
        proj_id = proj["id"]
        exp_resp = requests.post(
            f"{base_url}/projects/{folder_id}/{proj_id}/exports",
            headers=headers,
            json={},
            timeout=60,
        )
        exp_resp.raise_for_status()
        exp_id = exp_resp.json()["id"]

        export_url = None
        while time.time() < deadline:
            time.sleep(15)
            poll_exp = requests.get(
                f"{base_url}/projects/{folder_id}/{proj_id}/exports/{exp_id}",
                headers=headers,
                timeout=60,
            )
            poll_exp.raise_for_status()
            exp_data = poll_exp.json()
            if exp_data.get("status") == "ready":
                export_url = exp_data.get("src_url")
                break
            if exp_data.get("status") == "error":
                logger.warning("Klap export failed for %s", proj_id)
                break

        if export_url:
            clips.append(
                {
                    "clip_id": str(proj_id),
                    "title": proj.get("name") or title,
                    "description": "",
                    "hashtags": "",
                    "video_url": export_url,
                }
            )
    return clips


def create_clips(
    provider: str,
    video_url: str,
    title: str,
    keywords: List[str],
    max_clips: int = 2,
    poll_seconds: int = 30,
    timeout_minutes: int = 25,
) -> List[Dict[str, str]]:
    p = provider.strip().lower()
    if p == "opusclip":
        return _clip_with_opusclip(video_url, title, keywords, max_clips, poll_seconds, timeout_minutes)
    if p == "klap":
        return _clip_with_klap(video_url, title, max_clips, poll_seconds, timeout_minutes)
    raise ValueError(f"असमर्थित clip_provider: {provider}. 'opusclip' या 'klap' का उपयोग करें।")
