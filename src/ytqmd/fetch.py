"""Fetch YouTube transcripts via yt-dlp.

Wraps yt-dlp to download captions (no video/audio) and write a video_index.txt.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

PRINT_TEMPLATE = "%(id)s|%(upload_date)s|%(duration_string)s|%(title)s"
LIST_TEMPLATE = "%(id)s|%(title)s"


@dataclass
class VideoInfo:
    """Parsed metadata from yt-dlp --print."""
    video_id: str
    upload_date: str  # YYYYMMDD or NA
    duration_string: str  # e.g. "12:34"
    title: str


def _yt_dlp(args: Sequence[str], **kwargs):
    """Run yt-dlp with *args (do not include the binary name)."""
    import subprocess

    cmd = ["yt-dlp", *args]
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def parse_print_line(line: str) -> Optional[VideoInfo]:
    """Parse a yt-dlp --print line into VideoInfo."""
    line = line.strip()
    if not line or line.startswith("WARNING") or line.startswith("ERROR"):
        return None
    if "|" not in line:
        # bare video id from --print %(id)s
        if 8 <= len(line) <= 15 and " " not in line:
            return VideoInfo(video_id=line, upload_date="NA", duration_string="NA", title=line)
        return None
    parts = line.split("|")
    if len(parts) >= 4:
        vid, date, duration, title = parts[0], parts[1], parts[2], "|".join(parts[3:])
        if not vid:
            return None
        return VideoInfo(vid, date or "NA", duration or "NA", title)
    if len(parts) == 2:
        vid, title = parts
        if not vid:
            return None
        return VideoInfo(vid, "NA", "NA", title)
    if len(parts) == 3:
        vid, date, title = parts
        if not vid:
            return None
        return VideoInfo(vid, date or "NA", "NA", title)
    return None


def find_caption_vtt(out_dir: Path, video_id: str) -> Optional[Path]:
    """Return the preferred English caption file for a video id, if any.

    Prefers `.en.vtt` over regional variants. Skips `.en-orig.vtt`.
    """
    preferred = (
        out_dir / f"{video_id}.en.vtt",
        out_dir / f"{video_id}.en-US.vtt",
        out_dir / f"{video_id}.en-GB.vtt",
        out_dir / f"{video_id}.en-en.vtt",
    )
    for path in preferred:
        if path.exists():
            return path
    others = [
        p for p in sorted(out_dir.glob(f"{video_id}.*.vtt"))
        if "-orig" not in p.name
    ]
    return others[0] if others else None


def _infer_new_video_id(out_dir: Path, before: set) -> Optional[str]:
    after = {
        p.name.split(".")[0]
        for p in out_dir.glob("*.vtt")
        if "-orig" not in p.name
    }
    new = after - before
    if len(new) == 1:
        return next(iter(new))
    return None


def fetch_single(
    url: str,
    out_dir: Path,
    sub_langs: str = "en.*",
    sub_format: str = "vtt",
) -> Optional[VideoInfo]:
    """Fetch captions for a single video URL.

    `out_dir` is the transcripts directory. Returns VideoInfo on success.
    A non-zero yt-dlp exit (e.g. HTTP 429 on a secondary language) is OK if
    an English VTT was written.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    before = {
        p.name.split(".")[0]
        for p in out_dir.glob("*.vtt")
        if "-orig" not in p.name
    }
    args = [
        "--write-auto-subs",
        "--write-subs",
        f"--sub-langs={sub_langs}",
        f"--sub-format={sub_format}",
        "--skip-download",
        "--extractor-args", "youtube:player_client=android,web",
        "--output", str(out_dir / "%(id)s"),
        url,
    ]
    result = _yt_dlp(args)

    vid = _infer_new_video_id(out_dir, before)
    if vid is None:
        # Maybe the file already existed, or output used a known id from URL
        for candidate in list(before) + [p.name.split(".")[0] for p in out_dir.glob("*.vtt")]:
            if find_caption_vtt(out_dir, candidate):
                # Prefer a caption that matches the URL if present
                vid = candidate
        # Last resort: parse id from typical YouTube URLs
        if vid is None:
            import re
            m = re.search(r"(?:v=|/youtu\.be/|/shorts/)([A-Za-z0-9_-]{11})", url)
            if m and find_caption_vtt(out_dir, m.group(1)):
                vid = m.group(1)

    if vid is None or find_caption_vtt(out_dir, vid) is None:
        if result.stderr:
            print(result.stderr.strip())
        return None

    info = VideoInfo(video_id=vid, upload_date="NA", duration_string="NA", title=vid)
    meta = _yt_dlp([
        "--skip-download",
        "--no-playlist",
        f"--print={PRINT_TEMPLATE}",
        url,
    ])
    for line in reversed((meta.stdout or "").splitlines()):
        parsed = parse_print_line(line)
        if parsed and parsed.video_id == vid:
            info = parsed
            break
        if parsed and vid is None:
            info = parsed
            break
    return info


