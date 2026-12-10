"""Regression tests for the code-review findings: review rollback, approved upload files, packaging, the offline demo,
upload --dry-run preview, and `vlp doctor` on a CP1252 console."""

from __future__ import annotations

import io
import itertools
import json
import shutil
import sys
import tomllib

import pytest
from PIL import Image

from conftest import REPO, fake_media
from test_upload import _prepare
from vlp.config import Project
from vlp.manifest import StateError
from vlp.pipeline import Pipeline

KEY = "examples/demo-sources/demo-exam/class-5/paper-1/reasoning/answer-keys/2026-A.json"


def _upload(pipe: Pipeline, yt, ids=None):
    return pipe.upload(ids, limit=None, privacy=None, allow_public=False, client=yt, media=fake_media)


# ---------------------------------------------------------------- 1. a failed review revokes everything downstream
@pytest.mark.parametrize("state", ["reviewed", "rendered", "qa_passed", "approved"])
def test_failed_review_rolls_back_to_scripted_and_blocks_render(project, state):
    pipe = _prepare(project, {"ex01": state if state in ("qa_passed", "approved") else "qa_passed"})
    with pipe.store.open() as st:
        ep = st.episode("ex01")
        if state in ("reviewed", "rendered"):
            ep.rollback(state, "test setup")
    assert pipe.status()[0]["state"] == state
    key = project.root / KEY
    data = json.loads(key.read_text(encoding="utf-8"))
    data["answers"]["1"] = 3  # the lesson says 2: contradicts the official key
    key.write_text(json.dumps(data), encoding="utf-8")
    res = pipe.review("ex01")
    assert res["errors"] and "contradicts the official key" in res["errors"][0]
    assert res["state"] == "scripted"
    with pipe.store.open() as st:
        ep = st.episode("ex01")
        assert "approval" not in ep.data and "video" not in ep.data["hashes"]
    for dry in (False, True):
        with pytest.raises(StateError, match="vlp review"):
            Pipeline(project.series("example"), dry_run=dry).render("ex01")
    # fixing the key and reviewing again lets it go on
    data["answers"]["1"] = 2
    key.write_text(json.dumps(data), encoding="utf-8")
    assert pipe.review("ex01")["state"] == "reviewed"


def test_dry_run_review_never_changes_state(project):
    pipe = _prepare(project, {"ex01": "approved"})
    key = project.root / KEY
    data = json.loads(key.read_text(encoding="utf-8"))
    data["answers"]["1"] = 3
    key.write_text(json.dumps(data), encoding="utf-8")
    res = Pipeline(project.series("example"), dry_run=True).review("ex01")
    assert res["errors"] and res["state"] == "approved"
    assert pipe.status()[0]["state"] == "approved"


