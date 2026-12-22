"""Sprint 3: a non-technical user finishes a lesson on the Planner, without JSON or the terminal."""

import contextlib
import http.client
import json
import re
import threading
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest

from vlp.dashboard.app import create_server
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.lesson_form import (
    FormError,
    is_untouched_draft,
    move_draft_aside,
    plain_problem,
    save_form,
)
from vlp.dashboard.planner import Plan, PlanError
from vlp.dashboard.reasons import annotate_generation_job, retry_note
from vlp.dashboard.status import derive_status
from vlp.manifest import StateStore
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.pipeline import Pipeline

FILLED = {
    "title": "वारांचे गणित",
    "hook": "नमस्कार मित्रांनो! आज आपण वारांचे गणित शिकूया.",
    "heading": "सात वार",
    "points": ["आठवड्यात सात वार असतात.", "सात दिवसांनी तोच वार परत येतो."],
    "question": "आज सोमवार आहे. तीन दिवसांनंतर कोणता वार असेल?",
    "options": ["बुधवार", "गुरुवार", "शुक्रवार", "मंगळवार"],
    "answer": "2",
    "why": "सोमवारपासून तीन वार पुढे मोजले, की गुरुवार येतो.",
    "recap_heading": "आज काय शिकलो?",
    "recap_points": ["आठवड्यात सात वार.", "सात दिवसांनी तोच वार."],
}


def add(project, episode, topic):
    plan = Plan(project, "example")
    plan.change({"rev": plan.rev, "action": "add", "episode": episode, "topic": topic})


def draft(project, episode, topic="Topic"):
    add(project, episode, topic)
    Pipeline(project.series("example")).script(episode, provider="manual", offline=True)
    return project.series("example").lesson_path(episode)


def row_for(project, episode):
    return next(r for r in Plan(project, "example").snapshot()["rows"] if r["episode"] == episode)


def act(project, **fields):
    plan = Plan(project, "example")
    plan.change({"rev": plan.rev, **fields})
    return plan.result


def write_template(project, episode):
    folder = project.series("example").subject_dir / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{episode}.json").write_text(json.dumps([{
        "kind": "reading", "id": "read", "language": "mr", "heading": "वार",
        "body": ["सोमवार नंतर मंगळवार येतो."],
    }], ensure_ascii=False), encoding="utf-8")


# ---- plain status and one next step on every row

def test_every_row_has_a_plain_status_and_one_next_step(project):
    draft(project, "ex04")
    add(project, "ex05", "Nothing yet")
    rows = Plan(project, "example").snapshot()["rows"]
    for row in rows:
        assert row["display_status"] and row["next_action"]
        assert not re.search(r"\b[A-Z]{3,}_[A-Z_]+\b", row["next_action"])  # no raw codes
        assert "meta.status" not in row["next_action"] and "vlp " not in row["next_action"]
    by_id = {row["episode"]: row for row in rows}
    assert "Finish lesson" in by_id["ex04"]["next_action"]
    assert derive_status(None, has_lesson=False, source_readiness="ready")["next_action"] == (
        "Choose I'll write it myself or Build it from a template file")


# ---- the draft form

def test_draft_row_offers_the_form_with_empty_parts(project):
    draft(project, "ex04")
    row = row_for(project, "ex04")
    assert row["form"] == {"title": "Topic", "hook": "", "heading": "", "points": [], "question": "",
                           "options": [], "answer": None, "why": "", "recap_heading": "", "recap_points": []}
    assert row_for(project, "ex01")["form"] is None  # finished lessons written elsewhere are not opened


def test_saving_part_of_the_form_keeps_the_draft(project):
    path = draft(project, "ex04")
    result = act(project, action="save_lesson", episode="ex04",
                 lesson=json.dumps({**FILLED, "recap_points": []}))
    assert result["finished"] is False and result["missing"] == ["Recap points"]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["meta"]["status"] == "draft"
    assert row_for(project, "ex04")["form"]["hook"] == FILLED["hook"]  # reopens with the saved text


