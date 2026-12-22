"""Sprint 4: the remaining screen issues.

The batch page lives on the Planner (old /?run= links redirect), Resume and Retry redo only lessons whose
inputs changed, topics can be edited, source PDFs are never demanded, preview links need a real render,
times are IST, the manual brief is a plain checklist, and approval next steps have no terminal commands.
"""

import contextlib
import http.client
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest

from vlp.cli import build_parser
from vlp.dashboard.app import command, create_server
from vlp.dashboard.inputs import (
    INPUT_CODES,
    inputs_changed_at,
    parse_utc,
    record_topic_edit,
    resume_selection,
    topic_edits,
    unchanged_since,
)
from vlp.dashboard.planner import Plan, PlanError
from vlp.dashboard.reasons import annotate_generation_job
from vlp.dashboard.snapshot import batch_view, run_series_key
from vlp.dashboard.status import derive_status
from vlp.manifest import StateStore
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.orchestrator.worker import redo_list
from vlp.script.providers import LESSON_SPEC, ManualProvider, lesson_checklist

FUTURE = time.time() + 10_000


def store(project):
    return WorkflowStore(project.output_dir / "autopilot.db")


def set_job(project, run, episode, status, code=None, updated=None):
    with store(project)._transaction() as db:
        db.execute("UPDATE jobs SET status=?, error_code=?, updated_utc=? WHERE run_id=? AND episode=?",
                   (status, code, updated, run, episode))


def statuses(project, run):
    return {job["episode"]: job["status"] for job in store(project).jobs(run)}


def touch(path, when):
    os.utime(path, (when, when))


def act(project, **fields):
    plan = Plan(project, "example")
    run = plan.change({"rev": plan.rev, **fields})
    return plan, run


def row(project, episode):
    return next(r for r in Plan(project, "example").snapshot()["rows"] if r["episode"] == episode)


# ---- when inputs changed

@pytest.mark.parametrize(("value", "expected"), [
    (None, None), ("", None), (True, None), (False, None), (float("nan"), None), (float("inf"), None),
    ("not a time", None), ([], None), (0, 0.0), (12.5, 12.5), ("1970-01-01T00:00:10Z", 10.0),
    ("1970-01-01T05:30:10+05:30", 10.0),
])
def test_parse_utc_edge_cases(value, expected):
    assert parse_utc(value) == expected


def test_unchanged_since_needs_an_input_reason_and_no_newer_input(project):
    series = project.series("example")
    lesson = series.lesson_path("ex01")
    touch(lesson, FUTURE - 100)
    assert unchanged_since(series, "ex01", "QA_FAILED", FUTURE)
    # Network, quota and worker problems are not input problems: always tried again.
    for code in ("TIMEOUT", "TRANSIENT", "QUOTA", "RETRY_LIMIT", "PROJECT_BUSY", "STALE_INPUT", None, ""):
        assert code not in INPUT_CODES
        assert not unchanged_since(series, "ex01", code, FUTURE)
    # No time recorded, or no series: never hold a lesson back.
    assert not unchanged_since(series, "ex01", "QA_FAILED", None)
    assert not unchanged_since(series, "ex01", "QA_FAILED", "garbage")
    assert not unchanged_since(None, "ex01", "QA_FAILED", FUTURE)
    # Editing the lesson counts as a change.
    touch(lesson, FUTURE + 5)
    assert not unchanged_since(series, "ex01", "QA_FAILED", FUTURE)


