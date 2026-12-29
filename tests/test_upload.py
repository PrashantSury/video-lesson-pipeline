import json
from pathlib import Path

import pytest

from conftest import fake_media
from vlp.config import ConfigError, validate_channel
from vlp.delivery.chunks import MANIFEST_VERSION
from vlp.delivery.upload import Quota, QuotaExceeded, Uploader, UploadError
from vlp.lessons.lesson import Lesson
from vlp.manifest import StateError, StateStore
from vlp.pipeline import Pipeline
from vlp.util import sha256_file

CHANNEL = {"youtube": {"handle": "@T", "made_for_kids": False, "default_privacy": "unlisted", "category_id": "27",
                       "default_language": "mr", "default_audio_language": "mr", "allow_public": False},
           "quota": {}}
META = {
    "title": "Sample", "description": "desc", "tags": ["a"],
    "tts_provider": "edge", "tts_providers": ["edge"], "preview_only": False,
}


def files(tmp_path: Path, content: bytes = b"video-1") -> dict[str, Path]:
    (tmp_path / "final.mp4").write_bytes(content)
    (tmp_path / "thumbnail.png").write_bytes(b"png")
    (tmp_path / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
    return {"video": tmp_path / "final.mp4", "thumbnail": tmp_path / "thumbnail.png",
            "captions": tmp_path / "captions.srt"}


def approved_ep(store: StateStore, video_sha: str, ep_id: str = "e1", lesson_sha: str = "L"):
    ep = store.episode(ep_id)
    ep.advance("scripted", lesson=lesson_sha)
    ep.advance("reviewed")
    ep.advance("rendered", video=video_sha)
    ep.advance("qa_passed")
    ep.approve("Prashant", video_sha, lesson_sha)
    return ep


def make(tmp_path, yt, quota_cfg=None):
    store = StateStore(tmp_path / "state")
    store.data = {"episodes": {}}
    up = Uploader(yt, CHANNEL, store.save, Quota(tmp_path / "q.json", quota_cfg or {}), fake_media)
    return store, up


def test_fresh_upload_does_everything_once(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    vid = up.upload(ep, f, META, sha, "unlisted", "Example lessons")
    assert vid == "VID1" and ep.state == "uploaded"
    body = fake_yt.store["VID1"]
    assert body["status"] == {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False}
    assert f"vlp-{sha[:16]}" in body["snippet"]["tags"]
    assert fake_yt.playlist_items == [("PL1", "VID1")]
    assert fake_yt.thumbs == ["VID1"] and fake_yt.captions_ == ["VID1"]


def test_not_approved_is_never_uploaded(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = store.episode("e1")
    ep.advance("scripted", lesson="L")
    with pytest.raises(StateError, match="not approved"):
        up.upload(ep, f, META, sha, "unlisted", None)
    assert fake_yt.insert_calls == 0


def test_silent_or_unproven_render_never_reaches_upload_transport(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    for meta in (
        {**META, "tts_provider": "silent", "tts_providers": ["silent"], "preview_only": True},
        {key: value for key, value in META.items() if key != "tts_providers"},
    ):
        with pytest.raises(UploadError, match="preview-only or its provenance is unavailable"):
            up.upload(ep, f, meta, sha, "unlisted", "Example lessons")
    assert fake_yt.insert_calls == 0


def test_changed_video_after_approval_is_refused(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    f["video"].write_bytes(b"regenerated")
    with pytest.raises(StateError):
        up.upload(ep, f, META, sha256_file(f["video"]), "unlisted", None)
    assert fake_yt.insert_calls == 0


def test_resume_after_crash_finishes_steps_without_reinserting(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    calls = {"n": 0}

    def flaky_thumbs():
        def set_(videoId, media_body):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("network down")
            return type("R", (), {"execute": lambda self, num_retries=0: {}})()
        return type("T", (), {"set": staticmethod(set_)})()

    fake_yt.thumbnails = flaky_thumbs
    with pytest.raises(UploadError, match="thumbnail upload failed"):
        up.upload(ep, f, META, sha, "unlisted", None)
    assert ep.state == "approved" and ep.data["upload"]["video_id"] == "VID1"
    up.upload(ep, f, META, sha, "unlisted", None)
    assert fake_yt.insert_calls == 1 and ep.state == "uploaded"


def test_recovery_by_tag_when_response_was_lost(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    tag = f"vlp-{sha[:16]}"
    fake_yt.store["EXISTING"] = {"snippet": {"tags": ["a", tag]}}
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    ep.data["upload"] = {"video_sha256": sha, "privacy": "unlisted", "tag": tag, "steps": {}, "insert_started": True}
    assert up.upload(ep, f, META, sha, "unlisted", None) == "EXISTING"
    assert fake_yt.insert_calls == 0


def test_expired_session_without_match_suppresses_second_upload(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    ep.data["upload"] = {"video_sha256": sha, "privacy": "unlisted", "tag": f"vlp-{sha[:16]}", "steps": {},
                         "insert_started": True, "session_uri": "https://upload/session"}
    err = RuntimeError("gone")
    err.status_code = 404
    fake_yt.fail_insert = err
    with pytest.raises(UploadError, match="second upload is suppressed"):
        up.upload(ep, f, META, sha, "unlisted", None)
    assert fake_yt.store == {}


def test_uploaded_episode_regenerated_never_uploads_again(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    up.upload(ep, f, META, sha, "unlisted", None)
    with pytest.raises(StateError):
        up.upload(ep, f, META, sha, "unlisted", None)
    with pytest.raises(StateError):
        ep.advance("scripted")
    assert fake_yt.insert_calls == 1


def test_quota_stops_before_insert(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt, {"daily_units": 500})
    ep = approved_ep(store, sha)
    with pytest.raises(QuotaExceeded):
        up.upload(ep, f, META, sha, "unlisted", None)
    assert fake_yt.insert_calls == 0


def test_byte_limit_checked_before_upload(tmp_path, fake_yt):
    f = files(tmp_path)
    sha = sha256_file(f["video"])
    store, up = make(tmp_path, fake_yt)
    ep = approved_ep(store, sha)
    meta = {**META, "description": "अ" * 1700}  # 1700 chars but 5100 bytes
    with pytest.raises(UploadError, match="bytes"):
        up.upload(ep, f, meta, sha, "unlisted", None)


def test_made_for_kids_has_no_default():
    yt = {k: v for k, v in CHANNEL["youtube"].items() if k != "made_for_kids"}
    with pytest.raises(ConfigError, match="made_for_kids"):
        validate_channel({"youtube": yt}, Path("channel.yaml"))
    with pytest.raises(ConfigError):
        validate_channel({"youtube": {**yt, "made_for_kids": "no"}}, Path("channel.yaml"))


def test_privacy_defaults_to_unlisted_and_public_needs_two_switches(tmp_path):
    yt = {**CHANNEL["youtube"]}
    yt.pop("default_privacy")
    assert validate_channel({"youtube": yt}, Path("c.yaml"))["youtube"]["default_privacy"] == "unlisted"
    with pytest.raises(ConfigError):
        validate_channel({"youtube": {**yt, "default_privacy": "public"}}, Path("c.yaml"))


# ---------------------------------------------------------------- pipeline-level gate
def _prepare(project, states):
    series = project.series("example")
    pipe = Pipeline(series)
    lesson_sha = Lesson.load(series.lesson_path("ex01")).sha256()
    with pipe.store.open() as st:
        for ep_id, state in states.items():
            d = series.episode_dir(ep_id)
            d.mkdir(parents=True, exist_ok=True)
            f = files(d, ep_id.encode())
            (d / "metadata.json").write_text(json.dumps({**META, "thumbnail": "thumbnail.png",
                                                         "captions": "captions.srt"}), encoding="utf-8")
            sha = sha256_file(f["video"])
            provenance = {"tts_provider": "edge", "tts_providers": ["edge"], "preview_only": False}
            (d / "chunks").mkdir(exist_ok=True)
            (d / "chunks/manifest.json").write_text(json.dumps({
                "version": MANIFEST_VERSION, "episode": ep_id, **provenance,
                "stitched": {"video_sha256": sha, **provenance},
            }), encoding="utf-8")
            ep = st.episode(ep_id)
            ep.data["render_provenance"] = provenance
            ep.advance("scripted", lesson=lesson_sha)
            ep.advance("reviewed")
            ep.advance("rendered", video=sha)
            bundle = pipe.bundle_sha256(ep_id)
            ep.advance("qa_passed", bundle=bundle)
            if state == "approved":
                ep.approve("Prashant", sha, lesson_sha, bundle)
    return pipe


def test_limit_never_bypasses_approval(project, fake_yt):
    pipe = _prepare(project, {"ex01": "qa_passed", "ex02": "approved", "ex03": "qa_passed"})
    done = pipe.upload(None, limit=10, privacy=None, allow_public=False, client=fake_yt, media=fake_media)
    assert done == ["VID1"]
    assert [r["state"] for r in pipe.status()] == ["qa_passed", "uploaded", "qa_passed"]
    assert fake_yt.store["VID1"]["status"]["privacyStatus"] == "unlisted"


def test_pipeline_voice_provenance_matches_manifest_metadata_and_video(project):
    pipe = _prepare(project, {"ex01": "qa_passed"})
    assert pipe._recorded_tts_provenance("ex01") == {
        "tts_provider": "edge", "tts_providers": ["edge"], "preview_only": False,
    }
    metadata = project.series("example").episode_dir("ex01") / "metadata.json"
    saved = json.loads(metadata.read_text(encoding="utf-8"))
    metadata.write_text(json.dumps({**saved, "tts_provider": "silent"}), encoding="utf-8")
    assert pipe._recorded_tts_provenance("ex01") is None


def test_limit_caps_approved_uploads(project, fake_yt):
    pipe = _prepare(project, {"ex01": "approved", "ex02": "approved", "ex03": "approved"})
    assert len(pipe.upload(None, limit=1, privacy=None, allow_public=False, client=fake_yt, media=fake_media)) == 1


def test_explicit_unapproved_episode_is_skipped(project, fake_yt):
    pipe = _prepare(project, {"ex01": "qa_passed"})
    assert pipe.upload(["ex01"], limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media) == []
    assert fake_yt.insert_calls == 0


def test_public_needs_config_and_flag(project, fake_yt):
    pipe = _prepare(project, {"ex01": "approved"})
    with pytest.raises(StateError, match="allow_public"):
        pipe.upload(None, limit=None, privacy="public", allow_public=True, client=fake_yt, media=fake_media)


def test_lesson_edit_after_approval_revokes_it(project, fake_yt):
    pipe = _prepare(project, {"ex01": "approved"})
    path = pipe.series.lesson_path("ex01")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["title"] += " (edited)"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media) == []
    assert pipe.status()[0]["state"] == "scripted"

