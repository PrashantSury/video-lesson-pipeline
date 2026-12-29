"""Sprint 1: the blockers that stopped one finished lesson from reaching a preview."""

import contextlib
import http.client
import json
import re
import sqlite3
import threading
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest

from vlp.dashboard.app import create_server
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.generation_worker import process
from vlp.dashboard.planner import Plan
from vlp.dashboard.reasons import (
    explain_code,
    explain_generation_error,
    qa_problems,
    template_blockers,
    workflow_reason,
)
from vlp.dashboard.snapshot import workflow_jobs
from vlp.dashboard.status import derive_status
from vlp.delivery import publish
from vlp.lessons.lesson import LessonError
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.script.template import AnswerResolution, KeyReviewRequired, Passage, Question, compose, spoken_topic

KEY = "demo-exam/class-5/paper-1/reasoning/2020-a"


def add(project, episode, topic):
    plan = Plan(project, "example")
    plan.change({"rev": plan.rev, "action": "add", "episode": episode, "topic": topic})


def write_template(project, episode, records):
    folder = project.series("example").subject_dir / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{episode}.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")


READING = {"kind": "reading", "id": "read", "language": "mr", "heading": "वार",
           "body": ["सोमवार नंतर मंगळवार येतो."]}
MCQ = {"id": "q1", "key": KEY, "q": 1, "language": "mr", "prompt": "आज कोणता वार आहे?",
       "options": ["सोमवार", "मंगळवार"]}


def row_for(project, episode):
    return next(r for r in Plan(project, "example").snapshot()["rows"] if r["episode"] == episode)


# ---- 1. drafts say "Needs content", never "In progress"

def test_draft_row_needs_content_and_is_not_started(project):
    add(project, "ex04", "Draft topic")
    lesson = project.series("example").lesson_path("ex04")
    lesson.parent.mkdir(parents=True, exist_ok=True)
    lesson.write_text(json.dumps({"meta": {"status": "draft"}}), encoding="utf-8")
    plan = Plan(project, "example")
    assert "ex04" not in plan.ready
    row = row_for(project, "ex04")
    assert row["status"] == "Needs content" and row["display_status"] == "Needs content"
    assert "Needs content" in row["reason"] and "draft" in row["next_action"]


def test_parked_draft_batch_job_is_not_in_progress(project):
    add(project, "ex04", "Draft topic")
    lesson = project.series("example").lesson_path("ex04")
    lesson.parent.mkdir(parents=True, exist_ok=True)
    lesson.write_text(json.dumps({"meta": {"status": "draft"}}), encoding="utf-8")
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start("content/series/example.yaml", ["ex04"], config={"tts": "silent"})
    with contextlib.closing(sqlite3.connect(db.path)) as conn, conn:
        conn.execute("UPDATE jobs SET status='needs_input', error_code='DRAFT' WHERE run_id=?", (run,))
    row = row_for(project, "ex04")
    assert row["display_status"] == "Needs content" and row["status"] == "Needs content"
    assert row["run_id"] == run


def test_parked_non_draft_job_shows_the_real_reason(project):
    add(project, "ex04", "Topic")
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start("content/series/example.yaml", ["ex04"], config={"tts": "silent"})
    with contextlib.closing(sqlite3.connect(db.path)) as conn, conn:
        conn.execute("UPDATE jobs SET status='needs_input', error_code='KEY_MISSING' WHERE run_id=?", (run,))
    row = row_for(project, "ex04")
    assert row["display_status"] == "Failed or action required"
    assert row["reason"].startswith("Needs answer key")


# ---- 2. missing template file is named

def test_missing_template_is_named_on_the_job(project):
    add(project, "ex04", "Synthetic topic")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04"], "template", "script")
    process(project, job["id"])
    result = store.get(job["id"])["results"][0]
    assert result["status"] == "failed" and result["error_code"] == "TEMPLATE_MISSING"
    assert result["message"].startswith("No template file for ex04")
    assert not project.series("example").lesson_path("ex04").exists()


def test_generation_failure_keeps_the_underlying_reason(project, monkeypatch):
    add(project, "ex04", "Topic")

    class FakePipeline:
        def __init__(self, series):
            self.series = series

        def script(self, *args, **kwargs):
            raise RuntimeError("synthetic disk problem")

    monkeypatch.setattr("vlp.dashboard.generation_worker.Pipeline", FakePipeline)
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04"], "manual", "script")
    process(project, job["id"])
    result = store.get(job["id"])["results"][0]
    assert result["error_code"] == "GENERATION_FAILED" and "synthetic disk problem" in result["message"]
    assert "synthetic disk problem" in row_for(project, "ex04")["reason"]


