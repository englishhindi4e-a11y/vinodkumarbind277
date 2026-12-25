"""Reads sources.txt and discovers matching YouTube videos from URLs or names."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger("auto_clip_bot.discover")

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
YOUTUBE_LINK_RE = re.compile(
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?v=|@|channel/|c/|user/)|youtu\.be/)[^\s\"'<>]+"
)


def read_sources(sources_path: str = "sources.txt") -> List[str]:
    path = Path(sources_path)
    if not path.exists():
        path.write_text(
            "# यहाँ एक लाइन में एक YouTube चैनल URL, वेबसाइट URL, या चैनल का नाम लिखें।\n",
            encoding="utf-8",
        )
        return []
    entries: List[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        entries.append(line)
    return entries


def _extract_links_from_website(url: str) -> List[str]:
    try:
        resp = requests.get(
            url,
            timeout=20,
            headers={"User-Agent": "Mozilla/5.0 (compatible; AutoClipBot/1.0)"},
        )
        resp.raise_for_status()
    except Exception as exc:
        logger.warning("Website fetch failed for %s: %s", url, exc)
        return []

    found = set(YOUTUBE_LINK_RE.findall(resp.text))
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup.find_all(["a", "iframe"], href=True):
        href = tag.get("href", "")
        if "youtube.com" in href or "youtu.be" in href:
            found.add(href)
    for tag in soup.find_all("iframe", src=True):
        src = tag.get("src", "")
        if "youtube.com/embed/" in src:
            vid = src.split("/embed/")[-1].split("?")[0]
            if vid:
                found.add(f"https://www.youtube.com/watch?v={vid}")
    return list(found)


def _extract_video_id(url: str) -> Optional[str]:
    if "youtu.be/" in url:
        return url.split("youtu.be/")[-1].split("?")[0].split("&")[0]
    if "watch?v=" in url:
        return url.split("watch?v=")[-1].split("&")[0]
    return None


def _resolve_channel_id(entry: str, api_key: str) -> Optional[str]:
    # Direct channel ID URL
    m = re.search(r"youtube\.com/channel/(UC[a-zA-Z0-9_-]+)", entry)
    if m:
        return m.group(1)

    # @handle URL
    m = re.search(r"youtube\.com/@([a-zA-Z0-9_.-]+)", entry)
    if m:
        handle = m.group(1)
        resp = requests.get(
            f"{YOUTUBE_API_BASE}/channels",
            params={"part": "id", "forHandle": f"@{handle}", "key": api_key},
            timeout=20,
        )
        if resp.ok:
            items = resp.json().get("items", [])
            if items:
                return items[0]["id"]

    # Fallback: YouTube channel search by name / URL slug
    query = entry
    if entry.startswith("http"):
        parsed = urlparse(entry)
        query = parsed.path.strip("/").split("/")[-1].replace("-", " ").replace("_", " ")
    resp = requests.get(
        f"{YOUTUBE_API_BASE}/search",
        params={"part": "snippet", "type": "channel", "q": query, "maxResults": 1, "key": api_key},
        timeout=20,
    )
    if resp.ok:
        items = resp.json().get("items", [])
        if items:
            return items[0]["snippet"]["channelId"]
    return None


def _fetch_channel_videos(
    channel_id: str,
    api_key: str,
    keywords: List[str],
    max_results: int,
) -> List[Dict[str, str]]:
    query = " | ".join(keywords) if keywords else ""
    params = {
        "part": "snippet",
        "channelId": channel_id,
        "type": "video",
        "order": "date",
        "maxResults": max(1, min(max_results * 3, 25)),
        "key": api_key,
    }
    if query:
        params["q"] = query

    resp = requests.get(f"{YOUTUBE_API_BASE}/search", params=params, timeout=20)
    resp.raise_for_status()
    items = resp.json().get("items", [])
    results: List[Dict[str, str]] = []
    lower_kws = [k.lower() for k in keywords]

    for item in items:
        vid = item["id"].get("videoId")
        if not vid:
            continue
        snippet = item.get("snippet", {})
        title = snippet.get("title", "")
        desc = snippet.get("description", "")
        haystack = f"{title} {desc}".lower()
        if lower_kws and not any(k in haystack for k in lower_kws):
            continue
        results.append(
            {
                "video_id": vid,
                "title": title,
                "video_url": f"https://www.youtube.com/watch?v={vid}",
            }
        )
        if len(results) >= max_results:
            break
    return results


def discover_videos(
    sources_path: str,
    keywords: List[str],
    max_videos_per_source: int = 3,
) -> List[Dict[str, str]]:
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("YOUTUBE_API_KEY .env फ़ाइल में सेट नहीं है।")

    entries = read_sources(sources_path)
    discovered: List[Dict[str, str]] = []
    seen_ids = set()

    for entry in entries:
        logger.info("Checking source: %s", entry)
        try:
            # 1. Direct YouTube video URL
            if "youtube.com/watch" in entry or "youtu.be/" in entry:
                vid = _extract_video_id(entry)
                if vid and vid not in seen_ids:
                    seen_ids.add(vid)
                    discovered.append(
                        {
                            "video_id": vid,
                            "title": entry,
                            "video_url": f"https://www.youtube.com/watch?v={vid}",
                            "source_entry": entry,
                        }
                    )
                continue

            # 2. Non-YouTube website URL: scrape embedded YouTube links/channels
            if entry.startswith("http") and "youtube.com" not in entry and "youtu.be" not in entry:
                links = _extract_links_from_website(entry)
                if not links:
                    logger.info("No YouTube links found on website: %s", entry)
                    continue
                for link in links:
                    vid = _extract_video_id(link)
                    if vid and vid not in seen_ids:
                        seen_ids.add(vid)
                        discovered.append(
                            {
                                "video_id": vid,
                                "title": f"From {entry}",
                                "video_url": f"https://www.youtube.com/watch?v={vid}",
                                "source_entry": entry,
                            }
                        )
                    else:
                        ch_id = _resolve_channel_id(link, api_key)
                        if ch_id:
                            for v in _fetch_channel_videos(ch_id, api_key, keywords, max_videos_per_source):
                                if v["video_id"] not in seen_ids:
                                    seen_ids.add(v["video_id"])
                                    v["source_entry"] = entry
                                    discovered.append(v)
                continue

            # 3. YouTube channel URL or plain channel/website name
            ch_id = _resolve_channel_id(entry, api_key)
            if not ch_id:
                logger.warning("Could not resolve channel for: %s", entry)
                continue
            for v in _fetch_channel_videos(ch_id, api_key, keywords, max_videos_per_source):
                if v["video_id"] not in seen_ids:
                    seen_ids.add(v["video_id"])
                    v["source_entry"] = entry
                    discovered.append(v)
        except Exception as exc:
            logger.error("Error discovering from %s: %s", entry, exc)

    return discovered
