"""Sprint 5: upload approved videos from the Planner, private or unlisted only, never automatically.

Fake YouTube client and media only; no network and no real credentials.
"""

import json
import sqlite3
from contextlib import closing

import pytest

from conftest import fake_media
from test_dashboard_publish import (
    post,
    prepare,
    preview,
    request,
    running,
    start_job,
    token_of,
)
from vlp.dashboard.planner import Plan
from vlp.dashboard.publish import PublishStore, eligibility
from vlp.dashboard.publish_worker import process
from vlp.dashboard.snapshot import board_snapshot
from vlp.dashboard.status import derive_status
from vlp.manifest import StateStore

pytest_plugins = ["test_dashboard_publish"]


def rows(project):
    return {row["episode"]: row for row in Plan(project, "example").snapshot()["rows"]}


def board(project):
    return {row["id"]: row for row in board_snapshot(project)["episodes"]}


def state_of(project, episode):
    with StateStore(project.series("example").out_dir).open(read_only=True) as store:
        return store.episode(episode).state


NO_COMMAND = ("vlp ", "--by", "--enable-publish", "terminal")


def plain(text):
    return not any(word in text.lower() if word == "terminal" else word in text for word in NO_COMMAND)


# ---------------------------------------------------------------- plain status and next step

def test_approved_not_uploaded_and_uploaded_have_plain_status_on_planner_and_board(project):
    prepare(project, {"ex01": "approved", "ex02": "uploaded", "ex03": "qa_passed"})
    planner, rows_board = rows(project), board(project)
    for view in (planner, rows_board):
        assert view["ex01"]["display_status"] == "Approved, not uploaded"
        assert "Upload approved videos" in view["ex01"]["next_action"]
        assert "private or unlisted" in view["ex01"]["next_action"]
        assert "until you confirm" in view["ex01"]["next_action"]
        assert view["ex02"]["display_status"] == "Uploaded"
        assert view["ex03"]["display_status"] == "Needs approval"
        for episode in ("ex01", "ex02", "ex03"):
            assert plain(view[episode]["next_action"]), view[episode]["next_action"]


def test_approved_lesson_changed_after_approval_is_not_shown_as_ready_to_upload(project):
    prepare(project, {"ex01": "approved"})
    lesson = project.series("example").lesson_path("ex01")
    data = json.loads(lesson.read_text(encoding="utf-8"))
    data["title"] = data["title"] + " (edited)"
    lesson.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert rows(project)["ex01"]["display_status"] == "Approved, needs a new video"
    report = eligibility(project, "example", ["ex01"], "unlisted")
    assert report["eligible"] == []


def test_unfinished_upload_is_shown_as_not_finished(project):
    prepare(project, {"ex01": "approved"})
    with StateStore(project.series("example").out_dir).open() as store:
        store.episode("ex01").data["upload"] = {"privacy": "unlisted"}
    for view in (rows(project), board(project)):
        assert view["ex01"]["display_status"] == "Approved, upload not finished"
        assert "Retry" in view["ex01"]["next_action"] and plain(view["ex01"]["next_action"])


def test_status_mapping_for_approved_without_drift_information():
    assert derive_status("approved", has_lesson=True, source_readiness="ready")["display_status"] \
        == "Approved, not uploaded"
    assert derive_status("approved", has_lesson=True, source_readiness="ready", drift=False)["display_status"] \
        == "Approved, not uploaded"


# ---------------------------------------------------------------- nothing uploads without a person

def test_reaching_ready_for_review_or_approval_starts_no_upload(project, launched):
    prepare(project, {"ex01": "qa_passed", "ex02": "approved"})
    with running(project, enable_publish=True) as server:
        for path in ("/api/publish/status?series=example", "/api/planner?series=example", "/api/board"):
            request(server, "GET", path)
        Plan(project, "example").snapshot()
    assert launched == []
    assert not (project.output_dir / "dashboard-publish.sqlite").exists()
    assert state_of(project, "ex01") == "qa_passed" and state_of(project, "ex02") == "approved"


def test_preview_alone_never_uploads_and_start_needs_the_typed_confirmation(project, dashboard, launched, fake_yt):
    prepare(project, {"ex01": "approved"})
    status, body = preview(dashboard, ["ex01"], "private")
    assert status == 200 and [item["episode"] for item in body["eligible"]] == ["ex01"]
    assert launched == [] and state_of(project, "ex01") == "approved"
    status, _ = post(
        dashboard, "/api/publish/start", {"nonce": body["nonce"], "confirmation": "yes"})
    assert status == 422 and launched == []
    process_calls = fake_yt.insert_calls
    assert process_calls == 0 and state_of(project, "ex01") == "approved"


# ---------------------------------------------------------------- unapproved, private, unlisted, public

@pytest.mark.parametrize("state", ["qa_passed"])
def test_unapproved_video_is_refused(project, dashboard, launched, state):
    prepare(project, {"ex01": state})
    status, body = preview(dashboard, ["ex01"], "unlisted")
    assert status == 200 and body["eligible"] == [] and body["nonce"] is None
    assert "Not approved" in " ".join(body["ineligible"][0]["reasons"])
    assert plain(" ".join(body["ineligible"][0]["reasons"]))
    assert launched == [] and state_of(project, "ex01") == state