def test_saving_a_complete_form_removes_the_draft_flag_and_validates(project):
    path = draft(project, "ex04")
    result = act(project, action="save_lesson", episode="ex04", lesson=json.dumps(FILLED))
    assert result["finished"] is True and result["missing"] == [] and result["warnings"] == []
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "status" not in data["meta"] and data["meta"]["edited_with"] == "planner form"
    practice = data["slides"][2]
    assert practice["options"] == FILLED["options"] and practice["answer"] == 2
    assert {"timer": 5} in practice["say"]
    check = act(project, action="check_lesson", episode="ex04")
    assert check["ok"] is True and check["problems"] == []
    assert "Make videos" in check["notes"][0]
    row = row_for(project, "ex04")
    assert row["display_status"] == "Ready to render" and row["can_run"] is True
    assert Pipeline(project.series("example")).script("ex04", provider="manual", offline=True).startswith("ex04: scripted")
    run = Plan(project, "example")
    started = run.change({"rev": run.rev, "action": "run_selected", "episodes": '["ex04"]'})
    assert [j["episode"] for j in WorkflowStore(project.output_dir / "autopilot.db").jobs(started)] == ["ex04"]


def test_form_text_with_digits_is_warned_and_check_lesson_says_so_plainly(project):
    draft(project, "ex04")
    result = act(project, action="save_lesson", episode="ex04",
                 lesson=json.dumps({**FILLED, "hook": "आज 3 वार शिकूया."}))
    assert result["finished"] is True
    assert any("Opening" in w and "digits" in w and "words" in w for w in result["warnings"])
    check = act(project, action="check_lesson", episode="ex04")
    assert check["ok"] is False
    assert any(p.startswith("Opening:") and "digits" in p for p in check["problems"])
    assert not any("slide 1" in p or "speech_rules" in p for p in check["problems"])


def test_check_lesson_lists_empty_parts_of_a_draft(project):
    draft(project, "ex04")
    check = act(project, action="check_lesson", episode="ex04")
    assert check["ok"] is False
    assert "Still empty: Opening (what the video says first)." in check["problems"]
    assert "Still empty: Correct option." in check["problems"]


def test_check_lesson_names_a_missing_lesson_and_template(project):
    add(project, "ex05", "Nothing yet")
    check = act(project, action="check_lesson", episode="ex05")
    assert check["ok"] is False and "I'll write it myself" in check["problems"][0]
    with pytest.raises(PlanError):
        act(project, action="check_lesson", episode="nope")


def test_form_never_edits_a_lesson_made_elsewhere(project):
    path = project.series("example").lesson_path("ex01")
    before = path.read_bytes()
    with pytest.raises(PlanError, match="left unchanged"):
        act(project, action="save_lesson", episode="ex01", lesson=json.dumps(FILLED))
    assert path.read_bytes() == before


def test_form_rejects_bad_input_plainly(project):
    draft(project, "ex04")
    series = project.series("example")
    with pytest.raises(FormError):
        save_form(series, "ex04", {"unknown": "x"})
    with pytest.raises(FormError, match="too long"):
        save_form(series, "ex04", {**FILLED, "hook": "x" * 700})
    with pytest.raises(PlanError, match="invalid"):
        act(project, action="save_lesson", episode="ex04", lesson="{not json")


def test_form_refuses_approved_lessons(project):
    draft(project, "ex04")
    with StateStore(project.series("example").out_dir).open() as store:
        ep = store.episode("ex04")
        ep.data["state"] = "approved"
    with pytest.raises(PlanError, match="left unchanged"):
        act(project, action="save_lesson", episode="ex04", lesson=json.dumps(FILLED))


def test_plain_problem_translations():
    assert plain_problem("slide 3: answer must be an option number 1..4", form=True) == \
        "Practice question: choose which option is correct."
    assert plain_problem("slide 2: no narration in 'say'", form=False) == "Slide 2: there is nothing to say on this part."
    assert plain_problem("youtube.title is required", form=True) == "The video title is missing."


# ---- an untouched draft blocks the template: move it aside with a backup

def test_untouched_draft_is_detected_and_edited_drafts_are_not(project):
    path = draft(project, "ex04")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert is_untouched_draft(data)
    data["slides"][1]["heading"] = "My heading"
    assert not is_untouched_draft(data)


