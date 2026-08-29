"""Orchestration layer: add_channel, add_video, update.

Bridges config, fetch, convert, and qmd into high-level operations.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ytqmd.config import Config, load
from ytqmd.convert import convert, convert_dir
from ytqmd.fetch import (
    fetch_single,
    fetch_channel,
    find_caption_vtt,
    write_index,
    append_index,
    VideoInfo,
)
from ytqmd.qmd import ingest_collection


def _layout(cfg: Config, collection_name: str):
    coll = cfg.get(collection_name)
    if coll is None:
        raise KeyError(f"collection {collection_name!r} not found")
    vtt_dir = cfg.data_root() / coll.path.replace("transcripts_md", "transcripts")
    md_dir = cfg.data_root() / coll.path
    index_path = vtt_dir.parent / "video_index.txt"
    is_channel = coll.path.endswith("transcripts_md")
    return coll, vtt_dir, md_dir, index_path, is_channel


def add_video(
    url: str,
    collection_name: str,
    cfg: Optional[Config] = None,
    sub_langs: str = "en.*",
    sub_format: str = "vtt",
    sleep_seconds: float = 1.0,
) -> bool:
    """Fetch captions for a single video URL and add to a collection."""
    if cfg is None:
        cfg = load()

    coll, vtt_dir, md_dir, index_path, is_channel = _layout(cfg, collection_name)

    info = fetch_single(url, vtt_dir, sub_langs, sub_format)
    if info is None:
        return False

    append_index(index_path, info, index_format="channel" if is_channel else "root")

    vtt = find_caption_vtt(vtt_dir, info.video_id)
    if vtt is None:
        return False

    convert(
        vtt_path=vtt,
        out_dir=md_dir,
        video_id=info.video_id,
        title=info.title,
        index_format="channel" if is_channel else "root",
        index_path=index_path,
    )
    return True


def add_channel(
    channel_url: str,
    collection_name: str,
    cfg: Optional[Config] = None,
    sub_langs: str = "en.*",
    sub_format: str = "vtt",
    sleep_seconds: float = 1.0,
) -> List[VideoInfo]:
    """Fetch captions for a channel or playlist and convert to markdown."""
    if cfg is None:
        cfg = load()

    coll, vtt_dir, md_dir, index_path, _is_channel = _layout(cfg, collection_name)

    results = fetch_channel(channel_url, vtt_dir, sub_langs, sub_format, sleep_seconds)
    write_index(index_path, results, index_format="channel")
    convert_dir(vtt_dir, md_dir, index_path, index_format="channel")
    return results


def update_collection(
    collection_name: str,
    cfg: Optional[Config] = None,
    embed: bool = True,
) -> dict:
    """Re-convert all VTTs in a collection and optionally re-embed into qmd."""
    if cfg is None:
        cfg = load()

    coll, vtt_dir, md_dir, index_path, is_channel = _layout(cfg, collection_name)
    index_format = "channel" if is_channel else "root"
    converted = convert_dir(vtt_dir, md_dir, index_path, index_format=index_format)
    result = {"converted": converted}

    if embed:
        steps = ingest_collection(
            name=collection_name,
            path=str(md_dir),
            description=coll.description,
            context=cfg.load_context(collection_name),
            exclude=coll.exclude,
        )
        result["qmd"] = steps

    return result


if __name__ == "__main__":  # pragma: no cover
    print("Usage: ytqmd ingest --collection <name>")
