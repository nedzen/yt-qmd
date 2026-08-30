"""Fetch YouTube transcripts via yt-dlp.

Wraps yt-dlp to download captions (no video/audio) and write a video_index.txt.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ytqmd.config import Config

PRINT_TEMPLATE = "%(id)s|%(upload_date)s|%(duration_string)s|%(title)s"
LIST_TEMPLATE = "%(id)s|%(upload_date)s|%(timestamp)s|%(title)s"
CHANNEL_URL_RE = (
    r"youtube\.com/(@|channel/|c/|user/|playlist)|"
    r"youtu\.be/.*[?&]list="
)


@dataclass
class VideoInfo:
    """Parsed metadata from yt-dlp --print."""
    video_id: str
    upload_date: str  # YYYYMMDD or NA
    duration_string: str  # e.g. "12:34"
    title: str


@dataclass
class FetchReport:
    """Outcome of a caption fetch. Convert/ingest are not implied."""
    collection: str = ""
    scope: str = ""
    listed: int = 0
    excluded: int = 0
    fetched: List[VideoInfo] = field(default_factory=list)
    skipped: List[VideoInfo] = field(default_factory=list)
    missing: List[VideoInfo] = field(default_factory=list)
    videos: int = 0

    @property
    def ready(self) -> List[VideoInfo]:
        return [*self.skipped, *self.fetched]

    def to_dict(self) -> Dict[str, Any]:
        def row(info: VideoInfo) -> Dict[str, str]:
            return {
                "id": info.video_id,
                "title": info.title,
                "date": info.upload_date,
                "url": f"https://youtu.be/{info.video_id}",
            }
        return {
            "collection": self.collection,
            "scope": self.scope,
            "listed": self.listed,
            "excluded": self.excluded,
            "fetched": [row(v) for v in self.fetched],
            "skipped": [row(v) for v in self.skipped],
            "missing": [row(v) for v in self.missing],
            "ready": len(self.ready),
            "videos": self.videos,
        }

    def format_text(self) -> str:
        lines = [
            "--- fetch report ---",
            f"collection: {self.collection}",
            f"scope: {self.scope or '(single video)'}",
            f"listed: {self.listed}  in scope: {self.listed - self.excluded}  excluded: {self.excluded}",
            f"already had captions: {len(self.skipped)}",
            f"newly fetched: {len(self.fetched)}",
            f"missing captions: {len(self.missing)}",
            f"videos in config (have VTT): {self.videos}",
        ]
        for info in self.missing:
            lines.append(
                f"  - {info.video_id} — {info.title} — https://youtu.be/{info.video_id}"
            )
        lines.append("Stopped after fetch. Convert/ingest was not run.")
        if self.missing:
            lines.append(
                "For missing captions: drop `{id}.en.vtt` into the collection "
                "`transcripts/` folder, or skip those videos. Do not auto-transcribe."
            )
        return "\n".join(lines)


def is_channel_url(url: str) -> bool:
    return bool(re.search(CHANNEL_URL_RE, url))


def normalize_ymd(value: Optional[str]) -> Optional[str]:
    """Accept YYYY-MM-DD or YYYYMMDD. Return YYYYMMDD or None."""
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    if len(digits) != 8 or not digits.isdigit():
        raise ValueError(f"date must be YYYY-MM-DD or YYYYMMDD, got {value!r}")
    return digits


def count_caption_videos(out_dir: Path) -> int:
    """Unique video ids that have a preferred English VTT (not *-orig)."""
    if not out_dir.exists():
        return 0
    ids = set()
    for path in out_dir.glob("*.vtt"):
        if "-orig" in path.name:
            continue
        ids.add(path.name.split(".")[0])
    return len(ids)


def parse_listing_line(line: str) -> Optional[VideoInfo]:
    """Parse a channel listing line. Prefer id|upload_date|timestamp|title."""
    line = line.strip()
    if not line or line.startswith("WARNING") or line.startswith("ERROR"):
        return None
    if "|" not in line:
        return parse_print_line(line)
    parts = line.split("|")
    if len(parts) >= 4:
        vid, date, third, title = parts[0], parts[1], parts[2], "|".join(parts[3:])
        if not vid:
            return None
        if date in ("", "NA") and str(third).isdigit() and len(str(third)) >= 10:
            try:
                date = datetime.fromtimestamp(int(third), tz=timezone.utc).strftime("%Y%m%d")
            except (OSError, OverflowError, ValueError):
                date = date or "NA"
            duration = "NA"
        else:
            duration = third or "NA"
            date = date or "NA"
        return VideoInfo(vid, date or "NA", duration, title)
    return parse_print_line(line)


def in_date_scope(
    info: VideoInfo,
    *,
    year: Optional[int] = None,
    after: Optional[str] = None,
    before: Optional[str] = None,
) -> bool:
    """True if this video should be fetched under the given date window.

    Unknown dates (`NA`) are excluded when any date filter is set.
    """
    if year is None and after is None and before is None:
        return True
    date = info.upload_date
    if not date or date.upper() == "NA":
        return False
    if year is not None and not date.startswith(str(year)):
        return False
    if after and date < after:
        return False
    if before and date > before:
        return False
    return True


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


RESERVED_SLUGS = frozenset({"na", "unnamed-channel"})


def _blank_meta(value: str) -> bool:
    text = (value or "").strip()
    return not text or text.upper() == "NA"


def resolve_channel(url: str) -> dict:
    """Look up the channel behind any YouTube URL (video, short, channel, playlist).

    One cheap yt-dlp metadata call, no scraping. Returns dict with:
    channel_name (e.g. "Greg Isenberg"), channel_id, channel_url, is_channel (True
    when the URL itself points at a channel/playlist rather than a single video).
    Raises RuntimeError when yt-dlp cannot resolve the URL or identity is missing.
    """
    import re as _re

    is_channel = bool(_re.search(
        r"youtube\.com/(@|channel/|c/|user/|playlist)|youtu\.be/.*(list=)", url))
    if is_channel:
        result = _yt_dlp([
            "--skip-download", "--playlist-items", "1",
            "--print", "%(channel)s|%(channel_id)s|%(uploader_url)s|%(channel_url)s",
            url,
        ])
    else:
        result = _yt_dlp([
            "--skip-download", "--no-playlist", "--flat-playlist",
            "--print", "%(channel)s|%(channel_id)s|%(uploader_url)s|%(channel_url)s",
            url,
        ])
    if result.returncode != 0 and not result.stdout.strip():
        raise RuntimeError(f"yt-dlp could not resolve {url}: {result.stderr.strip()[:300]}")
    line = next((l for l in reversed(result.stdout.splitlines()) if "|" in l), "")
    parts = (line.split("|") + ["", "", "", ""])[:4]
    channel_name, channel_id, uploader_url, channel_url = (p.strip() for p in parts)
    if _blank_meta(channel_name) or _blank_meta(channel_id):
        raise RuntimeError(
            f"no channel identity for {url} (name={channel_name!r}, id={channel_id!r})"
        )
    if not channel_url or channel_url.upper() == "NA":
        channel_url = uploader_url if not _blank_meta(uploader_url) else ""
    if not channel_url:
        channel_url = f"https://www.youtube.com/channel/{channel_id}"
    return {
        "channel_name": channel_name,
        "channel_id": channel_id,
        "channel_url": channel_url,
        "is_channel": is_channel,
    }


def slugify(name: str) -> str:
    """'Greg Isenberg' -> 'greg-isenberg'; keeps [a-z0-9-], collapses the rest.

    Returns an empty string when nothing usable remains (caller must fail).
    """
    import re as _re
    return _re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def ensure_collection(url: str, cfg: Config, collection_override: Optional[str] = None) -> dict:
    """Step 0: resolve the channel and register a complete collection block.

    Creates `channels/<slug>/transcripts` + `transcripts_md`, writes identity
    fields and [context], saves the config. Idempotent. Does not save on failure.
    """
    info = resolve_channel(url)
    default_blurb = f"{info['channel_name']}: YouTube transcripts."

    existing = cfg.find_by_channel_id(info["channel_id"])
    if existing is not None:
        slug = existing.name
        created = False
        description = existing.description or default_blurb
        path = existing.path or f"channels/{slug}/transcripts_md"
        videos = existing.videos
        exclude = existing.exclude
    else:
        if collection_override is not None:
            slug = collection_override.strip()
        else:
            slug = slugify(info["channel_name"])
        if not slug or slug in RESERVED_SLUGS:
            raise RuntimeError(
                f"cannot derive a collection slug from channel {info['channel_name']!r}"
            )
        collided = cfg.get(slug)
        if collided is not None and collided.channel_id and collided.channel_id != info["channel_id"]:
            raise RuntimeError(
                f"slug {slug!r} already belongs to channel_id {collided.channel_id!r}"
            )
        created = collided is None
        if collided is None:
            description = default_blurb
            path = f"channels/{slug}/transcripts_md"
            videos = 0
            exclude = True
        else:
            description = collided.description or default_blurb
            path = collided.path or f"channels/{slug}/transcripts_md"
            videos = collided.videos
            exclude = collided.exclude

    cfg.set_collection(
        slug,
        description=description,
        path=path,
        videos=videos,
        exclude=exclude,
        channel_name=info["channel_name"],
        channel_id=info["channel_id"],
        channel_url=info["channel_url"],
    )
    cfg.set_context(slug, default_blurb, overwrite=False)
    cfg.save()

    coll = cfg.get(slug)
    coll_dir = cfg.data_root() / f"channels/{slug}"
    (coll_dir / "transcripts").mkdir(parents=True, exist_ok=True)
    md_dir = cfg.md_root() / f"channels/{slug}/transcripts_md"
    md_dir.mkdir(parents=True, exist_ok=True)

    return {
        **info,
        "slug": slug,
        "created": created,
        "collection": coll,
        "vtt_dir": coll_dir / "transcripts",
        "md_dir": md_dir,
        "index_path": coll_dir / "video_index.txt",
    }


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


def _fill_upload_date(info: VideoInfo) -> VideoInfo:
    """Best-effort upload_date via a cheap metadata call when listing had NA."""
    if info.upload_date and info.upload_date.upper() != "NA":
        return info
    meta = _yt_dlp([
        "--skip-download",
        "--no-playlist",
        f"--print={PRINT_TEMPLATE}",
        f"https://youtu.be/{info.video_id}",
    ])
    for line in reversed((meta.stdout or "").splitlines()):
        parsed = parse_print_line(line)
        if parsed and (parsed.video_id == info.video_id or info.video_id in (parsed.video_id, parsed.title)):
            if parsed.upload_date and parsed.upload_date.upper() != "NA":
                info.upload_date = parsed.upload_date
            if parsed.duration_string and parsed.duration_string != "NA":
                info.duration_string = parsed.duration_string
            if parsed.title and parsed.title != parsed.video_id:
                info.title = parsed.title
            break
        if parsed and parsed.upload_date and parsed.upload_date.upper() != "NA":
            info.upload_date = parsed.upload_date
            if parsed.title:
                info.title = parsed.title
            break
    return info


def fetch_channel(
    channel_url: str,
    out_dir: Path,
    sub_langs: str = "en.*",
    sub_format: str = "vtt",
    sleep_seconds: float = 1.0,
    *,
    year: Optional[int] = None,
    after: Optional[str] = None,
    before: Optional[str] = None,
    limit: Optional[int] = None,
) -> FetchReport:
    """Fetch captions for videos on a channel or playlist.

    `out_dir` is the transcripts directory (not the collection root).
    Already-downloaded videos are skipped. Date/limit filters apply before fetch.
    Missing captions are listed on the report; they are not downloaded as audio.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    report = FetchReport()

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
        return report

    rows = [parse_listing_line(line) for line in listing.stdout.splitlines()]
    playlist = [info for info in rows if info is not None]
    report.listed = len(playlist)

    need_dates = year is not None or after is not None or before is not None
    after_bound = after or (f"{year}0101" if year is not None else None)
    scoped: List[VideoInfo] = []
    stopped_early = False
    for i, info in enumerate(playlist):
        if need_dates and (not info.upload_date or info.upload_date.upper() == "NA"):
            print(f"[date {i + 1}/{report.listed}] {info.video_id}", flush=True)
            _fill_upload_date(info)
        if in_date_scope(info, year=year, after=after, before=before):
            scoped.append(info)
        else:
            report.excluded += 1
            if (
                need_dates
                and after_bound
                and info.upload_date
                and info.upload_date.upper() != "NA"
                and info.upload_date < after_bound
            ):
                rest = report.listed - i - 1
                report.excluded += rest
                stopped_early = True
                print(
                    f"Stopping listing: {info.video_id} ({info.upload_date}) is before "
                    f"{after_bound}; assuming older videos follow.",
                    flush=True,
                )
                break

    if limit is not None and limit >= 0:
        extra = len(scoped) - limit
        if extra > 0:
            report.excluded += extra
            scoped = scoped[:limit]

    total = len(scoped)
    print(
        f"Channel listing: {report.listed} videos, {total} in scope "
        f"({report.excluded} excluded{', stopped early' if stopped_early else ''})",
        flush=True,
    )

    for i, info in enumerate(scoped, 1):
        existing = find_caption_vtt(out_dir, info.video_id)
        if existing is not None:
            print(f"[{i}/{total}] skip {info.video_id} — {info.title}", flush=True)
            report.skipped.append(info)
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
            if (not fetched.upload_date or fetched.upload_date == "NA") and info.upload_date:
                fetched.upload_date = info.upload_date
            report.fetched.append(fetched)
        else:
            print(f"[{i}/{total}] missing captions {info.video_id}", flush=True)
            report.missing.append(info)
        if sleep_seconds:
            time.sleep(sleep_seconds)

    report.videos = count_caption_videos(out_dir)
    return report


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
