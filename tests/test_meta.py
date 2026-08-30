"""SQLite sidecar for video metrics."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ytqmd.meta import connect, parse_dump, upsert, get, caption_ids


def test_parse_dump_counts():
    row = parse_dump(
        {
            "id": "AbCdef12345",
            "title": "Hello",
            "description": "desc",
            "view_count": 100,
            "like_count": None,
            "comment_count": "12",
            "duration": 90,
            "upload_date": "20260826",
        },
        "jack-neel",
    )
    assert row["video_id"] == "AbCdef12345"
    assert row["view_count"] == 100
    assert row["like_count"] is None
    assert row["comment_count"] == 12
    assert row["duration_s"] == 90
    assert row["upload_date"] == "20260826"
    assert "T" in row["fetched_at"]


def test_upsert_and_get(tmp_path):
    conn = connect(tmp_path)
    row = parse_dump(
        {"id": "vid1", "title": "T", "view_count": 1, "duration": 10, "upload_date": "20260101"},
        "demo",
    )
    upsert(conn, row)
    got = get(conn, "vid1")
    assert got["title"] == "T"
    assert got["view_count"] == 1
    row["view_count"] = 99
    upsert(conn, row)
    assert get(conn, "vid1")["view_count"] == 99
    conn.close()


def test_caption_ids_skips_orig(tmp_path):
    (tmp_path / "aaa.en.vtt").write_text("x")
    (tmp_path / "aaa.en-orig.vtt").write_text("x")
    (tmp_path / "bbb.en-US.vtt").write_text("x")
    assert caption_ids(tmp_path) == ["aaa", "bbb"]