# ---- 3. leading topic number and other digits in Marathi speech

def test_spoken_topic_drops_only_a_leading_number():
    assert spoken_topic("2. सरावन मईन्यात (कविता)") == "सरावन मईन्यात (कविता)"
    assert spoken_topic("३) कविता") == "कविता"
    assert spoken_topic("Class 4 poem") == "Class 4 poem"
    assert spoken_topic("12") == "12"


def test_template_hook_does_not_speak_the_leading_number(project):
    brief = {"episode": {"id": "x", "topic": "3. वार"}, "language": "mr", "theme": "chai_hybrid",
             "verified_figures": []}
    passage = Passage("read", "mr", "वार", ("सोमवार नंतर मंगळवार येतो.",), None, "reading")
    data = compose(brief, [passage], project.root)
    hook = data["slides"][0]
    assert hook["title"] == "3. वार" and data["title"] == "3. वार"
    assert not re.search(r"[0-9०-९]", hook["say"][0]["text"])


def test_leading_number_topic_generates_end_to_end(project):
    add(project, "ex04", "2. वार")
    write_template(project, "ex04", [READING])
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04"], "template", "script")
    process(project, job["id"])
    result = store.get(job["id"])["results"][0]
    assert result["status"] == "generated", result


def test_other_digits_in_a_marathi_topic_are_reported_before_the_run(project):
    add(project, "ex04", "वर्ग 4 कविता")
    write_template(project, "ex04", [READING])
    blockers = template_blockers(project.series("example"), "ex04", "वर्ग 4 कविता")
    assert [code for code, _ in blockers] == ["SPEECH"]
    row = row_for(project, "ex04")
    assert row["status"] == "Needs input" and "digits" in row["reason"]
    assert "ex04" not in Plan(project, "example").ready


def test_speech_validation_error_is_plain():
    error = LessonError("lesson is invalid:\n- slide 1: digits or % in 'mr' speech ('आजचा विषय 3'): "
                        "write numbers as words so the voice reads them correctly")
    code, message = explain_generation_error(error, "lesson-0301")
    assert code == "SPEECH" and "Marathi speech cannot read digits in lesson-0301" in message
    assert "slide 1" in message


# ---- 4. missing answer key

def test_missing_answer_key_is_reported_before_and_during_the_run(project):
    add(project, "ex04", "प्रश्न सराव")
    write_template(project, "ex04", [MCQ])
    blockers = template_blockers(project.series("example"), "ex04", "प्रश्न सराव")
    assert blockers and "answer key" in blockers[0][1].lower()
    assert row_for(project, "ex04")["status"] == "Needs input"
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04"], "template", "script")
    process(project, job["id"])
    result = store.get(job["id"])["results"][0]
    assert result["status"] == "failed" and "answer key" in result["message"].lower()
    assert not project.series("example").lesson_path("ex04").exists()


def test_key_review_exception_is_plain():
    question = Question("q1", KEY, 3, "p", ("a", "b"), "mr")
    exc = KeyReviewRequired("needs_review: q1 (k Q3): Missing official answer key",
                            AnswerResolution(question, None, "Missing official answer key"))
    code, message = explain_generation_error(exc, "lesson-0301")
    assert code == "KEY_MISSING" and message.startswith("Needs answer key: lesson-0301")


# ---- 5. QA: chapters from the scaffold and the real duration

def test_manual_scaffold_chapters_merge_short_slides():
    lesson = {"meta": {"generated_by": "manual"}, "slides": [{"chapter": c} for c in "ABCD"]}
    timeline = {"slides": [{"start": s} for s in (0, 4, 30, 60)]}
    assert [t for t, _ in publish.chapters(lesson, timeline)] == [0, 30, 60]
    authored = {"meta": {}, "slides": lesson["slides"]}
    assert [t for t, _ in publish.chapters(authored, timeline)] == [0, 4, 30, 60]


