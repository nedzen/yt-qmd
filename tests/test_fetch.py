"""Tests for fetch helpers (no network)."""
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ytqmd.fetch import (
    VideoInfo,
    find_caption_vtt,
    parse_print_line,
    parse_listing_line,
    fetch_single,
    fetch_channel,
    write_index,
    append_index,
    in_date_scope,
    count_caption_videos,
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
    report = fetch_channel("https://www.youtube.com/@example/videos", tmp_path, sleep_seconds=0)
    assert len(report.fetched) == 1
    assert report.fetched[0].video_id == "abcDEF12345"
    assert (tmp_path / "abcDEF12345.en.vtt").exists()
    assert not (tmp_path / "transcripts").exists()


def test_parse_listing_uses_timestamp_when_date_na():
    info = parse_listing_line("abcDEF12345|NA|1767225600|Hello")
    assert info is not None
    assert info.video_id == "abcDEF12345"
    assert info.upload_date.startswith("202")  # unix 1767225600 is 2026-01-01 UTC-ish
    assert info.title == "Hello"


def test_in_date_scope_year():
    yes = VideoInfo("a", "20260826", "1:00", "t")
    no = VideoInfo("b", "20251201", "1:00", "t")
    na = VideoInfo("c", "NA", "1:00", "t")
    assert in_date_scope(yes, year=2026) is True
    assert in_date_scope(no, year=2026) is False
    assert in_date_scope(na, year=2026) is False
    assert in_date_scope(na) is True


def test_fetch_channel_year_filter(monkeypatch, tmp_path):
    def fake_yt_dlp(args, **kwargs):
        if "--flat-playlist" in args:
            return SimpleNamespace(
                returncode=0,
                stdout="in2026|20260301|NA|Keep\nout2025|20251201|NA|Drop\n",
                stderr="",
            )
        vid = None
        if any("in2026" in str(a) for a in args):
            vid = "in2026"
        elif any("out2025" in str(a) for a in args):
            vid = "out2025"
        if vid and "--write-auto-subs" in args:
            (tmp_path / f"{vid}.en.vtt").write_text("WEBVTT\n")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout=f"{vid}|20260301|1:00|Keep\n", stderr="")

    monkeypatch.setattr("ytqmd.fetch._yt_dlp", fake_yt_dlp)
    monkeypatch.setattr("ytqmd.fetch.time.sleep", lambda *_: None)
    report = fetch_channel(
        "https://www.youtube.com/@example/videos",
        tmp_path,
        sleep_seconds=0,
        year=2026,
    )
    assert report.listed == 2
    assert report.excluded == 1
    assert [v.video_id for v in report.fetched] == ["in2026"]
    assert not (tmp_path / "out2025.en.vtt").exists()


def test_fetch_channel_year_resolves_na_listing_dates(monkeypatch, tmp_path):
    """YouTube flat listings often have NA dates; year filter must resolve them."""
    def fake_yt_dlp(args, **kwargs):
        joined = " ".join(str(a) for a in args)
        if "--flat-playlist" in args:
            return SimpleNamespace(
                returncode=0,
                stdout="in2026|NA|NA|Keep\nout2025|NA|NA|Drop\n",
                stderr="",
            )
        if "--write-auto-subs" in args:
            vid = "in2026" if "in2026" in joined else "out2025"
            (tmp_path / f"{vid}.en.vtt").write_text("WEBVTT\n")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if "in2026" in joined:
            return SimpleNamespace(returncode=0, stdout="in2026|20260301|1:00|Keep\n", stderr="")
        return SimpleNamespace(returncode=0, stdout="out2025|20251201|1:00|Drop\n", stderr="")

    monkeypatch.setattr("ytqmd.fetch._yt_dlp", fake_yt_dlp)
    monkeypatch.setattr("ytqmd.fetch.time.sleep", lambda *_: None)
    report = fetch_channel(
        "https://www.youtube.com/@example/videos",
        tmp_path,
        sleep_seconds=0,
        year=2026,
    )
    assert [v.video_id for v in report.fetched] == ["in2026"]
    assert report.excluded >= 1
    assert not (tmp_path / "out2025.en.vtt").exists()


def test_count_caption_videos_skips_orig(tmp_path):
    (tmp_path / "aaa.en.vtt").write_text("x")
    (tmp_path / "aaa.en-orig.vtt").write_text("x")
    (tmp_path / "bbb.en-US.vtt").write_text("x")
    assert count_caption_videos(tmp_path) == 2
