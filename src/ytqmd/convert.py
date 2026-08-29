"""VTT -> Markdown conversion.

Single source of truth for how captions become markdown. Mirrors the behaviour of
the legacy `vtt_to_md.py` / `convert_channel.py` scripts so existing output stays
byte-identical, while centralising the logic for reuse and testing.

Output layout (matches legacy output exactly):

    # <title>

    Video: https://youtu.be/<id>

    [> HH:MM:SS — https://youtu.be/<id>?t=<sec>]
    <caption line 1>
    ...
    [> HH:MM:SS — https://youtu.be/<id>?t=<sec>]
    <caption line ...>
"""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

# Lines between timestamp markers -> one markdown chunk.
CHUNK_SIZE = 40

# The video id is case-sensitive: never lowercase it.
# Timestamp format in VTT: HH:MM:SS.mmm --> HH:MM:SS.mmm [align:start position:0%]
TS_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})\.\d{3} --> ")
TAG_RE = re.compile(r"<[^>]+>")


def format_seconds(h: int, m: int, s: int) -> int:
    """Convert HH:MM:SS to total seconds."""
    return h * 3600 + m * 60 + s


def video_id_from_vtt_name(name: str) -> str:
    """VIDEOID.en.vtt / VIDEOID.en-US.vtt -> VIDEOID. Never lowercase."""
    return Path(name).name.split(".")[0]


def iter_caption_vtts(vtt_dir: Path) -> Iterator[Tuple[Path, str]]:
    """Yield (path, video_id) for English captions, preferring `.en.vtt`.

    Skips `*-orig.vtt`. `Path.stem` is the wrong way to get the id because
    `foo.en.vtt`.stem == `foo.en`.
    """
    if not vtt_dir.exists():
        return
    by_id: Dict[str, Path] = {}
    for vtt in vtt_dir.glob("*.vtt"):
        if "-orig" in vtt.name:
            continue
        vid = video_id_from_vtt_name(vtt.name)
        prev = by_id.get(vid)
        if prev is None or vtt.name == f"{vid}.en.vtt":
            by_id[vid] = vtt
    for vid in sorted(by_id):
        yield by_id[vid], vid


def convert_dir(
    vtt_dir: Path,
    md_dir: Path,
    index_path: Optional[Path] = None,
    index_format: str = "channel",
) -> int:
    """Convert every English VTT in `vtt_dir` to markdown. Returns count."""
    converted = 0
    for vtt, vid in iter_caption_vtts(vtt_dir):
        title, _date, _dur = read_index(index_path, vid)
        convert(
            vtt_path=vtt,
            out_dir=md_dir,
            video_id=vid,
            title=title,
            index_format=index_format,
            index_path=index_path,
        )
        converted += 1
    return converted


def read_index(index_path: Optional[Path], video_id: str) -> Tuple[str, Optional[str], Optional[str]]:
    """Read the collection video_index.txt for one video.

    Returns (title, date, duration).
      * 2-field index (root): id|title
      * 4-field index (channel): id|date|duration|title
    Missing files are tolerated -> (video_id, None, None).
    """
    title = video_id
    date = None
    duration = None
    if index_path and index_path.exists():
        for line in index_path.read_text(errors="ignore").splitlines():
            if video_id in line and "|" in line:
                parts = line.split("|")
                if len(parts) == 2:
                    title = parts[1].strip()
                elif len(parts) == 4:
                    date, duration, title = parts[1].strip(), parts[2].strip(), parts[3].strip()
                break
    return title, date, duration


def render_markdown(
    vtt_path: Path,
    video_id: str,
    title: str,
    index_format: str = "channel",
    index_path: Optional[Path] = None,
) -> str:
    """Convert a single VTT file to markdown text.

    `index_format` selects how the title is parsed from the index:
      * "root"  -> 2-field (id|title)
      * "channel" -> 4-field (id|date|duration|title)
    """
    title, _date, _duration = read_index(index_path, video_id)

    # Single pass: parse VTT, dedup, track timestamps at chunk boundaries.
    # This mirrors the legacy scripts' behaviour exactly.
    lines: List[str] = []
    cur: Optional[str] = None  # running timestamp "HH:MM:SS"
    ts_at: Dict[int, Optional[str]] = {}  # chunk-boundary idx -> timestamp

    for raw in vtt_path.read_text(errors="ignore").splitlines():
        l = raw.strip()
        m = TS_RE.match(l)
        if m:
            cur = f"{m.group(1)}:{m.group(2)}:{m.group(3)}"
            continue
        if not l or l.startswith(("WEBVTT", "Kind:", "Language:")) or l == "align:start position:0%":
            continue
        l = TAG_RE.sub("", l)
        l = html.unescape(l)
        l = " ".join(l.split())
        if lines and lines[-1] == l:
            continue
        idx = len(lines)
        if idx % CHUNK_SIZE == 0 and idx not in ts_at:
            ts_at[idx] = cur
        lines.append(l)

    # Build output
    out: List[str] = []
    out.append(f"# {title}")
    out.append("")
    out.append(f"Video: https://youtu.be/{video_id}")
    out.append("")
    for i, l in enumerate(lines):
        if i in ts_at and ts_at[i]:
            h, m, s = map(int, ts_at[i].split(":"))
            out.append(f"[> {h:02d}:{m:02d}:{s:02d} — https://youtu.be/{video_id}?t={format_seconds(h, m, s)}]")
        out.append(l)
    return "\n".join(out)


def convert(vtt_path: Path, out_dir: Path, video_id: str, title: str,
            index_format: str = "channel", index_path: Optional[Path] = None) -> Path:
    """Convert and write the markdown file. Returns the output path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    md_text = render_markdown(vtt_path, video_id, title, index_format, index_path)
    out_file = out_dir / f"{video_id}.md"
    out_file.write_text(md_text, encoding="utf-8")
    return out_file


if __name__ == "__main__":  # pragma: no cover
    import sys
    vtt = Path(sys.argv[1])
    vid = vtt.name.split(".")[0]
    title, _d, _dur = read_index(Path(sys.argv[2]) if len(sys.argv) > 2 else None, vid)
    md = render_markdown(vtt, vid, title)
    print(md[:500])
