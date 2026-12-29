"""Phase 9E: guarded dashboard publishing (mocked YouTube client and media only; no network)."""

import contextlib
import http.client
import json
import re
import threading
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from filelock import FileLock

from conftest import fake_media
from vlp.cli import build_parser
from vlp.dashboard import publish as publish_module
from vlp.dashboard.app import create_server
from vlp.dashboard.publish import (
    Confirmations,
    PublishError,
    PublishStore,
    audit_path,
    confirmation_phrase,
    eligibility,
)
from vlp.dashboard.publish_worker import process
from vlp.delivery.chunks import MANIFEST_VERSION
from vlp.delivery.upload import UploadError
from vlp.lessons.lesson import Lesson
from vlp.pipeline import Pipeline
from vlp.util import sha256_file

META = {"title": "Sample", "description": "desc", "tags": ["a"]}
EDGE = {"tts_provider": "edge", "tts_providers": ["edge"], "preview_only": False}
SILENT = {"tts_provider": "silent", "tts_providers": ["silent"], "preview_only": True}


def prepare(project, states, provenance=None):
    """Synthetic rendered episodes. "approved" uses the manifest-level approval a terminal would record."""
    series = project.series("example")
    pipe = Pipeline(series)
    lesson_sha = Lesson.load(series.lesson_path("ex01")).sha256()
    provenance = provenance or {}
    with pipe.store.open() as st:
        for ep_id, state in states.items():
            voice = provenance.get(ep_id, EDGE)
            d = series.episode_dir(ep_id)
            d.mkdir(parents=True, exist_ok=True)
            (d / "final.mp4").write_bytes(ep_id.encode())
            (d / "thumbnail.png").write_bytes(b"png")
            (d / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
            (d / "metadata.json").write_text(json.dumps({**META, **voice, "thumbnail": "thumbnail.png",
                                                         "captions": "captions.srt"}), encoding="utf-8")
            sha = sha256_file(d / "final.mp4")
            (d / "chunks").mkdir(exist_ok=True)
            (d / "chunks/manifest.json").write_text(json.dumps({
                "version": MANIFEST_VERSION, "episode": ep_id, **voice, "stitched": {"video_sha256": sha, **voice},
            }), encoding="utf-8")
            ep = st.episode(ep_id)
            ep.data["render_provenance"] = voice
            ep.advance("scripted", lesson=lesson_sha)
            ep.advance("reviewed")
            ep.advance("rendered", video=sha)
            bundle = pipe.bundle_sha256(ep_id)
            ep.advance("qa_passed", bundle=bundle)
            if state in {"approved", "uploaded"}:
                ep.approve("Prashant", sha, lesson_sha, bundle)
            if state == "uploaded":
                ep.mark_uploaded("OLD1")
    return pipe


@contextlib.contextmanager
def running(project, *, enable_publish=True):
    with create_server(project, "", 0, ZoneInfo("UTC"), enable_publish=enable_publish) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(3)


@pytest.fixture
def dashboard(project):
    with running(project) as server:
        yield server


def request(server, method, path, body=None, headers=None):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        return response.status, response.read()


def token_of(server):
    _, page = request(server, "GET", "/ui/")
    return re.search(rb'<meta name="csrf-token" content="([^"]+)"', page).group(1).decode()


def post(server, path, fields, token=None, headers=None):
    body = urlencode({"token": token if token is not None else token_of(server), **fields})
    base = {"Origin": f"http://127.0.0.1:{server.server_port}", "Content-Type": "application/x-www-form-urlencoded"}
    status, payload = request(server, "POST", path, body, {**base, **(headers or {})})
    try:
        return status, json.loads(payload)
    except json.JSONDecodeError:
        return status, {"raw": payload.decode()}


def preview(server, episodes, privacy="unlisted"):
    return post(server, "/api/publish/preview",
                {"series": "example", "episodes": json.dumps(episodes), "privacy": privacy})


class Child:
    def __init__(self, alive=True):
        self.alive = alive

    def poll(self):
        return None if self.alive else 0


@pytest.fixture
def launched(monkeypatch):
    calls = []

    def fake_popen(argv, **kwargs):
        calls.append(argv)
        return Child(alive=False)

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", fake_popen)
    return calls


def assert_safe(project, payload):
    text = json.dumps(payload)
    assert str(project.root) not in text and str(project.root.parent) not in text
    assert "Traceback" not in text


# ---------------------------------------------------------------- disabled and request guards
def test_publishing_is_off_by_default_and_every_route_returns_403(project):
    prepare(project, {"ex01": "approved"})
    with running(project, enable_publish=False) as server:
        status, payload = request(server, "GET", "/api/publish/status?series=example")
        assert status == 403 and json.loads(payload)["enabled"] is False
        assert "turned off" in json.loads(payload)["error"]
        assert "vlp " not in json.loads(payload)["error"] and "--enable-publish" not in json.loads(payload)["error"]
        token = token_of(server)
        for path, fields in (
            ("/api/publish/preview", {"series": "example", "episodes": '["ex01"]', "privacy": "unlisted"}),
            ("/api/publish/start", {"nonce": "x", "confirmation": "UPLOAD 1 VIDEO"}),
            ("/api/publish/retry", {"job": "a" * 32}),
        ):
            status, body = post(server, path, fields, token)
            assert status == 403 and body["enabled"] is False
    assert not (project.output_dir / "dashboard-publish.sqlite").exists()


def test_cli_flag_is_opt_in():
    parser = build_parser()
    assert parser.parse_args(["autopilot", "dashboard"]).enable_publish is False
    assert parser.parse_args(["autopilot", "dashboard", "--enable-publish"]).enable_publish is True


def test_publish_routes_require_host_origin_token_and_form_encoding(project, dashboard):
    prepare(project, {"ex01": "approved"})
    fields = {"series": "example", "episodes": '["ex01"]', "privacy": "unlisted"}
    assert request(dashboard, "GET", "/api/publish/status?series=example", headers={"Host": "evil.test"})[0] == 403
    assert post(dashboard, "/api/publish/preview", fields, headers={"Origin": "http://evil.test"})[0] == 403
    assert post(dashboard, "/api/publish/preview", fields, headers={"Host": "localhost"})[0] == 403
    assert post(dashboard, "/api/publish/preview", fields, token="wrong")[0] == 403
    assert post(dashboard, "/api/publish/preview", fields, headers={"Content-Type": "application/json"})[0] == 403
    status, _ = post(dashboard, "/api/publish/preview", {**fields, "episodes": json.dumps(["ex01"] * 400)})
    assert status == 403  # body over the 4096-byte control limit
    assert post(dashboard, "/api/publish/preview", {**fields, "extra": "1"})[0] == 400


def test_no_signoff_approve_verify_or_abandon_endpoints_exist(project, dashboard):
    token = token_of(dashboard)
    for path in ("/api/approve", "/api/signoff", "/api/publish/abandon", "/api/figures/verify",
                 "/api/publish/mark-uploaded", "/api/auth"):
        assert post(dashboard, path, {"series": "example"}, token)[0] == 404


# ---------------------------------------------------------------- eligibility
def test_public_privacy_is_rejected(project, dashboard):
    prepare(project, {"ex01": "approved"})
    status, body = preview(dashboard, ["ex01"], privacy="public")
    assert status == 422 and "private or unlisted" in body["error"]
    with pytest.raises(PublishError):
        eligibility(project, "example", ["ex01"], "public")


def test_mixed_batch_reports_reasons_and_binds_only_eligible(project, dashboard):
    prepare(project, {"ex01": "approved", "ex02": "qa_passed", "ex03": "approved"}, {"ex03": SILENT})
    status, body = preview(dashboard, ["ex01", "ex02", "ex03"])
    assert status == 200
    assert [item["episode"] for item in body["eligible"]] == ["ex01"]
    reasons = {item["episode"]: " ".join(item["reasons"]) for item in body["ineligible"]}
    assert "Not approved" in reasons["ex02"] and "vlp " not in reasons["ex02"]
    assert "Preview-only" in reasons["ex03"]
    assert body["confirmation_phrase"] == "UPLOAD 1 VIDEO" and body["nonce"]
    assert body["privacy"] == "unlisted" and body["made_for_kids"] is False
    assert body["channel"]["handle"] == "@TestChannel"
    assert body["quota"]["estimated_units"] > 0 and "rights_reminder" in body
    assert_safe(project, body)


def test_changed_content_after_approval_is_ineligible(project):
    pipe = prepare(project, {"ex01": "approved", "ex02": "approved", "ex03": "approved"})
    (pipe.ep_dir("ex01") / "final.mp4").write_bytes(b"re-rendered")
    (pipe.ep_dir("ex02") / "thumbnail.png").write_bytes(b"new thumbnail")
    lesson = pipe.series.lesson_path("ex03")
    data = json.loads(lesson.read_text(encoding="utf-8"))
    data["title"] += " (edited)"
    lesson.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    state_before = (pipe.series.out_dir / "state.json").read_bytes()
    report = eligibility(project, "example", ["ex01", "ex02", "ex03"], "unlisted")
    assert report["eligible"] == []
    reasons = {item["episode"]: " ".join(item["reasons"]) for item in report["ineligible"]}
    assert "final.mp4 differs" in reasons["ex01"]
    assert "thumbnail" in reasons["ex02"]
    assert "lesson changed" in reasons["ex03"]
    assert (pipe.series.out_dir / "state.json").read_bytes() == state_before  # eligibility never writes state


def test_already_uploaded_and_unfinished_uploads_are_ineligible(project):
    pipe = prepare(project, {"ex01": "uploaded", "ex02": "approved"})
    with pipe.store.open() as st:
        st.episode("ex02").data["upload"] = {"video_sha256": "x", "privacy": "unlisted", "steps": {}}
    report = eligibility(project, "example", ["ex01", "ex02"], "unlisted")
    reasons = {item["episode"]: " ".join(item["reasons"]) for item in report["ineligible"]}
    assert reasons["ex01"] == "Already uploaded."
    assert "did not finish" in reasons["ex02"] and "vlp " not in reasons["ex02"]


def test_quota_is_shown_and_enforced(project):
    prepare(project, {"ex01": "approved", "ex02": "approved"})
    day = publish_module.settings(project, "example")["quota"]["day"]
    (project.output_dir / ".quota.json").write_text(json.dumps({day: {"units": 7000, "inserts": 3}}), encoding="utf-8")
    report = eligibility(project, "example", ["ex01", "ex02"], "unlisted")
    assert [item["episode"] for item in report["eligible"]] == ["ex01"]
    assert "quota" in report["ineligible"][0]["reasons"][0]
    assert report["quota"]["units_used"] == 7000 and report["quota"]["inserts_used"] == 3


# ---------------------------------------------------------------- confirmation binding
def test_confirmations_are_single_use_and_expire():
    now = [0.0]
    confirmations = Confirmations(ttl=300, clock=lambda: now[0])
    nonce, ttl = confirmations.issue({"episodes": []}, confirmation_phrase(2))
    assert ttl == 300 and confirmations.consume(nonce)["phrase"] == "UPLOAD 2 VIDEOS"
    with pytest.raises(PublishError) as reused:
        confirmations.consume(nonce)
    assert reused.value.status == 410
    late, _ = confirmations.issue({"episodes": []}, "UPLOAD 1 VIDEO")
    now[0] = 301
    with pytest.raises(PublishError):
        confirmations.consume(late)


def test_start_spawns_child_once_and_rejects_reuse_and_wrong_phrase(project, dashboard, launched):
    prepare(project, {"ex01": "approved", "ex02": "approved"})
    _, body = preview(dashboard, ["ex01"])
    status, wrong = post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 2 VIDEOS"})
    assert status == 422 and "UPLOAD 1 VIDEO" in wrong["error"]
    status, _ = post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 410  # the wrong phrase consumed it
    _, body = preview(dashboard, ["ex01"])
    status, started = post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 202 and started["status"] == "queued"
    assert launched[0][1:3] == ["-m", "vlp.dashboard.publish_worker"] and "--allow-public" not in launched[0]
    assert post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})[0] == 410
    job = PublishStore(project.output_dir / "dashboard-publish.sqlite").get(started["id"])
    assert [item["episode"] for item in job["episodes"]] == ["ex01"] and job["privacy"] == "unlisted"