def test_worker_skips_a_video_whose_approval_was_lost_after_confirmation(project, dashboard, launched, fake_yt):
    prepare(project, {"ex01": "approved"})
    job_id = start_job(dashboard, ["ex01"], "UPLOAD 1 VIDEO")
    with StateStore(project.series("example").out_dir).open() as store:
        store.episode("ex01").data.pop("approval", None)
    process(project, job_id, client=fake_yt, media=fake_media)
    assert fake_yt.insert_calls == 0 and fake_yt.store == {}
    assert state_of(project, "ex01") != "uploaded"


@pytest.mark.parametrize("privacy", ["private", "unlisted"])
def test_approved_video_uploads_with_the_chosen_private_or_unlisted_privacy(
        project, dashboard, launched, fake_yt, privacy):
    prepare(project, {"ex01": "approved", "ex02": "qa_passed"})
    status, body = preview(dashboard, ["ex01"], privacy)
    assert status == 200 and body["privacy"] == privacy and body["confirmation_phrase"] == "UPLOAD 1 VIDEO"
    status, started = post(dashboard, "/api/publish/start",
                           {"nonce": body["nonce"], "confirmation": "UPLOAD 1 VIDEO"})
    assert status == 202 and len(launched) == 1
    process(project, started["id"], client=fake_yt, media=fake_media)
    assert fake_yt.insert_calls == 1
    assert [item["status"]["privacyStatus"] for item in fake_yt.store.values()] == [privacy]
    assert state_of(project, "ex01") == "uploaded" and state_of(project, "ex02") == "qa_passed"
    assert rows(project)["ex01"]["display_status"] == "Uploaded"


@pytest.mark.parametrize("privacy", ["public", "PUBLIC", "", "friends"])
def test_public_or_unknown_privacy_is_refused_before_any_upload(project, dashboard, launched, privacy):
    prepare(project, {"ex01": "approved"})
    status, _body = preview(dashboard, ["ex01"], privacy)
    assert status in {400, 422} and launched == []
    assert state_of(project, "ex01") == "approved"


def test_public_privacy_is_refused_even_if_the_channel_allows_public(project, dashboard, launched):
    prepare(project, {"ex01": "approved"})
    channel = project.root / "config" / "channel.yaml"
    text = channel.read_text(encoding="utf-8")
    channel.write_text(text.replace("allow_public: false", "allow_public: true"), encoding="utf-8")
    status, _ = preview(dashboard, ["ex01"], "public")
    assert status == 422 and launched == []


def test_worker_never_uploads_a_stored_job_marked_public(project, fake_yt):
    prepare(project, {"ex01": "approved"})
    store = PublishStore(project.output_dir / "dashboard-publish.sqlite")
    job = store.create({"series": "example", "privacy": "unlisted", "resume": [],
                        "episodes": [["ex01", "x", "y"]]})
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE publish_jobs SET privacy='public' WHERE id=?", (job["id"],))
    process(project, job["id"], client=fake_yt, media=fake_media)
    assert fake_yt.insert_calls == 0 and fake_yt.store == {}
    assert state_of(project, "ex01") == "approved"
    assert store.get(job["id"])["status"] == "failed"


# ---------------------------------------------------------------- publishing disabled and already uploaded

def test_publishing_disabled_refuses_every_upload_request(project, launched):
    prepare(project, {"ex01": "approved"})
    with running(project, enable_publish=False) as server:
        token = token_of(server)
        for path, fields in (
            ("/api/publish/preview", {"series": "example", "episodes": '["ex01"]', "privacy": "private"}),
            ("/api/publish/start", {"nonce": "x", "confirmation": "UPLOAD 1 VIDEO"}),
            ("/api/publish/retry", {"job": "a" * 32}),
        ):
            status, body = post(server, path, fields, token)
            assert status == 403 and body["enabled"] is False and plain(body["error"])
    assert launched == [] and state_of(project, "ex01") == "approved"


def test_already_uploaded_video_is_never_uploaded_again(project, dashboard, launched, fake_yt):
    prepare(project, {"ex01": "uploaded"})
    status, body = preview(dashboard, ["ex01"], "unlisted")
    assert status == 200 and body["eligible"] == [] and body["nonce"] is None
    assert body["ineligible"][0]["reasons"] == ["Already uploaded."]
    assert launched == [] and fake_yt.insert_calls == 0
    assert state_of(project, "ex01") == "uploaded"


def test_second_upload_of_the_same_video_is_refused_after_it_was_uploaded(project, dashboard, launched, fake_yt):
    prepare(project, {"ex01": "approved"})
    job_id = start_job(dashboard, ["ex01"], "UPLOAD 1 VIDEO")
    process(project, job_id, client=fake_yt, media=fake_media)
    assert fake_yt.insert_calls == 1
    _, body = preview(dashboard, ["ex01"], "private")
    assert body["eligible"] == [] and body["ineligible"][0]["reasons"] == ["Already uploaded."]
    assert fake_yt.insert_calls == 1


# ---------------------------------------------------------------- plain words on the screens

def test_review_summary_next_steps_have_no_terminal_commands(project):
    from vlp.dashboard.artifacts import human_review_summary
    prepare(project, {"ex01": "qa_passed", "ex02": "approved"})
    for episode in ("ex01", "ex02"):
        data = human_review_summary(project, "example", episode)
        assert data is not None
        assert all(plain(step) for step in data["next_steps"]), data["next_steps"]


def test_publish_eligibility_reasons_have_no_terminal_commands(project):
    prepare(project, {"ex01": "qa_passed", "ex02": "uploaded"})
    report = eligibility(project, "example", ["ex01", "ex02"], "private")
    for item in report["ineligible"]:
        assert plain(" ".join(item["reasons"])), item["reasons"]