def test_template_answer_key_slide_plan_and_topic_edits_are_inputs(project):
    series = project.series("example")
    touch(series.lesson_path("ex01"), FUTURE - 100)
    assert inputs_changed_at(series, "ex01") == FUTURE - 100
    template = series.subject_dir / "templates" / "ex01.json"
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text("[]", encoding="utf-8")
    touch(template, FUTURE + 1)
    assert inputs_changed_at(series, "ex01") == FUTURE + 1
    key = series.subject_dir / "answer-keys" / "2025-a.json"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text("{}", encoding="utf-8")
    touch(key, FUTURE + 2)
    assert inputs_changed_at(series, "ex01") == FUTURE + 2
    plan = series.lesson_path("ex01").with_suffix(".slide-plan.md")
    plan.write_text("plan", encoding="utf-8")
    touch(plan, FUTURE + 3)
    assert inputs_changed_at(series, "ex01") == FUTURE + 3
    style = project.root / "config" / "style.yaml"
    style.write_text("{}" + chr(10), encoding="utf-8")
    touch(style, FUTURE + 3.5)
    assert inputs_changed_at(series, "ex01") == FUTURE + 3.5
    record_topic_edit(series, "ex01", FUTURE + 4)
    assert topic_edits(series) == {"ex01": FUTURE + 4}
    assert inputs_changed_at(series, "ex01") == FUTURE + 4
    # Unknown lessons and a corrupt edit log do not crash.
    assert inputs_changed_at(series, "nope") >= 0
    (series.out_dir / "topic-edits.json").write_text("[not json", encoding="utf-8")
    assert topic_edits(series) == {}
    (series.out_dir / "topic-edits.json").write_text('{"ex01": "x", "ex02": true, "ex03": 5}', encoding="utf-8")
    assert topic_edits(series) == {"ex03": 5.0}


def test_resume_selection_splits_only_lessons_that_need_a_person(project):
    series = project.series("example")
    touch(series.lesson_path("ex01"), FUTURE - 100)
    jobs = [
        {"episode": "ex01", "status": "needs_input", "error_code": "QA_FAILED", "updated_utc": FUTURE},
        {"episode": "ex02", "status": "needs_input", "error_code": "TIMEOUT", "updated_utc": FUTURE},
        {"episode": "ex03", "status": "paused", "error_code": None, "updated_utc": FUTURE},
        {"episode": "ex04", "status": "needs_input", "error_code": "QA_FAILED", "updated_utc": None},
        {"episode": "ex05", "status": "ready_for_review", "error_code": None, "updated_utc": None},
    ]
    assert resume_selection(series, jobs) == (["ex02", "ex04"], ["ex01"])
    assert resume_selection(series, []) == ([], [])
    assert resume_selection(None, jobs[:1]) == (["ex01"], [])


# ---- the worker resumes only the lessons it is told to redo

def test_workflow_control_redo_requeues_only_listed_lessons(project):
    db = store(project)
    run = db.start("content/series/example.yaml", ["ex01", "ex02", "ex03"], config={"tts": "silent"})
    set_job(project, run, "ex01", "paused")
    set_job(project, run, "ex02", "needs_input", "QA_FAILED")
    set_job(project, run, "ex03", "needs_input", "TIMEOUT")
    assert db.control(run, pause=False, redo=["ex03", "unknown", "ex03"])
    assert statuses(project, run) == {"ex01": "queued", "ex02": "needs_input", "ex03": "queued"}
    set_job(project, run, "ex01", "paused")
    assert db.control(run, pause=False, redo=[])
    assert statuses(project, run)["ex01"] == "queued"
    assert statuses(project, run)["ex02"] == "needs_input"
    # Remote (Telegram) resume never redoes lessons that need a person, even when told to.
    set_job(project, run, "ex01", "paused")
    db.control(run, pause=False, remote=False, redo=None)
    assert statuses(project, run) == {"ex01": "queued", "ex02": "queued", "ex03": "queued"}


def test_redo_option_and_worker_command():
    assert redo_list(None) is None
    assert redo_list("") == []
    assert redo_list(" a, b,,c ") == ["a", "b", "c"]
    args = build_parser().parse_args(["autopilot", "resume", "--run", "r1", "--redo", ""])
    assert args.redo == "" and args.run == "r1"
    assert build_parser().parse_args(["autopilot", "resume", "--run", "r1"]).redo is None
    assert build_parser().parse_args(["autopilot", "dashboard"]).timezone == "Asia/Kolkata"
    argv = command(Path("."), "resume", "run1", ["ex01", "ex02"])
    assert argv[-5:] == ["resume", "--redo", "ex01,ex02", "--run", "run1"]
    assert command(Path("."), "resume", "run1", [])[-4:] == ["--redo", "", "--run", "run1"]
    assert command(Path("."), "resume", "run1")[-3:] == ["resume", "--run", "run1"]
    for bad in (["../x"], ["a,b"], [""]):
        with pytest.raises(ValueError, match="invalid workflow command"):
            command(Path("."), "resume", "run1", bad)
    with pytest.raises(ValueError, match="invalid workflow command"):
        command(Path("."), "scheduled-resume", "run1", ["ex01"])


