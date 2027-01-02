import json
import time
from pathlib import Path

import pytest
import yaml

from vlp.cli import main
from vlp.dashboard.snapshot import preview, snapshot
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.pipeline import Pipeline
from vlp.render.compositor import Compositor
from vlp.sources import answer_keys
from vlp.util import read_json


@pytest.mark.parametrize("voice_gate", ["silent", "simulated_pass"])
def test_batch_gate(project, monkeypatch, voice_gate):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    if voice_gate == "simulated_pass":
        # Isolate successful QA checkpoint recovery from speech recognition.
        # The silent case below exercises the real gate and must stop at QA.
        from types import SimpleNamespace

        monkeypatch.setattr(
            "vlp.qa.timeline_qa_adapter.evaluate_voiced_g1b",
            lambda *_args, **_kwargs: SimpleNamespace(status="PASS", defects=()),
        )
    config = project.root / "content/series/example.yaml"
    data = yaml.safe_load(config.read_text("utf-8"))
    data["language"] = "en"
    data["style"]["qa"]["duration_min"] = 1
    data["style"]["video"] = {"preset": "ultrafast", "fps": 8}
    data["episodes"] = [dict(id=name, topic="Shapes") for name in ("a", "b")]
    config.write_text(yaml.safe_dump(data), encoding="utf-8")
    series = project.series("example")
    rows = read_json(Path(__file__).parent / "fixtures/template_questions.json")
    rows[0]["why"] = "A triangle has three sides."
    folder = series.subject_dir / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    key = answer_keys.key_path(series.sources_root, rows[0]["key"])
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text('{"answers":{"1":2}}', encoding="utf-8")
    (folder / "b.json").write_text(json.dumps(rows))
    rows[0]["key"] = rows[0]["key"][:-1] + "X"
    (folder / "a.json").write_text(json.dumps(rows))
    for action in ("upload", "approve", "signoff", "research"):
        monkeypatch.setattr(Pipeline, action, lambda *a, **k: pytest.fail("forbidden action"))
    args = ["--root", str(project.root), "autopilot"]
    # Lose the worker acknowledgement after each successful pipeline write.
    record = WorkflowStore.record
    render_chunk = Compositor.render_chunk
    effects = []

    def interrupt_render(*args, **kwargs):
        render_chunk(*args, **kwargs)
        if "interrupted" not in effects:
            effects.append("interrupted")
            raise KeyboardInterrupt

    def lose_checkpoint(db, lease, stage, digest, status, *rest):
        if status == "queued":
            effects.append(stage)
            raise KeyboardInterrupt
        return record(db, lease, stage, digest, status, *rest)

    monkeypatch.setattr(Compositor, "render_chunk", interrupt_render)
    monkeypatch.setattr(WorkflowStore, "record", lose_checkpoint)
    assert main([*args, "run", "--series", "example"]) == 130
    db = WorkflowStore(project.output_dir / "autopilot.db")
    with db._transaction(write=False) as conn:
        run = conn.execute("SELECT run_id FROM runs").fetchone()[0]
    stages = ["script", "review", "render", "render"]
    if voice_gate == "simulated_pass":
        stages.append("qa")
    for index, stage in enumerate(stages):
        job = db.jobs(run)[1]
        assert (job["stage"], job["status"]) == (stage, "running")
        assert main([*args, "resume", "--run", run]) == (0 if index == len(stages) - 1 else 130)
    if voice_gate == "silent":
        assert effects == ["script", "review", "interrupted", "render"]
        jobs = db.jobs(run)
        assert [j["error_code"] for j in jobs] == ["KEY_MISSING", "QA_FAILED"]
        assert jobs[1]["status"] == "needs_input"
        out = series.episode_dir("b")
        assert read_json(out / "qa.json")["g1b_voice_sync"]["value"] == "BLOCKED"
        assert not (out / "autopilot-review.json").exists()
        return
    assert effects == ["script", "review", "interrupted", "render", "qa"]
    jobs = db.jobs(run)
    assert [j["status"] for j in jobs] == ["needs_input", "ready_for_review"]
    assert jobs[0]["error_code"] == "KEY_MISSING"
    packet = read_json(series.episode_dir("b") / "autopilot-review.json")
    assert packet["needs_review"] and packet["dry_run"]["privacy"] == "unlisted"
    assert read_json(series.lesson_path("b"))["slides"][1]["answer"] == 2
    assert main([*args, "resume", "--run", run]) == 0
    assert db.jobs(run)[1]["sequence"] == jobs[1]["sequence"]

    board = snapshot(project, run, time.time())
    assert [row["status"] for row in board["jobs"]] == ["needs_input", "ready_for_review"]
    kind, image = preview(project, run, "b", "contact-sheet.png", time.time())
    assert kind == "image/png" and len(image) > 8
    kind, summary = preview(project, run, "b", "review", time.time())
    assert kind == "application/json" and json.loads(summary)["review_items"] > 0
