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
from vlp.dashboard.scheduler import definition
from vlp.dashboard.snapshot import preview, production, snapshot
from vlp.orchestrator.checkpoints import WorkflowStore


@pytest.fixture
def batch(project):
    stamp = datetime(2026, 12, 14, 0, 2, tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()
    store = WorkflowStore(project.output_dir / "autopilot.db", clock=lambda: stamp)
    run = store.start("content/series/example.yaml", ["ex01"], config={"tts": "silent", "secret": "DO NOT RETURN"})
    return store, run, stamp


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
            code, html = request("GET", "/")
            assert code == 200 and b"Video lesson queue" in html
            match = re.search(rb'name="token" value="([^"]+)"', html)
            assert match
            body = urlencode({"token": match[1].decode()})
            headers = {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}
            assert request("POST", "/pause", body)[0] == 403
            assert request("POST", "/pause", "token=wrong", **headers)[0] == 403
            assert request("POST", "/pause", body, **headers)[0] == 303
            assert json.loads(request("GET", "/status.json")[1])["state"] == "paused"
            with FileLock(str(project.output_dir / "autopilot.db") + ".lock"):
                assert request("POST", "/resume", body, **headers)[0] == 409
            assert request("POST", "/resume", body, **headers)[0] == 303
            assert request("POST", "/resume", body, **headers)[0] == 409
            assert request("POST", "/approve", body, **headers)[0] == 404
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
