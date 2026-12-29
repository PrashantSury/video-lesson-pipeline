"""Chunk-level editing: per-slide MP4s, incremental render, stitching, export/apply, replace/restore, state."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from vlp.cli import main
from vlp.config import Project
from vlp.delivery import chunks
from vlp.lessons.lesson import Lesson
from vlp.manifest import StateError
from vlp.pipeline import Pipeline
from vlp.util import sha256_file

REPO = Path(__file__).resolve().parents[1]
SMALL = "  video: {width: 640, height: 360, fps: 15, crf: 34, preset: ultrafast}\n"


def _frames(path: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames", "-of",
                        "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return int(r.stdout.strip())


@pytest.fixture(autouse=True)
def _small_video_skips_text_fit(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests render 640x360 for speed; the fixed-pixel layouts are designed for 1920x1080, so skip text fit."""
    monkeypatch.setattr(Pipeline, "_layout_errors", lambda *_: [])


@pytest.fixture(scope="module")
def base_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A small project (3 slides, 640x360, silent voice) rendered once; each test works on a copy."""
    root = tmp_path_factory.mktemp("chunks") / "proj"
    (root / "config").mkdir(parents=True)
    (root / "config" / "channel.yaml").write_text(
        "youtube:\n  handle: '@T'\n  made_for_kids: false\n  default_privacy: unlisted\n  category_id: '27'\n"
        "  default_language: mr\n  default_audio_language: mr\nquota:\n  daily_units: 10000\n  daily_video_inserts: 100\n",
        encoding="utf-8")
    shutil.copytree(REPO / "content", root / "content")
    shutil.copytree(REPO / "examples", root / "examples")
    series = root / "content/series/example.yaml"
    series.write_text(series.read_text(encoding="utf-8").replace("style:\n", "style:\n" + SMALL, 1), encoding="utf-8")
    lesson = root / "content/lessons/example/ex01.json"
    data = json.loads(lesson.read_text(encoding="utf-8"))
    data["slides"] = [data["slides"][i] for i in (0, 2, 5)]  # hook, flow, recap
    data["slides"][1]["id"] = "method"
    lesson.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    mp = pytest.MonkeyPatch()
    mp.setenv("VLP_USER_DIR", str(root.parent / "user"))
    try:
        pipe = Pipeline(Project(root).series("example"), tts_provider="silent")
        pipe.script("ex01")
        # 640x360 is a speed-only size the fixed-pixel layouts are not designed for, so skip the text-fit check here
        mp.setattr(Pipeline, "_layout_errors", lambda *_: [])
        assert not pipe.review("ex01")["errors"]
        pipe.render("ex01")
    finally:
        mp.undo()
    return root


@pytest.fixture
def pipe(base_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pipeline:
    root = tmp_path / "proj"
    shutil.copytree(base_root, root)
    monkeypatch.setenv("VLP_USER_DIR", str(tmp_path / "user"))
    return Pipeline(Project(root).series("example"), tts_provider="silent")


def cdir(p: Pipeline) -> Path:
    return p.ep_dir("ex01") / "chunks"


def state(p: Pipeline) -> str:
    with p.store.open() as st:
        return st.episode("ex01").state


def approve(p: Pipeline) -> None:
    """Walk the episode to approved without running the heavy QA gate (state logic is what is under test)."""
    with p.store.open() as st:
        ep = st.episode("ex01")
        ep.advance("qa_passed", qa="x")
        for item in ep.open_review_items():
            ep.sign_off("t", [item["id"]])
        ep.approve("tester", ep.data["hashes"]["video"], ep.data["hashes"]["lesson"])
        assert ep.state == "approved"


def edit_slide(p: Pipeline, text: str) -> Path:
    (doc,) = p.chunks_export("ex01", ["method"], p.ep_dir("ex01") / "edit")
    data = json.loads(doc.read_text(encoding="utf-8"))
    data["slide"]["heading"] = text
    doc.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return doc


# ---------------------------------------------------------------- ids and hashes
def test_ids_are_unique_explicit_or_derived():
    slides = [{"kind": "hook", "title": "Hello"}, {"kind": "mcq", "q": "1 2 3"}, {"kind": "mcq", "q": "x"},
              {"kind": "flow", "id": "method"}, {"kind": "steps", "heading": "Seven days"}]
    infos = chunks.derive(slides)
    assert [i.id for i in infos] == ["hook-hello", "mcq", "mcq-2", "method", "steps-seven-days"]
    assert [i.index for i in infos] == [1, 2, 3, 4, 5]
    assert chunks.resolve("03", infos).id == "mcq-2"
    assert chunks.resolve("method", infos).index == 4
    with pytest.raises(chunks.ChunkError, match="no chunk"):
        chunks.resolve("9", infos)


def test_hash_ignores_position_but_not_content_or_style(project: Project):
    lesson = Lesson.load(project.series("example").lesson_path("ex01"))
    style = project.series("example").style()
    ctx = chunks.hash_context(lesson.data, style, "whiteboard", None, "silent")
    info = chunks.derive(lesson.slides)[1]
    base = chunks.chunk_hash(info, ctx, False, False)
    moved = chunks.ChunkInfo(7, info.id, info.kind, info.title, info.slide)
    assert chunks.chunk_hash(moved, ctx, False, False) == base  # position is not part of the hash
    assert chunks.chunk_hash(info, ctx, True, False) != base  # the first chunk carries the lead-in
    edited = chunks.ChunkInfo(2, info.id, info.kind, info.title, {**info.slide, "heading": "changed"})
    assert chunks.chunk_hash(edited, ctx, False, False) != base
    louder = chunks.hash_context(lesson.data, {**style, "voices": {**style["voices"], "mr": {"rate": "+50%"}}},
                                 "whiteboard", None, "silent")
    assert chunks.chunk_hash(info, louder, False, False) != base
    quiet_music = chunks.hash_context(lesson.data, {**style, "music": {"enabled": False}}, "whiteboard", None, "silent")
    assert chunks.chunk_hash(info, quiet_music, False, False) == base  # music is whole-episode, not per chunk
    assert chunks.chunk_hash(info, {**ctx, "v": "9.9"}, False, False) != base  # package version


def test_lesson_validation_rejects_bad_and_duplicate_slide_ids(project: Project):
    from vlp.lessons.lesson import validate

    series = project.series("example")
    lesson = Lesson.load(series.lesson_path("ex01"))
    lesson.data["slides"][0]["id"] = "Bad Id"
    lesson.data["slides"][1]["id"] = "dup"
    lesson.data["slides"][2]["id"] = "dup"
    errs = validate(lesson, {}, series.style()["voices"], series.style())
    assert any("must be lowercase" in e for e in errs)
    assert any("used by another slide" in e for e in errs)


# ---------------------------------------------------------------- render, manifest, stitch
def test_render_writes_chunk_mp4s_and_manifest(pipe: Pipeline):
    c = cdir(pipe)
    man = json.loads((c / "manifest.json").read_text(encoding="utf-8"))
    assert [r["id"] for r in man["chunks"]] == ["hook", "method", "recap"]
    assert [r["file"] for r in man["chunks"]] == ["01_hook.mp4", "02_method.mp4", "03_recap.mp4"]
    fps = man["fps"]
    for r in man["chunks"]:
        assert (c / r["file"]).is_file()
        assert r["frames"] == round(r["duration"] * fps) == _frames(c / r["file"])  # whole frames, no drift
        assert not r["custom"] and len(r["hash"]) == 64 and r["enc"]["width"] == 640
    assert man["chunks"][0]["start"] == 0
    assert [r["end"] for r in man["chunks"][:-1]] == [r["start"] for r in man["chunks"][1:]]
    final = pipe.ep_dir("ex01") / "final.mp4"
    assert _frames(final) == sum(r["frames"] for r in man["chunks"])  # stitched, no frame lost or doubled
    assert man["stitched"]["stream_copy"] is True
    assert man["stitched"]["video_sha256"] == sha256_file(final)
    for name in ("captions.srt", "metadata.json", "contact-sheet.png", "thumbnail.png"):
        assert (pipe.ep_dir("ex01") / name).is_file()
    assert (pipe.ep_dir("ex01") / "work" / "layout.json").is_file()


def test_unchanged_render_is_skipped_and_force_redoes_everything(pipe: Pipeline):
    assert pipe.render("ex01")["skipped"] is True
    res = pipe.render("ex01", force=True)
    assert res["rendered"] == ["hook", "method", "recap"] and res["reused"] == []


def test_workspace_audio_reuses_unchanged_speech(pipe: Pipeline, monkeypatch):
    import numpy as np

    from vlp.audio.tts import SR, EdgeProvider, write_wav
    from vlp.dashboard.planner import Plan
    from vlp.orchestrator.graph import reconcile

    calls = []

    def synth(self, text, voice, out_wav):
        calls.append(text)
        write_wav(out_wav, 0.1 * np.sin(np.arange(SR) * 0.1))

    monkeypatch.setattr(EdgeProvider, "synth", synth)
    data = pipe.lesson("ex01").data
    data["id"] = "ex04"
    plan = Plan(pipe.project, "example")
    plan.change({"action": "add", "episode": "ex04", "topic": "Narration", "rev": plan.rev})
    plan = Plan(pipe.project, "example")
    plan.change({"action": "import_workspace", "episode": "ex04", "lesson": json.dumps(data), "rev": plan.rev})
    pipe = Pipeline(plan.series, tts_provider="silent")
    pipe.script("ex04", provider="manual")
    assert not pipe.review("ex04")["errors"]
    pipe.render("ex04")
    assert Plan(pipe.project, "example").info["ex04"]["preview_only"]
    pipe.tts_provider = "edge"
    assert reconcile(pipe, "ex04")["stage"] == "render"
    pipe.render("ex04")
    assert calls
    calls.clear()
    unchanged = pipe.ep_dir("ex04") / "chunks" / "02_method.mp4"
    before = unchanged.stat().st_mtime_ns
    lesson = pipe.lesson("ex04")
    lesson.data["slides"][0]["say"][1] = "आजचा वार ओळखा."
    lesson.path.write_text(json.dumps(lesson.data), encoding="utf-8")
    assert not pipe.review("ex04")["errors"]
    pipe.render("ex04")
    assert calls == ["आजचा वार ओळखा."]
    assert unchanged.stat().st_mtime_ns == before
    with pipe.store.open(read_only=True) as states:
        assert states.episode("ex04").state == "rendered"


def test_incremental_render_reuses_unchanged_chunks(pipe: Pipeline):
    c = cdir(pipe)
    before = {p.name: sha256_file(p) for p in c.glob("*.mp4")}
    old_total = json.loads((c / "manifest.json").read_text(encoding="utf-8"))["total"]
    edit_slide(pipe, "A different heading")
    pipe.chunks_apply("ex01", [pipe.ep_dir("ex01") / "edit" / "02_method.json"])
    after = {p.name: sha256_file(p) for p in c.glob("*.mp4")}
    assert after["01_hook.mp4"] == before["01_hook.mp4"] and after["03_recap.mp4"] == before["03_recap.mp4"]
    assert after["02_method.mp4"] != before["02_method.mp4"]
    man = json.loads((c / "manifest.json").read_text(encoding="utf-8"))
    assert man["total"] == old_total  # same narration, so the same length
    assert _frames(pipe.ep_dir("ex01") / "final.mp4") == sum(r["frames"] for r in man["chunks"])


def test_changing_a_slides_length_moves_the_others_without_rerendering_them(pipe: Pipeline):
    c = cdir(pipe)
    before = sha256_file(c / "03_recap.mp4")
    (doc,) = pipe.chunks_export("ex01", ["method"], pipe.ep_dir("ex01") / "edit")
    data = json.loads(doc.read_text(encoding="utf-8"))
    data["slide"]["say"] = [*data["slide"]["say"][:-1], "@r3 आणखी एक लांब वाक्य, जे या स्लाइडला जास्त वेळ देते.", "~2"]
    doc.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    res = pipe.chunks_apply("ex01", [doc])["render"]
    assert res["rendered"] == ["method"] and res["reused"] == ["hook", "recap"]
    assert sha256_file(c / "03_recap.mp4") == before
    man = json.loads((c / "manifest.json").read_text(encoding="utf-8"))
    assert man["chunks"][2]["start"] == man["chunks"][1]["end"]
    assert _frames(pipe.ep_dir("ex01") / "final.mp4") == sum(r["frames"] for r in man["chunks"])


def test_chunk_flag_with_no_stitch_only_touches_that_chunk(pipe: Pipeline):
    c = cdir(pipe)
    final = pipe.ep_dir("ex01") / "final.mp4"
    final_sha = sha256_file(final)
    before = {p.name: p.stat().st_mtime_ns for p in c.glob("*.mp4")}
    res = pipe.render("ex01", chunk=["2"], no_stitch=True)
    assert res["rendered"] == ["method"] and res["stitched"] is False
    assert sha256_file(final) == final_sha  # final.mp4 untouched
    assert (c / "02_method.mp4").stat().st_mtime_ns != before["02_method.mp4"]
    assert (c / "01_hook.mp4").stat().st_mtime_ns == before["01_hook.mp4"]
    assert state(pipe) == "rendered"
    with pytest.raises(chunks.ChunkError):
        pipe.render("ex01", chunk=["nope"])


def test_each_chunk_is_a_playable_standalone_mp4_with_sound(pipe: Pipeline):
    for p in sorted(cdir(pipe).glob("*.mp4")):
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(p)],
                           capture_output=True, text=True, check=True)
        assert sorted(r.stdout.split()) == ["audio", "video"]
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-f", "null", "-"], check=True, timeout=120)


# ---------------------------------------------------------------- list / export / apply
def test_list_reports_status_and_paths(pipe: Pipeline):
    rows = pipe.chunks_list("ex01")
    assert [(r["index"], r["id"], r["status"]) for r in rows] == [
        (1, "hook", "cached"), (2, "method", "cached"), (3, "recap", "cached")]
    assert all(Path(r["path"]).is_file() and r["duration"] > 0 for r in rows)
    assert pipe.chunks_summary("ex01").endswith("final.mp4: up to date")
    edit_slide(pipe, "Dirty")
    pipe.chunks_apply("ex01", [pipe.ep_dir("ex01") / "edit" / "02_method.json"], render=False)
    rows = pipe.chunks_list("ex01")
    assert [r["status"] for r in rows] == ["cached", "dirty", "cached"]
    assert "OUT OF DATE" in pipe.chunks_summary("ex01")


def test_export_apply_edits_one_chunk_and_leaves_the_rest_of_the_lesson_alone(pipe: Pipeline):
    path = pipe.series.lesson_path("ex01")
    before = json.loads(path.read_text(encoding="utf-8"))
    (doc,) = pipe.chunks_export("ex01", ["method"], pipe.ep_dir("ex01") / "edit")
    exported = json.loads(doc.read_text(encoding="utf-8"))
    assert exported["id"] == "method" and exported["index"] == 2 and exported["slide"] == before["slides"][1]
    edit_slide(pipe, "New heading")
    res = pipe.chunks_apply("ex01", [doc])
    assert res["changed"] == ["method"] and res["render"]["rendered"] == ["method"] and res["state"] == "rendered"
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["slides"][1]["heading"] == "New heading" and after["slides"][1]["id"] == "method"
    assert after["slides"][0] == before["slides"][0] and after["slides"][2] == before["slides"][2]
    assert {k: v for k, v in after.items() if k != "slides"} == {k: v for k, v in before.items() if k != "slides"}
    with pytest.raises(chunks.ChunkError, match="changed in the lesson"):
        pipe.chunks_apply("ex01", [doc])  # the lesson moved on since this export
    assert pipe.chunks_apply("ex01", [doc], force=True)["changed"] == []  # same content again: nothing to do


def test_apply_refuses_invalid_or_stale_edits_and_writes_nothing(pipe: Pipeline):
    path = pipe.series.lesson_path("ex01")
    before = path.read_text(encoding="utf-8")
    doc = edit_slide(pipe, "Fine")
    data = json.loads(doc.read_text(encoding="utf-8"))
    data["slide"]["say"] = ["@zzz this cue does not exist"]
    bad = doc.with_name("bad.json")
    bad.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(chunks.ChunkError, match="not applied"):
        pipe.chunks_apply("ex01", [bad])
    assert path.read_text(encoding="utf-8") == before
    # stale: the chunk changed in the lesson after it was exported
    pipe.chunks_apply("ex01", [doc], render=False)
    other = json.loads(doc.read_text(encoding="utf-8"))
    other["slide"]["heading"] = "Someone else's edit"
    doc.write_text(json.dumps(other, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(chunks.ChunkError, match="changed in the lesson after you exported"):
        pipe.chunks_apply("ex01", [doc])
    assert pipe.chunks_apply("ex01", [doc], render=False, force=True)["changed"] == ["method"]
    wrong = doc.with_name("wrong.json")
    wrong.write_text(json.dumps({"episode": "ex09", "slide": other["slide"]}), encoding="utf-8")
    with pytest.raises(chunks.ChunkError, match="not ex01"):
        pipe.chunks_apply("ex01", [wrong])


def test_update_takes_a_bare_slide_json_for_a_named_chunk(pipe: Pipeline):
    slide = json.loads(pipe.series.lesson_path("ex01").read_text(encoding="utf-8"))["slides"][1]
    slide["heading"] = "Bare slide"
    f = pipe.ep_dir("ex01") / "bare.json"
    f.write_text(json.dumps(slide, ensure_ascii=False), encoding="utf-8")
    res = pipe.chunks_apply("ex01", [f], select="2", render=False)
    assert res["changed"] == ["method"] and res["state"] == "reviewed"


def test_cli_list_export_update(base_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any):
    root = tmp_path / "p"
    shutil.copytree(base_root, root)
    monkeypatch.setenv("VLP_USER_DIR", str(tmp_path / "user"))
    base = ["--root", str(root)]
    assert main([*base, "chunks", "list", "--series", "example", "ex01", "--tts", "silent"]) == 0
    out = capsys.readouterr().out
    assert "method" in out and "cached" in out and "up to date" in out
    out_dir = tmp_path / "ex"
    assert main([*base, "chunks", "export", "--series", "example", "ex01", "--chunk", "2", "--out", str(out_dir)]) == 0
    doc = out_dir / "02_method.json"
    assert doc.is_file()
    data = json.loads(doc.read_text(encoding="utf-8"))
    data["slide"]["heading"] = "From the CLI"
    doc.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert main([*base, "--dry-run", "chunks", "update", "--series", "example", "ex01", "method", "--from-file",
                 str(doc)]) == 0
    assert "From the CLI" not in (root / "content/lessons/example/ex01.json").read_text(encoding="utf-8")
    assert main([*base, "chunks", "update", "--series", "example", "ex01", "method", "--from-file", str(doc),
                 "--tts", "silent", "--no-render"]) == 0
    assert "From the CLI" in (root / "content/lessons/example/ex01.json").read_text(encoding="utf-8")
    assert main([*base, "render", "--series", "example", "ex01", "--tts", "silent", "--chunk", "method", "--no-stitch"]) == 0
    assert "chunks only" in capsys.readouterr().out


# ---------------------------------------------------------------- state and approval
def test_chunk_edit_resets_approval_and_needs_fresh_qa(pipe: Pipeline):
    approve(pipe)
    old_video = sha256_file(pipe.ep_dir("ex01") / "final.mp4")
    edit_slide(pipe, "Approved text, now edited")
    pipe.chunks_apply("ex01", [pipe.ep_dir("ex01") / "edit" / "02_method.json"])
    with pipe.store.open() as st:
        ep = st.episode("ex01")
        assert ep.state == "rendered" and "approval" not in ep.data
        assert ep.data["hashes"]["video"] != old_video
        with pytest.raises(StateError):
            ep.approve("tester", ep.data["hashes"]["video"], ep.data["hashes"]["lesson"])


def test_no_render_apply_leaves_the_episode_unapproved_too(pipe: Pipeline):
    approve(pipe)
    edit_slide(pipe, "Edited, not yet rendered")
    res = pipe.chunks_apply("ex01", [pipe.ep_dir("ex01") / "edit" / "02_method.json"], render=False)
    assert res["state"] == "reviewed" and "vlp render" in res["note"]


def test_apply_to_an_uploaded_episode_is_refused(pipe: Pipeline):
    with pipe.store.open() as st:
        st.episode("ex01").mark_uploaded_manually("dQw4w9WgXcQ")
    doc = edit_slide(pipe, "Too late")
    with pytest.raises(StateError, match="already uploaded"):
        pipe.chunks_apply("ex01", [doc])
    with pytest.raises(StateError, match="already uploaded"):
        pipe.chunks_replace("ex01", "method", doc)


# ---------------------------------------------------------------- replace / restore
@pytest.fixture
def clip(tmp_path: Path) -> Path:
    path = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=2",
                    "-f", "lavfi", "-i", "sine=f=440:d=2", "-shortest", str(path)], check=True, timeout=120)
    return path


def test_replace_normalises_the_clip_stitches_it_and_restore_brings_the_slide_back(pipe: Pipeline, clip: Path):
    approve(pipe)
    c = cdir(pipe)
    generated = sha256_file(c / "02_method.mp4")
    res = pipe.chunks_replace("ex01", "method", clip)
    assert res["replaced"] == "method" and res["frames"] == 30  # 2 s at the episode's 15 fps
    enc = chunks.probe_enc(c / "02_method.mp4")
    assert (enc["width"], enc["height"], enc["pix_fmt"], enc["r_frame_rate"]) == (640, 360, "yuv420p", "15/1")
    man = json.loads((c / "manifest.json").read_text(encoding="utf-8"))
    assert man["chunks"][1]["custom"] is True and man["chunks"][1]["frames"] == 30
    assert man["stitched"]["stream_copy"] is True
    assert _frames(pipe.ep_dir("ex01") / "final.mp4") == sum(r["frames"] for r in man["chunks"])
    assert [r["status"] for r in pipe.chunks_list("ex01")] == ["cached", "custom", "cached"]
    assert state(pipe) == "rendered"  # approval gone: the video changed
    assert (c / "custom" / "method.wav").is_file()
    back = pipe.chunks_restore("ex01", "2")
    assert back["restored"] == "method"
    assert sha256_file(c / "02_method.mp4") == generated  # the generated slide is rendered again, identically
    assert not list((c / "custom").glob("method.*"))
    assert [r["status"] for r in pipe.chunks_list("ex01")] == ["cached", "cached", "cached"]
    with pytest.raises(chunks.ChunkError, match="not a replaced chunk"):
        pipe.chunks_restore("ex01", "2")


def test_replace_with_no_stitch_keeps_final_mp4_and_a_clip_without_sound_gets_silence(pipe: Pipeline, tmp_path: Path):
    silent = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=1",
                    str(silent)], check=True, timeout=120)
    final = pipe.ep_dir("ex01") / "final.mp4"
    sha = sha256_file(final)
    res = pipe.chunks_replace("ex01", "method", silent, stitch=False)
    assert res["render"]["stitched"] is False and sha256_file(final) == sha
    assert "OUT OF DATE" in pipe.chunks_summary("ex01")
    pipe.render("ex01")  # now stitch
    assert sha256_file(final) != sha
    assert "OUT OF DATE" not in pipe.chunks_summary("ex01")
    wav = chunks.custom_dir(cdir(pipe)) / "method.wav"
    assert wav.is_file() and json.loads(wav.with_suffix(".json").read_text(encoding="utf-8"))["had_audio"] is False


def test_replace_rejects_a_missing_clip_and_unknown_chunk(pipe: Pipeline, tmp_path: Path):
    with pytest.raises(chunks.ChunkError, match="clip not found"):
        pipe.chunks_replace("ex01", "method", tmp_path / "nope.mp4")
    with pytest.raises(chunks.ChunkError, match="no chunk"):
        pipe.chunks_replace("ex01", "9", tmp_path / "nope.mp4")


def test_manifest_records_which_chunks_the_final_video_was_stitched_from(pipe: Pipeline):
    man = json.loads((cdir(pipe) / "manifest.json").read_text(encoding="utf-8"))
    assert man["stitched"]["chunk_hashes"] == [r["hash"] for r in man["chunks"]]
    assert len({r["hash"] for r in man["chunks"]}) == 3