def test_untouched_draft_blocking_a_template_is_explained_and_moved_aside(project):
    path = draft(project, "ex04", "वार")
    write_template(project, "ex04")
    row = row_for(project, "ex04")
    assert row["can_move_draft"] is True
    assert "empty draft" in row["reason"] and "Move draft aside" in row["reason"]
    original = path.read_bytes()
    result = act(project, action="move_draft", episode="ex04")
    assert not path.exists()
    backup = project.series("example").out_dir / result["moved"]
    assert backup.read_bytes() == original
    assert "moved aside" in result["message"]
    assert row_for(project, "ex04")["can_move_draft"] is False
    Pipeline(project.series("example")).script("ex04", provider="template", offline=True)
    assert json.loads(path.read_text(encoding="utf-8"))["meta"].get("status") != "draft"


def test_edited_or_finished_lessons_are_never_moved(project):
    path = draft(project, "ex04")
    act(project, action="save_lesson", episode="ex04", lesson=json.dumps({**FILLED, "why": ""}))
    assert row_for(project, "ex04")["can_move_draft"] is False
    before = path.read_bytes()
    with pytest.raises(PlanError, match="left unchanged"):
        act(project, action="move_draft", episode="ex04")
    assert path.read_bytes() == before
    finished = project.series("example").lesson_path("ex01")
    keep = finished.read_bytes()
    with pytest.raises(FormError):
        move_draft_aside(project.series("example"), "ex01")
    assert finished.read_bytes() == keep


# ---- failure reasons on the job card survive a retry; say when a retry cannot help

def test_retry_note_until_the_template_is_added(project):
    add(project, "ex04", "Topic")
    series = project.series("example")
    note = retry_note(series, "ex04", "Topic", "template", "script")
    assert note and note.startswith("Retrying will not help until") and "No template file" in note
    write_template(project, "ex04")
    assert retry_note(series, "ex04", "Topic", "template", "script") is None


def test_generation_job_card_keeps_the_reason_and_notes_retry(project):
    add(project, "ex04", "Topic")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04"], "template", "script")
    store.update(job["id"], episode="ex04", result_status="failed", result_error="GENERATION_FAILED")
    annotated = annotate_generation_job(project.series("example"), store.get(job["id"]))
    result = annotated["results"][0]
    assert result["message"] == "Lesson generation failed for ex04."
    assert result["retry_note"].startswith("Retrying will not help")


def test_row_keeps_the_last_failure_while_a_retry_runs(project):
    add(project, "ex04", "Topic")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    first = store.create("example", ["ex04"], "template", "script")
    store.update(first["id"], status="failed", progress=100)
    store.update(first["id"], episode="ex04", result_status="failed", result_error="TEMPLATE_MISSING",
                 result_message="No template file for ex04.")
    second = store.create("example", ["ex04"], "template", "script")
    store.update(second["id"], status="running")
    store.update(second["id"], episode="ex04", result_status="running")
    row = row_for(project, "ex04")
    assert row["reason"] == "Trying again. Last time: No template file for ex04."


# ---- lesson-01: an older render with no voice record is not a failure

def test_qa_passed_without_voice_record_is_not_a_failure(project):
    with StateStore(project.series("example").out_dir).open() as store:
        ep = store.episode("ex02")
        ep.data["state"] = "qa_passed"
        ep.data.pop("render_provenance", None)
    row = row_for(project, "ex02")
    assert row["display_status"] == "Needs a real-voice video"
    assert "Make videos" in row["next_action"] and "real voice" in row["next_action"]
    status = derive_status("qa_passed", has_lesson=True, source_readiness="ready", voice_unrecorded=True)
    assert status["display_status"] == "Needs a real-voice video"
    assert derive_status("approved", has_lesson=True, source_readiness="ready", error=True,
                         voice_unrecorded=True)["display_status"] == "Failed or action required"


# ---- sign-off and approval are shown as next steps, never done automatically

def test_needs_approval_next_step_points_to_how_to_approve():
    status = derive_status("qa_passed", has_lesson=True, source_readiness="ready")
    assert status["display_status"] == "Needs approval" and "What to do next" in status["next_action"]
    review = derive_status("scripted", has_lesson=True, source_readiness="ready", open_review=True)
    assert review["display_status"] == "Needs review" and "review note" in review["next_action"]


