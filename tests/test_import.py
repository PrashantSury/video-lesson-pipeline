import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from conftest import fake_media
from vlp.cli import main
from vlp.config import ConfigError
from vlp.delivery.importer import discover, parse_video_id, read_folder
from vlp.manifest import StateError
from vlp.pipeline import Pipeline

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture(scope="session")
def clip(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("clip") / "c.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=white:s=1280x720:r=10:d=4",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=4", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(path)], check=True)
    return path


SERIES = """name: imp
language: mr
playlist: {title: "Example lessons"}
style: {qa: {duration_min: 1, duration_max: 30}}
episodes: []
"""


def make_ep(parent: Path, name: str, clip: Path, *, thumb=True, captions=True, title="शीर्षक · Title", desc="वर्णन\nline two",
            tags="एक, two ,three\n") -> Path:
    d = parent / name
    d.mkdir(parents=True)
    shutil.copy(clip, d / f"{name}.mp4")
    if thumb:
        Image.new("RGB", (1280, 720), "white").save(d / "thumbnail.png")
    (d / "title.txt").write_text(title, encoding="utf-8")
    (d / "description.txt").write_text(desc, encoding="utf-8")
    (d / "tags.txt").write_text(tags, encoding="utf-8")
    if captions:
        (d / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nनमस्कार\n", encoding="utf-8")
    return d


@pytest.fixture
def pipe(project):
    (project.root / "content/series/imp.yaml").write_text(SERIES, encoding="utf-8")
    return Pipeline(project.series("imp"))


@pytest.fixture
def upload_dir(tmp_path, clip) -> Path:
    root = tmp_path / "upload"
    for name in ("ep02-b", "ep01-a", "ep10-c"):
        make_ep(root, name, clip)
    return root


def test_reads_the_real_layout(tmp_path, clip):
    d = make_ep(tmp_path, "ep11-x", clip)
    f = read_folder(d)
    assert f.ep_id == "ep11-x" and f.video.name == "ep11-x.mp4"
    assert f.title == "शीर्षक · Title" and f.description == "वर्णन\nline two"
    assert f.tags == ["एक", "two", "three"]
    assert f.thumbnail.name == "thumbnail.png" and f.captions.name == "captions.srt"


def test_metadata_json_and_text_files_both_work(tmp_path, clip):
    d = make_ep(tmp_path, "a", clip, thumb=False, captions=False)
    for name in ("title.txt", "description.txt", "tags.txt"):
        (d / name).unlink()
    (d / "metadata.json").write_text(json.dumps({"title": "T", "description": "D", "tags": "x, y",
                                                  "needs_review": ["check Q3"]}), encoding="utf-8")
    f = read_folder(d)
    assert (f.title, f.description, f.tags, f.notes) == ("T", "D", ["x", "y"], ["check Q3"])
    (d / "title.txt").write_text("From file", encoding="utf-8")
    f = read_folder(d)
    assert f.title == "From file" and any("title" in w for w in f.warnings)


def test_missing_title_or_video_is_a_clear_error(tmp_path, clip):
    d = make_ep(tmp_path, "a", clip)
    (d / "title.txt").unlink()
    with pytest.raises(ConfigError, match="no title"):
        read_folder(d)
    (d / "a.mp4").unlink()
    with pytest.raises(ConfigError, match="no video"):
        read_folder(d)


def test_parent_folder_imports_in_sorted_order_and_single_folder(upload_dir):
    assert [f.ep_id for f in discover(upload_dir)] == ["ep01-a", "ep02-b", "ep10-c"]
    assert [f.ep_id for f in discover(upload_dir / "ep02-b")] == ["ep02-b"]
    assert discover(upload_dir / "ep02-b", "custom")[0].ep_id == "custom"
    with pytest.raises(ConfigError):
        discover(upload_dir, "custom")


def test_dry_run_writes_nothing(project, upload_dir):
    p = Pipeline(project.series("example"), dry_run=True)
    rows = p.import_episodes(upload_dir)
    assert [r["action"] for r in rows] == ["would import"] * 3
    assert not (project.root / "output/example").exists()


def test_import_enters_at_rendered_with_open_review_and_hashes(pipe, upload_dir):
    rows = pipe.import_episodes(upload_dir)
    assert [r["id"] for r in rows] == ["ep01-a", "ep02-b", "ep10-c"]
    status = {r["id"]: r for r in pipe.status()}
    assert status["ep01-a"]["state"] == "rendered" and status["ep01-a"]["open_review"] == 1
    out = pipe.ep_dir("ep01-a")
    meta = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
    assert meta["tags"] == ["एक", "two", "three"] and (out / "final.mp4").is_file() and (out / "thumbnail.png").is_file()
    with pipe.store.open() as st:
        ep = st.episode("ep01-a")
        assert ep.imported and ep.data["hashes"]["video"] and ep.data["hashes"]["lesson"]
    assert pipe.import_episodes(upload_dir / "ep01-a")[0]["action"] == "unchanged"


def test_qa_passes_for_good_files_and_fails_for_bad_metadata(pipe, upload_dir, tmp_path, clip):
    make_ep(upload_dir, "ep20-bad", clip, title="t" * 101, desc="अ" * 1700)
    Image.new("RGB", (400, 300), "white").save(upload_dir / "ep20-bad" / "thumbnail.png")
    pipe.import_episodes(upload_dir)
    assert pipe.qa("ep01-a")["_pass"] is True
    res = pipe.qa("ep20-bad")
    assert res["_pass"] is False
    assert not res["youtube_limits"]["pass"] and "bytes" in str(res["youtube_limits"]["value"])
    assert not res["thumbnail_16x9_min_1280x720_<=2MB"]["pass"]
    assert pipe.status()[3]["state"] == "rendered"
    assert res["loudness_report"]["value"]["target"] == -14


def test_oversize_thumbnail_fails_qa(pipe, upload_dir):
    import os

    big = upload_dir / "ep01-a" / "thumbnail.png"
    Image.frombytes("RGB", (1280, 720), os.urandom(1280 * 720 * 3)).save(big)
    assert big.stat().st_size > 2 * 1024 * 1024
    pipe.import_episodes(upload_dir)
    assert not pipe.qa("ep01-a")["thumbnail_16x9_min_1280x720_<=2MB"]["pass"]


def test_gate_never_auto_approves(pipe, upload_dir, fake_yt):
    pipe.import_episodes(upload_dir)
    with pytest.raises(StateError, match="only a qa_passed"):
        pipe.approve("ep01-a", "Prashant")
    pipe.qa("ep01-a")
    with pytest.raises(StateError, match="needs_review"):
        pipe.approve("ep01-a", "Prashant")
    assert pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media) == []
    assert fake_yt.insert_calls == 0


def test_full_gate_then_upload_once(pipe, upload_dir, fake_yt):
    pipe.import_episodes(upload_dir)
    for ep in ("ep01-a", "ep02-b"):
        pipe.qa(ep)
        pipe.signoff(ep, "Prashant", None)
        pipe.approve(ep, "Prashant")
    pipe.qa("ep10-c")  # QA only: not signed off, not approved
    done = pipe.upload(None, limit=1, privacy=None, allow_public=False, client=fake_yt, media=fake_media)
    assert len(done) == 1 and fake_yt.insert_calls == 1
    body = fake_yt.store[done[0]]
    assert body["snippet"]["title"] == "शीर्षक · Title" and body["status"]["privacyStatus"] == "unlisted"
    assert "two" in body["snippet"]["tags"] and fake_yt.thumbs and fake_yt.captions_
    pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media)
    pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media)
    assert fake_yt.insert_calls == 2  # one per approved episode, never a duplicate
    assert [r["state"] for r in pipe.status()] == ["uploaded", "uploaded", "qa_passed"]


