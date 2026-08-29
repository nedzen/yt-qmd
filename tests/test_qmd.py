"""qmd wrapper command construction (no live qmd required)."""
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import ytqmd.qmd as qmd_mod


def test_query_uses_dash_c_and_dash_n(monkeypatch):
    seen = {}

    def fake_qmd(args, **kwargs):
        seen["args"] = list(args)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(qmd_mod, "_qmd", fake_qmd)
    out = qmd_mod.query("demo", "solo AI", n=3, no_rerank=True)
    assert out == "ok"
    assert seen["args"] == ["query", "solo AI", "-c", "demo", "-n", "3", "--no-rerank"]


def test_add_collection_path_then_name(monkeypatch):
    seen = {}

    def fake_qmd(args, **kwargs):
        seen["args"] = list(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(qmd_mod, "_qmd", fake_qmd)
    qmd_mod.add_collection("demo", "/tmp/demo/transcripts_md", "desc")
    assert seen["args"][:3] == ["collection", "add", "/tmp/demo/transcripts_md"]
    assert "--name" in seen["args"]
    assert "demo" in seen["args"]


def test_embed_uses_qmd_embed(monkeypatch):
    seen = {}

    def fake_qmd(args, **kwargs):
        seen["args"] = list(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(qmd_mod, "_qmd", fake_qmd)
    qmd_mod.embed_collection("demo", "/tmp/demo")
    assert seen["args"] == ["embed", "-c", "demo"]
