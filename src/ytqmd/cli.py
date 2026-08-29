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
from ytqmd.fetch import fetch_single, fetch_channel, write_index, append_index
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
        "## Ingest (scrape → markdown → index)",
        "",
        "```bash",
        "# One video",
        "ytqmd fetch https://youtu.be/<VIDEO_ID> --collection <name>",
        "ytqmd convert --collection <name>",
        "",
        "# Whole channel or playlist",
        "ytqmd fetch https://www.youtube.com/@handle/videos --collection <name> --channel",
        "ytqmd convert --collection <name>",
        "",
        "# Convert + register/embed in qmd",
        "ytqmd ingest --collection <name>",
        "```",
        "",
        "## Retrieval",
        "",
        "Always scope with `--collection` / `-c`. Excluded collections are invisible to unscoped queries.",
        "Do **not** paste the user sentence into bare `qmd query \"...\"`. Author a structured document:",
        "",
        "```bash",
        "qmd query $'intent: ...\\nlex: ...\\nvec: ...\\nhyde: ...' -c <name> -n 5",
        "ytqmd query -C <name> --intent \"...\" --lex \"...\" --vec \"...\" --hyde \"...\"",
        "qmd search '\"exact phrase\"' -c <name> -n 5   # BM25; names, titles, rare words",
        "```",
        "",
        "Then `qmd get 'qmd://<collection>/<id>.md:<line>:40'` around each hit. Cite docid + line numbers.",
        "Every `youtu.be` link must keep `?t=` from `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]`.",
        "Video ids are case-sensitive — copy them exactly.",
        "",
        "## Configuration",
        "",
        "Config: `~/.config/ytqmd/config.toml` (override with `ytqmd --config`).",
        "Corpus data lives under `data_root` and is **not** part of the yt-qmd repo.",
        "",
    ])

    skill_content = "\n".join(lines)

    skill_dir = Path(args.target).expanduser() if args.target else Path.home() / ".hermes" / "skills" / "yt-qmd"
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_file = skill_dir / "SKILL.md"
    skill_file.write_text(skill_content, encoding="utf-8")
    print(f"Installed SKILL.md to {skill_file}")
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    """Fetch captions for a URL or channel."""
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

    if args.channel:
        results = fetch_channel(
            args.url, vtt_dir,
            sub_langs=args.sub_langs,
            sub_format=args.sub_format,
            sleep_seconds=args.sleep,
        )
        index_path = vtt_dir.parent / "video_index.txt"
        write_index(index_path, results, index_format="channel")
        print(f"Fetched {len(results)} videos from channel into {vtt_dir}")
        return 0 if results else 1

    info = fetch_single(
        args.url, vtt_dir,
        sub_langs=args.sub_langs,
        sub_format=args.sub_format,
    )
    if info:
        append_index(vtt_dir.parent / "video_index.txt", info, index_format="channel")
        print(f"Fetched: {info.video_id} — {info.title}")
        return 0
    print("Failed to fetch captions (no English VTT written). Check yt-dlp output.", file=sys.stderr)
    return 1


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
    md_dir = cfg.data_root() / coll.path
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
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    """Run doctor/scanner on collections."""
    cfg = load(args.config)
    total = Report()
    for coll in cfg.collections():
        md_dir = cfg.data_root() / coll.path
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

    p = sub.add_parser("fetch", help="Fetch captions for a URL or channel")
    p.add_argument("url", help="YouTube video, channel, or playlist URL")
    p.add_argument("--collection", "-C", required=True)
    p.add_argument("--channel", action="store_true", help="Treat URL as channel or playlist")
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
