"""Synthetic dashboard acceptance fixtures. No external services."""

import http.client
import json
import threading
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from vlp.dashboard.app import create_server
from vlp.dashboard.artifacts import chunk_details, episode_details, human_review_summary
from vlp.dashboard.snapshot import health_snapshot, quota_snapshot
from vlp.manifest import StateStore
from vlp.pipeline import Pipeline


def rendered(project):
    series = project.series("example")
    with StateStore(series.out_dir).open() as store:
        ep = store.episode("ex01")
        ep.advance("scripted")
        ep.advance("reviewed")
        ep.advance("rendered", video="saved")
    folder = series.episode_dir("ex01")
    folder.mkdir()
    (folder / "final.mp4").write_bytes(b"fixture")
    return folder


def test_slide_mapping(project, monkeypatch):
    folder = rendered(project)
    assert chunk_details(project, "example", "ex01")["slides"] == []
    (folder / "chunks").mkdir()
    (folder / "work").mkdir()
    (folder / "contact-sheet.png").write_bytes(b"sheet")
    records, timing, current = [], [], []
    for i, status in enumerate(("cached", "custom", "dirty", "missing")):
        cid = f"slide-{i}"
        records.append(dict(index=i + 1, id=cid, hash=cid, title=cid, kind="mcq" if not i else "text",
                            start=i, end=i+1, duration=1, custom=i == 1, file=cid+".mp4"))
        timing.append(dict(start=i or 0.4, end=i+1, timers=[1], segs=[{"text": cid}]))
        current.append(dict(index=i+1, id=cid, status=status if i != 3 else "dirty"))
        if i != 3:
            (folder / "chunks" / (cid+".mp4")).write_bytes(b"clip")
    monkeypatch.setattr(Pipeline, "chunks_list", lambda *_: current)
    manifest = dict(version=1, episode="ex01", chunks=records,
                    stitched=dict(video_sha256="saved", chunk_hashes=[r["hash"] for r in records]))
    (folder / "chunks/manifest.json").write_text(json.dumps(manifest))
    timeline = folder / "work/timeline.json"
    timeline.write_text(json.dumps({"slides": timing}))
    data = chunk_details(project, "example", "ex01")
    assert data["sheet"]
    slides = data["slides"]
    assert [r["status"] for r in slides] == ["cached", "custom", "dirty", "missing"]
    assert [r["cell"] for r in slides] == [0, 2, 3, 4]
    assert [r["start"] for r in slides] == [0, 1, 2, 3]
    assert slides[0]["narration"] == "slide-0" and not slides[1]["narration"]
    timing[2]["start"] = 2.5
    timeline.write_text(json.dumps({"slides": timing}))
    stale = chunk_details(project, "example", "ex01")
    assert not stale["sheet"] and all(s["start"] is None for s in stale["slides"])


def test_duplicate_imported_ids_and_redaction(project):
    folder = rendered(project)
    (project.root / "content/series/alt.yaml").write_text("name: second\nepisodes: []\n")
    series = project.series("alt")
    with StateStore(series.out_dir).open() as store:
        ep = store.episode("ex01")
        ep.import_rendered("video", "content", "sensitive source")
        ep.data["upload"] = dict(session_uri="private session", video_id="abcdefghijk", privacy="private")
    other = series.episode_dir("ex01")
    other.mkdir()
    (other / "final.mp4").write_bytes(b"video")
    (other / "metadata.json").write_text(json.dumps({"title": "Imported", "token": "private token"}))
    details = episode_details(project, "alt", "ex01")
    assert details["imported"] and details["metadata"] == {"title": "Imported"}
    assert "sensitive" not in json.dumps(details)
    assert chunk_details(project, "alt", "ex01")["slides"] == []
    assert episode_details(project, "example", "ex01")["hashes"]["video"] == "saved"
    (folder / "final.mp4").rename(folder / "old.mp4")
    assert not episode_details(project, "example", "ex01")["assets"]
    assert episode_details(project, "example", "..") is None
    quota = quota_snapshot(project)
    assert "session" not in json.dumps(quota)
    row = next(r for r in quota["rows"] if r["series"] == "alt")
    assert (row["status"], row["privacy"], row["video"]) == ("partial", "private", "abcdefghijk")


