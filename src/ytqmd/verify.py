"""Verify / doctor: scans the corpus for common issues.

Checks:
- VTT vs MD file counts per collection
- Broken deep-link markers (missing video ID in URL)
- Video-ID casing issues (lowercase IDs)
- Orphaned MD files (no corresponding VTT)
- Orphaned VTT files (no corresponding MD)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

TS_RE = re.compile(r"\[> (\d{2}:\d{2}:\d{2}) — https://youtu\.be/(.*?)\?t=(\d+)\]")
LOWERCASE_ID_RE = re.compile(r"youtu\.be/([a-z0-9]{11})")


@dataclass
class Report:
    """Aggregated verification report."""
    vtt_count: int = 0
    md_count: int = 0
    broken_markers: List[str] = field(default_factory=list)
    lowercase_ids: List[str] = field(default_factory=list)
    orphaned_md: List[str] = field(default_factory=list)
    orphaned_vtt: List[str] = field(default_factory=list)
    missing_md: List[str] = field(default_factory=list)

    @property
    def has_issues(self) -> bool:
        return bool(self.broken_markers or self.lowercase_ids or
                    self.orphaned_md or self.orphaned_vtt or self.missing_md)

    def summary(self) -> str:
        lines = [
            f"VTT files: {self.vtt_count}",
            f"MD files:  {self.md_count}",
        ]
        if self.broken_markers:
            lines.append(f"Broken markers: {len(self.broken_markers)}")
        if self.lowercase_ids:
            lines.append(f"Lowercase IDs:  {len(self.lowercase_ids)}")
        if self.orphaned_md:
            lines.append(f"Orphaned MD:    {len(self.orphaned_md)}")
        if self.orphaned_vtt:
            lines.append(f"Orphaned VTT:   {len(self.orphaned_vtt)}")
        if self.missing_md:
            lines.append(f"Missing MD:     {len(self.missing_md)}")
        return "\n".join(lines)


def _scan_md(md_dir: Path) -> Report:
    """Scan a transcripts_md directory for issues."""
    report = Report()
    if not md_dir.exists():
        return report

    md_files = list(md_dir.glob("*.md"))
    report.md_count = len(md_files)

    for md in md_files:
        vid = md.stem
        text = md.read_text(errors="ignore")

        # Check for broken markers (URL without video ID)
        for m in TS_RE.finditer(text):
            url_id = m.group(2)
            if not url_id or url_id == "/":
                report.broken_markers.append(f"{md.name}: broken marker")

        # Check for lowercase video IDs
        for m in LOWERCASE_ID_RE.finditer(text):
            report.lowercase_ids.append(f"{md.name}: lowercase ID {m.group(1)}")

        # Check for orphaned MD (no corresponding VTT) — VTT lang suffix varies (.en, .en-US)
        vtt_dir = md_dir.parent / "transcripts"
        if not list(vtt_dir.glob(f"{vid}.*.vtt")):
            report.orphaned_md.append(md.name)

    # Check for missing MD (VTT exists but no MD)
    vtt_dir = md_dir.parent / "transcripts"
    if vtt_dir.exists():
        vtt_files = sorted({v.name.split(".")[0]: v for v in vtt_dir.glob("*.vtt") if "-orig" not in v.name}.values())
        report.vtt_count = len(vtt_files)
        for vtt in vtt_files:
            vid = vtt.name.split(".")[0]
            if not (md_dir / f"{vid}.md").exists():
                report.missing_md.append(vtt.name)

    return report


def verify_collection(md_dir: Path) -> Report:
    """Scan one collection's transcripts_md dir."""
    return _scan_md(md_dir)


def verify(data_root: Path, collection_name: Optional[str] = None) -> Report:
    """Run verification on a collection or all collections."""
    if collection_name:
        coll_dir = data_root / collection_name
        return _scan_md(coll_dir)

    report = Report()
    for md_dir in sorted(data_root.glob("*/transcripts_md")):
        sub = _scan_md(md_dir)
        if sub.has_issues:
            report.broken_markers.extend(sub.broken_markers)
            report.lowercase_ids.extend(sub.lowercase_ids)
            report.orphaned_md.extend(sub.orphaned_md)
            report.orphaned_vtt.extend(sub.orphaned_vtt)
            report.missing_md.extend(sub.missing_md)
        report.vtt_count += sub.vtt_count
        report.md_count += sub.md_count

    return report


if __name__ == "__main__":  # pragma: no cover
    from ytqmd.config import load
    cfg = load()
    report = verify(cfg.data_root())
    print(report.summary())
