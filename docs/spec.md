# yt-qmd product spec

This is the product contract for yt-qmd: a CLI plus a Hermes / agent skill.

The tool has **two user-facing jobs**:

1. **Add data** — the user drops a YouTube URL (channel or single video).
2. **Retrieve data** — the user (or the skill) asks what was said in those transcripts.

This document specifies add-data **step 0 (register)** and **step 1 (fetch)**, **retrieval** (hybrid query + result schema), and the **metrics sidecar** (SQLite). Convert/ingest mechanics stay as implemented unless noted.

---

## 1. Mental model

The **channel is the atomic unit**. A collection is one YouTube channel’s transcripts, not one video.

| Input | What happens |
|---|---|
| Channel or playlist URL | Resolve that channel. Create or reuse its collection. |
| Single video URL | Resolve the **channel of that video**. Create or reuse that channel’s collection. The video belongs there; it never becomes its own collection. |

The user does not choose a collection name in the happy path. The tool derives a stable collection from the channel.

`config.toml` is the **single source of truth** for which collections exist. The Hermes skill’s collection table is a **generated snapshot** of that file. After the add-data pipeline finishes, the tool **must** regenerate that snapshot (`install-skill`) so Hermes cannot drift. `ytqmd install-skill` remains available as a standalone command for other agents / custom `--target`.

Corpus files (VTT, markdown) are **not** in this git repo. They live under `data_root` / `md_root`.

---

## 2. Add-data pipeline (gated)

From the user’s point of view, adding data starts with a URL. It is **not** one unattended command through to qmd.

The **skill must stop and talk to the user** at the gates below. The CLI still does one mechanical job per invocation.

| Step | Name | Outcome | Gate |
|---|---|---|---|
| **0** | **Register** | Channel resolved. Collection exists. `config.toml` complete. Folders exist. | None. |
| **1** | **Fetch** | Captions (VTT) for the **chosen scope** land in `transcripts/`. `video_index.txt` merged (not replaced). `videos` = count of ids that have an English VTT. A **fetch report** lists ready vs missing. | **Before** a channel/playlist fetch: all vs year vs date window vs newest N. **After** fetch: what to do about missing captions. Convert/ingest do **not** run in this step. |
| 2 | Convert | VTT → markdown in `transcripts_md/`. Only videos that have a VTT. | After the user accepts the fetch report (or supplies drop-in VTTs). |
| 3 | Ingest | Markdown registered and embedded in qmd as `-c <name>`. | After convert. |
| 4 | Skill refresh | Regenerate installed `SKILL.md` from the updated config. | After ingest, as the last step of a completed add run. |

Audio download and Whisper/MacWhisper are **not** part of step 1. Missing captions stay missing until the user skips them or drops `{id}.en.vtt` into `transcripts/`.

---

## 3. Step 0 — Register

### 3.1 Input

- A YouTube URL: video, short, `@handle`, `/channel/…`, `/c/…`, `/user/…`, or playlist.
- Optional override: collection slug (`--into`), for the rare case the derived name is wrong.
- Optional explicit `--collection` only as an escape hatch for a **pre-existing** collection. It must not skip channel resolution when the collection does not exist.

### 3.2 Resolution

One metadata lookup (yt-dlp, no download) must return:

| Field | Meaning |
|---|---|
| `channel_name` | Display name as YouTube reports it (e.g. `Greg Isenberg`). |
| `channel_id` | Stable YouTube channel id (`UC…`). **Identity key.** |
| `channel_url` | Canonical channel URL. Prefer `channel_url`, else `uploader_url`, else `https://www.youtube.com/channel/<channel_id>`. |

If `channel_name` or `channel_id` is missing, **fail**. Do not write a collection named `na`, `unnamed-channel`, or similar.

### 3.3 Matching an existing collection

Order of match:

1. **`channel_id`** against any existing collection’s `channel_id`.
2. Else **slug** (`--into` if given, otherwise `slugify(channel_name)`).

