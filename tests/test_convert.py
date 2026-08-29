"""Tests for convert.py — golden-fixture and unit tests."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ytqmd.convert import (
    render_markdown,
    convert,
    read_index,
    CHUNK_SIZE,
    TS_RE,
    TAG_RE,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


# ── Golden-fixture test ──────────────────────────────────────────────
def test_golden_root_format():
    """convert.py output must match the hand-written expected output."""
    vtt = FIXTURES / "test_video.en.vtt"
    index = FIXTURES / "video_index_root.txt"
    expected = (FIXTURES / "expected_root.md").read_text()

    result = render_markdown(vtt, "TESTVID", "TESTVID", index_format="root", index_path=index)
    assert result == expected, (
        f"Expected:\n{expected}\n---\nGot:\n{result}"
    )


def test_golden_channel_format():
    """Same VTT, channel index format."""
    vtt = FIXTURES / "test_video.en.vtt"
    index = FIXTURES / "video_index_channel.txt"

    result = render_markdown(vtt, "TESTVID", "TESTVID", index_format="channel", index_path=index)
    title, date, duration = read_index(index, "TESTVID")
    assert title == "My Test Video Title"
    assert date == "20260828"
    assert duration == "00:25"


def test_convert_writes_file(tmp_path):
    """convert() writes a .md file to the output directory."""
    vtt = FIXTURES / "test_video.en.vtt"
    out_dir = tmp_path / "out"
    index = FIXTURES / "video_index_root.txt"

    out_file = convert(vtt, out_dir, "TESTVID", "TESTVID", index_format="root", index_path=index)
    assert out_file.exists()
    assert out_file.name == "TESTVID.md"
    assert len(out_file.read_text()) > 0


# ── Unit tests ───────────────────────────────────────────────────────
def test_chunk_size():
    assert CHUNK_SIZE == 40


def test_ts_re_matches():
    """TS_RE should match VTT timestamp lines."""
    line = "00:00:00.000 --> 00:00:05.000 align:start position:0%"
    m = TS_RE.match(line)
    assert m is not None
    assert m.group(1) == "00"
    assert m.group(2) == "00"
    assert m.group(3) == "00"


def test_ts_re_no_match():
    """TS_RE should NOT match non-timestamp lines."""
    assert TS_RE.match("Hello world") is None
    assert TS_RE.match("") is None
    assert TS_RE.match("WEBVTT") is None


def test_tag_re_strips():
    """TAG_RE should strip HTML tags."""
    assert TAG_RE.sub("", "<em>bold</em>") == "bold"
    assert TAG_RE.sub("", "before <a href='x'>after</a>") == "before after"


def test_dedupe_consecutive():
    """Deduplication: no consecutive identical lines in output."""
    vtt = FIXTURES / "test_video.en.vtt"
    result = render_markdown(vtt, "TESTVID", "TESTVID", index_format="root")
    # Extract just the text lines (skip markers, blank lines, title)
    text_lines = [l for l in result.splitlines() if l and not l.startswith("[>") and not l.startswith("#")]
    for i in range(len(text_lines) - 1):
        assert text_lines[i] != text_lines[i + 1], f"duplicate at line {i}: {text_lines[i]!r}"


def test_read_index_missing():
    """Missing index file should return (video_id, None, None)."""
    title, date, duration = read_index(Path("/nonexistent"), "VID123")
    assert title == "VID123"
    assert date is None
    assert duration is None


def test_read_index_2field():
    """2-field index: id|title."""
    index = FIXTURES / "video_index_root.txt"
    title, date, duration = read_index(index, "TESTVID")
    assert title == "My Test Video Title"
    assert date is None
    assert duration is None


def test_read_index_4field():
    """4-field index: id|date|duration|title."""
    index = FIXTURES / "video_index_channel.txt"
    title, date, duration = read_index(index, "TESTVID")
    assert title == "My Test Video Title"
    assert date == "20260828"
    assert duration == "00:25"


def test_chunk_marker_every_40_lines():
    """Markers should appear at idx 0, 40, 80, ..."""
    # Build a synthetic VTT with >80 lines
    import tempfile
    lines = ["WEBVTT", ""]
    for i in range(100):
        sec = i * 5
        h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
        lines.append(f"{h:02d}:{m:02d}:{s:02d}.000 --> {h:02d}:{m:02d}:{s:02d}.500 align:start position:0%")
        lines.append(f"Line {i}")
    vtt_content = "\n".join(lines)

    with tempfile.NamedTemporaryFile(mode="w", suffix=".en.vtt", delete=False) as f:
        f.write(vtt_content)
        f.flush()
        vtt_path = Path(f.name)

    result = render_markdown(vtt_path, "SYNTH", "Synthetic", index_format="root")
    marker_count = result.count("[>")
    # Should have markers at idx 0, 40, 80 → 3 markers
    assert marker_count == 3, f"Expected 3 markers, got {marker_count}"
    vtt_path.unlink()
