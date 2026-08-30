---
name: yt-qmd
description: "Use for YouTube transcript questions. Fetch captions with yt-dlp, convert VTT to markdown, retrieve with qmd (`-c` collection required)."
version: 1.0.0
license: MIT
compatibility: Requires ytqmd CLI, yt-dlp, and qmd (`npm install -g @tobilu/qmd`).
---

# YouTube Transcripts (yt-qmd)

Fetch YouTube captions, convert VTT to clean markdown with timestamp deep-links, and retrieve them from **qmd** collections.

This skill does **not** ship a transcript library. Each user builds their own corpus.

## When to use

- The user asks what a YouTube creator said, or wants quotes from indexed talks/podcasts.
- The user wants to scrape a video, playlist, or channel into a new transcript collection.
- The user wants to search an existing yt-qmd / qmd collection.

## Ingest

Do **not** chain fetch → convert → ingest. Stop after fetch.

**Channel / playlist:** ask first — all videos, one year, a date range, or newest N. Then pass a scope flag (`--all`, `--year 2026`, `--after`/`--before`, `--limit`). Channel fetch without a scope is an error.

```bash
ytqmd fetch https://youtu.be/<VIDEO_ID>
ytqmd fetch https://www.youtube.com/@handle/videos --year 2026
ytqmd fetch https://www.youtube.com/@handle/videos --all
```

After fetch, show the report. If `missing captions` is non-empty, ask: skip those videos, or the user will drop `{id}.en.vtt` into that collection's `transcripts/` folder. Do **not** auto-download audio or run Whisper.

Only after the user agrees:

```bash
ytqmd convert --collection <name>
ytqmd ingest --collection <name>
```

Collection names live in `~/.config/ytqmd/config.toml` (`ytqmd list`).

## Retrieval

Always pass `-c` / `--collection`. Default: fill **all four** of `intent`, `lex`, `vec`, `hyde`. Rerank is on unless `--no-rerank`.

- `lex:` BM25 (names, titles, rare phrases)
- `vec:` paraphrase to embed
- `hyde:` hypothetical transcript chunk to embed (HyDE)
- `intent:` what to find and avoid (rerank), not a fourth index

```bash
ytqmd query -C <name> --intent "..." --lex "..." --vec "..." --hyde "..."
qmd get 'qmd://<name>/<videoid>.md:<line>:40'
ytqmd meta -C <name> <videoid>
```

Quote **verbatim** `qmd get` lines. Use the nearest `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` above the quote. Then answer with:

```yaml
search:
  collection: <name>
  methods: [lex, vec, hyde]
  rerank: true
  intent: "..."
results:
  - video_id: <id>
    title: "..."
    deep_link: "https://youtu.be/<id>?t=<sec>"
    timestamp: "HH:MM:SS"
    qmd_ref: "qmd://<name>/<id>.md:<line>:40"
    quote: "..."
    views: null
    likes: null
    comments: null
```

## Answer rules

- Raw retrieval: quote transcript text; do not invent what was said.
- No YouTube embeds. Plain markdown links only.
- Every `youtu.be` URL must keep `?t=` from the marker `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]`.
- Video ids are case-sensitive. Copy them exactly from the `Video:` line or qmd path.
- Auto-captions are imperfect; quote loosely when speech-to-text is messy.

After hits, offer: full transcript of one video, or a refined re-query.

## Verify

```bash
ytqmd verify
```
