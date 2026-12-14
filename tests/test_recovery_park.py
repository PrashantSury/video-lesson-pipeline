import pytest

from vlp.orchestrator import graph, worker
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.pipeline import Pipeline


@pytest.mark.parametrize("failure", ["unsupported", "stale", "transient"])
def test_one_notice_and_progress(project, monkeypatch, capsys, failure):
    sqlite = pytest.importorskip("langgraph.checkpoint.sqlite")
    now = [100.0]
    db = WorkflowStore(project.output_dir / "test.db", clock=lambda: now[0])
    pipe = Pipeline(project.series("example"), tts_provider="silent")
    run = db.start("example", ["ex01", "ex02"], config={})
    calls = []

    def select(pipe, name):
        return graph.State(episode=name, stage="qa" if name == "ex01" else "preview", digest="same", status="queued", reason=None)

    def qa(name):
        calls.append((name, now[0]))
        if failure == "transient":
            raise TimeoutError("do not log")
        if failure == "stale":
            raise graph.LessonError("STALE_INPUT: do not log")
        return {"_pass": False, "unexpected": {"pass": False}}

    monkeypatch.setattr(graph, "reconcile", select)
    monkeypatch.setattr(pipe, "qa", qa)
    monkeypatch.setattr(graph, "preview", lambda pipe, name: calls.append((name, now[0])))
    monkeypatch.setattr(worker, "time", type("Clock", (), {"sleep": lambda seconds: now.__setitem__(0, now[0] + seconds)}))
    with sqlite.SqliteSaver.from_conn_string(":memory:") as saver:
        worker.work(db, run, pipe, saver)
        assert [j["status"] for j in db.jobs(run)] == ["needs_input", "ready_for_review"]
        assert calls[1] == ("ex02", 100)
        db.control(run, pause=False)
        worker.work(db, run, pipe, saver)
    if failure == "transient":
        assert calls == [("ex01", 100), ("ex02", 100), ("ex01", 130), ("ex01", 190)]
    output = capsys.readouterr().out
    assert output.count("ex01") == 1 and "do not log" not in output
    if failure == "unsupported":
        assert "qa.json" in output
