---
name: yt-qmd
description: "Use for YouTube transcript questions. Fetch captions with yt-dlp, convert VTT to markdown, retrieve with qmd (`-c` collection required)."
version: 1.0.0
license: MIT
compatibility: Requires ytqmd CLI, yt-dlp, and qmd (`npm install -g @tobilu/qmd`).
---

# YouTube Transcripts (yt-qmd)

Fetch YouTube captions, convert VTT to markdown with timestamp deep-links, and retrieve them from **qmd** collections.

This skill does **not** ship a transcript library. Each user builds their own corpus.

## When to use

- The user asks what a YouTube creator said, or wants quotes from indexed talks/podcasts.
- The user wants to scrape a video, playlist, or channel into a new transcript collection.
- The user wants to search an existing yt-qmd / qmd collection.

## Retrieval

Always pass `-c` / `--collection`. Fill **intent, lex, vec, and hyde** (not one of them). Rerank on unless `--no-rerank`.

- `lex:` BM25 (names, titles, rare phrases)
- `vec:` paraphrase to embed
- `hyde:` hypothetical transcript paragraph to embed
- `intent:` find/avoid for rerank; not a fourth index

Do **not** pipe query output through `head` or `tail`. Snippets are short; **always** `qmd get` the top hit and every other hit whose title matches before answering. Default window `:40`.

```bash
ytqmd query -C <name> --intent "..." --lex "..." --vec "..." --hyde "..."
qmd get 'qmd://<name>/<videoid>.md:<line>:40'
ytqmd meta -C <name> <videoid>
```

**Timestamp:** nearest `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` **above** the quote (last marker with a smaller line number). Never a later marker. Copy `?t=` from that line.

Example: quote at line 178, markers at 169 (`?t=335`) and 210 (`?t=418`) → use `?t=335`.

ASR mangles names. Infer the proper noun in prose; keep the verbatim caption in YAML.

**Evidence** (quotes / what was said): lead with verbatim `qmd get` lines, then YAML.
**Briefing** (grasp a topic): synthesis is OK **after** `qmd get`. YAML still required.
Do not invent speech. Video ids are case-sensitive.

`results` lists every video you opened (typically 2–3), not only the winner:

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
    quote: "verbatim lines"
    views: null
    likes: null
    comments: null
```

After hits, offer: full transcript of one video, or a refined re-query.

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

Collection names live in `config.toml` (`ytqmd list`). The installed Hermes skill is generated (`ytqmd install-skill`) and lists **indexed** markdown counts, not fetch-window `videos`.

## Verify

```bash
ytqmd verify
```
