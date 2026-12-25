"""SQLite state tracker so the bot never processes or posts duplicates."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class StateDB:
    def __init__(self, db_path: str = "bot_state.db") -> None:
        self.db_path = Path(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS processed_videos (
                video_id TEXT PRIMARY KEY,
                source_entry TEXT,
                title TEXT,
                video_url TEXT,
                provider TEXT,
                status TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS posted_clips (
                clip_id TEXT PRIMARY KEY,
                video_id TEXT,
                platform TEXT,
                post_id TEXT,
                title TEXT,
                posted_at TEXT
            );
            """
        )
        self.conn.commit()

    def is_video_processed(self, video_id: str) -> bool:
        cur = self.conn.execute(
            "SELECT 1 FROM processed_videos WHERE video_id = ? AND status IN ('completed', 'processing', 'dry_run')",
            (video_id,),
        )
        return cur.fetchone() is not None

    def mark_video(
        self,
        video_id: str,
        source_entry: str,
        title: str,
        video_url: str,
        provider: str,
        status: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT INTO processed_videos (video_id, source_entry, title, video_url, provider, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET
                status = excluded.status,
                created_at = excluded.created_at
            """,
            (video_id, source_entry, title, video_url, provider, status, now),
        )
        self.conn.commit()

    def is_clip_posted(self, clip_id: str, platform: str) -> bool:
        cur = self.conn.execute(
            "SELECT 1 FROM posted_clips WHERE clip_id = ? AND platform = ?",
            (clip_id, platform),
        )
        return cur.fetchone() is not None

    def record_post(
        self,
        clip_id: str,
        video_id: str,
        platform: str,
        post_id: Optional[str],
        title: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        pk = f"{clip_id}::{platform}"
        self.conn.execute(
            """
            INSERT OR REPLACE INTO posted_clips (clip_id, video_id, platform, post_id, title, posted_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (pk, video_id, platform, post_id or "", title, now),
        )
        self.conn.commit()

    def count_posts_today(self) -> int:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        cur = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM posted_clips WHERE posted_at LIKE ?",
            (f"{today_prefix}%",),
        )
        row = cur.fetchone()
        return int(row["cnt"]) if row else 0

    def get_summary(self) -> dict:
        videos = self.conn.execute("SELECT COUNT(*) AS cnt FROM processed_videos").fetchone()["cnt"]
        clips = self.conn.execute("SELECT COUNT(*) AS cnt FROM posted_clips").fetchone()["cnt"]
        today = self.count_posts_today()
        return {
            "total_videos_tracked": int(videos),
            "total_posts_recorded": int(clips),
            "posts_today_utc": today,
        }

    def close(self) -> None:
        self.conn.close()
