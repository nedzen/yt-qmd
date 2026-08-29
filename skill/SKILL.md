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

Do **not** paste the user's sentence into bare `qmd query "..."`. You are a better expander than qmd's built-in model. Author a structured document:

- `intent:` what to find **and what to avoid**
- `lex:` exact terms, titles, names, rare phrases
- `vec:` paraphrase in source-like wording
- `hyde:` the transcript chunk that would answer the question

```bash
qmd query $'intent: Hormozi on constructing a grand slam offer, not gym anecdotes.\nlex: grand slam offer price guarantee risk reversal\nvec: how to make an offer so good people feel stupid saying no\nhyde: A talk where Hormozi walks through value, price, and guarantee.' -c alex-hormozi -n 5

ytqmd query -C alex-hormozi --intent "..." --lex "..." --vec "..." --hyde "..."

qmd search '"grand slam offer"' -c alex-hormozi -n 5   # BM25 for exact phrases
```

Then retrieve a window around each hit (never `sed`/`head`):

```bash
qmd get 'qmd://alex-hormozi/<videoid>.md:<line>:40'
qmd multi-get '#abc123,#def456' --format md
```

Cite `#docid` and line numbers. Use the nearest `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` **above** the quoted lines.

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