# ---- Continue (Resume) and Make videos (Retry) on the Planner

def test_planner_continue_redoes_only_changed_lessons(project):
    series = project.series("example")
    lesson = series.lesson_path("ex01")
    touch(lesson, FUTURE - 100)
    db = store(project)
    run = db.start("content/series/example.yaml", ["ex01", "ex02"], config={"tts": "silent"})
    set_job(project, run, "ex01", "needs_input", "QA_FAILED", FUTURE)
    set_job(project, run, "ex02", "ready_for_review", None, FUTURE)
    with pytest.raises(PlanError, match=r"Nothing can continue yet\. Nothing changed since ex01"):
        act(project, action="continue", run=run)
    # A paused lesson continues; the unchanged one is left waiting and named.
    set_job(project, run, "ex02", "paused", None, FUTURE)
    plan, returned = act(project, action="continue", run=run)
    assert returned == run and plan.redo == []
    assert [item["episode"] for item in plan.skipped] == ["ex01"]
    # Once the lesson changes, Continue redoes it.
    touch(lesson, FUTURE + 10)
    plan, _ = act(project, action="continue", run=run)
    assert plan.redo is None and plan.skipped == []  # nothing held back: plain resume


def test_pause_and_continue_do_not_need_a_fresh_queue_revision(project):
    db = store(project)
    run = db.start("content/series/example.yaml", ["ex01"], config={"tts": "silent"})
    Plan(project, "example").change({"rev": "stale", "action": "pause", "run": run})
    assert statuses(project, run) == {"ex01": "paused"}
    assert Plan(project, "example").change({"rev": "stale", "action": "continue", "run": run}) == run
    with pytest.raises(ValueError, match="Queue changed"):
        Plan(project, "example").change({"rev": "stale", "action": "up", "episode": "ex02"})
    with pytest.raises(PlanError, match="no longer exists"):
        Plan(project, "example").change({"rev": "stale", "action": "pause", "run": "missing"})


def test_make_videos_refuses_an_unchanged_failed_lesson(project):
    series = project.series("example")
    lesson = series.lesson_path("ex01")
    touch(lesson, FUTURE - 100)
    db = store(project)
    run = db.start("content/series/example.yaml", ["ex01"], config={"tts": "silent"})
    set_job(project, run, "ex01", "failed", "QA_FAILED", FUTURE)
    plan = Plan(project, "example")
    assert "Nothing changed since ex01" in (plan.readiness("ex01", validate=False) or "")
    with pytest.raises(PlanError, match="Nothing changed since ex01 last stopped"):
        plan.change({"rev": plan.rev, "action": "run_selected", "episodes": '["ex01"]', "voice": "silent"})
    # A network failure is not an input problem; it is not held back.
    set_job(project, run, "ex01", "failed", "TRANSIENT", FUTURE)
    assert Plan(project, "example").readiness("ex01", validate=False) is None
    set_job(project, run, "ex01", "failed", "QA_FAILED", FUTURE)
    touch(lesson, FUTURE + 1)
    assert Plan(project, "example").readiness("ex01", validate=False) is None


def test_generation_retry_note_when_nothing_changed(project):
    series = project.series("example")
    for item in series.data["episodes"]:
        if item["id"] in ("ex02", "ex03"):
            item["lesson"] = f"content/lessons/example/{item['id']}-missing.json"
    job = {"provider": "manual", "action": "script", "updated_utc": "2999-01-01T00:00:00Z", "results": [
        {"episode": "ex02", "status": "failed", "error_code": "GENERATION_FAILED"},
        {"episode": "ex03", "status": "failed", "error_code": "PROJECT_BUSY"},
        {"episode": "ex01", "status": "generated"},
    ]}
    results = {r["episode"]: r for r in annotate_generation_job(series, job)["results"]}
    assert "Nothing changed since ex02 failed" in results["ex02"]["retry_note"]
    assert results["ex03"]["retry_note"] is None
    assert "retry_note" not in results["ex01"]
    old = annotate_generation_job(series, {**job, "updated_utc": "2000-01-01T00:00:00Z"})
    assert all(r.get("retry_note") is None for r in old["results"])
    unknown = annotate_generation_job(series, {**job, "updated_utc": None})
    assert all(r.get("retry_note") is None for r in unknown["results"])


