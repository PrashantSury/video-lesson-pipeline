"""Exercise the actual local HTTP server using disposable episode artifacts."""

import http.client
import json
import shutil
import subprocess
import threading
from contextlib import closing
from zoneinfo import ZoneInfo

import pytest

from vlp.dashboard.app import create_server
from vlp.manifest import StateStore
from vlp.util import sha256_json

URL = "/api/preview/example/ex01/final.mp4"


@pytest.fixture
def media(project, request):
    series = project.series("example")
    store = StateStore(series.out_dir)
    with store.open():
        ep = store.episode("ex01")
        for state in ("scripted", "reviewed", "rendered"):
            ep.advance(state)
        if hasattr(request, "param"):
            ep.advance("qa_passed", qa=sha256_json(request.param))
        ep.data["needs_review"] = [{"id": "one", "detail": "Check answer"}, {"id": "two", "signed_off": True}]
        store.episode("ex02")
    folder = series.episode_dir("ex01")
    folder.mkdir()
    video = folder / "final.mp4"
    video.write_bytes(b"0123456789")
    (folder / "thumbnail.jpg").write_bytes(b"poster")
    before = store.path.read_bytes()
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()

        def fetch(path=URL, method="GET", **headers):
            with closing(http.client.HTTPConnection(*server.server_address, timeout=2)) as conn:
                conn.request(method, path, headers=headers)
                res = conn.getresponse()
                return res.status, res.headers, res.read()

        try:
            yield video, fetch, server.server_address
        finally:
            server.shutdown()
            thread.join(3)
    assert store.path.read_bytes() == before


def test_media_headers_and_snapshot(media):
    video, fetch, _ = media
    status, headers, body = fetch(method="HEAD")
    assert status == 200 and not body
    assert headers["Content-Length"] == "10" and headers["Accept-Ranges"] == "bytes"
    assert headers["Content-Type"] == "video/mp4"
    assert fetch()[2] == video.read_bytes()
    assert fetch(URL.replace("final.mp4", "thumbnail.jpg"))[2] == b"poster"
    assert fetch(Host="example.org")[0] == 403
    assert fetch("/ui/js/views.js")[0] == 200
    assert json.loads(fetch("/api/details/example/ex01")[2])["state"] == "rendered"
    assert json.loads(fetch("/api/chunks/example/ex01")[2])["slides"] == []
    assert "rows" in json.loads(fetch("/api/quota")[2])
    assert fetch("/api/details/example/%2e%2e")[0] == 404
    assert "media-src 'self'" in fetch("/ui/")[1]["Content-Security-Policy"]

    def rows():
        return {r["id"]: r for r in json.loads(fetch("/api/snapshot")[2])["episodes"] if r["series"] == "example"}

    data = rows()
    assert data["ex01"]["preview"] and data["ex01"]["poster"] == "thumbnail.jpg"
    assert not data["ex02"]["preview"]
    video.rename(video.with_suffix(".old"))
    assert fetch()[0] == 404 and not rows()["ex01"]["preview"]


def test_ranges(media):
    _, fetch, _ = media
    for spec, bounds, expected in [
        ("2-4", "2-4", b"234"), ("7-", "7-9", b"789"), ("-2", "8-9", b"89"), ("8-99", "8-9", b"89"),
    ]:
        code, headers, body = fetch(Range="bytes=" + spec)
        assert code == 206 and headers["Content-Range"] == f"bytes {bounds}/10"
        assert int(headers["Content-Length"]) == len(expected) and body == expected
    for spec in ("-", "-0", "10-", "7-6", "a", "0-1,4-6"):
        code, headers, body = fetch(Range="bytes=" + spec)
        assert code == 416 and headers["Content-Range"] == "bytes */10" and not body


def test_media_denials(media):
    video, fetch, _ = media
    for episode in ("ex02", "unknown"):
        sibling = video.parent.parent / episode
        sibling.mkdir()
        (sibling / video.name).write_bytes(b"other")
    for route in ("example/ex02/final.mp4", "example/unknown/final.mp4", "example/ex01/state.json",
                  "example/../final.mp4", "example/%2e%2e/final.mp4", "unknown/ex01/final.mp4"):
        assert fetch("/api/preview/" + route)[0] == 404


def test_concurrent_status(media):
    video, fetch, address = media
    with video.open("ab") as output:
        output.truncate(32 * 1024 * 1024)
    with closing(http.client.HTTPConnection(*address, timeout=3)) as slow:
        slow.request("GET", URL)
        response = slow.getresponse()
        assert response.read(10) == b"0123456789"
        assert fetch("/api/health")[0] == 200
        response.close()


def test_link_escape(media):
    video, fetch, _ = media
    outside = video.parent.parent / "other.mp4"
    video.rename(outside)
    try:
        video.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    assert fetch()[0] == 404


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg unavailable")
def test_decode_and_seek_over_http(media):
    video, _, (host, port) = media
    ffmpeg = ["ffmpeg", "-nostdin", "-loglevel", "error", "-xerror"]
    subprocess.run([*ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "3", "-c:v", "mpeg4",
                    "-c:a", "aac", str(video)], check=True, timeout=20)
    result = subprocess.run([*ffmpeg, "-ss", "2", "-i", f"http://{host}:{port}{URL}", "-map", "0:v",
                             "-map", "0:a", "-t", "0.5", "-f", "framemd5", "-"],
                            capture_output=True, check=True, timeout=20)
    for stream in (b"0,", b"1,"):
        assert any(line.startswith(stream) for line in result.stdout.splitlines())

QA_URL = "/api/qa/example/ex01"
REPORT = {"duration": {"pass": True, "value": 61}, "_pass": True, "_warnings": [{"slide": "a", "message": "Check crop"}]}


@pytest.mark.parametrize("media", [REPORT], indirect=True)
def test_recorded_qa(media):
    video, fetch, _ = media
    report = video.parent / "qa.json"
    report.write_text(json.dumps(REPORT))
    result = json.loads(fetch(QA_URL)[2])
    assert result["status"] == "recorded"
    assert result["warnings"] == ["Slide a: Check crop"]
    assert result["review"] == ["Check answer"]
    assert result["checks"] == [{"name": "duration", "passed": True, "value": "61"}]
    report.write_text(json.dumps({**REPORT, "_warnings": []}))
    assert json.loads(fetch(QA_URL)[2])["status"] == "stale"


def test_qa_missing_invalid_failed_and_stale(media):
    video, fetch, _ = media
    assert fetch("/api/qa/example/ex02")[0] == 404
    assert fetch("/api/qa/example/../qa.json")[0] == 404
    assert json.loads(fetch(QA_URL)[2])["status"] == "missing"
    work = video.parent / "work"
    work.mkdir()
    (work / "layout.json").write_text(json.dumps({"overflow": ["title"], "missing_glyphs": []}))
    report = video.parent / "qa.json"
    for bad in ("{", "[]", '{"_pass": true}', '{"_pass":true,"audio":{"pass":false}}'):
        report.write_text(bad)
        assert json.loads(fetch(QA_URL)[2])["status"] == "invalid"
    report.write_text(json.dumps(REPORT))
    assert json.loads(fetch(QA_URL)[2])["status"] == "stale"
    report.write_text(json.dumps({**REPORT, "_pass": False, "no_text_overflow": {"pass": False, "value": ["title"]}}))
    result = json.loads(fetch(QA_URL)[2])
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "no_text_overflow"
    assert result["layout"] == {"missing_glyphs": "", "overflow": '["title"]'}
