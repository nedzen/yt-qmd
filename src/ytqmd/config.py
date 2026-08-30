"""Configuration loading, path resolution, and the collection registry.

The config file (~/.config/ytqmd/config.toml) is the single source of truth for
which collections exist, their descriptions, and where their data lives. The skill's
collection table is generated from this registry, so it can never drift.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

try:  # Python 3.11+
    import tomllib as _toml
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    import tomli as _toml  # type: ignore

try:
    import tomli_w as _toml_w
except ModuleNotFoundError:
    import tomli_w  # type: ignore

HERE = Path(__file__).resolve().parent
# src/ytqmd/config.py → repo root is two parents in a checkout
REPO_ROOT = HERE.parent.parent
TEMPLATE_PATH = REPO_ROOT / "examples" / "config.example.toml"
PACKAGED_TEMPLATE = HERE / "config.example.toml"

def _default_config_path() -> Path:
    """Repo-local config.toml wins; falls back to ~/.config/ytqmd/config.toml."""
    here = Path(__file__).resolve().parent.parent.parent  # src/ytqmd -> repo root
    local = here / "config.toml"
    if local.exists():
        return local
    return Path.home() / ".config" / "ytqmd" / "config.toml"

DEFAULT_CONFIG_DIR = Path.home() / ".config" / "ytqmd"
DEFAULT_CONFIG_PATH = _default_config_path()


def template_path() -> Path:
    """Resolve the example config shipped with the repo or the package."""
    for candidate in (TEMPLATE_PATH, PACKAGED_TEMPLATE):
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        "config.example.toml not found. Copy the example from the yt-qmd repo."
    )


class Collection:
    """A single indexed collection and where its data lives."""

    def __init__(self, name: str, raw: Dict[str, Any]):
        self.name = name
        self.description = str(raw.get("description", "")).strip()
        self.path = str(raw.get("path", "")).strip()
        try:
            self.videos = int(raw.get("videos", 0))
        except (TypeError, ValueError):
            self.videos = 0
        self.exclude = bool(raw.get("exclude", True))
        self.channel_name = str(raw.get("channel_name", "")).strip()
        self.channel_id = str(raw.get("channel_id", "")).strip()
        self.channel_url = str(raw.get("channel_url", "")).strip()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "path": self.path,
            "videos": self.videos,
            "exclude": self.exclude,
            "channel_name": self.channel_name,
            "channel_id": self.channel_id,
            "channel_url": self.channel_url,
        }

    def __repr__(self) -> str:  # pragma: no cover - debug only
        return f"Collection(name={self.name!r}, videos={self.videos})"


class Config:
    """Loads, validates, and persists the yt-qmd configuration."""

    def __init__(self, path: Optional[str] = None):
        self.path = Path(path).expanduser() if path else DEFAULT_CONFIG_PATH
        self.data: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        if self.path.exists():
            with open(self.path, "rb") as fh:
                return _toml.load(fh)
        return {}

    # -- registry ---------------------------------------------------------
    def collections(self) -> List[Collection]:
        raw = self.data.get("collections", {})
        return [Collection(name, raw[name]) for name in raw]

    def get(self, name: str) -> Optional[Collection]:
        for c in self.collections():
            if c.name == name:
                return c
        return None

    def find_by_channel_id(self, channel_id: str) -> Optional[Collection]:
        cid = (channel_id or "").strip()
        if not cid:
            return None
        for c in self.collections():
            if c.channel_id == cid:
                return c
        return None

    def set_collection(
        self,
        name: str,
        *,
        description="",
        path="",
        videos=0,
        exclude=True,
        channel_name="",
        channel_id="",
        channel_url="",
    ) -> None:
        self.data.setdefault("collections", {})[name] = {
            "name": name,
            "description": description,
            "path": path,
            "videos": int(videos),
            "exclude": bool(exclude),
            "channel_name": channel_name,
            "channel_id": channel_id,
            "channel_url": channel_url,
        }

    def remove_collection(self, name: str) -> None:
        self.data.setdefault("collections", {}).pop(name, None)

    def set_context(self, name: str, text: str, *, overwrite: bool = False) -> None:
        ctx = self.data.setdefault("context", {})
        if not overwrite and str(ctx.get(name, "")).strip():
            return
        ctx[name] = text

    def set_videos(self, name: str, videos: int) -> None:
        coll = self.get(name)
        if coll is None:
            raise KeyError(f"no collection named {name!r}")
        self.set_collection(
            name,
            description=coll.description,
            path=coll.path,
            videos=int(videos),
            exclude=coll.exclude,
            channel_name=coll.channel_name,
            channel_id=coll.channel_id,
            channel_url=coll.channel_url,
        )

    def list(self) -> List[Dict[str, Any]]:
        return [c.to_dict() for c in self.collections()]

    # -- paths ------------------------------------------------------------
    def data_root(self) -> Path:
        root = self.data.get("data_root", "~/projects/business-intelligence")
        return Path(root).expanduser()

    def md_root(self) -> Path:
        """Where converted markdown lands. Defaults to data_root; set `md_root`
        to keep generated markdown outside the repo (e.g. a dump folder)."""
        root = self.data.get("md_root") or self.data.get("data_root", "~/projects/business-intelligence")
        return Path(root).expanduser()

    def collection_dir(self, name: str) -> Path:
        coll = self.get(name)
        if coll is None:
            raise KeyError(f"no collection named {name!r}")
        root = self.data_root()
        return root / coll.path if coll.path else root

    def markdown_dir(self, name: str) -> Path:
        """Converted markdown folder (`md_root` / collection `path`)."""
        coll = self.get(name)
        if coll is None:
            raise KeyError(f"no collection named {name!r}")
        return self.md_root() / coll.path if coll.path else self.md_root()

    def indexed_md_count(self, name: str) -> int:
        """How many `*.md` files Hermes can search for this collection."""
        folder = self.markdown_dir(name)
        if not folder.is_dir():
            return 0
        return sum(1 for p in folder.glob("*.md") if p.is_file())

    # -- persistence ------------------------------------------------------
    def save(self) -> None:
        self.data.setdefault("fetch", {})
        self.data.setdefault("qmd", {})
        self.data.setdefault("collections", {})
        self.data.setdefault("context", {})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "wb") as fh:
            _toml_w.dump(self.data, fh)

    def load_context(self, name: str) -> str:
        return str(self.data.get("context", {}).get(name, "")).strip()


def load(path: Optional[str] = None) -> Config:
    return Config(path)


def init(path: Optional[str] = None, force: bool = False) -> Path:
    """Write the config from the template. Returns the path written."""
    cfg = Config(path)
    if cfg.path.exists() and not force:
        raise FileExistsError(
            f"{cfg.path} already exists (pass force=True or `ytqmd init --force` to overwrite)"
        )
    with open(template_path(), "rb") as fh:
        cfg.data = _toml.load(fh)
    cfg.save()
    return cfg.path


if __name__ == "__main__":  # pragma: no cover
    import json
    cfg = load()
    print(json.dumps({"data_root": str(cfg.data_root()),
                      "collections": cfg.list()}, indent=2, default=str))
