"""Step 0: resolve channel and register a complete collection (no network)."""
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ytqmd.config import Config
from ytqmd.fetch import ensure_collection, resolve_channel, slugify


GREG = "Greg Isenberg|UCXazgXDIYyWH-yXLAkcrFxw|https://www.youtube.com/@GregIsenberg|https://www.youtube.com/channel/UCXazgXDIYyWH-yXLAkcrFxw"
URL = "https://youtu.be/abcdefghijk"


def _cfg(tmp_path):
    path = tmp_path / "config.toml"
    cfg = Config(str(path))
    cfg.data["data_root"] = str(tmp_path / "data")
    cfg.data["md_root"] = str(tmp_path / "md")
    return cfg


def _yt_stdout(monkeypatch, stdout, returncode=0, stderr=""):
    monkeypatch.setattr(
        "ytqmd.fetch._yt_dlp",
        lambda *a, **k: SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr),
    )


def test_slugify_greg():
    assert slugify("Greg Isenberg") == "greg-isenberg"


def test_slugify_empty_punctuation():
    assert slugify("!!!") == ""


def test_resolve_requires_channel_id(monkeypatch):
    _yt_stdout(monkeypatch, "Greg Isenberg||https://x|https://x\n")
    try:
        resolve_channel(URL)
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "identity" in str(e)


def test_resolve_rejects_na(monkeypatch):
    _yt_stdout(monkeypatch, "NA|NA||\n")
    try:
        resolve_channel(URL)
        assert False, "expected RuntimeError"
    except RuntimeError:
        pass


def test_register_writes_full_block(monkeypatch, tmp_path):
    _yt_stdout(monkeypatch, GREG + "\n")
    cfg = _cfg(tmp_path)
    result = ensure_collection(URL, cfg)
    assert result["slug"] == "greg-isenberg"
    assert result["created"] is True

    cfg2 = Config(str(tmp_path / "config.toml"))
    coll = cfg2.get("greg-isenberg")
    assert coll is not None
    d = coll.to_dict()
    assert d["name"] == "greg-isenberg"
    assert d["description"] == "Greg Isenberg: YouTube transcripts."
    assert d["path"] == "channels/greg-isenberg/transcripts_md"
    assert d["videos"] == 0
    assert d["exclude"] is True
    assert d["channel_name"] == "Greg Isenberg"
    assert d["channel_id"] == "UCXazgXDIYyWH-yXLAkcrFxw"
    assert "youtube.com/channel/UCXazgXDIYyWH-yXLAkcrFxw" in d["channel_url"]
    assert cfg2.load_context("greg-isenberg") == "Greg Isenberg: YouTube transcripts."
    assert (tmp_path / "data/channels/greg-isenberg/transcripts").is_dir()
    assert (tmp_path / "md/channels/greg-isenberg/transcripts_md").is_dir()
    text = (tmp_path / "config.toml").read_text()
    assert "[context]" in text
    assert "greg-isenberg =" in text.split("[context]")[1]


def test_register_idempotent_preserves_blurb(monkeypatch, tmp_path):
    _yt_stdout(monkeypatch, GREG + "\n")
    cfg = _cfg(tmp_path)
    ensure_collection(URL, cfg)
    cfg.set_collection(
        "greg-isenberg",
        description="Hand-written summary.",
        path="channels/greg-isenberg/transcripts_md",
        videos=12,
        exclude=False,
        channel_name="Greg Isenberg",
        channel_id="UCXazgXDIYyWH-yXLAkcrFxw",
        channel_url="https://www.youtube.com/channel/UCXazgXDIYyWH-yXLAkcrFxw",
    )
    cfg.set_context("greg-isenberg", "Custom context.", overwrite=True)
    cfg.save()

    result = ensure_collection(URL, cfg)
    assert result["created"] is False
    coll = cfg.get("greg-isenberg")
    assert coll.description == "Hand-written summary."
    assert coll.videos == 12
    assert coll.exclude is False
    assert cfg.load_context("greg-isenberg") == "Custom context."
    assert coll.channel_name == "Greg Isenberg"


def test_register_matches_channel_id_not_new_slug(monkeypatch, tmp_path):
    _yt_stdout(monkeypatch, GREG + "\n")
    cfg = _cfg(tmp_path)
    cfg.set_collection(
        "old-greg",
        description="Legacy name.",
        path="channels/old-greg/transcripts_md",
        videos=3,
        exclude=True,
        channel_name="Greg",
        channel_id="UCXazgXDIYyWH-yXLAkcrFxw",
        channel_url="https://example.invalid",
    )
    cfg.save()

    result = ensure_collection(URL, cfg)
    assert result["slug"] == "old-greg"
    assert cfg.get("greg-isenberg") is None
    coll = cfg.get("old-greg")
    assert coll.videos == 3
    assert coll.description == "Legacy name."
    assert coll.channel_name == "Greg Isenberg"
    assert coll.channel_url.startswith("https://www.youtube.com/")


def test_register_slug_collision(monkeypatch, tmp_path):
    _yt_stdout(monkeypatch, GREG + "\n")
    cfg = _cfg(tmp_path)
    cfg.set_collection(
        "greg-isenberg",
        description="Someone else.",
        path="channels/greg-isenberg/transcripts_md",
        videos=1,
        exclude=True,
        channel_name="Other",
        channel_id="UCotherchannelid00000000",
        channel_url="https://www.youtube.com/channel/UCotherchannelid00000000",
    )
    cfg.save()
    before = (tmp_path / "config.toml").read_text()
    try:
        ensure_collection(URL, cfg)
        assert False, "expected collision"
    except RuntimeError as e:
        assert "already belongs" in str(e)
    assert (tmp_path / "config.toml").read_text() == before


def test_register_failure_does_not_write_config(monkeypatch, tmp_path):
    _yt_stdout(monkeypatch, "NA|NA||\n")
    cfg = _cfg(tmp_path)
    try:
        ensure_collection(URL, cfg)
        assert False, "expected failure"
    except RuntimeError:
        pass
    assert not (tmp_path / "config.toml").exists()
    assert cfg.get("na") is None
    assert cfg.get("unnamed-channel") is None


def test_register_into_override(monkeypatch, tmp_path):
    _yt_stdout(monkeypatch, GREG + "\n")
    cfg = _cfg(tmp_path)
    result = ensure_collection(URL, cfg, collection_override="custom-slug")
    assert result["slug"] == "custom-slug"
    assert cfg.get("custom-slug").path == "channels/custom-slug/transcripts_md"
