"""qmd collection management.

Wraps the qmd CLI (2.8+) to add collections, set context, embed transcripts,
and query. Command shapes match `qmd collection --help` / `qmd query --help`.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence


class QmdNotFound(RuntimeError):
    """Raised when the qmd binary is not on PATH."""


def _qmd(args: Sequence[str], **kwargs) -> subprocess.CompletedProcess:
    """Run qmd CLI and return the completed process."""
    if shutil.which("qmd") is None:
        raise QmdNotFound(
            "qmd CLI not found on PATH. Install: `npm install -g @tobilu/qmd` "
            "(https://github.com/tobi/qmd)."
        )
    cmd = ["qmd", *args]
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def add_collection(name: str, path: str, description: str = "") -> subprocess.CompletedProcess:
    """Register a folder of markdown transcripts as a qmd collection."""
    return _qmd(["collection", "add", path, "--name", name, "--mask", "**/*.md"])


def exclude_collection(name: str) -> subprocess.CompletedProcess:
    """Exclude a collection from default (unscoped) queries."""
    return _qmd(["collection", "exclude", name])


def include_collection(name: str) -> subprocess.CompletedProcess:
    """Include a collection in default queries."""
    return _qmd(["collection", "include", name])


def exclude_video(name: str, video_id: str) -> subprocess.CompletedProcess:
    """Deprecated alias: qmd excludes collections, not individual videos.

    Kept so older call sites do not crash. Prefer exclude_collection().
    """
    return exclude_collection(name)


def include_video(name: str, video_id: str) -> subprocess.CompletedProcess:
    """Deprecated alias of include_collection()."""
    return include_collection(name)


def set_context(name: str, description: str, path: Optional[str] = None) -> subprocess.CompletedProcess:
    """Attach a human-written summary used for query expansion.

    qmd 2.8: `qmd context add qmd://<collection> "text"`
    """
    target = f"qmd://{name}"
    return _qmd(["context", "add", target, description])


def embed_collection(name: str, path: str = "") -> subprocess.CompletedProcess:
    """Refresh vector embeddings for a collection."""
    return _qmd(["embed", "-c", name])


def status(name: str) -> str:
    """Return `qmd collection show` output."""
    result = _qmd(["collection", "show", name])
    return (result.stdout or result.stderr).strip()


def list_collections() -> List[str]:
    """List registered collection names (best-effort parse of `qmd collection list`)."""
    result = _qmd(["collection", "list"])
    if result.returncode != 0:
        return []
    names: List[str] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("Collections") or line.startswith("Pattern") or line.startswith("Files") or line.startswith("Updated") or line.startswith("Context"):
            continue
        # `name (qmd://name/) [excluded]`
        token = line.split()[0] if line else ""
        if token and not token.startswith("qmd://") and "(" not in token:
            names.append(token)
    return names


def structured_query(
    intent: str = "",
    lex: str = "",
    vec: str = "",
    hyde: str = "",
) -> str:
    """Build a qmd 2.x query document. Agents should author these fields, not the expander."""
    lines: List[str] = []
    if intent:
        lines.append(f"intent: {intent}")
    if lex:
        lines.append(f"lex: {lex}")
    if vec:
        lines.append(f"vec: {vec}")
    if hyde:
        lines.append(f"hyde: {hyde}")
    return "\n".join(lines)


def query(
    name: str,
    query_text: str,
    n: int = 10,
    no_rerank: bool = False,
    explain: bool = False,
    fmt: str = "",
    intent: str = "",
    lex: str = "",
    vec: str = "",
    hyde: str = "",
) -> str:
    """Hybrid query one collection. Prefer a structured document over a bare string."""
    raw = (query_text or "").strip()
    structured = bool(intent or lex or vec or hyde)
    already_doc = raw.startswith("intent:") or raw.startswith("lex:") or "\nvec:" in raw
    if structured:
        doc = structured_query(
            intent=intent or ("" if already_doc else raw),
            lex=lex,
            vec=vec or ("" if already_doc or intent else raw),
            hyde=hyde,
        )
    else:
        doc = raw
    args: List[str] = ["query", doc, "-c", name, "-n", str(n)]
    if no_rerank:
        args.append("--no-rerank")
    if explain:
        args.append("--explain")
    if fmt:
        args.extend(["--format", fmt])
    result = _qmd(args)
    if result.returncode != 0:
        return (result.stderr or result.stdout or "qmd query failed").strip()
    return result.stdout


def ingest_collection(
    name: str,
    path: str,
    description: str,
    context: Optional[str] = None,
    exclude: bool = True,
) -> Dict[str, str]:
    """Full ingest pipeline: add collection, optional exclude, context, embed."""
    steps: Dict[str, str] = {}

    add_result = add_collection(name, path, description)
    steps["add"] = "ok" if add_result.returncode == 0 else f"failed: {add_result.stderr}"

    if exclude:
        ex = exclude_collection(name)
        steps["exclude"] = "ok" if ex.returncode == 0 else f"failed: {ex.stderr}"

    if context:
        ctx_result = set_context(name, context, path=path)
        steps["context"] = "ok" if ctx_result.returncode == 0 else f"failed: {ctx_result.stderr}"

    embed_result = embed_collection(name, path)
    steps["embed"] = "ok" if embed_result.returncode == 0 else f"failed: {embed_result.stderr}"

    return steps


if __name__ == "__main__":  # pragma: no cover
    import sys
    name = sys.argv[1] if len(sys.argv) > 1 else "default"
    print(status(name))
