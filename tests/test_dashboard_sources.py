import contextlib
import http.client
import json
import re
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import pymupdf
import pytest

from vlp.dashboard.app import create_server
from vlp.dashboard.source_jobs import SourceError, SourceStore, safe_filename, validate_pdf
from vlp.dashboard.sources_worker import process


def pdf_bytes(text="Synthetic source"):
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((30, 40), text)
        return document.tobytes()


@pytest.fixture
def dashboard(project):
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(3)


def request(server, method, path, body=None, headers=None):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        return response.status, response.read()


def token_for(server):
    status, page = request(server, "GET", "/ui/")
    assert status == 200
    return re.search(rb'<meta name="csrf-token" content="([^"]+)"', page).group(1).decode()


def upload(server, token, filename, data, **extra_headers):
    headers = {
        "Origin": f"http://127.0.0.1:{server.server_port}",
        "X-VLP-Token": token,
        "Content-Type": "application/pdf",
        "Content-Length": str(len(data)),
        **extra_headers,
    }
    return request(
        server,
        "POST",
        f"/api/sources/upload?series=example&kind=notes&filename={quote(filename)}",
        data,
        headers,
    )


def test_safe_filename_and_pdf_validation(tmp_path):
    for name in ("../escape.pdf", "folder\\escape.pdf", "CON.pdf", "NUL.PDF", "bad.txt", "a" * 121 + ".pdf"):
        with pytest.raises(SourceError):
            safe_filename(name)
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(pdf_bytes())
    pages, digest = validate_pdf(path)
    assert pages == 1 and len(digest) == 64
    path.write_bytes(b"not-a-pdf")
    with pytest.raises(SourceError, match="signature"):
        validate_pdf(path)
    path.write_bytes(b"%PDF- broken file")
    with pytest.raises(SourceError, match="could not be opened"):
        validate_pdf(path)


def test_upload_auth_validation_duplicate_conflict_and_read_only_get(project, dashboard, monkeypatch):
    token = token_for(dashboard)
    original = pdf_bytes()
    before_db = (project.output_dir / "dashboard-sources.sqlite").exists()
    status, data = request(dashboard, "GET", "/api/sources?series=example")
    assert status == 200 and json.loads(data)["sources"] == []
    assert (project.output_dir / "dashboard-sources.sqlite").exists() is before_db

    assert upload(dashboard, token, "missing.pdf", original, **{"X-VLP-Token": "bad"})[0] == 403
    bad_origin = {
        "Origin": "http://example.test", "X-VLP-Token": token,
        "Content-Type": "application/pdf", "Content-Length": str(len(original)),
    }
    assert request(
        dashboard, "POST",
        "/api/sources/upload?series=example&kind=notes&filename=missing.pdf", original, bad_origin,
    )[0] == 403
    assert upload(dashboard, token, "spoof.pdf", b"not a pdf body")[0] == 400
    assert upload(
        dashboard, token, "wrong-type.pdf", original, **{"Content-Type": "application/octet-stream"}
    )[0] == 415
    assert upload(dashboard, token, "reserved.pdf", original, Host="example.test")[0] == 403
    assert upload(dashboard, token, "CON.pdf", original)[0] == 400
    assert upload(dashboard, token, "damaged.pdf", b"%PDF- broken")[0] == 400
    unknown_query = {
        "Origin": f"http://127.0.0.1:{dashboard.server_port}",
        "X-VLP-Token": token, "Content-Type": "application/pdf",
        "Content-Length": str(len(original)),
    }
    assert request(
        dashboard, "POST",
        "/api/sources/upload?series=example&kind=notes&filename=extra.pdf&path=unknown",
        original, unknown_query,
    )[0] == 400

    status, body = upload(dashboard, token, "paper.pdf", original)
    assert status == 201
    record = json.loads(body)
    assert record["status"] == "uploaded" and record["path"].startswith("sources/inbox/dashboard/")
    status, duplicate = upload(dashboard, token, "copy.pdf", original)
    assert status == 200 and json.loads(duplicate)["status"] == "duplicate"
    assert json.loads(duplicate)["id"] == record["id"]
    status, conflict = upload(dashboard, token, "paper.pdf", pdf_bytes("different"))
    assert status == 409 and json.loads(conflict)["code"] == "NAME_CONFLICT"
    assert str(project.root) not in body.decode()


