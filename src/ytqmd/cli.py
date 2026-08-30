"""CLI entry point for yt-qmd.

Subcommands:
    init            Write ~/.config/ytqmd/config.toml from the example template
    install-skill   Generate SKILL.md from config and install to an agent skills dir
    fetch           Fetch captions for a URL or channel
    convert         Convert VTT files to markdown
    ingest          Add/update a collection (convert + qmd embed)
    verify          Run doctor/scanner on collections
    query           Query a qmd collection
    list            List collections from config
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from ytqmd.config import Config, load, init, DEFAULT_CONFIG_PATH
from ytqmd.convert import convert_dir
from ytqmd.fetch import (
    ensure_collection,
    fetch_single,
    fetch_channel,
    append_index,
    is_channel_url,
    count_caption_videos,
    normalize_ymd,
    FetchReport,
    VideoInfo,
)
import re
from ytqmd.ingest import add_video, add_channel, update_collection
from ytqmd.qmd import QmdNotFound, query
from ytqmd.verify import verify_collection, Report


def _resolve_collection(args: argparse.Namespace) -> Optional[str]:
    return getattr(args, "collection", None) or getattr(args, "collection_pos", None)


def _cmd_init(args: argparse.Namespace) -> int:
    try:
        path = init(args.config if args.config != str(DEFAULT_CONFIG_PATH) else None, force=args.force)
    except FileExistsError as e:
        print(e, file=sys.stderr)
        return 1
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"Wrote {path}")
    print("Edit data_root and [collections.*] then run: ytqmd install-skill")
    return 0


def _cmd_install_skill(args: argparse.Namespace) -> int:
    """Generate SKILL.md from config and install to a skills directory."""
    cfg = load(args.config)
    try:
        path = write_skill(cfg, args.target)
    except OSError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"Installed SKILL.md to {path}")
    return 0


def write_skill(cfg: Config, target: Optional[str] = None) -> Path:
    """Generate SKILL.md from config and install to a skills directory."""

    coll_names = ", ".join(c.name for c in cfg.collections()) or "your collections"
    lines = [
        "---",
        "name: yt-qmd",
        f'description: "Use for YouTube transcript questions ({coll_names}). Fetch VTT, convert to markdown, query qmd collections with -c."',
        "version: 1.0.0",
        "---",
        "",
        "# YouTube Transcripts (yt-qmd)",
        "",
        "Fetch YouTube transcripts, convert VTT to clean markdown, and retrieve them from qmd collections.",
        "",
        "This is **raw retrieval**: quote transcript chunks with provenance. Do not embed YouTube players.",
        "",
        "## Collections",
        "",
    ]

    if not cfg.collections():
        lines.append("_No collections in config yet. Add `[collections.<name>]` blocks and re-run `ytqmd install-skill`._")
        lines.append("")
    for coll in cfg.collections():
        exclude_mark = " (excluded from default queries — always pass `-c`)" if coll.exclude else ""
        lines.append(f"- **{coll.name}** — {coll.description}{exclude_mark}")
        lines.append(f"  - Videos: {coll.videos}")
        lines.append(f"  - Path: `{coll.path}`")
        lines.append("")

    lines.extend([
        "## Add data (gated)",
        "",
        "Do **not** run fetch → convert → ingest in one shot. Stop after fetch and show the report.",
        "",
        "### Channel or playlist URL",
        "",
        "Ask **before** fetching: all videos, one year (`--year 2026`), a date window (`--after` / `--before`), or newest N (`--limit`). Channel fetch **requires** one of these flags.",
        "",
        "```bash",
        "ytqmd fetch https://www.youtube.com/@handle/videos --year 2026",
        "ytqmd fetch https://www.youtube.com/@handle/videos --all",
        "ytqmd fetch https://www.youtube.com/@handle/videos --limit 20",
        "```",
        "",
        "### After fetch",
        "",
        "Read the fetch report. `missing captions` need a human choice: skip them, or drop `{id}.en.vtt` into `transcripts/`. Do **not** auto-download audio or run Whisper.",
        "Only then, if the user wants the corpus searchable:",
        "",
        "```bash",
        "ytqmd convert --collection <name>",
        "ytqmd ingest --collection <name>",
        "```",
        "",
        "### One video",
        "",
        "```bash",
        "ytqmd fetch https://youtu.be/<VIDEO_ID>",
        "```",
        "",
        "## Retrieval",
        "",
        "Hybrid search: **fill intent, lex, vec, and hyde** by default (not pick one). Rerank is on unless `--no-rerank`.",
        "`lex` = BM25. `vec` = embed paraphrase. `hyde` = embed a hypothetical transcript chunk. `intent` = find/avoid (rerank), not a fourth index.",
        "Evidence is **raw** `qmd get` windows. Do not paraphrase what was said.",
        "",
        "```bash",
        "ytqmd query -C <name> --intent \"...\" --lex \"...\" --vec \"...\" --hyde \"...\"",
        "qmd get 'qmd://<name>/<id>.md:<line>:40'",
        "ytqmd meta -C <name> <id>   # views/likes/description sidecar",
        "```",
        "",
        "Cite the nearest `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` above the quote.",
        "Answer with this schema (null metrics if sidecar missing):",
        "",
        "```yaml",
        "search:",
        "  collection: <name>",
        "  methods: [lex, vec, hyde]",
        "  rerank: true",
        "  intent: \"...\"",
        "results:",
        "  - video_id: <id>",
        "    title: \"...\"",
        "    deep_link: \"https://youtu.be/<id>?t=<sec>\"",
        "    timestamp: \"HH:MM:SS\"",
        "    qmd_ref: \"qmd://<name>/<id>.md:<line>:40\"",
        "    quote: \"...\"",
        "    views: null",
        "    likes: null",
        "    comments: null",
        "```",
        "",
        "## Configuration",
        "",
        "Config: `~/.config/ytqmd/config.toml` (override with `ytqmd --config`).",
        "Corpus data lives under `data_root` (raw VTT) and `md_root` (converted markdown, defaults to `data_root`); neither is part of the yt-qmd repo.",
        "",
    ])

    skill_content = "\n".join(lines)

    skill_dir = Path(target).expanduser() if target else Path.home() / ".hermes" / "skills" / "yt-qmd"
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_file = skill_dir / "SKILL.md"
    skill_file.write_text(skill_content, encoding="utf-8")
    return skill_file


def _scope_from_args(args: argparse.Namespace):
    year = getattr(args, "year", None)
    after = normalize_ymd(getattr(args, "after", None)) if getattr(args, "after", None) else None
    before = normalize_ymd(getattr(args, "before", None)) if getattr(args, "before", None) else None
    limit = getattr(args, "limit", None)
    want_all = bool(getattr(args, "all", False))
    has_scope = bool(want_all or year or after or before or limit)
    bits = []
    if want_all and not (year or after or before or limit):
        bits.append("all")
    if year:
        bits.append(f"year={year}")
    if after:
        bits.append(f"after={after}")
    if before:
        bits.append(f"before={before}")
    if limit is not None:
        bits.append(f"limit={limit}")
    return has_scope, year, after, before, limit, ", ".join(bits) or "all"


def _finalize_fetch(cfg, name: str, vtt_dir, index_path, report: FetchReport, as_json: bool) -> int:
    for info in report.ready:
        append_index(index_path, info, index_format="channel")
    report.videos = count_caption_videos(vtt_dir)
    report.collection = name
    try:
        cfg.set_videos(name, report.videos)
        cfg.save()
    except KeyError:
        pass
    if as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(report.format_text())
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    """Step 0 (if needed) + step 1: register channel, fetch captions, stop with a report."""
    cfg = load(args.config)
    channel_mode = is_channel_url(args.url) or args.channel
    as_json = bool(getattr(args, "json", False))

    if channel_mode:
        try:
            has_scope, year, after, before, limit, scope = _scope_from_args(args)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
        if not has_scope:
            print(
                "Error: channel fetch requires a scope: --all, --year YYYY, "
                "--after DATE, --before DATE, and/or --limit N",
                file=sys.stderr,
            )
            return 1
    else:
        year = after = before = limit = None
        scope = "single video"

    name = _resolve_collection(args)
    if name:
        coll = cfg.get(name)
        if coll is None:
            print(f"Error: collection {name!r} not found", file=sys.stderr)
            return 1
        vtt_dir = cfg.data_root() / coll.path.replace("transcripts_md", "transcripts")
        index_path = vtt_dir.parent / "video_index.txt"
        print(f"Collection: {name} (pre-registered)")
    else:
        try:
            resolved = ensure_collection(args.url, cfg, collection_override=args.into)
        except RuntimeError as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
        name = resolved["slug"]
        vtt_dir = resolved["vtt_dir"]
        index_path = resolved["index_path"]
        print(
            f"Channel: {resolved['channel_name']} -> collection '{name}' "
            f"({resolved['channel_url'] or 'url n/a'})"
        )

    if channel_mode:
        report = fetch_channel(
            args.url, vtt_dir,
            sub_langs=args.sub_langs,
            sub_format=args.sub_format,
            sleep_seconds=args.sleep,
            year=year,
            after=after,
            before=before,
            limit=limit,
        )
        report.scope = scope
        return _finalize_fetch(cfg, name, vtt_dir, index_path, report, as_json)

    info = fetch_single(
        args.url, vtt_dir,
        sub_langs=args.sub_langs,
        sub_format=args.sub_format,
    )
    report = FetchReport(collection=name, listed=1, scope="single video")
    if info:
        report.fetched.append(info)
    else:
        vid = args.url
        m = re.search(r"(?:v=|/youtu\.be/|/shorts/)([A-Za-z0-9_-]{11})", args.url)
        if m:
            vid = m.group(1)
        report.missing.append(VideoInfo(vid, "NA", "NA", vid))
    return _finalize_fetch(cfg, name, vtt_dir, index_path, report, as_json)


def _cmd_convert(args: argparse.Namespace) -> int:
    """Convert VTT files in a collection to markdown."""
    cfg = load(args.config)
    name = _resolve_collection(args)
    if not name:
        print("Error: --collection is required", file=sys.stderr)
        return 1
    coll = cfg.get(name)
    if coll is None:
        print(f"Error: collection {name!r} not found", file=sys.stderr)
        return 1

    vtt_dir = cfg.data_root() / coll.path.replace("transcripts_md", "transcripts")
    md_dir = cfg.md_root() / coll.path
    index_path = vtt_dir.parent / "video_index.txt"
    is_channel = coll.path.endswith("transcripts_md")
    converted = convert_dir(
        vtt_dir, md_dir, index_path,
        index_format="channel" if is_channel else "root",
    )
    print(f"Converted {converted} files to {md_dir}")
    return 0


def _cmd_ingest(args: argparse.Namespace) -> int:
    """Full ingest pipeline for a collection."""
    cfg = load(args.config)
    name = _resolve_collection(args)
    if not name:
        print("Error: --collection is required", file=sys.stderr)
        return 1
    coll = cfg.get(name)
    if coll is None:
        print(f"Error: collection {name!r} not found", file=sys.stderr)
        return 1

    result = update_collection(name, cfg, embed=not args.no_embed)
    print(json.dumps(result, indent=2))
    try:
        skill_path = write_skill(cfg, getattr(args, "skill_target", None))
        print(f"Installed SKILL.md to {skill_path}")
    except OSError as e:
        print(f"Warning: ingest ok but skill refresh failed: {e}", file=sys.stderr)
        return 1
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    """Run doctor/scanner on collections."""
    cfg = load(args.config)
    total = Report()
    for coll in cfg.collections():
        md_dir = cfg.md_root() / coll.path
        sub = verify_collection(md_dir)
        print(f"[{coll.name}] {sub.summary()}")
        total.vtt_count += sub.vtt_count
        total.md_count += sub.md_count
        total.broken_markers += [f"{coll.name}:{x}" for x in sub.broken_markers]
        total.lowercase_ids += [f"{coll.name}:{x}" for x in sub.lowercase_ids]
        total.orphaned_md += [f"{coll.name}:{x}" for x in sub.orphaned_md]
        total.orphaned_vtt += [f"{coll.name}:{x}" for x in sub.orphaned_vtt]
        total.missing_md += [f"{coll.name}:{x}" for x in sub.missing_md]
    print(f"TOTAL VTT: {total.vtt_count}  MD: {total.md_count}")
    return 1 if total.has_issues else 0


def _cmd_query(args: argparse.Namespace) -> int:
    """Query a qmd collection (structured intent/lex/vec/hyde when given)."""
    name = _resolve_collection(args)
    if not name:
        print("Error: --collection is required", file=sys.stderr)
        return 1
    if not args.query and not (args.intent or args.lex or args.vec or args.hyde):
        print("Error: query text or --intent/--lex/--vec/--hyde is required", file=sys.stderr)
        return 1
    try:
        results = query(
            name,
            args.query,
            args.n,
            no_rerank=args.no_rerank,
            explain=args.explain,
            intent=args.intent,
            lex=args.lex,
            vec=args.vec,
            hyde=args.hyde,
        )
    except QmdNotFound as e:
        print(e, file=sys.stderr)
        return 1
    print(results)
    return 0


def _collection_dirs(cfg, name: str):
    coll = cfg.get(name)
    if coll is None:
        return None, None, None
    vtt_dir = cfg.data_root() / coll.path.replace("transcripts_md", "transcripts")
    coll_dir = vtt_dir.parent
    return coll, vtt_dir, coll_dir


def _cmd_enrich(args: argparse.Namespace) -> int:
    from ytqmd.meta import enrich_collection

    cfg = load(args.config)
    name = _resolve_collection(args)
    if not name:
        print("Error: --collection is required", file=sys.stderr)
        return 1
    coll, vtt_dir, coll_dir = _collection_dirs(cfg, name)
    if coll is None:
        print(f"Error: collection {name!r} not found", file=sys.stderr)
        return 1
    stats = enrich_collection(name, coll_dir, vtt_dir, sleep_seconds=args.sleep)
    print(json.dumps(stats, indent=2))
    return 0 if stats["failed"] == 0 or stats["enriched"] else 1


def _cmd_meta(args: argparse.Namespace) -> int:
    from ytqmd.meta import connect, get as meta_get

    cfg = load(args.config)
    name = _resolve_collection(args)
    if not name:
        print("Error: --collection is required", file=sys.stderr)
        return 1
    coll, vtt_dir, coll_dir = _collection_dirs(cfg, name)
    if coll is None:
        print(f"Error: collection {name!r} not found", file=sys.stderr)
        return 1
    conn = connect(coll_dir)
    try:
        row = meta_get(conn, args.video_id)
    finally:
        conn.close()
    if row is None:
        print(f"No sidecar row for {args.video_id!r}", file=sys.stderr)
        return 1
    print(json.dumps(row, indent=2))
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    """List collections from config."""
    cfg = load(args.config)
    if not cfg.collections():
        print("No collections in config. Edit ~/.config/ytqmd/config.toml")
        return 0
    for coll in cfg.collections():
        exclude = " (excluded)" if coll.exclude else ""
        print(f"{coll.name}: {coll.description}{exclude}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ytqmd",
        description="Fetch YouTube transcripts, convert VTT to markdown, retrieve with qmd.",
    )
    parser.add_argument("--config", "-c", default=str(DEFAULT_CONFIG_PATH),
                        help="Path to config.toml")

    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("init", help="Write config.toml from the example template")
    p.add_argument("--force", action="store_true", help="Overwrite an existing config")
    p.set_defaults(func=_cmd_init)

    p = sub.add_parser("install-skill", help="Generate SKILL.md from config and install")
    p.add_argument("--target", help="Skills directory (default: ~/.hermes/skills/yt-qmd)")
    p.set_defaults(func=_cmd_install_skill)

    p = sub.add_parser("fetch", help="Fetch captions for a URL (auto-registers the channel's collection)")
    p.add_argument("url", help="YouTube video, channel, or playlist URL")
    p.add_argument("--collection", "-C", default=None,
                   help="Existing collection to fetch into (skips auto-registration)")
    p.add_argument("--into", default=None,
                   help="Override the collection name derived from the channel")
    p.add_argument("--channel", action="store_true", help="Treat URL as channel or playlist")
    p.add_argument("--all", action="store_true", help="Channel: fetch every listed video")
    p.add_argument("--year", type=int, help="Channel: only videos uploaded in this calendar year")
    p.add_argument("--after", help="Channel: inclusive start date (YYYY-MM-DD or YYYYMMDD)")
    p.add_argument("--before", help="Channel: inclusive end date (YYYY-MM-DD or YYYYMMDD)")
    p.add_argument("--limit", type=int, help="Channel: at most N videos (listing order, usually newest first)")
    p.add_argument("--json", action="store_true", help="Print the fetch report as JSON")
    p.add_argument("--sub-langs", "--sub-lang", dest="sub_langs", default="en.*")
    p.add_argument("--sub-format", dest="sub_format", default="vtt")
    p.add_argument("--sleep", type=float, default=1.0)
    p.set_defaults(func=_cmd_fetch)

    p = sub.add_parser("convert", help="Convert VTT files to markdown")
    p.add_argument("collection_pos", nargs="?", help="Collection name")
    p.add_argument("--collection", "-C")
    p.set_defaults(func=_cmd_convert)

    p = sub.add_parser("ingest", help="Convert + register/embed collection in qmd")
    p.add_argument("collection_pos", nargs="?", help="Collection name")
    p.add_argument("--collection", "-C")
    p.add_argument("--no-embed", action="store_true")
    p.set_defaults(func=_cmd_ingest)

    p = sub.add_parser("verify", help="Run doctor/scanner")
    p.set_defaults(func=_cmd_verify)

    p = sub.add_parser("query", help="Query a qmd collection (prefer structured fields)")
    p.add_argument("--collection", "-C", required=True)
    p.add_argument("query", nargs="?", default="",
                   help="Plain text or a full intent:/lex:/vec:/hyde: document")
    p.add_argument("--n", type=int, default=5)
    p.add_argument("--no-rerank", action="store_true")
    p.add_argument("--explain", action="store_true", help="Include qmd ranking traces")
    p.add_argument("--intent", default="", help="What to find and what to avoid")
    p.add_argument("--lex", default="", help="Exact terms, titles, rare words")
    p.add_argument("--vec", default="", help="Natural-language paraphrase")
    p.add_argument("--hyde", default="", help="Hypothetical document that would match")
    p.set_defaults(func=_cmd_query)

    p = sub.add_parser("enrich", help="Fill SQLite sidecar (views, likes, description) from yt-dlp")
    p.add_argument("collection_pos", nargs="?", help="Collection name")
    p.add_argument("--collection", "-C")
    p.add_argument("--sleep", type=float, default=0.5)
    p.set_defaults(func=_cmd_enrich)

    p = sub.add_parser("meta", help="Print sidecar metrics for one video id")
    p.add_argument("--collection", "-C", required=True)
    p.add_argument("video_id", help="YouTube video id (case-sensitive)")
    p.set_defaults(func=_cmd_meta)

    p = sub.add_parser("list", help="List collections from config")
    p.set_defaults(func=_cmd_list)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
