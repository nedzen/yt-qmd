# yt-qmd

**YouTube transcripts → markdown → qmd retrieval.**

CLI and [Hermes](https://hermes-agent.com) / agent **skill** that fetches YouTube captions with [yt-dlp](https://github.com/yt-dlp/yt-dlp), converts VTT subtitles to clean markdown (with timestamp deep-links), and searches them with [qmd](https://github.com/tobi/qmd) hybrid search (BM25 + vectors + optional LLM rerank).

This repository is the **tooling**, not a dataset. It does **not** include anyone’s transcript library.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)

**Keywords:** YouTube transcripts, YouTube captions, VTT to markdown, yt-dlp subtitles, qmd, RAG over transcripts, Hermes skill, agent skill, podcast transcript search, channel archive.

## Why

Agents answer “what did this creator actually say?” badly if they only have titles and comments. yt-qmd builds a **local, quotable corpus**: one markdown file per video, `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` markers every 40 lines, indexed in qmd collections you can query with `-c`.

## Requirements

- Python 3.9+
- [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) on `PATH` (fetch)
- [`qmd`](https://github.com/tobi/qmd) 2.8+ on `PATH` (query / ingest embed)

```bash
pip install -U yt-dlp
npm install -g @tobilu/qmd
```

## Install

```bash
git clone https://github.com/nedzen/yt-qmd.git
cd yt-qmd
pip install -e .
ytqmd init                          # writes ~/.config/ytqmd/config.toml
# edit data_root and add your [collections.<name>] blocks
ytqmd install-skill                 # Hermes: ~/.hermes/skills/yt-qmd/SKILL.md
```

Copy `examples/config.example.toml` by hand if you prefer.

## Quick start

```bash
# 1. Add a collection in ~/.config/ytqmd/config.toml, e.g. [collections.demo]
#    path = "demo/transcripts_md"

# 2. Fetch captions (video or --channel / playlist)
ytqmd fetch https://youtu.be/<VIDEO_ID> --collection demo
ytqmd fetch https://www.youtube.com/@handle/videos --collection demo --channel

# 3. VTT → markdown
ytqmd convert --collection demo

# 4. Register + embed in qmd (or skip embed with --no-embed)
ytqmd ingest --collection demo

# 5. Retrieve (always pass --collection / qmd -c)
# Prefer a structured query document over a bare sentence:
ytqmd query -C demo --intent "what they said about pricing, not ads" \
  --lex "price offer guarantee" \
  --vec "how to raise prices without losing customers"
qmd query $'intent: ...\nlex: ...\nvec: ...\nhyde: ...' -c demo -n 5
qmd search '"exact phrase"' -c demo -n 5
qmd get 'qmd://demo/<videoid>.md:<line>:40'

# 6. Corpus health
ytqmd verify
ytqmd list
```

## How it is laid out

```
~/.config/ytqmd/config.toml     ← collection registry (source of truth)
<data_root>/
  <collection>/
    video_index.txt             ← id|date|duration|title
    transcripts/                ← raw VTT (*.en.vtt, regional variants)
    transcripts_md/             ← converted markdown, one file per video
```

Config drives the skill table: `ytqmd install-skill` regenerates `SKILL.md` from `config.toml`, so the agent’s collection list cannot drift.

## CLI

| Command | What it does |
|---|---|
| `ytqmd init` | Write example config to `~/.config/ytqmd/config.toml` |
| `ytqmd install-skill [--target DIR]` | Generate SKILL.md (default: Hermes) |
| `ytqmd fetch URL -C NAME [--channel]` | Download captions only (no video) |
| `ytqmd convert [-C] NAME` | VTT → markdown |
| `ytqmd ingest [-C] NAME` | Convert + `qmd collection add` + embed |
| `ytqmd query -C NAME --intent … --lex … --vec …` | Structured qmd query (preferred) |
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

After you add collections, run `ytqmd install-skill` so the local skill lists **your** corpora. Invoke as `/yt-qmd` in Hermes.

## What is not in this repo

- No transcript files, VTT dumps, or `video_index.txt` from private libraries
- No bundled YouTube data (Starter Story, podcasts, etc.)
- Your `~/.config/ytqmd/config.toml` stays on your machine

## Development

```bash
pip install -e ".[dev]"
python -m pytest tests/ -v
```

Tests cover conversion (golden fixtures), config, CLI argparse, fetch command construction (mocked yt-dlp), and qmd wrapper argv. Live YouTube / qmd index calls are not required for CI.

## License

MIT — see [LICENSE](LICENSE). YouTube captions remain subject to YouTube’s terms; this tool only stores what yt-dlp writes for **your** use.
