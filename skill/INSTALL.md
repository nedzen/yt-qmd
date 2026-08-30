# Install the yt-qmd skill

## 1. Install the CLI

```bash
git clone https://github.com/nedzen/yt-qmd.git
cd yt-qmd
pip install -e .
```

External tools:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — captions
- [qmd](https://github.com/tobi/qmd) (`npm install -g @tobilu/qmd`) — retrieval

## 2. Config

```bash
ytqmd init
# edit ~/.config/ytqmd/config.toml
#   data_root, [collections.<name>], [context]
```

## 3. Generate SKILL.md from your collections

Hermes (default):

```bash
ytqmd install-skill
# writes ~/.hermes/skills/yt-qmd/SKILL.md
```

Other agents:

```bash
ytqmd install-skill --target ~/.agents/skills/yt-qmd
# or
cp skill/SKILL.md ~/.agents/skills/yt-qmd/SKILL.md
```

The generated file lists **your** collections. The copy in `skill/SKILL.md` is generic and has no personal corpus.

## 4. Keep cache & config inside the repo (optional, local testing)

- `config.toml` lives at the repo root (auto-detected; falls back to `~/.config/ytqmd/config.toml`).
- Run `./qmd <cmd>` — a wrapper that sets `XDG_CACHE_HOME` to `<repo>/.cache`, so the qmd
  index DB, vectors, and downloaded GGUF models all live inside the repo.
  First `./qmd embed` re-downloads models (~2.4GB) into `.cache/qmd/models`.
- `md_root` in `config.toml` can point generated markdown outside the repo (e.g. a dump folder);
  raw VTT + `video_index.txt` under `data_root` are the only state kept after fetching.
