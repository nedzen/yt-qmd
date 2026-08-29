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


def test_structured_query_document(monkeypatch):
    seen = {}

    def fake_qmd(args, **kwargs):
        seen["args"] = list(args)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(qmd_mod, "_qmd", fake_qmd)
    qmd_mod.query(
        "demo",
        "",
        n=5,
        intent="Hormozi on pricing, not gyms",
        lex="grand slam offer price",
        vec="how to make an offer too good to refuse",
        hyde="A transcript where Hormozi explains offer construction and pricing.",
    )
    doc = seen["args"][1]
    assert doc.startswith("intent:")
    assert "lex: grand slam offer price" in doc
    assert "hyde:" in doc
    assert seen["args"][2:6] == ["-c", "demo", "-n", "5"]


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
