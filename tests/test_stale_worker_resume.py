"""Resume a batch whose worker died and left a lesson 'running' with an expired lease."""
import http.client
import json
import re
import sqlite3
import threading
import time
from contextlib import closing
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest

from vlp.dashboard.app import create_server
from vlp.dashboard.planner import Plan, PlanError
from vlp.dashboard.snapshot import batch_view
from vlp.orchestrator.checkpoints import WorkflowStore


def _stuck_batch(project, *, pause: bool):
    store = WorkflowStore(project.output_dir / "autopilot.db")
    run = store.start("content/series/example.yaml", ["ex01", "ex02"], config={"tts": "silent"})
    jobs = {j["episode"]: j for j in store.jobs(run)}
    lease = store.claim(jobs["ex01"]["thread_id"], "dead-worker", ttl=60)
    store.record(lease, "render", "digest", "running", None, "silent")
    if pause:
        store.control(run, pause=True)
    return store, run


def _expire(project):
    with closing(sqlite3.connect(project.output_dir / "autopilot.db")) as db, db:
        db.execute("UPDATE leases SET expires_utc=?", (time.time() - 5,))


def _statuses(store, run):
    return {j["episode"]: j["status"] for j in store.jobs(run)}


def test_paused_batch_with_stale_running_lesson_can_resume(project):
    store, run = _stuck_batch(project, pause=True)
    assert _statuses(store, run) == {"ex01": "running", "ex02": "paused"}
    _expire(project)
    view = batch_view(project, run, time.time())
    stale = {lesson["episode"]: lesson["worker_stale"] for lesson in view["lessons"]}
    assert stale["ex01"] is True and view["paused"]
    assert view["can_resume"] is True
    plan = Plan(project, "example")
    assert plan.change({"action": "continue", "run": run}) == run


def test_batch_with_only_stale_running_lesson_can_resume(project):
    store, run = _stuck_batch(project, pause=False)
    assert set(_statuses(store, run).values()) == {"running", "queued"}
    before = batch_view(project, run, time.time())
    assert before["can_resume"] is False  # live worker: nothing to resume
    _expire(project)
    view = batch_view(project, run, time.time())
    assert all(lesson["worker_stale"] for lesson in view["lessons"] if lesson["status"] == "running")
    assert view["can_resume"] is True
    plan = Plan(project, "example")
    assert plan.change({"action": "continue", "run": run}) == run


def test_planner_continue_post_starts_resume_for_stale_running_lesson(project, monkeypatch):
    _, run = _stuck_batch(project, pause=True)
    _expire(project)
    launches = []

    class Child:
        def poll(self):
            return 0

    def spawn(argv, **kwargs):
        launches.append(argv)
        return Child()

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", spawn)
    with create_server(project, run, 0, ZoneInfo("UTC")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            port = server.server_port

            def request(method, path, body=None, **headers):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request(method, path, body, headers)
                    response = conn.getresponse()
                    return response.status, response.read()
                finally:
                    conn.close()

            view = json.loads(request("GET", f"/api/batch?run={run}")[1])
            assert view["can_resume"] is True
            shell = request("GET", "/ui/")[1].decode()
            token = re.search(r'name="csrf-token" content="([^"]+)"', shell).group(1)
            headers = {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}
            body = urlencode({"token": token, "series": "example", "action": "continue", "run": run})
            code, payload = request("POST", "/api/planner", body, **headers)
            assert code == 200, payload
            assert json.loads(payload)["action"] == "continue"
            assert len(launches) == 1 and "resume" in launches[0] and run in launches[0]
        finally:
            server.shutdown()


def test_live_running_lesson_alone_still_has_nothing_to_continue(project):
    _, run = _stuck_batch(project, pause=False)
    plan = Plan(project, "example")
    with pytest.raises(PlanError, match="nothing waiting"):
        plan.change({"action": "continue", "run": run})