def fetch_channel(
    channel_url: str,
    out_dir: Path,
    sub_langs: str = "en.*",
    sub_format: str = "vtt",
    sleep_seconds: float = 1.0,
) -> List[VideoInfo]:
    """Fetch captions for videos on a channel or playlist.

    `out_dir` is the transcripts directory (not the collection root).
    Already-downloaded videos are skipped.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    results: List[VideoInfo] = []

    listing = _yt_dlp([
        "--flat-playlist",
        "--print", LIST_TEMPLATE,
        "--skip-download",
        "--extractor-args", "youtube:player_client=android,web",
        channel_url,
    ])
    if listing.returncode != 0:
        listing = _yt_dlp([
            "--print", PRINT_TEMPLATE,
            "--skip-download",
            "--flat-playlist",
            "--extractor-args", "youtube:player_client=android,web",
            channel_url,
        ])
    if listing.returncode != 0:
        if listing.stderr:
            print(listing.stderr.strip())
        return results

    rows = [parse_print_line(line) for line in listing.stdout.splitlines()]
    playlist = [info for info in rows if info is not None]
    total = len(playlist)
    print(f"Channel listing: {total} videos", flush=True)

    for i, info in enumerate(playlist, 1):
        existing = find_caption_vtt(out_dir, info.video_id)
        if existing is not None:
            print(f"[{i}/{total}] skip {info.video_id} — {info.title}", flush=True)
            results.append(info)
            continue
        print(f"[{i}/{total}] fetch {info.video_id} — {info.title}", flush=True)
        fetched = fetch_single(
            f"https://youtu.be/{info.video_id}",
            out_dir,
            sub_langs,
            sub_format,
        )
        if fetched:
            if (not fetched.title or fetched.title == fetched.video_id) and info.title:
                fetched.title = info.title
            results.append(fetched)
        else:
            print(f"[{i}/{total}] FAIL {info.video_id}", flush=True)
        if sleep_seconds:
            time.sleep(sleep_seconds)

    return results


def append_index(
    index_path: Path,
    info: VideoInfo,
    index_format: str = "channel",
) -> None:
    """Append one video to video_index.txt if the id is not already present."""
    index_path.parent.mkdir(parents=True, exist_ok=True)
    existing_ids = set()
    if index_path.exists():
        for line in index_path.read_text().splitlines():
            if "|" in line:
                existing_ids.add(line.split("|", 1)[0])
    if info.video_id in existing_ids:
        return
    with open(index_path, "a") as f:
        if index_format == "channel":
            f.write(f"{info.video_id}|{info.upload_date}|{info.duration_string}|{info.title}\n")
        else:
            f.write(f"{info.video_id}|{info.title}\n")


def write_index(
    index_path: Path,
    videos: List[VideoInfo],
    index_format: str = "channel",
) -> Path:
    """Write (or replace) the video_index.txt file.

    Channel format: id|date|duration|title
    Root format:    id|title
    """
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with open(index_path, "w") as f:
        for v in videos:
            if index_format == "channel":
                f.write(f"{v.video_id}|{v.upload_date}|{v.duration_string}|{v.title}\n")
            else:
                f.write(f"{v.video_id}|{v.title}\n")
    return index_path


if __name__ == "__main__":  # pragma: no cover
    import sys
    url = sys.argv[1]
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("transcripts")
    info = fetch_single(url, out)
    if info:
        print(f"Fetched: {info.video_id} — {info.title}")
    else:
        print("Failed to fetch")
