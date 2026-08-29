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

```bash
# One video
ytqmd fetch https://youtu.be/<VIDEO_ID> --collection <name>
ytqmd convert --collection <name>

# Channel or playlist
ytqmd fetch https://www.youtube.com/@handle/videos --collection <name> --channel
ytqmd convert --collection <name>

# Convert + qmd collection add/embed
ytqmd ingest --collection <name>
```

Collection names and paths live in `~/.config/ytqmd/config.toml`. List them with `ytqmd list`.

## Retrieval

Collections are usually **excluded** from default qmd queries. Always pass `-c`.

```bash
ytqmd query --collection <name> "<search>" --n 5
qmd query "<search>" -c <name> -n 5
qmd query "<search>" -c <name> -n 5 --no-rerank   # faster, no LLM rerank
qmd search "<keyword>" -c <name> -n 5             # BM25 only
```

Then fetch full sources with `qmd get 'qmd://<collection>/<videoid>.md:<line>:<count>'`.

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
