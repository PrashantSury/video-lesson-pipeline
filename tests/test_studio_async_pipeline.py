"""Tests for non-blocking Studio topic pipeline runner and live progress tracking."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from vlp.config import Project
from vlp.dashboard import studio


def test_start_studio_topic_pipeline_returns_immediately_and_dedups(
    tmp_path: Path, monkeypatch: Any
) -> None:
    gate = threading.Event()
    started = threading.Event()

    def slow_run(
        _project: Project,
        _payload: dict[str, Any],
        *,
        queue_render_fn: Any = None,
        _progress_cb: Any = None,
    ) -> dict[str, Any]:
        started.set()
        if _progress_cb is not None:
            _progress_cb(2, "Drafting explanations…")
        gate.wait(timeout=5.0)
        return {"overall_status": "ready", "status": "ready"}

    monkeypatch.setattr(studio, "run_studio_topic_pipeline", slow_run)
    proj = Project(tmp_path)
    studio.clear_studio_job_status("s1", "ep1")

    t0 = time.perf_counter()
    res = studio.start_studio_topic_pipeline(proj, {"series": "s1", "episode": "ep1"})
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.5
    assert res["status"] == "running"
    assert res["active_step"] == 1
    assert started.wait(timeout=2.0)

    # Second concurrent start returns already_running cleanly without spawning a duplicate.
    dup = studio.start_studio_topic_pipeline(proj, {"series": "s1", "episode": "ep1"})
    assert dup["already_running"] is True
    assert dup["status"] == "running"

    job = studio.get_studio_job_status("s1", "ep1")
    assert job is not None
    assert job["active_step"] == 2
    assert job["detail"] == "Drafting explanations…"

    gate.set()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        cur = studio.get_studio_job_status("s1", "ep1")
        if cur and cur.get("status") == "ready":
            break
        time.sleep(0.02)
    final = studio.get_studio_job_status("s1", "ep1")
    assert final is not None
    # A successful preparation preserves the pipeline's ready-for-render state.
    assert final["status"] == "ready"
    assert final["active_step"] == 5
    studio.clear_studio_job_status("s1", "ep1")


def test_start_studio_topic_pipeline_records_worker_errors(
    tmp_path: Path, monkeypatch: Any
) -> None:
    def boom(*_a: Any, **_kw: Any) -> dict[str, Any]:
        raise studio.StudioError("PDF missing", status=400)

    monkeypatch.setattr(studio, "run_studio_topic_pipeline", boom)
    proj = Project(tmp_path)
    studio.clear_studio_job_status("s1", "ep2")

    res = studio.start_studio_topic_pipeline(proj, {"series": "s1", "episode": "ep2"})
    assert res["status"] == "running"

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        cur = studio.get_studio_job_status("s1", "ep2")
        if cur and cur.get("status") == "error":
            break
        time.sleep(0.02)
    final = studio.get_studio_job_status("s1", "ep2")
    assert final is not None
    assert final["status"] == "error"
    assert "PDF missing" in str(final["error"])
    studio.clear_studio_job_status("s1", "ep2")