If (1) hits, reuse that collection even if the display name or slug would have changed. Do not create a second collection for the same channel.

If (2) hits a collection with a **different** `channel_id`, fail with a clear error (slug collision). Do not overwrite.

### 3.4 Slug

`slugify(channel_name)`:

- lowercase
- keep `[a-z0-9]`
- replace any other run of characters with a single `-`
- strip leading/trailing `-`
- if the result is empty, **fail** (do not invent `unnamed-channel`)

Example: `Greg Isenberg` → `greg-isenberg`.

### 3.5 Directories (created in step 0)

Canonical on-disk layout (the only layout for new collections):

```
<data_root>/channels/<slug>/
  transcripts/           # raw *.vtt (empty until step 1)
  video_index.txt        # may be created empty or on first fetch
<md_root>/channels/<slug>/
  transcripts_md/        # converted *.md (empty until step 2)
```

`md_root` defaults to `data_root` when unset.

`config` `path` always points at the **markdown** folder, relative to `md_root`:

```
channels/<slug>/transcripts_md
```

Legacy flat paths (`example/transcripts_md` without `channels/`) may exist in old configs. Step 0 must not create new ones.

### 3.6 Success criteria (definition of done for step 0)

After a successful register:

1. `[collections.<slug>]` exists with **all required collection fields** (section 4.2).
2. `[context.<slug>]` exists with a non-empty string (section 4.3).
3. No collection identity fields live under the wrong table (context strings never inside `[collections.*]`).
4. Directories in 3.5 exist.
5. The operation is **idempotent**: running it again for the same channel does not duplicate blocks or wipe a hand-edited `description` / `context` (section 3.7).
6. On failure, `config.toml` is unchanged (no partial `na` collections).

Step 0 does **not** require: VTT files, markdown files, or a qmd index.

### 3.7 Idempotent updates vs preserve

On first create, write generated `description` and `context`.

On reuse (matched by `channel_id` or slug):

- **Always refresh** identity fields that come from YouTube: `channel_name`, `channel_id`, `channel_url`.
- **Do not overwrite** `description` or `context` if they already exist and are non-empty (user or agent may have improved them).
- **Do not reset** `videos` or `exclude`.

---

## 3.8 Step 1 — Fetch captions

Register (step 0) may run in the same `ytqmd fetch` invocation when the collection is new. Fetch itself **stops**. It does not convert, ingest, fetch audio, or transcribe.

### 3.8.1 Inputs

- A YouTube URL (video, channel, playlist). Channel URLs are auto-detected (`@`, `/channel/`, `/c/`, `/user/`, `/playlist`, `list=`). `--channel` forces playlist mode.
- Optional `--collection` if the collection already exists.

**Single video:** no scope flags. Fetch that id’s English VTT (or report it missing).

**Channel or playlist:** a **scope is required**. The skill must ask the user before calling fetch:

| Flag | Meaning |
|---|---|
| `--all` | Every video in the listing. |
| `--year YYYY` | Calendar year of `upload_date` (e.g. `--year 2026`). |
| `--after DATE` / `--before DATE` | Inclusive window (`YYYY-MM-DD` or `YYYYMMDD`). |
| `--limit N` | At most N videos in listing order (YouTube tabs are usually newest first). |

Flags combine: `--year 2026 --limit 20` is the 20 newest 2026 videos in the listing. If none of these are present on a channel URL, the CLI errors (so the agent cannot silently scrape 500 videos).

Unknown `upload_date` (`NA`) is **excluded** when any date filter is set, unless a follow-up metadata call fills the date (YouTube `--flat-playlist` listings often omit dates). Channel tabs are treated as newest-first: once a dated video is **before** the window, remaining listed ids are excluded without fetching.

### 3.8.2 Behaviour

- Skip ids that already have an English VTT.
- Merge into `video_index.txt` (append-if-missing). **Do not** rewrite the index from only this scope (that would drop older videos).
- Set `videos` to the number of distinct ids in `transcripts/` with an English VTT (not `*-orig.vtt`).
- Do not download audio. Do not call Whisper.

