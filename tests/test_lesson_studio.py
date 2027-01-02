"""Tests for the unified 3-stage VLP Lesson Studio backend and UI shell."""

from __future__ import annotations

import base64
import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from vlp.config import Project
from vlp.dashboard.app import create_server
from vlp.dashboard.studio import (
    StudioError,
    create_studio_series,
    get_studio_publish_preview,
    get_studio_topic_status,
    list_studio_series,
    run_studio_topic_pipeline,
)


def _make_project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "channel.yaml").write_text(
        "youtube:\n  privacy: unlisted\n  kids: false\n",
        encoding="utf-8",
    )
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sources" / "msce-scholarship").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sources" / "msce-scholarship" / "exam.yaml").write_text(
        "name: MSCE Scholarship\nmedium: marathi\n",
        encoding="utf-8",
    )
    sub_dir = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    (sub_dir / "syllabus").mkdir(parents=True, exist_ok=True)
    (sub_dir / "books").mkdir(parents=True, exist_ok=True)

    series_yaml = {
        "name": "msce-c4-marathi",
        "language": "mr",
        "audience": "Class 4 students",
        "sources": {
            "exam": "msce-scholarship",
            "class": "class-4",
            "paper": "paper-1",
            "subject": "marathi",
        },
        "episodes": [
            {
                "id": "st-2-2",
                "topic": "विरुद्धार्थी शब्द (Antonyms)",
                "syllabus_subtopic_id": "2.2",
                "syllabus_objective_id": "2.2",
                "unit": "शब्दसंपत्ती",
            },
            {
                "id": "st-2-1",
                "topic": "समानार्थी शब्द (Synonyms)",
                "syllabus_subtopic_id": "2.1",
                "syllabus_objective_id": "2.1",
                "unit": "शब्दसंपत्ती",
            },
        ],
    }
    (tmp_path / "content" / "series" / "msce-c4-marathi.yaml").write_text(
        yaml.safe_dump(series_yaml, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    # Create a rendered video + thumbnail for st-2-2
    ep_out = tmp_path / "output" / "msce-c4-marathi" / "st-2-2"
    ep_out.mkdir(parents=True, exist_ok=True)
    (ep_out / "final.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (ep_out / "thumbnail.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    return Project(tmp_path)


def test_list_studio_series_returns_syllabus_series_and_topic_statuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("vlp.dashboard.studio.qa_details", lambda *_: pytest.fail("eager QA read"))
    project = _make_project(tmp_path)
    data = list_studio_series(project, discover=False)
    assert data["approve_enabled"] is False
    assert data["signoff_enabled"] is False
    assert data["publish_enabled"] is False
    assert len(data["series"]) == 1

    ser = data["series"][0]
    assert ser["series"] == "msce-c4-marathi"
    assert ser["topic_count"] == 2
    assert ser["rendered_count"] == 1
    assert ser["recommended_teaching_style"]

    by_ep = {t["episode"]: t for t in ser["topics"]}
    assert by_ep["st-2-2"]["status"] == "rendered"
    assert by_ep["st-2-2"]["has_video"] is True
    assert by_ep["st-2-2"]["qa_pending"] is True
    assert by_ep["st-2-2"]["qa_passed"] is False
    assert by_ep["st-2-1"]["qa_pending"] is False
    assert by_ep["st-2-2"]["video_url"] == "/api/preview/msce-c4-marathi/st-2-2/final.mp4"
    assert by_ep["st-2-2"]["thumbnail_url"] == "/api/preview/msce-c4-marathi/st-2-2/thumbnail.png"
    assert by_ep["st-2-1"]["status"] == "not_started"
    assert by_ep["st-2-1"]["has_video"] is False


def test_create_studio_series_creates_sources_and_rejects_traversal(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    sample_pdf = base64.b64encode(b"%PDF-1.4\n%test\n").decode("ascii")

    res = create_studio_series(
        project,
        {
            "exam": "MSCE Scholarship",
            "exam_name": "MSCE Scholarship",
            "class": "Class 5",
            "paper": "Paper 1",
            "subject": "Mathematics",
            "language": "mr",
            "files": [
                {"kind": "syllabus", "filename": "class5-syllabus.pdf", "content_base64": sample_pdf},
                {"kind": "textbook", "filename": "balbharati-c5-math.pdf", "content_base64": sample_pdf},
            ],
        },
    )
    assert res["created"] is True
    assert res["series"] == "msce-scholarship-class-5-paper-1-mathematics"
    assert len(res["saved_files"]) == 2
    assert (
        tmp_path
        / "sources"
        / "msce-scholarship"
        / "class-5"
        / "paper-1"
        / "mathematics"
        / "syllabus"
        / "class5-syllabus.pdf"
    ).is_file()
    assert (
        tmp_path
        / "sources"
        / "msce-scholarship"
        / "class-5"
        / "paper-1"
        / "mathematics"
        / "books"
        / "balbharati-c5-math.pdf"
    ).is_file()
    assert (tmp_path / "content" / "series" / f"{res['series']}.yaml").is_file()

    # Path traversal in scope or filename must be rejected
    with pytest.raises(StudioError):
        create_studio_series(project, {"exam": "../escape", "class": "4", "paper": "1", "subject": "math", "language": "en"})
    with pytest.raises(StudioError):
        create_studio_series(
            project,
            {
                "exam": "msce-scholarship",
                "class": "class-5",
                "paper": "paper-1",
                "subject": "english",
                "language": "en",
                "files": [{"kind": "syllabus", "filename": "../evil.pdf", "content_base64": sample_pdf}],
            },
        )
    # Non-PDF bytes for .pdf upload must be rejected
    with pytest.raises(StudioError):
        create_studio_series(
            project,
            {
                "exam": "msce-scholarship",
                "class": "class-5",
                "paper": "paper-1",
                "subject": "english",
                "language": "en",
                "files": [
                    {
                        "kind": "syllabus",
                        "filename": "fake.pdf",
                        "content_base64": base64.b64encode(b"not a pdf").decode("ascii"),
                    }
                ],
            },
        )


def test_publish_preview_and_topic_status_keep_signoff_locked(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    pv = get_studio_publish_preview(project, "msce-c4-marathi", "st-2-2")
    assert "विरुद्धार्थी शब्द" in pv["title"]
    assert pv["description"]
    assert pv["visibility"] == "unlisted"
    assert pv["thumbnail_url"] == "/api/preview/msce-c4-marathi/st-2-2/thumbnail.png"
    assert pv["approve_enabled"] is False
    assert pv["signoff_enabled"] is False
    assert pv["publish_enabled"] is False
    assert "locked" in pv["lock_notice"].lower()
    assert len(pv["checklist"]) == 3

    st = get_studio_topic_status(project, "msce-c4-marathi", "st-2-2")
    assert st["has_video"] is True
    assert len(st["steps"]) == 5
    assert st["approve_enabled"] is False


def test_studio_tracks_render_instead_of_previous_mp4(tmp_path: Path) -> None:
    from vlp.orchestrator.checkpoints import WorkflowStore

    project = _make_project(tmp_path)
    key, ep = "msce-c4-marathi", "st-2-2"
    series = project.series(key).path.relative_to(project.root).as_posix()
    store = WorkflowStore(project.output_dir / "autopilot.db")
    run = store.start(series, [ep], config={"tts": "gemini"})
    lease = store.claim(store.jobs(run)[0]["thread_id"], "worker", ttl=60)
    store.record(lease, "render", "hash", "needs_input", "TTS_REQUIRED")
    stopped = get_studio_topic_status(project, key, ep)
    assert not stopped["has_video"] and not stopped["video_url"]
    assert stopped["steps"][3]["status"] == "attention"
    assert "gemini" in stopped["steps"][3]["note"]
    assert stopped["steps"][4]["status"] == "pending"
    new = store.start(series, [ep], config={"tts": "edge"})
    assert store.jobs(run)[0]["status"] == "skipped"
    current = get_studio_topic_status(project, key, ep)
    assert current["run_id"] == new and current["pipeline_running"]
    assert current["steps"][3]["status"] == "running" and not current["has_video"]


def test_studio_http_endpoints_and_default_ui(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    server = create_server(project, "", 0, ZoneInfo("Asia/Kolkata"))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        # 1. Default HTML loads cleanly with Studio CSS & nav link while keeping Pipeline Board
        with urllib.request.urlopen(base + "/ui/index.html", timeout=5) as resp:
            html = resp.read().decode("utf-8")
        assert resp.status == 200
        assert "css/studio.css" in html
        assert 'data-view="studio"' in html
        match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
        assert match is not None
        csrf = match.group(1)

        # 2. Studio static assets are served
        with urllib.request.urlopen(base + "/ui/js/studio.js", timeout=5) as resp:
            studio_js = resp.read().decode("utf-8")
        assert "VLP Lesson Studio" in studio_js
        assert 'href="#batch" class="nav-item" data-view="batch"' in html
        assert "st?.has_video ?? top?.has_video" in studio_js
        assert "VLP 2.0" not in studio_js
        assert "VLP 1.0" not in studio_js

        # 3. GET /api/studio/series
        with urllib.request.urlopen(base + "/api/studio/series", timeout=5) as resp:
            series_data = json.loads(resp.read().decode("utf-8"))
        assert series_data["series"][0]["series"] == "msce-c4-marathi"

        # 4. GET /api/studio/topics/publish-preview
        with urllib.request.urlopen(
            base + "/api/studio/topics/publish-preview?series=msce-c4-marathi&episode=st-2-2",
            timeout=5,
        ) as resp:
            pv = json.loads(resp.read().decode("utf-8"))
        assert pv["approve_enabled"] is False
        assert pv["publish_enabled"] is False

        # A blocked preparation worker must not delay the HTTP acknowledgement or progress.
        from unittest.mock import patch

        from vlp.dashboard import studio

        key, episode = "msce-c4-marathi", "st-2-2"
        release, started = threading.Event(), threading.Event()

        def waiting(*args, **kwargs):
            kwargs["_progress_cb"](2, "Drafting text")
            started.set()
            release.wait(10)
            return {"status": "ready"}

        with patch.object(studio, "run_studio_topic_pipeline", waiting):
            try:
                req = urllib.request.Request(
                    base + "/api/studio/topics/run",
                    data=json.dumps({"series": key, "episode": episode, "background": True}).encode(),
                    headers={"Content-Type": "application/json", "Origin": base, "X-VLP-Token": csrf},
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    assert resp.status == 202
                    assert json.load(resp)["steps"][0]["status"] == "running"
                assert started.wait(2)
                with patch.object(studio, "inspect_objective", side_effect=AssertionError("blocking scan")):
                    status = get_studio_topic_status(project, key, episode)
                    assert status["steps"][1]["status"] == "running"
                    assert status["pipeline_job"]["detail"] == "Drafting text"
            finally:
                release.set()
                for _ in range(100):
                    if (studio.get_studio_job_status(key, episode) or {}).get("status") != "running":
                        break
                    threading.Event().wait(0.01)
                studio.clear_studio_job_status(key, episode)

        # 5. POST /api/studio/series/create with CSRF & Origin
        pdf_b64 = base64.b64encode(b"%PDF-1.4\n%hello\n").decode("ascii")
        req = urllib.request.Request(
            base + "/api/studio/series/create",
            data=json.dumps(
                {
                    "exam": "Navodaya",
                    "class": "Class 6",
                    "paper": "single",
                    "subject": "English",
                    "language": "en",
                    "files": [{"kind": "syllabus", "filename": "navodaya.pdf", "content_base64": pdf_b64}],
                }
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Origin": base,
                "X-VLP-Token": csrf,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 201
        assert created["created"] is True
        assert created["series"] == "navodaya-class-6-english"

        # 6. POST /api/studio/topics/run returns structured pipeline steps
        run_res = run_studio_topic_pipeline(
            project,
            {"series": "msce-c4-marathi", "episode": "st-2-1", "use_ollama": False, "mode": "generate"},
        )
        assert len(run_res["steps"]) == 5
        assert run_res["approve_enabled"] is False
    finally:
        server.shutdown()
        server.server_close()
