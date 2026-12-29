"""Sprint 2: one Planner button runs ready lessons end to end and stops at "ready for review"."""

import contextlib
import http.client
import json
import sqlite3
import threading
from zoneinfo import ZoneInfo

import pytest

from vlp.dashboard.app import create_server
from vlp.dashboard.planner import Plan, PlanError
from vlp.lessons.lesson import Lesson
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.orchestrator.graph import perform, reconcile
from vlp.pipeline import Pipeline
from vlp.util import sha256_file

SERIES = "content/series/example.yaml"


def add(project, episode, topic):
    plan = Plan(project, "example")
    plan.change({"rev": plan.rev, "action": "add", "episode": episode, "topic": topic})


def write_lesson(project, episode, data):
    path = project.series("example").lesson_path(episode)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def row_for(project, episode):
    return next(r for r in Plan(project, "example").snapshot()["rows"] if r["episode"] == episode)


def run_selected(project, episodes, **extra):
    plan = Plan(project, "example")
    run = plan.change({"rev": plan.rev, "action": "run_selected", "episodes": json.dumps(episodes), **extra})
    return run, plan.skipped


def park(db, run, code):
    with contextlib.closing(sqlite3.connect(db.path)) as conn, conn:
        conn.execute("UPDATE jobs SET status='needs_input', error_code=? WHERE run_id=?", (code, run))


# ---- the one button: readiness first, then only ready lessons start

def test_run_selected_starts_ready_lessons_with_a_real_voice(project):
    add(project, "ex04", "Draft topic")
    write_lesson(project, "ex04", {"meta": {"status": "draft"}})
    add(project, "ex05", "Nothing yet")
    run, skipped = run_selected(project, ["ex05", "ex04", "ex02"])
    db = WorkflowStore(project.output_dir / "autopilot.db")
    assert db.run(run)["tts"] == "edge"  # the default run is meant to be approved, so it uses a real voice
    assert [j["episode"] for j in db.jobs(run)] == ["ex02"]
    reasons = {item["episode"]: item["reason"] for item in skipped}
    assert set(reasons) == {"ex04", "ex05"}
    assert reasons["ex04"].startswith("Needs content") and "draft" in reasons["ex04"]
    assert "no lesson file and no template file" in reasons["ex05"]
    assert not any("DRAFT" in reason or "MISSING_LESSON" in reason for reason in reasons.values())


def test_run_selected_keeps_planner_order_not_click_order(project):
    run, _ = run_selected(project, ["ex03", "ex01"])
    db = WorkflowStore(project.output_dir / "autopilot.db")
    assert [j["episode"] for j in db.jobs(run)] == ["ex01", "ex03"]


def test_silent_preview_is_still_available_and_still_preview_only(project):
    run, _ = run_selected(project, ["ex01"], voice="silent")
    assert WorkflowStore(project.output_dir / "autopilot.db").run(run)["tts"] == "silent"
    with pytest.raises(PlanError, match="real voice"):
        run_selected(project, ["ex02"], voice="elevenlabs")