def test_changed_metadata_or_video_needs_reapproval(pipe, upload_dir, fake_yt, clip):
    pipe.import_episodes(upload_dir)
    pipe.qa("ep01-a")
    pipe.signoff("ep01-a", "P", None)
    pipe.approve("ep01-a", "P")
    (upload_dir / "ep01-a" / "description.txt").write_text("new text", encoding="utf-8")
    assert pipe.import_episodes(upload_dir / "ep01-a")[0]["action"].startswith("updated")
    assert pipe.status()[0]["state"] == "rendered" and pipe.status()[0]["open_review"] == 1
    assert pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media) == []
    # a different video file
    pipe.qa("ep01-a")
    pipe.signoff("ep01-a", "P", None)
    pipe.approve("ep01-a", "P")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clip), "-vf", "negate", "-c:a", "copy",
                    str(upload_dir / "ep01-a" / "ep01-a.mp4")], check=True)
    assert pipe.import_episodes(upload_dir / "ep01-a")[0]["action"].startswith("updated")
    assert pipe.status()[0]["state"] == "rendered"


def test_tampering_with_the_imported_copy_revokes_approval(pipe, upload_dir, fake_yt):
    pipe.import_episodes(upload_dir)
    pipe.qa("ep01-a")
    pipe.signoff("ep01-a", "P", None)
    pipe.approve("ep01-a", "P")
    meta_path = pipe.ep_dir("ep01-a") / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["title"] = "changed behind our back"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    assert pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media) == []
    assert pipe.status()[0]["state"] == "rendered"


