# yt-qmd

**YouTube transcripts → markdown → qmd retrieval.**

CLI and [Hermes](https://hermes-agent.com) / agent **skill** that fetches YouTube captions with [yt-dlp](https://github.com/yt-dlp/yt-dlp), converts VTT subtitles to clean markdown (with timestamp deep-links), and searches them with [qmd](https://github.com/tobi/qmd) hybrid search (BM25 + vectors + optional LLM rerank).

This repository is the **tooling**, not a dataset. It does **not** include anyone’s transcript library.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)

**Keywords:** YouTube transcripts, YouTube captions, VTT to markdown, yt-dlp subtitles, qmd, RAG over transcripts, Hermes skill, agent skill, podcast transcript search, channel archive.

Product contract (gates, config schema, retrieval): [`docs/spec.md`](docs/spec.md).

## Why

Agents answer “what did this creator actually say?” badly if they only have titles and comments. yt-qmd builds a **local, quotable corpus**: one markdown file per video, `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` markers every 40 lines, indexed in qmd collections you can query with `-c`.

The **channel** is the collection. Drop a video or channel URL; the tool resolves the channel, registers it, and fetches captions. Add-data is **gated**: fetch stops with a report. Convert and ingest run only when you choose to.

## Requirements

- Python 3.9+
- [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) on `PATH` (fetch)
- [`qmd`](https://github.com/tobi/qmd) 2.8+ on `PATH` (query / ingest embed)

```bash
pip install -U yt-dlp
npm install -g @tobilu/qmd
```

qmd keeps its search index and models in the **normal user cache**. This repo does not vendor a qmd cache.

## Install

```bash
git clone https://github.com/nedzen/yt-qmd.git
cd yt-qmd
pip install -e .
ytqmd init                          # writes ~/.config/ytqmd/config.toml
# edit data_root (and optional md_root)
ytqmd install-skill                 # Hermes: ~/.hermes/skills/yt-qmd/SKILL.md
```

Copy `examples/config.example.toml` by hand if you prefer. A repo-local `config.toml` is used when present (gitignored).

## Quick start

```bash
# One video — registers the channel collection, fetches captions, prints a report
ytqmd fetch https://youtu.be/<VIDEO_ID>

# Channel / playlist — scope is required (--all, --year, --after/--before, and/or --limit)
ytqmd fetch https://www.youtube.com/@handle/videos --year 2026
ytqmd fetch https://www.youtube.com/@handle/videos --all

# After you accept the fetch report:
ytqmd convert --collection <name>
ytqmd enrich --collection <name>    # optional: views/likes/description → meta.sqlite
ytqmd ingest --collection <name>    # qmd add + embed; refreshes the installed skill

# Retrieve (always pass --collection / qmd -c)
ytqmd query -C <name> --intent "what they said about pricing, not ads" \
  --lex "price offer guarantee" \
  --vec "how to raise prices without losing customers" \
  --hyde "A stretch of transcript about changing price without losing customers"
qmd get 'qmd://<name>/<videoid>.md:<line>:40'
ytqmd meta -C <name> <videoid>
```

Do not chain fetch → convert → ingest in one unattended shot. Channel fetch without a scope is an error (so a 500-video scrape cannot start by accident).

## How it is laid out

```
~/.config/ytqmd/config.toml          ← collection registry (or repo-local config.toml)
<data_root>/channels/<slug>/
  video_index.txt                    ← id|date|duration|title
  transcripts/                       ← raw *.vtt
  meta.sqlite                        ← optional sidecar (views, likes, description)
<md_root>/channels/<slug>/
  transcripts_md/                    ← converted *.md (qmd indexes this)
```

`videos` in config is **how many English VTTs this collection has**, not the YouTube channel’s total upload count.

`ytqmd ingest` regenerates the installed skill from config so the agent’s collection list cannot drift.

## CLI

| Command | What it does |
|---|---|
| `ytqmd init` | Write example config to `~/.config/ytqmd/config.toml` |
| `ytqmd install-skill [--target DIR]` | Generate SKILL.md (default: Hermes) |
| `ytqmd fetch URL [--year N \| --all \| --limit N …]` | Register channel if needed; download captions; print report |
| `ytqmd convert [-C] NAME` | VTT → markdown |
| `ytqmd enrich [-C] NAME` | Fill `meta.sqlite` from yt-dlp (no comment threads) |
| `ytqmd meta -C NAME VIDEO_ID` | Print sidecar row |
| `ytqmd ingest [-C] NAME` | Convert + `qmd collection add` + embed + skill refresh |
| `ytqmd query -C NAME --intent … --lex … --vec … --hyde …` | Structured qmd query (rerank on unless `--no-rerank`) |
| `ytqmd verify` | Counts, missing MD, broken deep-links |
| `ytqmd list` | Collections from config |

## VTT → markdown

- Drops consecutive duplicate caption lines (rolling YouTube auto-captions)
- Strips HTML tags and decodes entities
- Inserts deep-link markers every 40 lines: `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]`
- Preserves video-id casing (YouTube ids are case-sensitive)
- Prefers `.en.vtt` over `.en-US.vtt`; skips `.en-orig.vtt`

## Agent skill

Generic skill (no personal collections): [`skill/SKILL.md`](skill/SKILL.md)

Install notes: [`skill/INSTALL.md`](skill/INSTALL.md)

After you add collections, `ytqmd ingest` (or `ytqmd install-skill`) lists **your** corpora. Invoke as `/yt-qmd` in Hermes.

Default retrieval: fill `intent`, `lex`, `vec`, and `hyde`; quote raw `qmd get` windows; keep `?t=` on every `youtu.be` link.

## What is not in this repo

- No transcript files, VTT dumps, `video_index.txt`, or `meta.sqlite` from private libraries
- No bundled YouTube data
- No qmd index/models (user cache)
- Your `config.toml` stays on your machine

## Development

```bash
pip install -e ".[dev]"
python -m pytest tests/ -v
```

Tests cover conversion (golden fixtures), config, CLI argparse, fetch (mocked yt-dlp), register, sidecar, and qmd argv. Live YouTube / qmd index calls are not required for CI.

## License

MIT — see [LICENSE](LICENSE). YouTube captions remain subject to YouTube’s terms; this tool only stores what yt-dlp writes for **your** use.