# ---- edit a topic

def test_edit_topic_changes_only_that_topic(project):
    path = project.series("example").path
    before = path.read_text(encoding="utf-8")
    plan, _ = act(project, action="edit_topic", episode="ex02", topic='  New "quoted" \\ topic: #1  वार ')
    after = path.read_text(encoding="utf-8")
    assert Plan(project, "example").topics["ex02"] == 'New "quoted" \\ topic: #1 वार'
    assert plan.result["message"].startswith("Topic of ex02 saved.")
    assert "lesson file is not changed" in plan.result["message"]
    changed = [(a, b) for a, b in zip(before.splitlines(), after.splitlines(), strict=True) if a != b]
    assert len(changed) == 1 and "Second" in changed[0][0]
    assert "ex02" in topic_edits(project.series("example"))
    # Unchanged topic: nothing written.
    plan, _ = act(project, action="edit_topic", episode="ex02", topic='New "quoted" \\ topic: #1 वार')
    assert "unchanged" in plan.result["message"]
    assert path.read_text(encoding="utf-8") == after


def test_edit_topic_works_on_planner_added_flow_records(project):
    act(project, action="add", episode="new01", topic="Old")
    act(project, action="edit_topic", episode="new01", topic="Fresh")
    assert Plan(project, "example").topics["new01"] == "Fresh"
    assert row(project, "new01")["can_edit_topic"] is True


@pytest.mark.parametrize("topic", ["", "   ", "x" * 201, "bad\x00char"])
def test_edit_topic_rejects_bad_topics(project, topic):
    before = project.series("example").path.read_bytes()
    with pytest.raises(PlanError, match="1 to 200"):
        act(project, action="edit_topic", episode="ex02", topic=topic)
    assert project.series("example").path.read_bytes() == before


def test_edit_topic_refuses_unknown_protected_and_busy_lessons(project):
    with pytest.raises(PlanError, match="Choose a lesson"):
        act(project, action="edit_topic", episode="nope", topic="x")
    with pytest.raises(ValueError, match="Queue changed"):
        Plan(project, "example").change({"rev": "stale", "action": "edit_topic", "episode": "ex02", "topic": "x"})
    with StateStore(project.series("example").out_dir).open() as states:
        states.episode("ex03").data["state"] = "approved"
    with pytest.raises(PlanError, match="left unchanged"):
        act(project, action="edit_topic", episode="ex03", topic="x")
    assert row(project, "ex03")["can_edit_topic"] is False
    run = store(project).start("content/series/example.yaml", ["ex02"], config={"tts": "silent"})
    set_job(project, run, "ex02", "running")
    with pytest.raises(PlanError, match="being worked on"):
        act(project, action="edit_topic", episode="ex02", topic="x")
    # A lesson in a paused batch may be renamed.
    set_job(project, run, "ex02", "paused")
    act(project, action="edit_topic", episode="ex02", topic="Renamed")
    assert Plan(project, "example").topics["ex02"] == "Renamed"


def test_edit_topic_refuses_a_series_file_it_cannot_edit_safely(project):
    path = project.series("example").path
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('    topic: "Second"\n', ""), encoding="utf-8")
    with pytest.raises(PlanError, match="series file"):
        act(project, action="edit_topic", episode="ex02", topic="x")
    assert path.read_text(encoding="utf-8") == text.replace('    topic: "Second"\n', "")


# ---- sources are never demanded; preview links need a real render

