## Learned User Preferences

- Write product specs first, then align code and tests to the spec.
- Add-data is gated: after fetch, stop and talk to the user; do not auto-run convert → ingest.
- Do not auto-download audio or auto-run Whisper for missing captions; wait for a user decision or drop-in VTT.
- Before a channel fetch, ask for explicit scope (all vs year vs date window vs newest N); do not pull an unbounded channel by default.

## Learned Workspace Facts

- yt-qmd is a CLI plus Hermes skill with two jobs: add YouTube transcripts and retrieve them.
- The channel is the atomic collection unit; a video URL registers that video's channel, never a per-video collection.
- `config.toml` is the collection registry; the skill collection table is a generated snapshot of it.
- Skill refresh (`install-skill`) runs after ingest as the last step of a completed add run, not after register or fetch.
- The product contract lives in `docs/spec.md`.
- Missing captions stay missing until the user skips them or drops `{id}.en.vtt` into `transcripts/`.
- Corpus files (VTT, markdown) are not in this git repo; they live under `data_root` / `md_root`.