### 3.8.3 Fetch report (required)

After fetch, print a report (human text; `--json` for the object):

- `collection`, `scope`
- `listed`, `excluded` (out of date/limit scope)
- `skipped` (already had VTT), `fetched` (new VTT), `missing` (in scope, no VTT)
- each missing row: `id`, `title`, `https://youtu.be/{id}`
- `videos` (config count)
- explicit line: convert/ingest was **not** run

Exit 0 if the listing/fetch run completed (including “all missing”). Exit 1 for hard errors (bad scope, unknown collection, resolve failure).

### 3.8.4 After-fetch gate (skill, not CLI)

The agent **must not** run `convert` / `ingest` until the user answers.

If `missing` is empty: ask whether to convert+ingest now.

If `missing` is non-empty, offer:

1. Proceed with Ready only (leave missing out of the corpus).
2. User will drop `{id}.en.vtt` into `<data_root>/channels/<slug>/transcripts/` (same name convert already expects). Then convert.
3. Skip/delete stray audio later if any was added by hand. The CLI does not fetch audio in step 1.

Do not auto-transcribe.

### 3.8.5 Success criteria

1. Scope was explicit for channel URLs.
2. Report matches files on disk.
3. `videos` equals English VTT unique ids.
4. Index was merged, not clobbered.
5. No convert, ingest, skill refresh, or audio download ran as a side effect.

---

## 4. `config.toml` schema

### 4.1 File location

Resolution order:

1. `--config` / `-c` if passed.
2. Repo-local `config.toml` if it exists (dev checkout).
3. `~/.config/ytqmd/config.toml`.

The file is personal. It is not committed. The shipped template is `examples/config.example.toml`.

### 4.2 Global keys

| Key | Required | Meaning |
|---|---|---|
| `data_root` | yes | Root for raw VTT and `video_index.txt`. |
| `md_root` | no | Root for converted markdown. Defaults to `data_root`. |

`[fetch]` and `[qmd]` are reserved for later steps. They are not required for step 0.

### 4.3 Collection table — `[collections.<slug>]`

Every collection **must** have:

| Field | Type | Required after step 0 | Meaning |
|---|---|---|---|
| `name` | string | yes | Same as `<slug>`. Collection id used by CLI and qmd `-c`. |
| `description` | string | yes | Human/agent blurb for the skill table. First-create default: `"<channel_name>: YouTube transcripts."` |
| `path` | string | yes | Markdown dir relative to `md_root`. Always `channels/<slug>/transcripts_md` for new collections. |
| `videos` | integer | yes | Count of videos **in this collection** that have an English VTT (not YouTube channel total). `0` is valid at step 0. Updated at the end of step 1. |
| `exclude` | bool | yes | Default `true`. Excluded collections are only queried with explicit `-c` / `--collection`. |
| `channel_name` | string | yes | YouTube display name. |
| `channel_id` | string | yes | Stable `UC…` id. Identity key. |
| `channel_url` | string | yes | Canonical channel URL. |

`name` is duplicated as the table key (`[collections.<slug>]`) and as a field so the block is self-describing when copied.

**Forbidden inside a collection table:** context / blurb keys for other collections (e.g. `starterstory = "..."` under `[collections.alex-hormozi]`). Those belong only in `[context]`.

### 4.4 Context table — `[context]`

| Key | Value |
|---|---|
| `<slug>` | Short retrieval hint for qmd query expansion and the skill. |

Required: one key per collection, non-empty.

First-create default: same sentence as `description`, or `"Transcripts from <channel_name>."`

This text is what `ytqmd ingest` later passes to `qmd context add`. It must be loadable via `config.load_context(slug)`.

### 4.5 Canonical example (one collection after step 0)

