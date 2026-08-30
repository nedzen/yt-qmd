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

## 4. Where state lives

- `config.toml` may sit at the repo root for local dev (auto-detected; otherwise `~/.config/ytqmd/config.toml`).
- qmd’s index, vectors, and models use the **normal user cache** (`qmd` on `PATH` from `npm install -g @tobilu/qmd`). Do not keep a qmd cache inside this clone.
- Corpus (VTT, markdown, `meta.sqlite`) lives under `data_root` / `md_root` and is not part of the git repo.