def test_qa_failure_reports_the_real_duration(project):
    problems = qa_problems({"duration_180_240s": {"pass": False, "value": 95.2},
                            "audio_present": {"pass": True, "value": True}, "_pass": False})
    assert len(problems) == 1 and problems[0].startswith("Too short: the video is 95.2 seconds long, under the 180–")
    assert "Nothing was added to pad it" in problems[0] and "Add more lesson content" not in problems[0]
    series = project.series("example")
    out = series.episode_dir("ex01")
    out.mkdir(parents=True, exist_ok=True)
    (out / "qa.json").write_text(json.dumps({"duration_180_240s": {"pass": False, "value": 95.2}}), encoding="utf-8")
    assert "95.2 seconds" in workflow_reason("QA_FAILED", "ex01", series)
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start("content/series/example.yaml", ["ex01"], config={"tts": "edge"})
    with contextlib.closing(sqlite3.connect(db.path)) as conn, conn:
        conn.execute("UPDATE jobs SET status='needs_input', error_code='QA_FAILED' WHERE run_id=?", (run,))
    job = workflow_jobs(project, run_id=run)[0]
    assert "95.2 seconds" in job["results"][0]["message"]


def test_workflow_results_without_a_code_have_no_error(project):
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start("content/series/example.yaml", ["ex01"], config={"tts": "silent"})
    result = workflow_jobs(project, run_id=run)[0]["results"][0]
    assert result["error_code"] is None and result["message"] is None


# ---- 6. bulk generation skips existing lessons and continues

def test_bulk_generation_skips_existing_and_continues(project):
    add(project, "ex04", "Existing")
    add(project, "ex05", "New")
    existing = project.series("example").lesson_path("ex04")
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text('{"keep": true}', encoding="utf-8")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04", "ex05"], "manual", "script")
    process(project, job["id"])
    result = store.get(job["id"])
    assert result["status"] == "completed"
    assert [r["status"] for r in result["results"]] == ["skipped", "draft"]
    assert result["results"][0]["error_code"] == "LESSON_EXISTS"
    assert "ex04 already has a lesson" in result["results"][0]["message"]
    assert existing.read_text(encoding="utf-8") == '{"keep": true}'


@pytest.fixture
def dashboard(project):
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(3)


def post(server, path, fields):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        conn.request("GET", "/ui/")
        page = conn.getresponse().read()
    token = re.search(rb'<meta name="csrf-token" content="([^"]+)"', page).group(1).decode()
    headers = {"Origin": f"http://127.0.0.1:{server.server_port}",
               "Content-Type": "application/x-www-form-urlencoded"}
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        conn.request("POST", path, urlencode({"token": token, **fields}), headers)
        response = conn.getresponse()
        return response.status, json.loads(response.read() or b"{}")


def test_generation_api_names_existing_lessons(project, dashboard, monkeypatch):
    add(project, "ex04", "Existing")
    add(project, "ex05", "New")
    existing = project.series("example").lesson_path("ex04")
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text('{"keep": true}', encoding="utf-8")

    class Child:
        def poll(self):
            return None

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", lambda argv, **kwargs: Child())
    fields = {"series": "example", "provider": "manual", "action": "script"}
    status, body = post(dashboard, "/api/generation", {**fields, "episodes": json.dumps(["ex04"])})
    assert status == 409 and "ex04" in body["error"] and "never overwritten" in body["error"]
    status, body = post(dashboard, "/api/generation", {**fields, "episodes": json.dumps(["ex04", "ex05"])})
    assert status == 202 and body["skipped"] == ["ex04"]


# ---- 7. the batch can render a real voice; silent stays preview-only

def test_planner_start_can_choose_the_real_voice(project):
    plan = Plan(project, "example")
    run = plan.change({"rev": plan.rev, "action": "start", "episodes": '["ex01"]', "voice": "edge"})
    assert WorkflowStore(project.output_dir / "autopilot.db").run(run)["tts"] == "edge"
    plan = Plan(project, "example")
    with pytest.raises(ValueError):
        plan.change({"rev": plan.rev, "action": "start", "episodes": '["ex01"]', "voice": "elevenlabs"})
    plan = Plan(project, "example")
    silent = plan.change({"rev": plan.rev, "action": "start", "episodes": '["ex02"]'})
    assert WorkflowStore(project.output_dir / "autopilot.db").run(silent)["tts"] == "silent"


def test_silent_preview_status_is_unchanged():
    status = derive_status("qa_passed", has_lesson=True, source_readiness="ready", preview_only=True)
    assert status["display_status"] == "Preview only"


def test_every_code_has_a_plain_message():
    for code in ("TEMPLATE_MISSING", "KEY_MISSING", "SPEECH", "DRAFT", "LESSON_EXISTS", "QA_FAILED",
                 "GENERATION_FAILED", "RENDER_FAILED"):
        message = explain_code(code, "lesson-0301")
        assert message and code not in message
    assert explain_code(None) is None