```toml
data_root = "~/yt-qmd-corpus"
md_root = "~/yt-qmd-corpus"

[collections.greg-isenberg]
name = "greg-isenberg"
description = "Greg Isenberg: YouTube transcripts."
path = "channels/greg-isenberg/transcripts_md"
videos = 0
exclude = true
channel_name = "Greg Isenberg"
channel_id = "UCXazgXDIYyWH-yXLAkcrFxw"
channel_url = "https://www.youtube.com/channel/UCXazgXDIYyWH-yXLAkcrFxw"

[context]
greg-isenberg = "Greg Isenberg: YouTube transcripts."
```

(`channel_id` / `channel_url` in this example are illustrative.)

---

## 5. Hermes skill

The skill is generated from config. After step 0, `ytqmd install-skill` must be able to list each **searchable** collection:

- collection `name`
- `description`
- **indexed** — count of `*.md` files under `md_root` / `path` (what qmd can search)
- `path`
- exclude flag

Do **not** list collections with zero markdown files (registered but not converted/ingested yet). `config.toml` `videos` remains the English-VTT count from fetch; the skill table uses indexed markdown so Hermes is not told a stale fetch-window number.

Identity fields (`channel_id`, `channel_url`) do not need to appear in `SKILL.md`, but they must be in config so register stays correct.

Generated skill order: **retrieval first**, then collections, then add-data gates. A research turn must not require reading fetch-scope rules before the query commands.

### 5.1 Skill refresh (step 4)

Run after **ingest** (step 3), not after fetch. Fetch must not refresh the skill.

When convert+ingest completes, regenerate the installed skill from config in that ingest process (or immediately after). Do not ask the user to run `ytqmd install-skill`.

If refresh fails: non-zero exit, do not roll back captions or qmd. Retry with `ytqmd install-skill`.

Standalone `ytqmd install-skill` stays for first-time setup, `--target`, and retry.

### 5.2 Skill gates for add-data

The generated `SKILL.md` must tell the agent to:

1. On a **channel** URL, ask all vs year vs date window vs newest N **before** `ytqmd fetch`.
2. Pass the matching scope flags. Never fetch a channel without a scope.
3. After fetch, quote the report. Do not convert/ingest until the user answers.
4. Never auto-run audio→transcript. Drop-in path is `transcripts/{id}.en.vtt`.

### 5.3 Retrieval (skill)

This is **hybrid search** via one qmd **structured query document**, then `qmd get` for evidence. The agent does **not** pick a single method. **Default: fill `intent`, `lex`, `vec`, and `hyde`.** Use lex-only / `qmd search '"…"'` when the user needs an exact phrase. Omit `hyde` only if a hypothetical chunk cannot be written honestly.

| Field | Role |
|---|---|
| `lex` | BM25 (names, titles, rare tokens, quoted phrases). |
| `vec` | Embed this paraphrase; nearest real chunks. |
| `hyde` | HyDE: embed a **hypothetical transcript paragraph** that would answer the question; nearest real chunks. |
| `intent` | What to find **and avoid**. Not a fourth index; steers expansion/rerank. |

**Rerank** is **on** unless `--no-rerank`. It reranks hybrid candidates; it is not another index.

**Evidence is raw.** `qmd get` returns markdown transcript windows (ASR errors included). Do not invent what was said. Auto-captions mangle names; infer the likely proper noun in prose, but keep the verbatim line in YAML.

Cite the nearest `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` **above** the quote (the last marker with a line number **less than** the quote). Never use a later marker. Copy `?t=` from that marker only.

Example: quote at line 178, markers at 169 (`00:05:35 ?t=335`) and 210 (`00:06:58 ?t=418`) → use `00:05:35` / `?t=335`.

**Modes**

- **Evidence** (default when the user wants quotes / “what did they say”): lead with verbatim `qmd get` lines, then YAML.
- **Briefing** (user wants to grasp a topic): synthesis is allowed **after** `qmd get`. YAML still required, with verbatim quotes.

Do not pipe query output through `head` / `tail`. Search snippets are short on purpose; **always** `qmd get` the top hit and every other hit whose title clearly matches before answering. Default get window is 40 lines; expand if the idea spans further.

