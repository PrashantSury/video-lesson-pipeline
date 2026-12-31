import contextlib
import http.client
import json
import re
import threading
import xml.etree.ElementTree as ET
from datetime import date, datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from filelock import FileLock

from vlp.cli import main
from vlp.dashboard.app import create_server
from vlp.dashboard.planner import Plan, PlanError
from vlp.dashboard.scheduler import definition
from vlp.dashboard.snapshot import event_snapshot, health_snapshot, preview, production, snapshot, workflow_jobs
from vlp.dashboard.status import derive_status
from vlp.orchestrator.checkpoints import WorkflowStore


@pytest.fixture
def batch(project):
    stamp = datetime(2026, 12, 14, 0, 2, tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()
    store = WorkflowStore(project.output_dir / "autopilot.db", clock=lambda: stamp)
    run = store.start("content/series/example.yaml", ["ex01"], config={"tts": "silent", "secret": "DO NOT RETURN"})
    return store, run, stamp


def test_planner_preserves_series_and_skips_reserved_jobs(project, batch):
    db, run, _ = batch
    plan = Plan(project, "example")
    assert plan.ready == ["ex02", "ex03"]
    assert plan.rows["ex01"][1] == run
    original = plan.source
    plan.change(dict(rev=plan.rev, action="add", episode="next", topic="मराठी <test>"))
    plan = Plan(project, "example")
    assert plan.source.startswith(original)
    assert next(row for row in plan.snapshot()["rows"] if row["episode"] == "next")["topic"] == "मराठी <test>"
    assert plan.rows["next"][0] == "Needs input"
    for bad in ("../bad", "EX01", "next"):
        with pytest.raises(ValueError):
            plan.change(dict(rev=plan.rev, action="add", episode=bad, topic="Bad"))
    plan.change(dict(rev=plan.rev, action="up", episode="ex03"))
    changed = Plan(project, "example")
    with pytest.raises(ValueError):
        changed.change(dict(rev=plan.rev, action="start", episodes='["ex03"]'))
    with pytest.raises(PlanError, match="Select lessons"):
        changed.change(dict(rev=changed.rev, action="start", limit="1"))
    new_run = changed.change(dict(rev=changed.rev, action="start", episodes='["ex03"]'))
    assert [job["episode"] for job in db.jobs(new_run)] == ["ex03"]
    assert db.run(new_run)["tts"] == "silent"
    assert Plan(project, "example").ready == ["ex02"]
    with pytest.raises(ValueError):
        Plan(project, "../example")


def test_planner_bulk_and_single_topics_mint_editable_unique_ids(project):
    plan = Plan(project, "example")
    assert plan.suggested_prefix == "ex"
    ids = ["ex04", "ex05"]
    plan.change({
        "rev": plan.rev, "action": "add_many", "mode": "bulk", "prefix": "ex",
        "topics": "Addition\nवाचन", "ids": json.dumps(ids),
    })
    updated = Plan(project, "example")
    assert [row["episode"] for row in updated.snapshot()["rows"]][-2:] == ids
    assert [updated.topics[episode] for episode in ids] == ["Addition", "वाचन"]
    assert updated.snapshot()["suggested_ids"][0] == "ex06"
    with pytest.raises(ValueError, match="Single mode"):
        updated.change({
            "rev": updated.rev, "action": "add_many", "mode": "single", "prefix": "ex",
            "topics": "One\nTwo", "ids": json.dumps(["ex06", "ex07"]),
        })
    with pytest.raises(ValueError, match="unique and unused"):
        updated.change({
            "rev": updated.rev, "action": "add_many", "mode": "single", "prefix": "ex",
            "topics": "Duplicate", "ids": json.dumps(["EX01"]),
        })


def test_episode_status_mapping_is_pure_and_preserves_lesson_availability():
    # Sprint 4: source PDFs never hold a lesson; writing it yourself or a template file needs none.
    for readiness in ("missing", "processing", "failed", "unknown", "not_configured"):
        assert derive_status(
            None, has_lesson=False, source_readiness=readiness, source_required=True,
        )["display_status"] == "Needs lesson"
    assert derive_status(
        None, has_lesson=True, source_readiness="missing",
    )["display_status"] == "Ready to render"
    assert derive_status(
        "rendered", has_lesson=True, source_readiness="ready",
    )["next_action"].startswith("Select it and press Make videos")
    assert derive_status(
        "qa_passed", has_lesson=True, source_readiness="ready",
    )["display_status"] == "Needs approval"
    assert derive_status(
        "approved", has_lesson=True, source_readiness="ready", drift=True,
    )["display_status"] == "Approved, needs a new video"
    assert derive_status(
        "rendered", has_lesson=True, source_readiness="ready", preview_only=True,
    )["display_status"] == "Preview only"
    assert derive_status(
        "qa_passed", has_lesson=True, source_readiness="ready", error=True,
    )["display_status"] == "Failed or action required"


def test_workflow_progress_reads_persisted_state_without_creating_database(project):
    database = project.output_dir / "autopilot.db"
    assert workflow_jobs(project, series_path="content/series/example.yaml") == []
    assert not database.exists()
    store = WorkflowStore(database)
    run_id = store.start("content/series/example.yaml", ["ex01", "ex02"], config={"tts": "silent"})
    queued = workflow_jobs(project, series_path="content/series/example.yaml")
    assert queued[0]["id"] == run_id and queued[0]["progress"] == 0 and queued[0]["preview_only"]
    with store._transaction() as db:
        db.execute(
            "UPDATE jobs SET stage='render',status='ready_for_review',updated_utc=1 WHERE run_id=? AND episode='ex01'",
            (run_id,),
        )
        db.execute(
            "UPDATE jobs SET stage='render',status='running',updated_utc=2 WHERE run_id=? AND episode='ex02'",
            (run_id,),
        )
    active = workflow_jobs(project, run_id=run_id)
    assert active[0]["status"] == "running" and active[0]["progress"] == 50
    with store._transaction() as db:
        db.execute(
            "UPDATE jobs SET status='failed',error_code='QA_FAILED',updated_utc=3 WHERE run_id=? AND episode='ex02'",
            (run_id,),
        )
    finished = workflow_jobs(project, run_id=run_id)
    assert finished[0]["status"] == "partial" and finished[0]["last_error"] == "QA_FAILED"


def test_planner_http_start(project, monkeypatch):
    launches = []
    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", lambda argv, **kw: launches.append(argv))
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            port = server.server_port
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/")
            response = conn.getresponse()
            assert response.status == 303 and response.getheader("Location") == "/ui/"
            response.read()
            conn.request("GET", "/plan?series=example")
            response = conn.getresponse()
            assert response.status == 303 and response.getheader("Location") == "/ui/?series=example#planner"
            response.read()
            conn.request("GET", "/ui/")
            shell = conn.getresponse().read().decode()
            token = re.search(r'<meta name="csrf-token" content="([^"]+)"', shell).group(1)
            assert 'data-view="planner"' in shell and 'href="/plan"' not in shell

            conn.request("GET", "/api/episode-index?view=planner")
            preview = json.loads(conn.getresponse().read())
            assert len([row for row in preview["episodes"] if row["series"] == "example"]) == 3
            conn.request("GET", "/api/episode-index?view=board")
            assert "episodes" in json.loads(conn.getresponse().read())
            conn.request("GET", "/api/snapshot?view=board")
            assert "episodes" in json.loads(conn.getresponse().read())

            conn.request("GET", "/api/planner?series=example")
            initial = json.loads(conn.getresponse().read())
            assert initial["available_count"] == 3
            assert not (project.output_dir / "autopilot.db").exists()
            conn.request("GET", "/api/planner?series=missing")
            response = conn.getresponse()
            assert response.status == 404 and json.loads(response.read())["error"] == "Select an existing series."
            body = urlencode(dict(token=token, series="example", rev=initial["revision"],
                                  action="add", episode="next", topic="<script>"))
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            conn.request("POST", "/api/planner", body, headers)
            assert conn.getresponse().status == 403
            headers["Origin"] = f"http://127.0.0.1:{port}"
            conn.request("POST", "/api/planner", urlencode(dict(token="wrong", series="example",
                                                                 rev=initial["revision"], action="add",
                                                                 episode="next", topic="<script>")), headers)
            assert conn.getresponse().status == 403
            conn.request("POST", "/api/planner", body, headers)
            response = conn.getresponse()
            assert response.status == 200
            updated = json.loads(response.read())["plan"]
            row = next(row for row in updated["rows"] if row["episode"] == "next")
            assert row["topic"] == "<script>" and row["status"] == "Needs input"
            conn.request("POST", "/api/planner", urlencode(dict(token=token, series="example",
                                                                 rev=initial["revision"], action="up",
                                                                 episode="ex02")), headers)
            response = conn.getresponse()
            assert response.status == 409 and "Refresh the planner" in json.loads(response.read())["error"]
            conn.request("POST", "/api/planner", urlencode(dict(token=token, series="example",
                                                                 rev=updated["revision"], action="start",
                                                                 episodes='["ex01"]')), headers)
            response = conn.getresponse()
            assert response.status == 200
            run = json.loads(response.read())["run_id"]
            assert run == launches[0][-1]
            assert [job["episode"] for job in WorkflowStore(project.output_dir / "autopilot.db").jobs(run)] == ["ex01"]
            conn.request("GET", "/?run=" + run)
            response = conn.getresponse()
            response.read()
            # The old batch page moved to the Planner; old links redirect there.
            assert response.status == 303
            assert response.getheader("Location") == f"/ui/?series=example&run={run}#planner"
            conn.request("GET", "/api/planner?series=example")
            current = json.loads(conn.getresponse().read())
            conn.request("POST", "/plan", urlencode(dict(token=token, series="example",
                                                           rev=current["revision"], action="add",
                                                           episode="legacy", topic="Legacy link")), headers)
            response = conn.getresponse()
            assert response.status == 303
            assert response.getheader("Location") == "/ui/?series=example#planner"
            conn.request("GET", "/api/planner?series=example")
            latest = json.loads(conn.getresponse().read())
            topics = "\n".join(["अ" * 200] * 4)
            bulk = urlencode(dict(
                token=token, series="example", rev=latest["revision"], action="add_many",
                mode="bulk", prefix="ex", topics=topics,
                ids=json.dumps(["ex04", "ex05", "ex06", "ex07"]),
            ))
            assert len(bulk) > 4096
            conn.request("POST", "/api/planner", bulk, headers)
            response = conn.getresponse()
            assert response.status == 200
            rows = json.loads(response.read())["plan"]["rows"]
            assert [row["episode"] for row in rows][-4:] == ["ex04", "ex05", "ex06", "ex07"]
            conn.close()
        finally:
            server.shutdown()


def test_snapshot_is_read_only_and_detects_stale_worker(project, batch):
    db, run, stamp = batch
    lease = db.claim(db.jobs(run)[0]["thread_id"], "worker", ttl=10)
    db.record(lease, "review", "digest", "running", None, "template")
    before = db.path.read_bytes()
    assert snapshot(project, "unknown", stamp)["jobs"] == []
    active = snapshot(project, run, stamp)
    assert active["jobs"][0]["worker_stale"] is False
    assert snapshot(project, run, stamp + 11)["jobs"][0]["worker_stale"] is True
    assert "secret" not in json.dumps(active) and "digest" not in json.dumps(active)
    assert db.path.read_bytes() == before


def test_preview_bounds_and_review_summary(project, batch, tmp_path):
    _, run, stamp = batch
    folder = project.series("example").episode_dir("ex01")
    folder.mkdir(parents=True)
    (folder / "autopilot-review.json").write_text(
        json.dumps({"needs_review": ["private source text"], "warnings": [], "hashes": {"x": "private"}})
    )
    content, raw = preview(project, run, "ex01", "review", stamp)
    assert content == "application/json" and json.loads(raw) == {"review_items": 1, "qa_warnings": 0}
    for episode, asset in (("../ex01", "review"), ("ex01", "../state.json"), ("ex02", "review")):
        with pytest.raises(FileNotFoundError):
            preview(project, run, episode, asset, stamp)
    target = tmp_path / "outside.png"
    target.write_bytes(b"\x89PNG\r\n\x1a\noutside")
    try:
        (folder / "thumbnail.png").symlink_to(target)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(FileNotFoundError):
        preview(project, run, "ex01", "thumbnail.png", stamp)


def test_http_loopback_gate_and_controls(project, batch, monkeypatch):
    _, run, _ = batch
    class Active:
        def poll(self):
            return None

    launches = []

    def spawn(argv, **kwargs):
        launches.append((argv, kwargs))
        return Active()

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", spawn)
    with create_server(project, run, 0, ZoneInfo("UTC")) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            port = server.server_port

            def request(method, path, body=None, **headers):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    conn.request(method, path, body, headers)
                    response = conn.getresponse()
                    return response.status, response.read()
                finally:
                    conn.close()

            assert server.server_address[0] == "127.0.0.1"
            assert request("GET", "/", Host="example.test")[0] == 403
            assert request("GET", "/")[0] == 303
            code, html = request("GET", "/ui/")
            assert code == 200
            match = re.search(rb'name="csrf-token" content="([^"]+)"', html)
            assert match
            body = urlencode({"token": match[1].decode()})
            headers = {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}
            assert request("POST", "/pause", body)[0] == 403
            assert request("POST", "/pause", "token=wrong", **headers)[0] == 403
            denied_origin = dict(headers, Origin="http://example.test")
            assert request("POST", "/pause", body, **denied_origin)[0] == 403
            denied_type = headers.copy()
            denied_type["Content-Type"] = "text/plain"
            assert request("POST", "/pause", body, **denied_type)[0] == 403
            assert request("POST", "/pause", "x" * 4097, **headers)[0] == 403
            assert request("POST", "/approve", body, **headers)[0] == 404
            assert json.loads(request("GET", "/status.json")[1])["state"] == "available"
            assert request("POST", "/pause", body, **headers)[0] == 303
            assert json.loads(request("GET", "/status.json")[1])["state"] == "paused"
            with FileLock(str(project.output_dir / "autopilot.db") + ".lock"):
                assert request("POST", "/resume", body, **headers)[0] == 409
            assert request("POST", "/resume", body, **headers)[0] == 303
            assert request("POST", "/resume", body, **headers)[0] == 409
            assert request("POST", "/approve", body, **headers)[0] == 404
            # A running child accepts a cooperative pause but blocks a second launch.
            assert request("POST", f"/pause?run={run}", body, **headers)[0] == 303
            paused = json.loads(request("GET", f"/api/batch?run={run}")[1])
            assert paused["paused"] and paused["can_resume"] and not paused["active"]
            resume = body + "&" + urlencode({"series": "example", "action": "continue", "run": run})
            assert request("POST", "/api/planner", resume, **headers)[0] == 409
            assert len(launches) == 1
            assert request("POST", f"/stop?run={run}", body, **headers)[0] == 404
            assert len(json.loads(request("GET", f"/api/batch?run={run}")[1])["lessons"]) == 1
            assert launches[0][0][-3:] == ["resume", "--run", run]
        finally:
            server.shutdown()
            worker.join(3)


def test_schedule_export_and_pause_and_overlap(project, batch, tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    db, run, _ = batch
    args = ["--root", str(project.root), "autopilot"]
    path = tmp_path / "schedule.xml"
    assert main([*args, "schedule-export", "--run", run, "--at", "09:15", "--out", str(path)]) == 0
    tree = ET.fromstring(path.read_bytes())
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    assert tree.findtext(".//t:MultipleInstancesPolicy", namespaces=ns) == "IgnoreNew"
    assert tree.findtext(".//t:StartWhenAvailable", namespaces=ns) == "true"
    assert tree.findtext(".//t:WorkingDirectory", namespaces=ns) == str(project.root)
    assert f"scheduled-resume --run {run}" in tree.findtext(".//t:Arguments", "", ns)
    with pytest.raises(ValueError):
        definition(project.root, run, "25:00")
    assert main([*args, "pause", "--run", run]) == 0
    assert main([*args, "scheduled-resume", "--run", run]) == 0
    assert db.jobs(run)[0]["status"] == "paused"
    with FileLock(str(db.path) + ".lock"):
        assert main([*args, "scheduled-resume", "--run", run]) != 0


def test_production_timezone_and_retry_dedup(project, batch):
    db, run, stamp = batch
    with db._transaction() as conn:
        for seq in range(2):
            conn.execute("INSERT INTO events(event_id,run_id,type,safe_payload,created_utc) VALUES(?,?,?,?,?)",
                         (f"retry-{seq}", run, "retry_scheduled", '{"episode":"ep001"}', stamp + seq * 60))
    report = production(project, run, date(2026, 12, 14), ZoneInfo("Asia/Kolkata"))
    assert report["retry_scheduled"] == 1 and report["elapsed_seconds"] == 60
    assert report["provider_usage"] is None
    assert production(project, run, date(2026, 12, 14), ZoneInfo("UTC"))["retry_scheduled"] == 0


def test_event_log_is_bounded_and_redacted(project, batch):
    db, run, stamp = batch
    with db._transaction() as conn:
        conn.execute(
            "INSERT INTO events(event_id,run_id,type,safe_payload,created_utc) VALUES(?,?,?,?,?)",
            ("safe-1", run, "failed", json.dumps({
                "episode": "ex01", "stage": "review", "code": "MISSING_LESSON",
                "provider": "template", "secret": "DO NOT RETURN",
            }), stamp),
        )
    data = event_snapshot(project, run, 50)
    matched = [event for event in data["events"] if event["episode"] == "ex01"]
    assert matched and matched[-1]["code"] == "MISSING_LESSON"
    assert "secret" not in json.dumps(data)
    assert event_snapshot(project, "../bad", 50)["events"] == []


def test_event_endpoint_enforces_limit_and_preserves_database(project, batch):
    db, run, _ = batch
    before = db.path.read_bytes()
    with create_server(project, run, 0, ZoneInfo("UTC")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as conn:
                conn.request("GET", f"/api/events/{run}?limit=201")
                assert conn.getresponse().status == 400
                conn.request("GET", f"/api/events/{run}?limit=1")
                response = conn.getresponse()
                assert response.status == 200 and len(json.loads(response.read())["events"]) <= 1
                assert db.path.read_bytes() == before
                conn.request("GET", "/api/approve")
                assert conn.getresponse().status == 404
        finally:
            server.shutdown()


def test_health_worker(project, batch):
    store, run, now = batch
    assert health_snapshot(project, now)[-1]["status"] == "Idle"
    store.claim(store.jobs(run)[0]["thread_id"], "test", ttl=10)
    assert health_snapshot(project, now)[-1]["status"] == "Active"
    assert health_snapshot(project, now + 11)[-1]["status"] != "Active"
    assert "DO NOT RETURN" not in json.dumps(health_snapshot(project, now))


def test_dashboard_board(project):
    from vlp.manifest import StateStore

    store = StateStore(project.series("example").out_dir)
    with store.open():
        ep = store.episode("ex01")
        ep.advance("scripted", lesson="old")
        ep.data["needs_review"] = [{"id": "a"}, {"id": "b", "signed_off": True}]
    before = store.path.read_bytes()
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as conn:
                def get(path):
                    conn.request("GET", path)
                    response = conn.getresponse()
                    return response, response.read()

                redirect, _ = get("/ui")
                assert redirect.status == 303 and redirect.getheader("Location") == "/ui/"
                page, html = get("/ui/")
                assert page.status == 200 and b"Pipeline Board" in html
                assert "connect-src 'self'" in page.getheader("Content-Security-Policy")
                response, checks = get("/api/health")
                assert response.status == 200
                health = {item["name"]: item["status"] for item in json.loads(checks)}
                assert set(health) >= {"FFprobe", "Fonts", "Disk", "Channel", "FFmpeg", "edge-tts", "OAuth", "Database", "Worker"}
                assert health["OAuth"] == "Not checked" and health["Database"] == "Not created"
                assert not (project.output_dir / "autopilot.db").exists()
                response, data = get("/api/snapshot")
                assert response.status == 200
                row = next(r for r in json.loads(data)["episodes"] if r["series"] == "example" and r["id"] == "ex01")
                assert row["state"] == "scripted" and row["open_review"] == 1
                assert row["drift"] is True and row["hash"] == "old"
                assert row["display_status"] == "Needs review" and row["source_readiness"] == "missing"
                assert row["next_action"]
                assert store.path.read_bytes() == before
                assert get("/ui/index.html")[1] == html
                assert "script-src 'self'" in page.getheader("Content-Security-Policy")
                assert "script-src" not in get("/plan")[0].getheader("Content-Security-Policy")
                for name in ("css/base.css", "css/themes.css", "js/app.js", "js/theme.js",
                             "js/board.js", "js/navigation.js", "js/review.js", "js/views.js", "js/planner.js"):
                    asset, body = get("/ui/" + name)
                    assert asset.status == 200 and body
                    assert asset.headers.get_content_type() == ("text/css" if name.endswith(".css") else "text/javascript")
                assert get("/ui/../app.py")[0].status == 404
        finally:
            server.shutdown()


def test_planner_page_stable_filter_sort_and_bounds():
    from vlp.dashboard.planner import PageError, PlannerPage

    rows = [dict(episode=f"id{i}", position=i, topic="Same" if i % 2 else "Other",
                 display_status="Ready" if i < 24 else "Uploaded", status="ready", preview=False)
            for i in range(1, 30)]
    result = PlannerPage(page=99, search="SAME", status="ready", sort="topic", direction="desc").project(rows)
    assert (result["page"], result["totalPages"], result["totalElements"]) == (1, 2, 12)
    assert [r["position"] for r in result["rows"]] == [21, 23]
    assert len(result["summary"]) == 29
    empty = PlannerPage(search="missing").project(rows)
    assert empty["rows"] == [] and empty["first"] and empty["last"] and empty["totalPages"] == 0
    for size in (10, 25, 50, 100):
        assert PlannerPage.parse({"size": [str(size)]}) == PlannerPage(size=size)
    for bad in ({"page": ["-1"]}, {"sort": ["path"]}, {"direction": ["up"]}, {"size": ["10", "25"]}):
        with pytest.raises(PageError):
            PlannerPage.parse(bad)


def test_planner_cross_page_http(project):
    for i in range(4, 13):
        plan = Plan(project, "example")
        plan.change(dict(action="add", rev=plan.rev, episode=f"ex{i:02}", topic=f"Topic {i}"))
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            conn.request("GET", "/ui/")
            token = re.search(r'name="csrf-token" content="([^"]+)"', conn.getresponse().read().decode()).group(1)
            headers = {"Origin": origin, "Content-Type": "application/x-www-form-urlencoded"}
            url = "/api/planner?series=example&size=10&page="
            conn.request("GET", url + "0")
            first = json.loads(conn.getresponse().read())
            assert len(first["rows"]) == 10 and first["total_count"] == 12
            assert first["rows"][-1]["can_move_down"]
            body = urlencode(dict(token=token, series="example", rev=first["revision"],
                                  action="down", episode="ex10"))
            conn.request("POST", url + "-1", body, headers)
            response = conn.getresponse()
            assert response.status == 400 and json.loads(response.read())["error"]
            conn.request("POST", url + "0", body, headers)
            updated = json.loads(conn.getresponse().read())["plan"]
            assert updated["page"] == 0 and updated["rows"][-1]["episode"] == "ex11"
            conn.request("GET", url + "1")
            second = json.loads(conn.getresponse().read())
            assert second["rows"][0]["position"] == 11 and second["rows"][0]["episode"] == "ex10"
            conn.request("POST", url + "0", body, headers)
            assert conn.getresponse().status == 409
            conn.close()
        finally:
            server.shutdown()


def test_gemini_planner_switch_and_queue(project, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test")
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            conn.request("GET", "/ui/")
            token = re.search(rb'name="csrf-token" content="([^"]+)"', conn.getresponse().read()).group(1).decode()
            headers = {"Origin": f"http://127.0.0.1:{server.server_port}", "X-VLP-Token": token,
                       "Content-Type": "application/json"}
            rev = Plan(project, "example").rev
            for name in ("Charon", "Algieba", "Orus", "Fenrir", "Sulafat", "Kore"):
                pid = "mr-gemini-" + name.lower()
                payload = json.dumps({"series": "example", "preset": pid, "revision": rev})
                conn.request("POST", "/api/voices/series", payload, headers)
                reply = conn.getresponse()
                result = json.loads(reply.read())
                assert reply.status == 200, result
                rev = result["revision"]
                plan = Plan(project, "example")
                assert plan.rev == rev
                assert plan.series.style()["voices"]["mr"]["voice"] == name
            run = plan.change(dict(rev=rev, action="run_selected", voice="edge", episodes='["ex01","ex02"]'))
            assert WorkflowStore(plan.db).run(run)["tts"] == "gemini"
            conn.close()
        finally:
            server.shutdown()
            worker.join()