def test_run_selected_refuses_when_nothing_is_ready_and_says_why(project):
    add(project, "ex04", "Draft topic")
    write_lesson(project, "ex04", {"meta": {"status": "draft"}})
    with pytest.raises(PlanError) as error:
        run_selected(project, ["ex04"])
    assert str(error.value).startswith("Nothing was started.") and "ex04" in str(error.value)
    db = project.output_dir / "autopilot.db"
    if db.exists():
        with contextlib.closing(sqlite3.connect(db)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


@pytest.mark.parametrize("episodes", ["[]", "not json", json.dumps(["ex01", "ex01"]), json.dumps(["nope"])])
def test_run_selected_rejects_bad_selection(project, episodes):
    plan = Plan(project, "example")
    with pytest.raises(PlanError):
        plan.change({"rev": plan.rev, "action": "run_selected", "episodes": episodes})


def test_invalid_finished_lesson_is_checked_before_the_run(project):
    add(project, "ex04", "Broken")
    write_lesson(project, "ex04", {"meta": {}, "slides": []})
    with pytest.raises(PlanError) as error:
        run_selected(project, ["ex04"])
    message = str(error.value)
    assert "ex04" in message and "INVALID_OUTPUT" not in message and "Traceback" not in message


def test_lessons_already_in_a_batch_point_to_continue(project):
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start(SERIES, ["ex01"], config={"tts": "edge"})
    park(db, run, "QA_FAILED")
    with pytest.raises(PlanError, match="Press Continue"):
        run_selected(project, ["ex01"])
    queued = db.start(SERIES, ["ex02"], config={"tts": "edge"})
    assert queued
    with pytest.raises(PlanError, match="already running"):
        run_selected(project, ["ex02"])


def test_approved_or_real_voice_ready_lessons_are_left_alone(project):
    series = project.series("example")
    pipe = Pipeline(series)
    with pipe.store.open() as store:
        ep = store.episode("ex02")
        for state in ("scripted", "reviewed", "rendered", "qa_passed"):
            ep.advance(state)
        ep.data["render_provenance"] = {"tts_provider": "edge", "tts_providers": ["edge"], "preview_only": False}
        ep.data["hashes"]["lesson"] = Lesson.load(series.lesson_path("ex02")).sha256()
    with pytest.raises(PlanError, match="waiting for your review"):
        run_selected(project, ["ex02"])
    with pipe.store.open() as store:
        store.episode("ex02").data["hashes"]["lesson"] = "edited-since"
    run, skipped = run_selected(project, ["ex02"])  # an edited lesson runs again (sync rolls it back)
    assert run and not skipped
    WorkflowStore(project.output_dir / "autopilot.db").control(run, pause=True)
    with contextlib.closing(sqlite3.connect(project.output_dir / "autopilot.db")) as conn, conn:
        conn.execute("UPDATE jobs SET status='skipped' WHERE run_id=?", (run,))
    with pipe.store.open() as store:
        store.episode("ex02").data["render_provenance"] = {
            "tts_provider": "silent", "tts_providers": ["silent"], "preview_only": True,
        }
    run, skipped = run_selected(project, ["ex02"])  # a silent preview may be re-rendered with a real voice
    assert run and not skipped


# ---- Continue resumes the parked batch once the draft is finished

def test_continue_after_the_draft_is_finished(project, lesson_data):
    add(project, "ex04", "Draft topic")
    write_lesson(project, "ex04", {"meta": {"status": "draft"}})
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start(SERIES, ["ex04"], config={"tts": "edge"})
    park(db, run, "DRAFT")
    row = row_for(project, "ex04")
    assert row["display_status"] == "Needs content" and row["continue_run"] is None
    assert "Continue" in row["reason"]
    plan = Plan(project, "example")
    with pytest.raises(PlanError, match="Nothing can continue yet"):
        plan.change({"rev": plan.rev, "action": "continue", "run": run})

    write_lesson(project, "ex04", lesson_data)
    row = row_for(project, "ex04")
    assert row["display_status"] == "Ready to continue" and row["continue_run"] == run
    assert "Press Continue" in row["reason"] and row["next_action"] == "Press Continue to resume its batch"
    plan = Plan(project, "example")
    assert plan.change({"rev": plan.rev, "action": "continue", "run": run}) == run
    # The dashboard then starts "vlp autopilot resume", which requeues the parked lesson.
    assert db.control(run, pause=False)
    assert [j["status"] for j in db.jobs(run)] == ["queued"]


def test_pause_then_continue_from_the_planner(project):
    db = WorkflowStore(project.output_dir / "autopilot.db")
    run = db.start(SERIES, ["ex01"], config={"tts": "edge"})
    plan = Plan(project, "example")
    assert plan.change({"rev": plan.rev, "action": "pause", "run": run}) == ""
    assert [j["status"] for j in db.jobs(run)] == ["paused"]
    row = row_for(project, "ex01")
    assert row["continue_run"] == run and row["display_status"] == "Ready to continue"
    plan = Plan(project, "example")
    assert plan.change({"rev": plan.rev, "action": "continue", "run": run}) == run


def test_continue_only_for_this_series_batches(project):
    db = WorkflowStore(project.output_dir / "autopilot.db")
    other = db.start("content/series/other.yaml", ["ex01"], config={"tts": "edge"})
    park(db, other, "QA_FAILED")
    plan = Plan(project, "example")
    with pytest.raises(PlanError, match="another series"):
        plan.change({"rev": plan.rev, "action": "continue", "run": other})
    plan = Plan(project, "example")
    with pytest.raises(PlanError):
        plan.change({"rev": plan.rev, "action": "continue", "run": "../x"})


# ---- the dashboard API starts the worker and returns plain reasons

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


def call(server, method, path, fields=None):
    import re
    from urllib.parse import urlencode

    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        conn.request("GET", "/ui/")
        page = conn.getresponse().read()
    token = re.search(rb'<meta name="csrf-token" content="([^"]+)"', page).group(1).decode()
    headers = {"Origin": f"http://127.0.0.1:{server.server_port}",
               "Content-Type": "application/x-www-form-urlencoded"}
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        body = urlencode({"token": token, **(fields or {})}) if method == "POST" else None
        conn.request(method, path, body, headers if method == "POST" else {})
        response = conn.getresponse()
        return response.status, json.loads(response.read() or b"{}")


def test_workspace_api_create_only(project, dashboard, lesson_data):
    add(project, "ex04", "Imported lesson")
    plan = Plan(project, "example")
    assert plan.can_import("ex04")
    fields = {"series": "example", "rev": plan.rev, "episode": "ex04", "action": "import_workspace"}
    target = project.series("example").lesson_path("ex04")
    for source in ("final.mp4", "[]", json.dumps(lesson_data), '{"id":"ex04","slides":[null]}'):
        status, _ = call(dashboard, "POST", "/api/workspace", {**fields, "lesson": source})
        assert status == 409 and not target.exists()
    lesson_data["id"] = "ex04"
    fields["lesson"] = json.dumps(lesson_data)
    status, body = call(dashboard, "POST", "/api/workspace", fields)
    assert status == 200, body
    assert Lesson.load(target).data == lesson_data
    assert Plan(project, "example").readiness("ex04") is None
    fields["rev"] = body["plan"]["revision"]
    assert call(dashboard, "POST", "/api/workspace", fields)[0] == 409


def test_workspace_references(project, lesson_data):
    import base64
    import io

    from PIL import Image

    add(project, "ex04", "With figures")
    plan = Plan(project, "example")
    lesson_data["id"] = "ex04"
    slide = next(s for s in lesson_data["slides"] if s["kind"] == "steps")
    fields = {"rev": plan.rev, "episode": "ex04", "action": "import_workspace"}
    path = plan.series.lesson_path("ex04")
    for name in ("../bad.png", "missing.png", "CON.png"):
        slide["figure"] = name
        with pytest.raises(PlanError):
            plan.change({**fields, "lesson": json.dumps(lesson_data)})
        assert not path.exists() and not path.with_suffix(".assets").exists()
    slide["figure"] = "demo.png"
    image = io.BytesIO()
    Image.new("RGB", (128, 128)).save(image, "PNG")
    fields.update(lesson=json.dumps(lesson_data), figures=json.dumps({
        "demo.png": base64.b64encode(image.getvalue()).decode()
    }))
    plan.change(fields)
    assert Lesson.load(path).figure_path(slide).read_bytes() == image.getvalue()


def test_planner_api_runs_selected_lessons_end_to_end(project, dashboard, monkeypatch):
    add(project, "ex04", "Draft topic")
    write_lesson(project, "ex04", {"meta": {"status": "draft"}})
    started = []

    class Child:
        def poll(self):
            return 0

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", lambda argv, **kwargs: started.append(argv) or Child())
    _, plan = call(dashboard, "GET", "/api/planner?series=example")
    status, body = call(dashboard, "POST", "/api/planner", {
        "series": "example", "rev": plan["revision"], "action": "run_selected",
        "episodes": json.dumps(["ex01", "ex04"]), "voice": "edge",
    })
    assert status == 200 and body["action"] == "run_selected"
    assert [item["episode"] for item in body["skipped"]] == ["ex04"]
    assert started and started[-1][-4:] == ["autopilot", "resume", "--run", body["run_id"]]
    assert "upload" not in " ".join(started[-1]) and "approve" not in " ".join(started[-1])

    _, plan = call(dashboard, "GET", "/api/planner?series=example")
    status, body = call(dashboard, "POST", "/api/planner", {
        "series": "example", "rev": plan["revision"], "action": "run_selected",
        "episodes": json.dumps(["ex04"]),
    })
    assert status == 409 and body["error"].startswith("Nothing was started.") and "draft" in body["error"]


# ---- LangGraph: a real-voice run never reuses a silent render

def _rendered(pipe, provenance):
    out = pipe.ep_dir("ex01")
    out.mkdir(parents=True, exist_ok=True)
    (out / "final.mp4").write_bytes(b"synthetic video")
    perform(pipe, reconcile(pipe, "ex01"))  # validate
    assert reconcile(pipe, "ex01")["stage"] == "review"
    with pipe.store.open() as store:
        ep = store.episode("ex01")
        ep.advance("reviewed")
        ep.advance("rendered", video=sha256_file(out / "final.mp4"))
        if provenance is not None:
            ep.data["render_provenance"] = provenance
    (out / "review.md").write_text("review", encoding="utf-8")


SILENT = {"tts_provider": "silent", "tts_providers": ["silent"], "preview_only": True}
EDGE = {"tts_provider": "edge", "tts_providers": ["edge"], "preview_only": False}


@pytest.mark.parametrize("provenance", [SILENT, None])
def test_real_voice_run_renders_a_silent_preview_again(project, provenance):
    series = project.series("example")
    _rendered(Pipeline(series, tts_provider="silent"), provenance)
    assert reconcile(Pipeline(series, tts_provider="silent"), "ex01")["stage"] == "qa"
    state = reconcile(Pipeline(series, tts_provider="edge"), "ex01")
    assert state["stage"] == "render" and state["status"] == "queued"
    with Pipeline(series).store.open(read_only=True) as store:
        ep = store.episode("ex01")
        assert ep.state == "reviewed" and "render_provenance" not in ep.data


def test_real_voice_render_is_kept(project):
    series = project.series("example")
    _rendered(Pipeline(series, tts_provider="edge"), EDGE)
    assert reconcile(Pipeline(series, tts_provider="edge"), "ex01")["stage"] == "qa"


def test_preview_stops_at_ready_for_review_without_upload(project, monkeypatch):
    pipe = Pipeline(project.series("example"), tts_provider="edge")
    called = []
    monkeypatch.setattr("vlp.orchestrator.graph.preview", lambda p, name: called.append(name))
    result = perform(pipe, {"episode": "ex01", "stage": "preview", "digest": "", "status": "queued", "reason": None})
    assert result == {"status": "ready_for_review"} and called == ["ex01"]
    with pipe.store.open(read_only=True) as store:
        ep = store.episode("ex01")
        assert not ep.at_least("approved") and not ep.data.get("upload")