After hits, join **sidecar** metrics by `video_id` (`ytqmd meta`). qmd does not read the sidecar.

### 5.4 Result schema (user-facing)

Every retrieval answer that uses qmd must include (YAML or equivalent markdown):

```yaml
search:
  collection: <slug>
  methods: [lex, vec, hyde]   # fields actually sent
  rerank: true
  intent: "..."

results:
  - video_id: <exact id>
    title: "..."
    deep_link: "https://youtu.be/<id>?t=<sec>"
    timestamp: "HH:MM:SS"
    qmd_ref: "qmd://<slug>/<id>.md:<line>:40"
    quote: "verbatim lines..."
    views: null    # from sidecar; null if missing
    likes: null
    comments: null # count, not threads
```

`methods` is what was queried, not which scorer won a row. Lead with one line: e.g. `Hybrid search (lex + vec + hyde), rerank on.`

`results` is a **result set**, not a trophy. Include the top hit plus every other video you opened with `qmd get` (typically 2–3). One YAML row is only correct when a single video was retrieved.

---

## 9. Metrics sidecar (SQLite)

**Not** qmd’s index. qmd SQLite/vectors are opaque search storage.

Path: `<data_root>/channels/<slug>/meta.sqlite` (gitignored with the corpus).

```sql
CREATE TABLE videos (
  video_id      TEXT PRIMARY KEY,  -- same as markdown stem, case-sensitive
  collection    TEXT NOT NULL,
  title         TEXT,
  description   TEXT,              -- YouTube description
  view_count    INTEGER,
  like_count    INTEGER,           -- NULL if hidden
  comment_count INTEGER,           -- count only
  duration_s    INTEGER,
  upload_date   TEXT,              -- YYYYMMDD
  fetched_at    TEXT NOT NULL      -- ISO-8601 UTC snapshot time
);
```

Filled by `ytqmd enrich --collection <name>` (per-video yt-dlp metadata; no comment threads). Comment **bodies** stay out of scope. Metrics are snapshots (`fetched_at`); refresh by re-running enrich.

Retrieval: qmd for quotes, sidecar for notoriety. Do not put view/like numbers into caption markdown (pollutes BM25). Description may stay only in SQLite for v1.

---

## 10. Convert, ingest, deep links (step 2–4)

**Convert:** English VTT → `{id}.md`; insert `[> HH:MM:SS — https://youtu.be/<id>?t=<sec>]` every 40 caption lines. Title from `video_index.txt`.

**Ingest:** `qmd collection add` on `transcripts_md/`, exclude if configured, `qmd context add` from `[context]`, `qmd embed`. Then **skill refresh** (step 4) in the same `ytqmd ingest` process.

---

## 6. Failures (step 0)

| Situation | Behaviour |
|---|---|
| yt-dlp cannot resolve the URL | Error. No config write. |
| Missing `channel_name` or `channel_id` | Error. No config write. Empty slug. |
| Slug collision with a different `channel_id` | Error. No overwrite. |
| `--collection` names a collection that does not exist | Error. Do not silently create under that name without resolution. |
| User-only `--into` with empty slugify result | Error. |

Never persist a collection whose name is `na`, `NA`, or `unnamed-channel`.

---

## 7. Out of scope for this document

- Fetching audio for missing captions; running Whisper / MacWhisper.
- Scraping comment **threads** (only `comment_count` in the sidecar).
- Migrating legacy collections that lack `channel_id`.
- Storing YouTube channel **total** video count in `config.toml` (that is not `videos`).

---

## 8. Current code vs this spec (gap list)

Step 0–1, sidecar (`ytqmd enrich` / `ytqmd meta`), ingest skill refresh, and retrieve schema in skill text are implemented.

Still open:

- Existing local `config.toml` misplaced `[context]` keys (not auto-migrated).
- Audio / Whisper (section 7).
- Result YAML is a skill contract; `ytqmd query` still prints raw qmd stdout (agent formats the schema).