def test_mark_uploaded_skips_and_freezes(pipe, upload_dir, fake_yt):
    msg = pipe.mark_uploaded("ep01-a", "https://youtu.be/dQw4w9WgXcQ", "Prashant")
    assert "dQw4w9WgXcQ" in msg
    row = pipe.import_episodes(upload_dir)[0]
    assert row["action"].startswith("skipped: already uploaded")
    pipe.qa("ep02-b")
    pipe.signoff("ep02-b", "P", None)
    pipe.approve("ep02-b", "P")
    pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media)
    assert fake_yt.insert_calls == 1
    assert pipe.status()[0]["video_id"] == "dQw4w9WgXcQ"
    assert pipe.mark_uploaded("ep01-a", "dQw4w9WgXcQ")  # same id again is fine
    with pytest.raises(StateError, match="already recorded"):
        pipe.mark_uploaded("ep01-a", "AAAAAAAAAAA")


def test_import_already_uploaded_option(pipe, upload_dir):
    rows = pipe.import_episodes(upload_dir, already_uploaded={"ep02-b": "dQw4w9WgXcQ"})
    assert [r["action"].split(":")[0] for r in rows] == ["imported", "recorded as already uploaded", "imported"]
    assert {r["id"]: r["state"] for r in pipe.status()}["ep02-b"] == "uploaded"
    single = pipe.import_episodes(upload_dir / "ep10-c", already_uploaded={None: "dQw4w9WgXcR"})
    assert single[0]["action"].startswith("recorded")


def test_video_id_parsing():
    assert parse_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=3") == "dQw4w9WgXcQ"
    assert parse_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    with pytest.raises(ConfigError):
        parse_video_id("not an id")


def test_cli_import_and_mark_uploaded(project, upload_dir, capsys):
    (project.root / "content/series/imp.yaml").write_text(SERIES, encoding="utf-8")

    def run(*a):
        return main(["--root", str(project.root), *a])

    assert run("--dry-run", "import", "--series", "imp", str(upload_dir)) == 0
    assert "nothing was copied" in capsys.readouterr().out
    assert run("import", "--series", "imp", str(upload_dir), "--already-uploaded", "ep02-b=dQw4w9WgXcQ") == 0
    assert run("mark-uploaded", "--series", "imp", "ep01-a", "dQw4w9WgXcR") == 0
    assert run("mark-uploaded", "--series", "imp", "ep10-c=dQw4w9WgXcS") == 0
    assert run("mark-uploaded", "--series", "imp", "ep10-c") == 2
    capsys.readouterr()
    assert run("status", "--series", "imp") == 0
    out = capsys.readouterr().out
    assert out.count("uploaded") >= 3 and "dQw4w9WgXcQ" in out
    assert run("qa", "--series", "imp", "ep01-a") == 2  # already uploaded: frozen


# ---------------------------------------------------------------- review fixes: captions QA and upload-file tampering
def test_srt_end_is_the_latest_cue_end_not_the_last_cue(tmp_path):
    from vlp.qa.qa import _srt_end

    srt = tmp_path / "c.srt"
    srt.write_text("1\n00:00:00,000 --> 00:01:40,000\nlate\n\n2\n00:00:00,000 --> 00:00:02,000\nlast in file\n", encoding="utf-8")
    assert _srt_end(srt) == (2, 100.0)
    srt.write_text("1\n00:00:00,000 --> 00:00:02,500\na\n\n2\n00:00:03,000 --> 00:00:07,250\nb\n", encoding="utf-8")
    assert _srt_end(srt) == (2, 7.25)
    srt.write_text("nothing here", encoding="utf-8")
    assert _srt_end(srt) == (0, 0.0)


def test_import_qa_rejects_out_of_order_caption_past_the_video(pipe, upload_dir):
    (upload_dir / "ep01-a" / "captions.srt").write_text(
        "1\n00:00:00,000 --> 00:01:40,000\nruns past the 4 s video\n\n2\n00:00:00,000 --> 00:00:02,000\nlast cue ends early\n",
        encoding="utf-8")
    pipe.import_episodes(upload_dir)
    res = pipe.qa("ep01-a")
    assert res["_pass"] is False
    assert res["captions_in_range"]["pass"] is False and res["captions_in_range"]["value"]["last_end_s"] == 100.0
    assert pipe.status()[0]["state"] == "rendered"


@pytest.mark.parametrize("victim", ["captions.srt", "thumbnail.png", "metadata.json"])
def test_imported_upload_files_changed_after_approval_block_the_upload(pipe, upload_dir, fake_yt, victim):
    pipe.import_episodes(upload_dir)
    pipe.qa("ep01-a")
    pipe.signoff("ep01-a", "P", None)
    pipe.approve("ep01-a", "P")
    path = pipe.ep_dir("ep01-a") / victim
    if victim == "thumbnail.png":
        Image.new("RGB", (1280, 720), "black").save(path)
    elif victim == "captions.srt":
        path.write_text("1\n00:00:00,000 --> 00:00:01,000\nedited\n", encoding="utf-8")
    else:
        meta = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**meta, "extra": "edited after approval"}), encoding="utf-8")
    assert pipe.upload(["ep01-a"], limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media) == []
    assert fake_yt.insert_calls == 0 and pipe.status()[0]["state"] == "rendered"
