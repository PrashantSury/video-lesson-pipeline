import contextlib
import http.client
import json
import re
import threading
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from filelock import FileLock

from vlp.dashboard.app import create_server
from vlp.dashboard.generation_jobs import GenerationStore, public_job
from vlp.dashboard.generation_worker import process
from vlp.dashboard.planner import Plan
from vlp.orchestrator.checkpoints import WorkflowStore


def add_episode(project, episode):
    plan = Plan(project, "example")
    plan.change({
        "rev": plan.rev, "action": "add", "episode": episode,
        "topic": f"Synthetic topic {episode}",
    })


def test_generation_store_validates_limits_and_lists_jobs(project):
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    first = store.create("example", ["ex01"], "manual", "script")
    second = store.create("example", ["ex02"], "template", "plan-only")
    assert store.get(first["id"])["results"][0]["status"] == "queued"
    assert [job["id"] for job in store.list("example")] == [second["id"], first["id"]]
    assert public_job(first)["type"] == "generation"
    with pytest.raises(ValueError):
        store.create("example", ["ex01"] * 33, "manual", "script")
    with pytest.raises(ValueError):
        store.create("example", ["ex01"], "openai", "script")


def test_manual_generation_is_offline_draft_and_does_not_overwrite(project):
    add_episode(project, "ex04")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04"], "manual", "script")
    process(project, job["id"])

    result = store.get(job["id"])
    lesson = project.series("example").lesson_path("ex04")
    assert result["status"] == "completed"
    assert result["results"][0]["status"] == "draft"
    assert json.loads(lesson.read_text(encoding="utf-8"))["meta"]["status"] == "draft"
    assert lesson.with_suffix(".brief.md").is_file()

    lesson.write_text('{"keep": true}', encoding="utf-8")
    retry = store.create("example", ["ex04"], "manual", "script")
    process(project, retry["id"])
    assert store.get(retry["id"])["results"][0]["error_code"] == "LESSON_EXISTS"
    assert lesson.read_text(encoding="utf-8") == '{"keep": true}'


def test_plan_only_and_use_plan_are_template_only_and_keep_result_paths(project, monkeypatch):
    plan = Plan(project, "example")
    plan.change({"rev": plan.rev, "action": "add", "episode": "ex04", "topic": "Synthetic topic"})
    templates = project.series("example").subject_dir / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    (templates / "ex04.json").write_text(json.dumps([
        {"kind": "reading", "id": "read", "language": "en", "heading": "Heading", "body": ["Body line."]},
    ]), encoding="utf-8")

    class FakePipeline:
        def __init__(self, series):
            self.series = series

        def script(self, episode, provider, *, offline, plan_only=False, use_plan=False, create_only=False):
            assert provider == "template" and offline is True
            lesson = self.series.lesson_path(episode)
            if plan_only:
                lesson.with_suffix(".slide-plan.md").write_text("Synthetic plan\n", encoding="utf-8")
            else:
                assert use_plan and create_only
                lesson.write_text(json.dumps({"meta": {"status": "draft"}}), encoding="utf-8")

    monkeypatch.setattr("vlp.dashboard.generation_worker.Pipeline", FakePipeline)
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    plan_job = store.create("example", ["ex04"], "template", "plan-only")
    process(project, plan_job["id"])
    plan = project.series("example").lesson_path("ex04").with_suffix(".slide-plan.md")
    assert store.get(plan_job["id"])["results"][0]["status"] == "plan_ready"
    assert plan.is_file()

    lesson_job = store.create("example", ["ex04"], "template", "use-plan")
    process(project, lesson_job["id"])
    assert store.get(lesson_job["id"])["results"][0]["status"] == "draft"
    assert project.series("example").lesson_path("ex04").is_file()


def test_partial_failures_and_project_lock_are_visible(project, monkeypatch):
    add_episode(project, "ex04")
    add_episode(project, "ex05")

    class FakePipeline:
        def __init__(self, series):
            self.series = series

        def script(self, episode, provider, *, offline, create_only=False, **_kwargs):
            assert provider == "manual" and offline is True and create_only
            if episode == "ex05":
                raise RuntimeError("synthetic failure")
            self.series.lesson_path(episode).write_text(
                json.dumps({"meta": {"status": "draft"}}), encoding="utf-8"
            )

    monkeypatch.setattr("vlp.dashboard.generation_worker.Pipeline", FakePipeline)
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create("example", ["ex04", "ex05"], "manual", "script")
    process(project, job["id"])
    result = store.get(job["id"])
    assert result["status"] == "partial"
    assert [item["status"] for item in result["results"]] == ["draft", "failed"]
    assert result["results"][1]["error_code"] == "GENERATION_FAILED"

    locked = store.create("example", ["ex04"], "manual", "script")
    with FileLock(str(project.output_dir / "autopilot.db") + ".lock"):
        process(project, locked["id"])
    assert store.get(locked["id"])["error_code"] == "PROJECT_BUSY"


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


def request(server, method, path, body=None, headers=None):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        return response.status, response.read()


def test_generation_api_requires_local_token_and_returns_persisted_status(project, dashboard, monkeypatch):
    add_episode(project, "ex04")
    _, page = request(dashboard, "GET", "/ui/")
    token = re.search(rb'<meta name="csrf-token" content="([^"]+)"', page).group(1).decode()
    launched = []

    class Child:
        def poll(self):
            return None

    def fake_popen(argv, **kwargs):
        launched.append((argv, kwargs))
        return Child()

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", fake_popen)
    body = urlencode({
        "token": token, "series": "example", "episodes": json.dumps(["ex04"]),
        "provider": "manual", "action": "script",
    })
    headers = {
        "Origin": f"http://127.0.0.1:{dashboard.server_port}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    assert request(dashboard, "POST", "/api/generation", body, {**headers, "Origin": "http://example.test"})[0] == 403
    status, payload = request(dashboard, "POST", "/api/generation", body, headers)
    assert status == 202
    job_id = json.loads(payload)["id"]
    assert launched and launched[0][0][1:4] == ["-m", "vlp.dashboard.generation_worker", "--root"]
    status, payload = request(dashboard, "GET", f"/api/jobs/{job_id}")
    assert status == 200 and json.loads(payload)["job"]["status"] == "queued"
    status, payload = request(dashboard, "GET", "/api/jobs?series=example")
    assert status == 200 and json.loads(payload)["jobs"][0]["id"] == job_id
    run_id = WorkflowStore(project.output_dir / "autopilot.db").start(
        "content/series/example.yaml", ["ex04"], config={"tts": "silent"},
    )
    status, payload = request(dashboard, "GET", "/api/jobs?series=example")
    workflow = next(item for item in json.loads(payload)["jobs"] if item["type"] == "workflow")
    assert status == 200 and workflow["preview_only"] and workflow["progress"] == 0
    status, payload = request(dashboard, "GET", f"/api/jobs/{run_id}")
    assert status == 200 and json.loads(payload)["job"]["type"] == "workflow"

    bad_provider = urlencode({
        "token": token, "series": "example", "episodes": json.dumps(["ex04"]),
        "provider": "openai", "action": "script",
    })
    assert request(dashboard, "POST", "/api/generation", bad_provider, headers)[0] == 400