def test_lessons_are_never_held_for_source_pdfs(project):
    act(project, action="add", episode="new01", topic="No lesson yet")
    new = row(project, "new01")
    assert new["display_status"] == "Needs lesson"
    assert "PDF" not in new["next_action"] and "source" not in new["next_action"].lower()
    for readiness in ("missing", "processing", "failed", "unknown"):
        status = derive_status(None, has_lesson=False, source_readiness=readiness, source_required=True)
        assert status["display_status"] == "Needs lesson"


def test_rows_offer_a_preview_only_for_rendered_videos(project):
    assert all(r["preview"] is False for r in Plan(project, "example").snapshot()["rows"])
    series = project.series("example")
    with StateStore(series.out_dir).open() as states:
        states.episode("ex01").data["state"] = "rendered"
    # Rendered state but no video file: still no preview link.
    assert row(project, "ex01")["preview"] is False
    folder = series.episode_dir("ex01")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "final.mp4").write_bytes(b"\0" * 32)
    assert row(project, "ex01")["preview"] is True


# ---- batch view on the Planner

def test_batch_view_one_row_per_lesson_with_history_and_counts(project):
    series = project.series("example")
    touch(series.lesson_path("ex01"), FUTURE - 100)
    db = store(project)
    old = db.start("content/series/example.yaml", ["ex01"], config={"tts": "silent"})
    set_job(project, old, "ex01", "failed", "QA_FAILED", 1_000_000)
    run = db.start("content/series/example.yaml", ["ex01", "ex02", "ex03"], config={"tts": "edge"})
    set_job(project, run, "ex01", "needs_input", "QA_FAILED", FUTURE)
    set_job(project, run, "ex02", "ready_for_review", None, FUTURE)
    set_job(project, run, "ex03", "paused", None, None)
    before = db.path.read_bytes()
    view = batch_view(project, run, time.time())
    assert db.path.read_bytes() == before
    assert view is not None
    assert view["series"] == "example" and view["voice"] == "edge" and not view["preview_only"]
    assert [lesson["episode"] for lesson in view["lessons"]] == ["ex01", "ex02", "ex03"]
    assert view["counts"] == {"total": 3, "working": 0, "paused": 1, "needs_you": 1, "failed": 0, "ready": 1,
                              "unchanged": 0}
    lesson = view["lessons"][0]
    assert lesson["topic"] and lesson["left_waiting"] is True and lesson["preview"] is False
    assert len(lesson["history"]) == 1 and lesson["history"][0]["run_id"] == old
    assert lesson["history"][0]["updated_utc"] == "1970-01-12T13:46:40Z"
    assert view["lessons"][1]["history"] == []
    assert view["can_resume"] and not view["can_pause"] and not view["active"]
    assert view["status"] == "paused"
    assert "secret" not in json.dumps(view) and "digest" not in json.dumps(view)
    assert run_series_key(project, run) == "example"
    assert run_series_key(project, "missing") is None and run_series_key(project, "../x") is None
    assert batch_view(project, "missing", time.time()) is None
    assert batch_view(project, "../bad", time.time()) is None


def test_batch_view_history_is_capped_and_tracks_live_work(project):
    db = store(project)
    for _ in range(7):
        db.start("content/series/example.yaml", ["ex01"], config={"tts": "silent"})
        with db._transaction() as conn:
            conn.execute("UPDATE jobs SET status='failed'")
    run = db.start("content/series/example.yaml", ["ex01"], config={"tts": "silent"})
    view = batch_view(project, run, time.time())
    assert len(view["lessons"][0]["history"]) == 5
    assert view["counts"]["working"] == 1 and view["can_pause"] and view["active"]
    assert view["preview_only"] and view["status"] == "queued"


def test_batch_view_without_a_database(project):
    assert batch_view(project, "abc", time.time()) is None
    assert run_series_key(project, "abc") is None


# ---- old links redirect to the Planner; legacy controls still work

@contextlib.contextmanager
def server(project, monkeypatch, launches):
    class Active:
        def poll(self):
            return None

    def spawn(argv, **_kwargs):
        launches.append(argv)
        return Active()

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", spawn)
    with create_server(project, "", 0, ZoneInfo("Asia/Kolkata")) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield srv.server_port
        finally:
            srv.shutdown()
            thread.join(3)


