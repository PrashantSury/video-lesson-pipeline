from unittest.mock import PropertyMock

import pytest
from filelock import FileLock

from vlp.cli import main
from vlp.manifest import EpisodeState
from vlp.orchestrator.checkpoints import WorkflowError, WorkflowStore
from vlp.orchestrator.graph import perform, reconcile
from vlp.pipeline import Pipeline
from vlp.util import atomic_write_json


@pytest.mark.parametrize("state", ["approved", "uploaded"])
def test_protected(project, monkeypatch, state):
    pipe = Pipeline(project.series("example"))
    monkeypatch.setattr(EpisodeState, "state", PropertyMock(return_value=state))
    assert reconcile(pipe, "ex01")["status"] == "skipped"


def test_existing_lesson_and_edit(project, lesson_data):
    pipe = Pipeline(project.series("example"))
    path = pipe.series.lesson_path("ex01")
    original = path.read_bytes()
    state = reconcile(pipe, "ex01")
    assert state["stage"] == "validate"
    perform(pipe, state)
    assert path.read_bytes() == original
    assert not pipe.review("ex01")["errors"]
    assert reconcile(pipe, "ex01")["stage"] == "render"
    lesson_data["title"] += " edited"
    atomic_write_json(path, lesson_data)
    assert reconcile(pipe, "ex01")["stage"] == "review"
    lesson_data.setdefault("meta", {})["status"] = "draft"
    atomic_write_json(path, lesson_data)
    assert reconcile(pipe, "ex01")["reason"] == "DRAFT"


def test_import_only_uses_qa(project, tmp_path):
    pipe = Pipeline(project.series("example"))
    folder = tmp_path / "incoming"
    folder.mkdir()
    (folder / "title.txt").write_text("Synthetic import", encoding="utf-8")
    (folder / "final.mp4").write_bytes(b"synthetic")
    pipe.import_episodes(folder, ep_id="incoming")
    assert reconcile(pipe, "incoming")["stage"] == "qa"


def test_pause_boundary_and_fencing(project):
    now = [10.0]
    db = WorkflowStore(project.output_dir / "autopilot.db", clock=lambda: now[0])
    run = db.start("example", ["ex01", "ex02"], config={})
    thread = db.jobs(run)[0]["thread_id"]
    lease = db.claim(thread, "first", ttl=10)
    db.record(lease, "render", "hash", "running", None)
    args = ["--root", str(project.root), "autopilot"]
    assert main([*args, "pause", "--run", run]) == 0
    assert [j["status"] for j in db.jobs(run)] == ["running", "paused"]
    db.record(lease, "render", "hash", "queued", None)
    assert all(j["status"] == "paused" for j in db.jobs(run))
    assert main([*args, "status", "--run", run]) == 0
    db.control(run, pause=False)
    now[0] += 11
    second = db.claim(thread, "second", ttl=10)
    with pytest.raises(WorkflowError, match="stale"):
        db.record(lease, "render", "hash", "failed", None)
    db.renew(second, 30)
    db.release(second)
    pytest.importorskip("langgraph.checkpoint.sqlite")
    with FileLock(str(db.path) + ".lock"):
        assert main([*args, "resume", "--run", run]) == 2
