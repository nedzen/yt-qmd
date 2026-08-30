"""SQLite sidecar for per-video YouTube metadata (not qmd's search index)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ytqmd.fetch import _yt_dlp, count_caption_videos

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
  video_id TEXT PRIMARY KEY,
  collection TEXT NOT NULL,
  title TEXT,
  description TEXT,
  view_count INTEGER,
  like_count INTEGER,
  comment_count INTEGER,
  duration_s INTEGER,
  upload_date TEXT,
  fetched_at TEXT NOT NULL
);
"""


def db_path(collection_dir: Path) -> Path:
    return collection_dir / "meta.sqlite"


def connect(collection_dir: Path) -> sqlite3.Connection:
    collection_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path(collection_dir)))
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    return conn


def _int(value: Any) -> Optional[int]:
    if value is None or value == "NA":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_dump(raw: Dict[str, Any], collection: str) -> Dict[str, Any]:
    vid = str(raw.get("id") or "").strip()
    upload = raw.get("upload_date") or ""
    if upload and str(upload).upper() == "NA":
        upload = ""
    duration = raw.get("duration")
    return {
        "video_id": vid,
        "collection": collection,
        "title": (raw.get("title") or vid) or vid,
        "description": raw.get("description") or "",
        "view_count": _int(raw.get("view_count")),
        "like_count": _int(raw.get("like_count")),
        "comment_count": _int(raw.get("comment_count")),
        "duration_s": _int(duration),
        "upload_date": str(upload) if upload else None,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def fetch_metadata(video_id: str) -> Optional[Dict[str, Any]]:
    result = _yt_dlp([
        "--skip-download",
        "--no-playlist",
        "--dump-json",
        f"https://youtu.be/{video_id}",
    ])
    text = (result.stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text.splitlines()[-1])
    except json.JSONDecodeError:
        return None


def upsert(conn: sqlite3.Connection, row: Dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO videos (
          video_id, collection, title, description,
          view_count, like_count, comment_count, duration_s,
          upload_date, fetched_at
        ) VALUES (
          :video_id, :collection, :title, :description,
          :view_count, :like_count, :comment_count, :duration_s,
          :upload_date, :fetched_at
        )
        ON CONFLICT(video_id) DO UPDATE SET
          collection=excluded.collection,
          title=excluded.title,
          description=excluded.description,
          view_count=excluded.view_count,
          like_count=excluded.like_count,
          comment_count=excluded.comment_count,
          duration_s=excluded.duration_s,
          upload_date=excluded.upload_date,
          fetched_at=excluded.fetched_at
        """,
        row,
    )
    conn.commit()


def get(conn: sqlite3.Connection, video_id: str) -> Optional[Dict[str, Any]]:
    cur = conn.execute("SELECT * FROM videos WHERE video_id = ?", (video_id,))
    found = cur.fetchone()
    return dict(found) if found else None


def caption_ids(vtt_dir: Path) -> List[str]:
    ids = []
    if not vtt_dir.exists():
        return ids
    seen = set()
    for path in sorted(vtt_dir.glob("*.vtt")):
        if "-orig" in path.name:
            continue
        vid = path.name.split(".")[0]
        if vid not in seen:
            seen.add(vid)
            ids.append(vid)
    return ids


def enrich_collection(
    collection: str,
    collection_dir: Path,
    vtt_dir: Path,
    sleep_seconds: float = 0.5,
) -> Dict[str, int]:
    import time

    conn = connect(collection_dir)
    ok = failed = 0
    try:
        for vid in caption_ids(vtt_dir):
            raw = fetch_metadata(vid)
            if not raw:
                failed += 1
                continue
            row = parse_dump(raw, collection)
            if not row["video_id"]:
                row["video_id"] = vid
            upsert(conn, row)
            ok += 1
            if sleep_seconds:
                time.sleep(sleep_seconds)
    finally:
        conn.close()
    return {"enriched": ok, "failed": failed, "have_vtt": count_caption_videos(vtt_dir)}