def test_expired_confirmation_is_rejected(project, monkeypatch, launched):
    prepare(project, {"ex01": "approved"})
    monkeypatch.setattr("vlp.dashboard.app.Confirmations", lambda: Confirmations(ttl=-1))
    with running(project) as server:
        _, body = preview(server, ["ex01"])
        status, payload = post(server, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 410 and "expired" in payload["error"]
    assert launched == []


@pytest.mark.parametrize("change", ["video", "bundle", "privacy"])
def test_confirmation_is_bound_to_exact_hashes(project, dashboard, launched, change):
    pipe = prepare(project, {"ex01": "approved", "ex02": "approved"})
    _, body = preview(dashboard, ["ex01", "ex02"])
    assert body["confirmation_phrase"] == "UPLOAD 2 VIDEOS"
    if change == "video":
        (pipe.ep_dir("ex02") / "final.mp4").write_bytes(b"swapped")
    elif change == "bundle":
        (pipe.ep_dir("ex02") / "captions.srt").write_text("changed", encoding="utf-8")
    else:
        channel = project.root / "config" / "channel.yaml"
        channel.write_text(channel.read_text(encoding="utf-8").replace("@TestChannel", "@Other"), encoding="utf-8")
    status, payload = post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 2 VIDEOS"})
    assert status == 409 and "Preview again" in payload["error"]
    assert launched == []


def test_concurrent_publish_and_running_worker_return_409(project, dashboard, monkeypatch):
    prepare(project, {"ex01": "approved"})
    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", lambda argv, **kwargs: Child(alive=True))
    _, body = preview(dashboard, ["ex01"])
    assert post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})[0] == 202
    _, body = preview(dashboard, ["ex01"])
    status, payload = post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 409 and "Another dashboard job" in payload["error"]