def test_quota_period_and_missing_config(project, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz.key == "America/Los_Angeles"
            return cls(2026, 12, 14, tzinfo=tz)

    monkeypatch.setattr("vlp.delivery.upload.datetime", Clock)
    project.output_dir.mkdir(exist_ok=True)
    path = project.output_dir / ".quota.json"
    assert quota_snapshot(project)["usage"]["units"] == 0 and not path.exists()
    path.write_text(json.dumps({"2026-12-13": {"units": 90, "inserts": 3}, "2026-12-14": {"units": 15, "inserts": 1}}))
    data = quota_snapshot(project)
    assert data["channel"] == {"privacy": "unlisted", "kids": False}
    assert data["usage"]["units"] == 15 and data["usage"]["inserts"] == 1
    path.write_text("broken")
    assert quota_snapshot(project)["usage"] is None
    (project.config_dir / "channel.yaml").rename(project.config_dir / "unused.yaml")
    assert quota_snapshot(project)["channel"] is None


def test_diagnostics(project, monkeypatch):
    monkeypatch.setattr("vlp.dashboard.snapshot.shutil.which", lambda _: None)
    monkeypatch.setattr("vlp.dashboard.snapshot.shutil.disk_usage", lambda _: SimpleNamespace(free=1234))
    monkeypatch.setattr("vlp.dashboard.snapshot.find_spec", lambda _: None)
    (project.config_dir / "channel.yaml").write_text("youtube: [PRIVATE")
    rows = health_snapshot(project, 0)
    checks = {row["name"]: row["status"] for row in rows}
    assert checks["FFprobe"] == checks["FFmpeg"] == checks["numpy"] == "Missing"
    assert checks["Disk"] == "Low" and checks["Channel"] == "Check config"
    assert "PRIVATE" not in json.dumps(rows)


def test_human_review_summary_is_read_only(project):
    folder = rendered(project)
    (folder / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nTest\n")
    data = human_review_summary(project, "example", "ex01")
    assert data is not None
    assert data["captions"] is True
    assert data["blocked"]
    assert data["next_steps"]
    assert "quality report" in " ".join(data["next_steps"])
    assert "vlp " not in " ".join(data["next_steps"])
    assert not {"signoff", "approve", "upload", "verified"}.intersection(data)


def test_silent_preview_is_not_eligible_for_human_signoff(project):
    rendered(project)
    with StateStore(project.series("example").out_dir).open() as store:
        store.episode("ex01").data["render_provenance"] = {
            "tts_provider": "silent", "tts_providers": ["silent"], "preview_only": True,
        }
    data = human_review_summary(project, "example", "ex01")
    assert data is not None and not data["ready"]
    assert "Silent preview is preview-only and cannot be approved or uploaded" in data["blocked"]
    assert "human signoff" not in " ".join(data["next_steps"]).lower()


def test_human_review_http_is_read_only(project):
    rendered(project)
    store = StateStore(project.series("example").out_dir)
    before = store.path.read_bytes()
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as conn:
                conn.request("GET", "/api/review/example/ex01")
                response = conn.getresponse()
                data = json.loads(response.read())
                assert response.status == 200 and data["blocked"] and not data["ready"]
                assert not {"signoff", "approve", "upload", "verified"}.intersection(data)
                assert store.path.read_bytes() == before
        finally:
            server.shutdown()


def test_single_thumbnail_is_sufficient_for_review(project):
    folder = rendered(project)
    (folder / "thumbnail.png").write_bytes(b"fixture")
    report = human_review_summary(project, "example", "ex01")
    assert report and "Thumbnail is unavailable" not in report["blocked"]
    assert not report["ready"]
