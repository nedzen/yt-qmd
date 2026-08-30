"""CLI parser and convert helpers."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ytqmd.cli import build_parser, render_skill_markdown, write_skill
from ytqmd.config import Config
from ytqmd.convert import video_id_from_vtt_name, iter_caption_vtts, convert_dir
from ytqmd.config import template_path, init


def test_channel_fetch_parser_scope_flags():
    parser = build_parser()
    args = parser.parse_args([
        "fetch", "https://www.youtube.com/@x/videos", "--year", "2026", "--limit", "5",
    ])
    assert args.year == 2026
    assert args.limit == 5
    assert args.all is False
    parser = build_parser()
    args = parser.parse_args(["fetch", "https://youtu.be/x", "-C", "demo"])
    assert args.sub_langs == "en.*"
    assert args.sub_format == "vtt"
    assert args.channel is False


def test_fetch_parser_sub_lang_alias():
    parser = build_parser()
    args = parser.parse_args(["fetch", "https://youtu.be/x", "-C", "demo", "--sub-lang", "en"])
    assert args.sub_langs == "en"


def test_convert_positional_collection():
    parser = build_parser()
    args = parser.parse_args(["convert", "demo"])
    assert args.collection_pos == "demo"


def test_video_id_from_vtt_name_keeps_casing():
    assert video_id_from_vtt_name("8kM-JcKpcDs.en.vtt") == "8kM-JcKpcDs"
    assert video_id_from_vtt_name("8kM-JcKpcDs.en-US.vtt") == "8kM-JcKpcDs"


def test_iter_caption_skips_orig_prefers_en(tmp_path):
    vid = "8kM-JcKpcDs"
    (tmp_path / f"{vid}.en-orig.vtt").write_text("orig")
    (tmp_path / f"{vid}.en-US.vtt").write_text("us")
    (tmp_path / f"{vid}.en.vtt").write_text("en")
    items = list(iter_caption_vtts(tmp_path))
    assert items == [(tmp_path / f"{vid}.en.vtt", vid)]


def test_convert_dir_uses_id_not_stem(tmp_path):
    vtt_dir = tmp_path / "transcripts"
    md_dir = tmp_path / "transcripts_md"
    vtt_dir.mkdir()
    (vtt_dir / "TESTVID.en.vtt").write_text(
        "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello\n"
    )
    (tmp_path / "video_index.txt").write_text("TESTVID|Hello Title\n")
    n = convert_dir(vtt_dir, md_dir, tmp_path / "video_index.txt", index_format="root")
    assert n == 1
    assert (md_dir / "TESTVID.md").exists()
    assert not (md_dir / "TESTVID.en.md").exists()
    text = (md_dir / "TESTVID.md").read_text()
    assert "Hello Title" in text
    assert "youtu.be/TESTVID" in text


def test_template_path_exists():
    assert template_path().exists()


def test_render_skill_skips_empty_and_puts_retrieval_first(tmp_path):
    md_root = tmp_path / "md"
    live = md_root / "channels" / "live" / "transcripts_md"
    live.mkdir(parents=True)
    (live / "vid.md").write_text("# t\n")
    cfg_path = tmp_path / "config.toml"
    cfg = Config(str(cfg_path))
    cfg.data["md_root"] = str(md_root)
    cfg.set_collection("live", description="Live talks.", path="channels/live/transcripts_md", videos=1)
    cfg.set_collection("ghost", description="Not converted.", path="channels/ghost/transcripts_md", videos=0)
    text = render_skill_markdown(cfg)
    assert text.index("## Retrieval") < text.index("## Collections")
    assert text.index("## Collections") < text.index("## Add data")
    assert "**live**" in text
    assert "Indexed: 1" in text
    assert "ghost" not in text
    assert "do **not** pipe" in text.lower() or "Do **not** pipe" in text
    assert "?t=335" in text
    dest = write_skill(cfg, target=str(tmp_path / "skills" / "yt-qmd"))
    assert dest.read_text() == text


def test_init_writes_config(tmp_path):
    dest = tmp_path / "config.toml"
    path = init(str(dest))
    assert path.exists()
    text = path.read_text()
    assert "data_root" in text
    assert "starterstory" not in text
