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
    coll = Collection("test", {"name": "test", "description": "desc", "path": "p", "videos": 5, "exclude": False})
    d = coll.to_dict()
    assert d["name"] == "test"
    assert d["exclude"] is False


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