def call(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        return response.status, response.getheader("Location"), response.read()
    finally:
        conn.close()


def token_and_headers(port):
    html = call(port, "GET", "/ui/")[2]
    match = re.search(rb'name="csrf-token" content="([^"]+)"', html)
    assert match
    headers = {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}
    return match[1].decode(), headers


def test_http_batch_api_redirects_and_legacy_resume(project, monkeypatch):
    series = project.series("example")
    touch(series.lesson_path("ex01"), FUTURE - 100)
    run = store(project).start("content/series/example.yaml", ["ex01", "ex02"], config={"tts": "silent"})
    set_job(project, run, "ex01", "needs_input", "QA_FAILED", FUTURE)
    set_job(project, run, "ex02", "needs_input", "TIMEOUT", FUTURE)
    launches: list = []
    with server(project, monkeypatch, launches) as port:
        status, _, body = call(port, "GET", "/api/batch?run=" + run)
        assert status == 200 and json.loads(body)["run_id"] == run
        status, _, body = call(port, "GET", "/api/batch?run=missing")
        assert status == 404 and "not found" in json.loads(body)["error"]
        assert call(port, "GET", "/api/batch")[0] == 404
        assert call(port, "GET", "/api/batch?run=../x")[0] == 400
        status, location, body = call(port, "GET", "/?run=" + run)
        assert status == 303 and location == f"/ui/?series=example&run={run}#planner"
        assert b"Video lesson queue" not in body
        status, location, _ = call(port, "GET", "/?run=unknown")
        assert status == 303 and location == "/ui/?run=unknown#planner"
        assert call(port, "GET", "/")[1] == "/ui/"
        token, headers = token_and_headers(port)
        status, location, _ = call(port, "POST", "/resume?run=" + run, urlencode({"token": token}), headers)
        assert status == 303 and location == f"/ui/?series=example&run={run}#planner"
        # The unchanged QA failure stays waiting; the network failure is tried again.
        assert launches[-1][-5:] == ["resume", "--redo", "ex02", "--run", run]
        status, location, _ = call(port, "POST", "/pause?run=" + run, urlencode({"token": token}), headers)
        assert status == 303 and location == f"/ui/?series=example&run={run}#planner"


def test_http_planner_continue_passes_redo_to_the_worker(project, monkeypatch):
    series = project.series("example")
    touch(series.lesson_path("ex01"), FUTURE - 100)
    run = store(project).start("content/series/example.yaml", ["ex01", "ex02"], config={"tts": "silent"})
    set_job(project, run, "ex01", "needs_input", "QA_FAILED", FUTURE)
    set_job(project, run, "ex02", "paused", None, FUTURE)
    launches: list = []
    with server(project, monkeypatch, launches) as port:
        token, headers = token_and_headers(port)
        status, _, body = call(port, "POST", "/api/planner", urlencode({
            "token": token, "series": "example", "rev": "stale", "action": "continue", "run": run,
        }), headers)
        assert status == 200
        result = json.loads(body)
        assert result["run_id"] == run and result["skipped"][0]["episode"] == "ex01"
        assert launches[-1][-4:] == ["--redo", "", "--run", run]
        # A second press while that worker runs is refused, not doubled.
        status, _, body = call(port, "POST", "/api/planner", urlencode({
            "token": token, "series": "example", "rev": "stale", "action": "continue", "run": run,
        }), headers)
        assert status == 409 and len(launches) == 1


# ---- the manual brief is a plain checklist

def test_manual_brief_is_a_plain_checklist(tmp_path):
    out = tmp_path / "ep1.json"
    brief = {"episode": {"id": "ep1", "topic": "वार"}, "language": "mr", "theme": "chai_hybrid",
             "audience": "Class 4", "duration_seconds": {"duration_min": 150, "duration_max": 600},
             "research_file": "research/ep1.md", "research_text": "W1: a note", "sources": "msce/class-4"}
    ManualProvider().write(brief, out)
    text = out.with_suffix(".brief.md").read_text(encoding="utf-8")
    assert text.startswith("# Lesson checklist: वार (ep1)")
    assert "- [ ] Open the Planner, find ep1 and press Finish lesson." in text
    assert "2 min 30 s to 10 min 0 s" in text and "W1: a note" in text and "optional" in text
    assert LESSON_SPEC[:40] not in text and "Return ONE JSON" not in text and "```" not in text
    assert "vlp " not in text
    assert json.loads(out.read_text(encoding="utf-8"))["meta"]["status"] == "draft"


def test_checklist_handles_missing_details():
    text = lesson_checklist({})
    assert text.startswith("# Lesson checklist:") and "## Steps" in text
    assert "Video length" not in lesson_checklist({"duration_seconds": {"duration_min": 0, "duration_max": 5}})
    assert "Video length" not in lesson_checklist({"duration_seconds": {"duration_min": 9, "duration_max": 5}})
    assert "## Research notes" not in lesson_checklist({"research_text": "   "})


def test_batch_history_restarts_filters_and_worker_isolation(project, monkeypatch):
    launches = []
    with server(project, monkeypatch, launches) as port:
        assert json.loads(call(port, "GET", "/api/batches")[2])["rows"] == []
        assert not (project.output_dir / "autopilot.db").exists()
    db = store(project)
    runs = []
    for i in range(27):
        run = db.start("content/series/example.yaml", ["ex01", "ex02"], config={"tts": "silent"})
        runs.append(run)
        with db._transaction() as conn:
            conn.execute("UPDATE runs SET created_utc=? WHERE run_id=?", (i * 86400, run))
            conn.execute("UPDATE jobs SET status='skipped' WHERE run_id=?", (run,))
    set_job(project, runs[-1], "ex01", "running")
    set_job(project, runs[-1], "ex02", "queued")
    set_job(project, runs[-2], "ex01", "ready_for_review")
    set_job(project, runs[-2], "ex02", "failed", "QA_FAILED")
    set_job(project, runs[-3], "ex01", "needs_input", "DRAFT")
    original = [dict(job) for job in db.jobs(runs[-1])]
    for _ in range(2):
        with server(project, monkeypatch, launches) as port:
            def listing(**fields):
                code, _, body = call(port, "GET", "/api/batches?" + urlencode(fields))
                assert code == 200
                return json.loads(body)

            page = listing()
            assert page["totalElements"] == 27 and page["totalPages"] == 3
            assert [r["run_id"] for r in page["rows"]] == runs[::-1][:10]
            assert page["rows"][0]["counts"]["working"] == page["rows"][0]["counts"]["waiting"] == 1
            assert page["rows"][1]["counts"]["ready"] == page["rows"][1]["counts"]["failed"] == 1
            assert page["rows"][2]["counts"]["needs_you"] == page["rows"][2]["counts"]["done"] == 1
            assert page["rows"][0]["voice"] == "silent"
            assert page["rows"][0]["subject"] == "reasoning"
            assert listing(size=25, page=1)["rows"][0]["run_id"] == runs[1]
            assert len(listing(size=50)["rows"]) == 27
            assert listing(page=500)["page"] == 2
            assert listing(search="EXAMPLE LESSONS", exam="demo-exam", series="example",
                           paper="paper-1", status="partial")["totalElements"] == 2
            assert listing(search=runs[2].upper())["totalElements"] == 1
            assert listing(paper="other")["rows"] == []
            assert listing(**{"from": "1970-01-02", "to": "1970-01-02"})["rows"][0]["run_id"] == runs[1]
            for bad in ("size=100", "page=-1", "page=1&page=2", "status=madeup", "foo=x",
                        "from=2026-02-30", "from=2026-12-01&to=2026-01-01", "search=" + "x" * 201):
                assert call(port, "GET", "/api/batches?" + bad)[0] == 400
            assert call(port, "GET", "/api/batches", headers={"Host": "invalid.test"})[0] == 403
            details = json.loads(call(port, "GET", "/api/batch?run=" + runs[-2])[2])
            assert details["status"] == page["rows"][1]["status"] == "partial"
            assert not details["lessons"][0]["preview"]
            assert details["lessons"][1]["message"]
            assert details["lessons"][1]["history"]
    assert [dict(job) for job in db.jobs(runs[-1])] == original
    assert not launches