# ---- batches start only the selected rows

def test_legacy_start_uses_selected_rows_not_the_first_available(project):
    plan = Plan(project, "example")
    with pytest.raises(PlanError, match="Select lessons"):
        plan.change({"rev": plan.rev, "action": "start", "limit": "2"})
    plan = Plan(project, "example")
    run = plan.change({"rev": plan.rev, "action": "start", "episodes": '["ex03"]'})
    assert [j["episode"] for j in WorkflowStore(project.output_dir / "autopilot.db").jobs(run)] == ["ex03"]


# ---- over HTTP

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


def request(server, method, path, fields=None):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        conn.request("GET", "/ui/")
        page = conn.getresponse().read()
    token = re.search(rb'<meta name="csrf-token" content="([^"]+)"', page).group(1).decode()
    headers = {"Origin": f"http://127.0.0.1:{server.server_port}",
               "Content-Type": "application/x-www-form-urlencoded"}
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        body = urlencode({"token": token, **fields}) if fields is not None else None
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        return response.status, json.loads(response.read() or b"{}")


def test_form_save_and_check_over_http(project, dashboard):
    draft(project, "ex04")
    _, plan = request(dashboard, "GET", "/api/planner?series=example")
    status, body = request(dashboard, "POST", "/api/planner", {
        "series": "example", "rev": plan["revision"], "action": "save_lesson", "episode": "ex04",
        "lesson": json.dumps(FILLED),
    })
    assert status == 200 and body["result"]["finished"] is True
    status, body = request(dashboard, "POST", "/api/planner", {
        "series": "example", "rev": body["plan"]["revision"], "action": "check_lesson", "episode": "ex04",
    })
    assert status == 200 and body["result"]["ok"] is True


def test_generation_api_explains_an_untouched_draft(project, dashboard, monkeypatch):
    draft(project, "ex04")
    write_template(project, "ex04")
    status, body = request(dashboard, "POST", "/api/generation", {
        "series": "example", "provider": "template", "action": "script", "episodes": '["ex04"]',
    })
    assert status == 409 and "empty draft" in body["error"] and "Move draft aside" in body["error"]


def test_jobs_api_carries_retry_notes(project, dashboard):
    add(project, "ex04", "Topic")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04"], "template", "script")
    store.update(job["id"], status="failed", progress=100, error_code="GENERATION_FAILED")
    store.update(job["id"], episode="ex04", result_status="failed", result_error="TEMPLATE_MISSING",
                 result_message="No template file for ex04.")
    status, body = request(dashboard, "GET", "/api/jobs?series=example")
    result = body["jobs"][0]["results"][0]
    assert status == 200 and result["message"] == "No template file for ex04."
    assert result["retry_note"].startswith("Retrying will not help")


def test_planner_series_catalog_handles_paperless_and_unreadable_sibling(project, dashboard):
    (project.root / "content/series/jnvst-mental.yaml").write_text(
        "name: jnvst-mental\n"
        "language: mr\n"
        "playlist:\n  title: JNVST Mental Ability\n"
        "sources:\n  exam: jnvst\n  class: class-5\n  subject: mental-ability\n"
        "episodes: []\n",
        encoding="utf-8",
    )
    (project.root / "content/series/broken-sibling.yaml").write_text(":\n  - [unclosed\n", encoding="utf-8")
    status, body = request(dashboard, "GET", "/api/planner?series=example")
    assert status == 200
    assert {"broken-sibling", "example", "jnvst-mental"} <= set(body["series_options"])
    catalog = {item["key"]: item for item in body["series_catalog"]}
    assert catalog["example"]["active"] is True
    assert catalog["example"]["invalid"] is False
    assert catalog["jnvst-mental"]["exam"] == "jnvst"
    assert catalog["jnvst-mental"]["level"] == "class-5"
    assert catalog["jnvst-mental"]["paper"] == ""
    assert catalog["jnvst-mental"]["subject"] == "mental-ability"
    assert catalog["jnvst-mental"]["title"] == "JNVST Mental Ability"
    assert catalog["jnvst-mental"]["invalid"] is False
    assert catalog["broken-sibling"]["invalid"] is True
    assert catalog["broken-sibling"]["paper"] == ""
