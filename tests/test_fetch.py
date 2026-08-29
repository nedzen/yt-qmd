"""Tests for fetch helpers (no network)."""
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ytqmd.fetch import (
    VideoInfo,
    find_caption_vtt,
    parse_print_line,
    fetch_single,
    fetch_channel,
    write_index,
    append_index,
    _yt_dlp,
)


def test_parse_print_4field():
    info = parse_print_line("abcDEF12345|20260828|12:34|A Title With | pipes")
    assert info is not None
    assert info.video_id == "abcDEF12345"
    assert info.title == "A Title With | pipes"


def test_parse_print_2field():
    info = parse_print_line("abcDEF12345|Just a title")
    assert info.video_id == "abcDEF12345"
    assert info.title == "Just a title"
    assert info.upload_date == "NA"


def test_parse_print_bare_id():
    info = parse_print_line("jNQXAC9IVRw")
    assert info is not None
    assert info.video_id == "jNQXAC9IVRw"


def test_parse_print_ignores_noise():
    assert parse_print_line("WARNING: something") is None
    assert parse_print_line("") is None


def test_find_caption_prefers_en(tmp_path):
    vid = "8kM-JcKpcDs"
    (tmp_path / f"{vid}.en-orig.vtt").write_text("orig")
    (tmp_path / f"{vid}.en-US.vtt").write_text("us")
    (tmp_path / f"{vid}.en.vtt").write_text("en")
    found = find_caption_vtt(tmp_path, vid)
    assert found is not None
    assert found.name == f"{vid}.en.vtt"


def test_find_caption_falls_back_to_en_us(tmp_path):
    vid = "abc"
    (tmp_path / f"{vid}.en-orig.vtt").write_text("orig")
    (tmp_path / f"{vid}.en-US.vtt").write_text("us")
    found = find_caption_vtt(tmp_path, vid)
    assert found.name == f"{vid}.en-US.vtt"


def test_write_index_channel(tmp_path):
    path = tmp_path / "video_index.txt"
    write_index(path, [VideoInfo("id1", "20260101", "1:00", "T")], index_format="channel")
    assert path.read_text() == "id1|20260101|1:00|T\n"


def test_append_index_skips_duplicate(tmp_path):
    path = tmp_path / "video_index.txt"
    info = VideoInfo("id1", "20260101", "1:00", "T")
    append_index(path, info)
    append_index(path, info)
    assert path.read_text().count("id1") == 1


def test_yt_dlp_does_not_double_binary(monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("subprocess.run", fake_run)
    _yt_dlp(["--version"])
    assert seen["cmd"][0] == "yt-dlp"
    assert seen["cmd"][1] != "yt-dlp"
    assert seen["cmd"] == ["yt-dlp", "--version"]


def test_fetch_single_writes_vtt_even_if_exit_1(monkeypatch, tmp_path):
    calls = []

    def fake_yt_dlp(args, **kwargs):
        calls.append(list(args))
        vid = "jNQXAC9IVRw"
        if "--write-auto-subs" in args:
            (tmp_path / f"{vid}.en.vtt").write_text("WEBVTT\n")
            return SimpleNamespace(returncode=1, stdout="", stderr="HTTP Error 429")
        return SimpleNamespace(
            returncode=0,
            stdout=f"{vid}|20050423|0:19|Me at the zoo\n",
            stderr="",
        )

    monkeypatch.setattr("ytqmd.fetch._yt_dlp", fake_yt_dlp)
    info = fetch_single("https://youtu.be/jNQXAC9IVRw", tmp_path)
    assert info is not None
    assert info.video_id == "jNQXAC9IVRw"
    assert info.title == "Me at the zoo"
    assert calls[0][0] != "yt-dlp"
    assert "--write-auto-subs" in calls[0]
    assert "youtube:player_client=android,web" in calls[0]


def test_fetch_channel_uses_out_dir_as_transcripts(monkeypatch, tmp_path):
    """Channel fetch must not nest transcripts/transcripts/."""
    calls = []

    def fake_yt_dlp(args, **kwargs):
        calls.append(list(args))
        if "--flat-playlist" in args:
            return SimpleNamespace(
                returncode=0,
                stdout="abcDEF12345|Hello\n",
                stderr="",
            )
        (tmp_path / "abcDEF12345.en.vtt").write_text("WEBVTT\n")
        return SimpleNamespace(
            returncode=0,
            stdout="abcDEF12345|20260101|1:00|Hello\n",
            stderr="",
        )

    monkeypatch.setattr("ytqmd.fetch._yt_dlp", fake_yt_dlp)
    monkeypatch.setattr("ytqmd.fetch.time.sleep", lambda *_: None)
    results = fetch_channel("https://www.youtube.com/@example/videos", tmp_path, sleep_seconds=0)
    assert len(results) == 1
    assert results[0].video_id == "abcDEF12345"
    assert (tmp_path / "abcDEF12345.en.vtt").exists()
    assert not (tmp_path / "transcripts").exists()
