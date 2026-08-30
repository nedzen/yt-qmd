"""Tests for config.py — TOML load/save and registry CRUD."""
from pathlib import Path
import sys, tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ytqmd.config import Config, Collection, load


def test_config_load_save(tmp_path):
    """Config round-trips through save/load."""
    cfg_path = tmp_path / "config.toml"
    cfg = Config(str(cfg_path))
    cfg.set_collection("test", description="Test coll", path="transcripts_md", videos=10, exclude=True)
    cfg.save()

    # Reload
    cfg2 = Config(str(cfg_path))
    colls = cfg2.collections()
    assert len(colls) == 1
    assert colls[0].name == "test"
    assert colls[0].description == "Test coll"
    assert colls[0].videos == 10


def test_config_data_root():
    """data_root() expands ~."""
    cfg = Config()
    root = cfg.data_root()
    assert root.is_absolute() or str(root).startswith("~")


def test_config_get_missing():
    """get() returns None for missing collection."""
    cfg = Config()
    assert cfg.get("nonexistent") is None


def test_config_remove():
    """remove_collection() removes a collection."""
    cfg = Config()
    cfg.set_collection("to_remove", description="r", path="p", videos=1)
    cfg.remove_collection("to_remove")
    assert cfg.get("to_remove") is None


def test_collection_to_dict():
    """Collection.to_dict() returns correct structure."""
    coll = Collection("test", {
        "name": "test",
        "description": "desc",
        "path": "p",
        "videos": 5,
        "exclude": False,
        "channel_name": "Test",
        "channel_id": "UCabc",
        "channel_url": "https://www.youtube.com/channel/UCabc",
    })
    d = coll.to_dict()
    assert d["name"] == "test"
    assert d["exclude"] is False
    assert d["channel_id"] == "UCabc"


def test_find_by_channel_id(tmp_path):
    cfg = Config(str(tmp_path / "config.toml"))
    cfg.set_collection(
        "greg-isenberg",
        description="d",
        path="channels/greg-isenberg/transcripts_md",
        videos=0,
        channel_id="UCXazgXDIYyWH-yXLAkcrFxw",
    )
    found = cfg.find_by_channel_id("UCXazgXDIYyWH-yXLAkcrFxw")
    assert found is not None
    assert found.name == "greg-isenberg"
    assert cfg.find_by_channel_id("") is None
    assert cfg.find_by_channel_id("UCmissing") is None


def test_config_list(tmp_path):
    """list() returns dicts for all collections."""
    cfg_path = tmp_path / "config.toml"
    cfg = Config(str(cfg_path))
    cfg.set_collection("a", description="A", path="p1", videos=1)
    cfg.set_collection("b", description="B", path="p2", videos=2)
    cfg.save()
    cfg2 = Config(str(cfg_path))
    items = cfg2.list()
    assert len(items) == 2
    names = {i["name"] for i in items}
    assert names == {"a", "b"}


def test_indexed_md_count(tmp_path):
    cfg_path = tmp_path / "config.toml"
    md_root = tmp_path / "md"
    md_dir = md_root / "channels" / "demo" / "transcripts_md"
    md_dir.mkdir(parents=True)
    (md_dir / "aaa.md").write_text("# a\n")
    (md_dir / "bbb.md").write_text("# b\n")
    cfg = Config(str(cfg_path))
    cfg.data["md_root"] = str(md_root)
    cfg.set_collection("demo", path="channels/demo/transcripts_md", videos=99)
    cfg.set_collection("empty", path="channels/empty/transcripts_md", videos=0)
    assert cfg.indexed_md_count("demo") == 2
    assert cfg.indexed_md_count("empty") == 0