def test_project_lock_held_by_worker_returns_409(project, dashboard, launched):
    prepare(project, {"ex01": "approved"})
    _, body = preview(dashboard, ["ex01"])
    with FileLock(str(project.output_dir / "autopilot.db") + ".lock"):
        status, payload = post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 409 and "project lock" in payload["error"]
    assert launched == []


def test_child_start_failure_is_reported_safely(project, dashboard, monkeypatch):
    prepare(project, {"ex01": "approved"})

    def broken(argv, **kwargs):
        raise OSError("/secret/path/python not found")

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", broken)
    _, body = preview(dashboard, ["ex01"])
    status, payload = post(dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 503 and "/secret" not in json.dumps(payload)
    job = PublishStore(project.output_dir / "dashboard-publish.sqlite").list("example")[0]
    assert job["status"] == "failed" and job["results"][0]["error_code"] == "WORKER_START_FAILED"


# ---------------------------------------------------------------- worker, outcomes, retry and audit
def start_job(server, episodes, phrase):
    _, body = preview(server, episodes)
    status, started = post(server, "/api/publish/start", {"nonce": body["nonce"], "confirmation": phrase})
    assert status == 202
    return started["id"]


def test_worker_uploads_and_status_reports_outcomes_and_audit(project, dashboard, launched, fake_yt):
    prepare(project, {"ex01": "approved", "ex02": "approved"})
    token = token_of(dashboard)
    job_id = start_job(dashboard, ["ex01", "ex02"], "UPLOAD 2 VIDEOS")
    process(project, job_id, client=fake_yt, media=fake_media)
    assert fake_yt.insert_calls == 2
    assert {body["status"]["privacyStatus"] for body in fake_yt.store.values()} == {"unlisted"}
    status, payload = request(dashboard, "GET", f"/api/publish/status?id={job_id}")
    job = json.loads(payload)["job"]
    assert status == 200 and job["status"] == "completed" and not job["retry_possible"]
    assert [item["url"] for item in job["results"]] == ["https://youtu.be/VID1", "https://youtu.be/VID2"]
    status, payload = request(dashboard, "GET", "/api/publish/status?series=example")
    listing = json.loads(payload)
    assert listing["enabled"] is True and listing["jobs"][0]["id"] == job_id
    assert listing["privacy_options"] == ["private", "unlisted"]
    assert_safe(project, listing)
    lines = [json.loads(line) for line in audit_path(project).read_text(encoding="utf-8").splitlines()]
    assert [line["event"] for line in lines] == ["start", "result", "result"]
    assert all(line["source"] == "dashboard" and line["utc"].endswith("Z") for line in lines)
    assert lines[1]["episodes"][0]["video_id"] == "VID1" and lines[1]["episodes"][0]["video_sha256"]
    raw = audit_path(project).read_text(encoding="utf-8")
    assert token not in raw and str(project.root) not in raw and "oauth" not in raw.lower()
    # a second preview now reports them as uploaded
    _, body = preview(dashboard, ["ex01"])
    assert body["eligible"] == [] and body["ineligible"][0]["reasons"] == ["Already uploaded."]


def test_episode_changed_after_start_is_skipped_by_worker(project, dashboard, launched, fake_yt):
    pipe = prepare(project, {"ex01": "approved"})
    job_id = start_job(dashboard, ["ex01"], "UPLOAD 1 VIDEO")
    (pipe.ep_dir("ex01") / "final.mp4").write_bytes(b"tampered")
    process(project, job_id, client=fake_yt, media=fake_media)
    job = PublishStore(project.output_dir / "dashboard-publish.sqlite").get(job_id)
    assert job["status"] == "failed" and job["results"][0]["status"] == "skipped"
    assert fake_yt.insert_calls == 0


def test_interrupted_upload_retries_failed_only_without_duplicate(project, dashboard, launched, fake_yt):
    prepare(project, {"ex01": "approved", "ex02": "approved"})
    calls = {"n": 0}
    original = fake_yt.thumbnails

    def flaky():
        def set_(videoId, media_body):
            calls["n"] += 1
            if videoId == "VID2" and calls["n"] == 2:
                raise RuntimeError("network down")
            return original().set(videoId=videoId, media_body=media_body)
        return type("T", (), {"set": staticmethod(set_)})()

    fake_yt.thumbnails = flaky
    job_id = start_job(dashboard, ["ex01", "ex02"], "UPLOAD 2 VIDEOS")
    process(project, job_id, client=fake_yt, media=fake_media)
    store = PublishStore(project.output_dir / "dashboard-publish.sqlite")
    job = store.get(job_id)
    assert job["status"] == "partial"
    assert [item["status"] for item in job["results"]] == ["uploaded", "failed"]
    assert job["results"][1]["error_code"] == "UPLOAD_FAILED"
    # plain preview refuses the unfinished upload; retry continues it
    _, plain = preview(dashboard, ["ex02"])
    assert plain["eligible"] == [] and "did not finish" in plain["ineligible"][0]["reasons"][0]
    status, retry = post(dashboard, "/api/publish/retry", {"job": job_id})
    assert status == 200 and [item["episode"] for item in retry["eligible"]] == ["ex02"]
    assert retry["confirmation_phrase"] == "UPLOAD 1 VIDEO"
    status, started = post(dashboard, "/api/publish/start", {"nonce": retry["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 202
    process(project, started["id"], client=fake_yt, media=fake_media)
    second = store.get(started["id"])
    assert second["status"] == "completed" and second["retry_of"] == job_id
    assert second["results"][0]["video_id"] == "VID2"
    assert fake_yt.insert_calls == 2  # VID2 was never inserted twice
    assert post(dashboard, "/api/publish/retry", {"job": started["id"]})[0] == 409


def test_dead_worker_is_reported_interrupted_with_terminal_recovery(project, dashboard, launched):
    prepare(project, {"ex01": "approved"})
    job_id = start_job(dashboard, ["ex01"], "UPLOAD 1 VIDEO")
    store = PublishStore(project.output_dir / "dashboard-publish.sqlite")
    store.update(job_id, status="running", episode="ex01", result_status="running")
    status, payload = request(dashboard, "GET", f"/api/publish/status?id={job_id}")
    job = json.loads(payload)["job"]
    assert status == 200
    assert job["status"] == "interrupted" and job["retry_possible"]
    assert "terminal_command" not in job["results"][0] and "vlp " not in payload.decode()
    assert "--abandon" not in payload.decode() and "--allow-public" not in payload.decode()


def test_quota_exceeded_during_upload_stops_cleanly(project, dashboard, launched, fake_yt, monkeypatch):
    prepare(project, {"ex01": "approved", "ex02": "approved"})
    job_id = start_job(dashboard, ["ex01", "ex02"], "UPLOAD 2 VIDEOS")
    quota_error = RuntimeError("quota exceeded")
    quota_error.status_code = 403
    fake_yt.fail_insert = quota_error
    process(project, job_id, client=fake_yt, media=fake_media)
    job = PublishStore(project.output_dir / "dashboard-publish.sqlite").get(job_id)
    assert [(item["status"], item["error_code"]) for item in job["results"]] == [
        ("failed", "QUOTA_EXCEEDED"), ("skipped", "QUOTA_EXCEEDED"),
    ]
    assert fake_yt.store == {}


def test_missing_sign_in_never_opens_browser(project, dashboard, launched, monkeypatch):
    prepare(project, {"ex01": "approved"})
    job_id = start_job(dashboard, ["ex01"], "UPLOAD 1 VIDEO")
    seen = []

    def no_token(channel, reset=False, *, interactive=True):
        seen.append(interactive)
        raise UploadError("YouTube sign-in is missing or expired. Run vlp auth in a terminal.")

    monkeypatch.setattr("vlp.delivery.upload.build_client", no_token)
    process(project, job_id)
    job = PublishStore(project.output_dir / "dashboard-publish.sqlite").get(job_id)
    assert seen == [False] and job["results"][0]["error_code"] == "AUTH_REQUIRED"


def test_build_client_non_interactive_refuses_without_token(project, monkeypatch):
    pytest.importorskip("google_auth_oauthlib")
    import google_auth_oauthlib.flow as flow

    from vlp.delivery.upload import build_client

    monkeypatch.setattr(flow.InstalledAppFlow, "from_client_secrets_file",
                        classmethod(lambda cls, *a, **k: pytest.fail("interactive sign-in attempted")))
    with pytest.raises(UploadError, match="vlp auth"):
        build_client(project.channel(), interactive=False)


def test_project_busy_worker_records_safe_failure(project, dashboard, launched, fake_yt):
    prepare(project, {"ex01": "approved"})
    job_id = start_job(dashboard, ["ex01"], "UPLOAD 1 VIDEO")
    with FileLock(str(project.output_dir / "autopilot.db") + ".lock"):
        process(project, job_id, client=fake_yt, media=fake_media)
    job = PublishStore(project.output_dir / "dashboard-publish.sqlite").get(job_id)
    assert job["status"] == "failed" and job["error_code"] == "PROJECT_BUSY"
    assert fake_yt.insert_calls == 0


def test_cli_upload_still_works_unchanged(project, fake_yt):
    pipe = prepare(project, {"ex01": "approved"})
    assert pipe.upload(None, limit=None, privacy=None, allow_public=False, client=fake_yt, media=fake_media) == ["VID1"]