# ---------------------------------------------------------------- 2. metadata, thumbnail, captions are part of the approval
def _tamper(pipe: Pipeline, what: str) -> None:
    d = pipe.ep_dir("ex01")
    if what == "metadata":
        meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
        (d / "metadata.json").write_text(json.dumps({**meta, "title": "Changed after approval"}), encoding="utf-8")
    elif what == "thumbnail":
        (d / "thumbnail.png").write_bytes(b"a different thumbnail")
    else:
        (d / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nedited\n", encoding="utf-8")


@pytest.mark.parametrize("what", ["metadata", "thumbnail", "captions"])
def test_upload_files_changed_after_approval_are_never_uploaded(project, fake_yt, what):
    pipe = _prepare(project, {"ex01": "approved"})
    _tamper(pipe, what)
    assert _upload(pipe, fake_yt) == []
    assert fake_yt.insert_calls == 0
    assert pipe.status()[0]["state"] == "rendered"  # back to QA: needs `vlp qa`, sign-off and approval again


@pytest.mark.parametrize("what", ["metadata", "thumbnail", "captions"])
def test_files_changed_between_the_sync_and_the_upload_are_still_refused(project, fake_yt, monkeypatch, what):
    pipe = _prepare(project, {"ex01": "approved"})
    _tamper(pipe, what)
    monkeypatch.setattr(Pipeline, "sync", lambda self, ep: None)  # nothing noticed the change before the upload
    with pytest.raises(StateError, match="differ from what was approved"):
        _upload(pipe, fake_yt)
    assert fake_yt.insert_calls == 0


@pytest.mark.parametrize("what", ["metadata", "thumbnail", "captions"])
def test_files_changed_after_qa_cannot_be_approved(project, what):
    pipe = _prepare(project, {"ex01": "qa_passed"})
    _tamper(pipe, what)
    with pytest.raises(StateError, match="only a qa_passed"):
        pipe.approve("ex01", "Prashant")
    assert pipe.status()[0]["state"] == "rendered"


def test_unchanged_files_still_upload_and_approval_stores_the_digest(project, fake_yt):
    pipe = _prepare(project, {"ex01": "approved"})
    with pipe.store.open() as st:
        assert st.episode("ex01").data["approval"]["bundle_sha256"] == pipe.bundle_sha256("ex01")
    assert _upload(pipe, fake_yt) == ["VID1"]
    assert fake_yt.thumbs == ["VID1"] and fake_yt.captions_ == ["VID1"]


def test_state_from_before_the_digest_existed_needs_qa_again(project, fake_yt):
    pipe = _prepare(project, {"ex01": "approved"})
    with pipe.store.open() as st:
        ep = st.episode("ex01")
        ep.data["hashes"].pop("bundle")
        ep.data["approval"].pop("bundle_sha256")
    assert _upload(pipe, fake_yt) == [] and fake_yt.insert_calls == 0
    assert pipe.status()[0]["state"] == "rendered"


# ---------------------------------------------------------------- 3. the wheel carries every asset
def test_package_data_covers_every_asset_file():
    cfg = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = cfg["tool"]["setuptools"]["package-data"]["vlp"]
    pkg = REPO / "src" / "vlp"
    listed = {p for pat in patterns for p in pkg.glob(pat)}
    on_disk = {p for p in (pkg / "assets").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert (pkg / "assets/translit/en-mr.json") in listed
    assert on_disk <= listed, f"not packaged: {sorted(str(p.relative_to(pkg)) for p in on_disk - listed)}"


# ---------------------------------------------------------------- 6. upload --dry-run previews QA-passed episodes
def test_dry_run_previews_a_qa_passed_episode_and_marks_it_unapproved(project, fake_yt, capsys):
    pipe = _prepare(project, {"ex01": "qa_passed", "ex02": "approved"})
    dry = Pipeline(project.series("example"), dry_run=True)
    assert dry.upload(["ex01"], limit=None, privacy=None, allow_public=False) == []
    out = capsys.readouterr().out
    assert "NOT YET APPROVED" in out and "qa_passed" in out and "videos.insert" in out and "Sample" in out
    dry.upload(["ex02"], limit=None, privacy=None, allow_public=False)
    out = capsys.readouterr().out
    assert "Status: approved" in out and "NOT YET APPROVED" not in out
    assert [r["state"] for r in pipe.status()][:2] == ["qa_passed", "approved"]  # a dry run changes nothing


def test_real_upload_still_needs_approval_and_dry_run_keeps_the_public_gate(project, fake_yt):
    pipe = _prepare(project, {"ex01": "qa_passed"})
    assert _upload(pipe, fake_yt, ["ex01"]) == [] and fake_yt.insert_calls == 0
    dry = Pipeline(project.series("example"), dry_run=True)
    with pytest.raises(StateError, match="allow_public"):
        dry.upload(["ex01"], limit=None, privacy="public", allow_public=True)


# ---------------------------------------------------------------- 7. vlp doctor on a CP1252 console
def test_doctor_does_not_crash_on_a_cp1252_console(project, monkeypatch):
    from vlp import doctor

    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", console)
    doctor.run(project)
    console.flush()
    text = raw.getvalue().decode("cp1252")
    assert "shaping smoke test" in text and "Devanagari sample width" in text
    assert text.isascii()


def test_doctor_output_is_ascii_for_the_normal_checks(project, monkeypatch):
    from vlp import doctor

    buf = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buf)
    doctor.run(project)
    assert buf.getvalue().isascii()


# ---------------------------------------------------------------- 4. the documented offline demo passes QA
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_documented_offline_demo_passes_qa_end_to_end(tmp_path, monkeypatch):
    """README: vlp script / review / render --tts silent / qa on the example series (needs no network)."""
    root = tmp_path / "demo"
    (root / "config").mkdir(parents=True)
    shutil.copy(REPO / "config/channel.example.yaml", root / "config/channel.yaml")
    shutil.copytree(REPO / "content", root / "content")
    shutil.copytree(REPO / "examples", root / "examples")
    monkeypatch.setenv("VLP_USER_DIR", str(tmp_path / "user"))
    pipe = Pipeline(Project(root).series("example"), tts_provider="silent")
    pipe.script("ex01")
    assert not pipe.review("ex01")["errors"]
    pipe.render("ex01")
    res = pipe.qa("ex01")
    failed = {k: v for k, v in res.items() if isinstance(v, dict) and v.get("pass") is False}
    assert res["_pass"] is True, failed
    chapters = json.loads((root / "output/example/ex01/metadata.json").read_text(encoding="utf-8"))["chapters"]
    assert all(b[0] - a[0] >= 10 for a, b in itertools.pairwise(chapters))  # the real 10 s rule, not weakened
    assert pipe.status()[0]["state"] == "qa_passed"
    # and the whole generated-episode gate works on a real render: tamper with the captions after approval
    pipe.signoff("ex01", "P", None)
    pipe.approve("ex01", "P")
    cap = root / "output/example/ex01/captions.srt"
    cap.write_text(cap.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert pipe.status()[0]["state"] == "rendered"
    with Image.open(root / "output/example/ex01/thumbnail.png") as im:
        assert im.size == (1280, 720)