def test_upload_size_limit_does_not_change_existing_form_limit(project, dashboard, monkeypatch):
    import vlp.dashboard.app as app

    monkeypatch.setattr(app, "upload_limit", lambda: 10)
    token = token_for(dashboard)
    status, _ = upload(dashboard, token, "large.pdf", b"x" * 11)
    assert status == 413
    headers = {
        "Origin": f"http://127.0.0.1:{dashboard.server_port}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    status, _ = request(dashboard, "POST", "/api/planner", "x" * 4097, headers)
    assert status == 403


def test_concurrent_duplicate_uploads_share_one_source_record(dashboard):
    token = token_for(dashboard)
    data = pdf_bytes()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda _: upload(dashboard, token, "concurrent.pdf", data),
            range(2),
        ))
    assert sorted(status for status, _ in results) == [200, 201]
    assert len({json.loads(body)["id"] for _, body in results}) == 1


def test_truncated_upload_is_rejected_with_stable_error(dashboard):
    token = token_for(dashboard)
    data = pdf_bytes()
    conn = http.client.HTTPConnection("127.0.0.1", dashboard.server_port, timeout=10)
    try:
        conn.putrequest(
            "POST",
            "/api/sources/upload?series=example&kind=notes&filename=truncated.pdf",
        )
        conn.putheader("Origin", f"http://127.0.0.1:{dashboard.server_port}")
        conn.putheader("X-VLP-Token", token)
        conn.putheader("Content-Type", "application/pdf")
        conn.putheader("Content-Length", str(len(data) + 10))
        conn.endheaders()
        conn.send(data)
        assert conn.sock is not None
        conn.sock.shutdown(socket.SHUT_WR)
        response = conn.getresponse()
        result = json.loads(response.read())
        assert response.status == 400 and result["code"] == "TRUNCATED_BODY"
    finally:
        conn.close()


def test_source_process_indexes_in_child_and_survives_status_reads(project, dashboard, monkeypatch):
    token = token_for(dashboard)
    status, body = upload(dashboard, token, "source.pdf", pdf_bytes())
    assert status == 201
    source_id = json.loads(body)["id"]

    class Finished:
        def poll(self):
            return 0

    def run_worker(argv, **kwargs):
        assert argv[1:4] == ["-m", "vlp.dashboard.sources_worker", "--root"]
        process(project, source_id)
        return Finished()

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", run_worker)
    headers = {
        "Origin": f"http://127.0.0.1:{dashboard.server_port}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    form = urlencode({"token": token, "id": source_id, "series": "example"})
    status, body = request(dashboard, "POST", "/api/sources/process", form, headers)
    assert status == 202 and json.loads(body)["status"] == "processing"
    status, body = request(dashboard, "GET", f"/api/jobs/{source_id}")
    job = json.loads(body)["job"]
    assert status == 200 and job["status"] == "ready" and job["progress"] == 100

    status, body = request(dashboard, "GET", "/api/sources?series=example")
    row = next(item for item in json.loads(body)["sources"] if item["name"] == "source.pdf")
    assert status == 200 and row["status"] == "ready" and row["indexed"] and row["pages"] == 1
    target = project.series("example").subject_dir / "notes" / "source.pdf"
    assert target.is_file()
    index = json.loads((project.series("example").subject_dir / "index.json").read_text(encoding="utf-8"))
    assert any(document["path"] == "notes/source.pdf" for document in index["documents"])


def test_source_retry_only_allows_failed_job(project):
    store = SourceStore(project.output_dir / "dashboard-sources.sqlite")
    row = {
        "id": "a" * 32, "series": "example",
        "source_ref": "demo-exam/class-5/paper-1/reasoning", "kind": "notes", "filename": "failed.pdf",
        "relative_path": "sources/inbox/dashboard/" + "a" * 32 + "/failed.pdf", "sha256": "b" * 64,
        "size": 20, "pages": 1, "status": "failed", "error_code": "INDEX_FAILED",
        "indexed": 0, "created_utc": "2026-01-01T00:00:00Z", "updated_utc": "2026-01-01T00:00:00Z",
    }
    assert store.add(row)[0] == "uploaded"
    store.update(row["id"], status="failed", error_code="INDEX_FAILED")
    assert store.get(row["id"])["error_code"] == "INDEX_FAILED"
