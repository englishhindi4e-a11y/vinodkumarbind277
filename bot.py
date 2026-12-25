"""Main background automation daemon.

Reads config.json and sources.txt dynamically on every cycle so the user
never needs to edit code or restart the script when adding new websites/channels.
"""

from __future__ import annotations

import json
import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict

from dotenv import load_dotenv

from clipper import create_clips, download_file
from discover import discover_videos
from publisher import publish_instagram_reel, upload_youtube_short
from state import StateDB


def load_config(path: str = "config.json") -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def setup_logging(log_file: str) -> logging.Logger:
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("auto_clip_bot")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        fh = RotatingFileHandler(log_path, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(fh)
        logger.addHandler(sh)
    return logger


def build_caption(cfg: Dict[str, Any], clip: Dict[str, str]) -> str:
    default_tags = " ".join(cfg.get("default_hashtags", []))
    hashtags = f"{clip.get('hashtags', '').strip()} {default_tags}".strip()
    template = cfg.get("caption_template", "{title}\n\n{description}\n\n{hashtags}")
    return template.format(
        title=clip.get("title", "").strip(),
        description=clip.get("description", "").strip(),
        hashtags=hashtags,
    ).strip()


def run_cycle(cfg: Dict[str, Any], db: StateDB, logger: logging.Logger) -> None:
    dry_run = bool(cfg.get("dry_run", True))
    max_posts_per_day = int(cfg.get("max_posts_per_day", 5))
    keywords = list(cfg.get("keywords", []))
    provider = str(cfg.get("clip_provider", "opusclip"))
    downloads_dir = Path(cfg.get("downloads_dir", "downloads"))

    if db.count_posts_today() >= max_posts_per_day:
        logger.info("Daily post limit (%s) reached. Skipping cycle.", max_posts_per_day)
        return

    videos = discover_videos(
        sources_path="sources.txt",
        keywords=keywords,
        max_videos_per_source=int(cfg.get("max_videos_per_source", 3)),
    )
    logger.info("Discovered %d candidate videos.", len(videos))

    for video in videos:
        vid = video["video_id"]
        if db.is_video_processed(vid):
            continue

        if db.count_posts_today() >= max_posts_per_day:
            logger.info("Daily post limit reached mid-cycle.")
            break

        title = video["title"]
        video_url = video["video_url"]
        source_entry = video.get("source_entry", "")

        if dry_run:
            logger.info("[DRY RUN] Would clip & post: %s (%s)", title, video_url)
            db.mark_video(vid, source_entry, title, video_url, provider, "dry_run")
            continue

        try:
            db.mark_video(vid, source_entry, title, video_url, provider, "processing")
            clips = create_clips(
                provider=provider,
                video_url=video_url,
                title=title,
                keywords=keywords,
                max_clips=int(cfg.get("max_clips_per_video", 2)),
                poll_seconds=int(cfg.get("clip_poll_seconds", 30)),
                timeout_minutes=int(cfg.get("clip_timeout_minutes", 25)),
            )

            for idx, clip in enumerate(clips, 1):
                clip_id = clip["clip_id"]
                caption = build_caption(cfg, clip)
                local_path = downloads_dir / f"{vid}_{idx}.mp4"
                download_file(clip["video_url"], local_path)

                if cfg.get("post_to_youtube", True) and not db.is_clip_posted(clip_id, "youtube"):
                    yt_id = upload_youtube_short(
                        video_path=local_path,
                        title=clip["title"],
                        description=caption,
                        tags=cfg.get("default_hashtags", []),
                        category_id=str(cfg.get("youtube_category_id", "20")),
                        privacy_status=str(cfg.get("youtube_privacy_status", "private")),
                        client_secrets_file=str(cfg.get("youtube_client_secrets_file", "client_secret.json")),
                    )
                    db.record_post(clip_id, vid, "youtube", yt_id, clip["title"])

                if cfg.get("post_to_instagram", True) and not db.is_clip_posted(clip_id, "instagram"):
                    ig_id = publish_instagram_reel(
                        public_video_url=clip["video_url"],
                        caption=caption,
                    )
                    db.record_post(clip_id, vid, "instagram", ig_id, clip["title"])

            db.mark_video(vid, source_entry, title, video_url, provider, "completed")
        except Exception as exc:
            logger.exception("Failed processing video %s: %s", vid, exc)
            db.mark_video(vid, source_entry, title, video_url, provider, "failed")


def main() -> None:
    load_dotenv()
    cfg = load_config()
    logger = setup_logging(cfg.get("log_file", "logs/bot.log"))
    db = StateDB(cfg.get("db_path", "bot_state.db"))

    logger.info("AutoClip Bot started. dry_run=%s", cfg.get("dry_run", True))
    try:
        while True:
            # Reload config every cycle so changes take effect without restart
            cfg = load_config()
            run_cycle(cfg, db, logger)
            sleep_minutes = max(1, int(cfg.get("poll_interval_minutes", 30)))
            logger.info("Cycle complete. Sleeping for %d minutes...", sleep_minutes)
            time.sleep(sleep_minutes * 60)
    except KeyboardInterrupt:
        logger.info("AutoClip Bot stopped by user.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
