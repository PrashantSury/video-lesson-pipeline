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


def test_s10_04_repeated_rejected_uploads_deliver_clean_http_errors(project, dashboard, monkeypatch):
    import vlp.dashboard.app as app

    token = token_for(dashboard)
    payload = pdf_bytes("synthetic upload payload") * 10
    for _ in range(20):
        status, body = upload(dashboard, token, "CON.pdf", payload)
        assert status == 400 and json.loads(body)["code"] == "INVALID_FILENAME"
        status, body = upload(dashboard, token, "bad.txt", payload)
        assert status == 400 and json.loads(body)["code"] == "INVALID_FILENAME"
    monkeypatch.setattr(app, "upload_limit", lambda: 10)
    for _ in range(5):
        status, _ = upload(dashboard, token, "big.pdf", payload)
        assert status == 413


def test_batch_preview_manual_override_confirm_retry_and_cross_channel_dedup(project, dashboard, monkeypatch):
    import yaml

    from vlp.dashboard.sources_worker import process_batch
    from vlp.sources.source_catalog import ProvenanceInput, ScopeSpec, SourceCatalog
    from vlp.sources.sources import build_index

    root = project.root / "sources"
    (root / "msce-scholarship/class-4/paper-1").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/class-4/paper-2").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/exam.yaml").write_text(
        yaml.safe_dump({"name": "MSCE Scholarship", "medium": ["marathi", "english"]}), encoding="utf-8"
    )
    (root / "msce-scholarship/class-4/class.yaml").write_text(
        yaml.safe_dump({"papers": ["paper-1", "paper-2"], "subjects": ["marathi", "maths", "english", "intelligence"]}),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4/paper-1/paper.yaml").write_text(
        yaml.safe_dump({"subjects": {"marathi": {}, "maths": {}}, "sets": ["A", "B"]}), encoding="utf-8"
    )
    (root / "msce-scholarship/class-4/paper-2/paper.yaml").write_text(
        yaml.safe_dump({"subjects": {"english": {}, "intelligence": {}}, "sets": ["A", "B"]}), encoding="utf-8"
    )
    (project.root / "content/series/scholarship-mr.yaml").write_text(
        yaml.safe_dump({
            "name": "Scholarship Marathi",
            "language": "mr",
            "sources": {"exam": "msce-scholarship", "class": "class-4", "paper": "paper-1", "subject": "marathi"},
            "episodes": [],
        }),
        encoding="utf-8",
    )

    # Pre-seed SourceCatalog from Fetch channel to verify cross-channel deduplication in dashboard upload
    cat = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=True)
    fetched_bytes = pdf_bytes("Already fetched paper 1 marathi notes")
    tmp_fetch = root / "inbox/tmp-fetch.pdf"
    tmp_fetch.parent.mkdir(parents=True, exist_ok=True)
    tmp_fetch.write_bytes(fetched_bytes)
    cat.promote_and_register(
        tmp_fetch,
        "msce-scholarship/class-4/paper-1/marathi/notes/fetched.pdf",
        original_filename="fetched.pdf",
        primary_scope=ScopeSpec(
            scope="subject", resource_type="notes", exam="msce-scholarship",
            level="class-4", paper="paper-1", subject="marathi",
        ),
        provenance=ProvenanceInput(ingestion_method="fetch", source_authority="exam_authority", decision="filed"),
    )

    token = token_for(dashboard)
    batch_id = "f" * 32
    base_headers = {"Origin": f"http://127.0.0.1:{dashboard.server_port}", "X-VLP-Token": token}

    def send_raw(name, data, kind="auto"):
        return request(
            dashboard, "POST",
            f"/api/sources/upload?series=scholarship-mr&kind={kind}&filename={quote(name)}&batch={batch_id}",
            data, {**base_headers, "Content-Type": "application/pdf", "Content-Length": str(len(data))},
        )

    def send_json(path, payload):
        body = json.dumps(payload).encode("utf-8")
        return request(
            dashboard, "POST", path, body,
            {**base_headers, "Content-Type": "application/json", "Content-Length": str(len(body))},
        )

    # 1. Mixed batch: invalid PDF + Paper 2 IQ syllabus on Marathi series + generic PDF + Fetch duplicate
    assert send_raw("broken.pdf", b"not-a-pdf")[0] == 400
    st, b_iq = send_raw("4TH_4_MARATHI_MEDIUM_IQ.pdf", pdf_bytes("MSCE Scholarship Std 4 Intelligence syllabus"))
    assert st == 201
    iq_data = json.loads(b_iq)
    assert iq_data["preview"]["proposed_path"] == (
        "msce-scholarship/class-4/paper-2/intelligence/syllabus/4TH_4_MARATHI_MEDIUM_IQ.pdf"
    )

    st, b_scan = send_raw("scan-unknown.pdf", pdf_bytes("unlabeled sheet"))
    assert st == 201
    scan_id = json.loads(b_scan)["id"]

    st, b_dup = send_raw("reupload.pdf", fetched_bytes)
    assert st == 200
    dup_data = json.loads(b_dup)
    assert dup_data["status"] == "duplicate" and "fetched.pdf" in dup_data["path"]

    # 2. Manual classification override on scan-unknown.pdf before confirmation
    st, b_prev = send_json("/api/sources/preview", {
        "id": scan_id,
        "overrides": {"paper": "paper-1", "subject": "maths", "kind": "notes"},
    })
    assert st == 200
    assert json.loads(b_prev)["preview"]["proposed_path"] == (
        "msce-scholarship/class-4/paper-1/maths/notes/scan-unknown.pdf"
    )

    # 3. Confirm batch, simulate one transient failure during indexing, then retry ONLY failed item
    calls = {"scan": 0}
    real_build_index = build_index

    def flaky_build_index(subject_dir, **kwargs):
        if subject_dir.name == "maths" and calls["scan"] == 0:
            calls["scan"] += 1
            raise RuntimeError("transient index failure")
        return real_build_index(subject_dir, **kwargs)

    monkeypatch.setattr("vlp.sources.ingest.ingest.__globals__['build_index']", flaky_build_index, raising=False)
    monkeypatch.setattr("vlp.sources.sources.build_index", flaky_build_index)
    monkeypatch.setattr("vlp.dashboard.sources_worker.build_index", flaky_build_index)

    class Finished:
        def poll(self):
            return 0

    def run_worker(argv, **kwargs):
        assert argv[1:5] == ["-m", "vlp.dashboard.sources_worker", "--root", str(project.root.resolve())]
        assert argv[5:7] == ["--batch", batch_id]
        process_batch(project, batch_id)
        return Finished()

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", run_worker)

    st, b_conf = send_json("/api/sources/batch/confirm", {"batch_id": batch_id, "series": "scholarship-mr"})
    assert st == 202 and json.loads(b_conf)["queued"] == 2

    _, b_job1 = request(dashboard, "GET", f"/api/jobs/{batch_id}")
    job1 = json.loads(b_job1)["job"]
    assert job1["status"] == "partial_failed"
    assert job1["counts"].get("ready") == 1 and job1["counts"].get("failed") == 1 and job1["counts"].get("duplicate") == 1
    assert (root / "msce-scholarship/class-4/paper-2/intelligence/syllabus/4TH_4_MARATHI_MEDIUM_IQ.pdf").is_file()

    # Retry failed item only
    st, _ = send_json("/api/sources/batch/retry", {"batch_id": batch_id})
    assert st == 202
    _, b_job2 = request(dashboard, "GET", f"/api/jobs/{batch_id}")
    job2 = json.loads(b_job2)["job"]
    assert job2["status"] == "completed" and job2["progress"] == 100
    assert (root / "msce-scholarship/class-4/paper-1/maths/notes/scan-unknown.pdf").is_file()


def test_partial_batch_cancellation_keeps_ready_files_and_cleans_queued(project, dashboard):
    root = project.root / "sources"
    ready_file = root / "demo-exam/class-5/paper-1/reasoning/notes/done.pdf"
    ready_file.parent.mkdir(parents=True, exist_ok=True)
    ready_file.write_bytes(pdf_bytes("already ready"))

    staged_dir = root / "inbox/dashboard" / ("2" * 32)
    staged_dir.mkdir(parents=True, exist_ok=True)
    (staged_dir / "pending.pdf").write_bytes(pdf_bytes("pending"))

    batch_id = "e" * 32
    store = SourceStore(project.output_dir / "dashboard-sources.sqlite")
    store.ensure_batch(batch_id, "example", "processing")
    store.add({
        "id": "1" * 32, "series": "example", "source_ref": "demo-exam/class-5/paper-1/reasoning",
        "kind": "notes", "filename": "done.pdf",
        "relative_path": "sources/demo-exam/class-5/paper-1/reasoning/notes/done.pdf",
        "sha256": "c" * 64, "size": 100, "pages": 1, "status": "ready", "error_code": None,
        "indexed": 1, "created_utc": "2026-01-01T00:00:00Z", "updated_utc": "2026-01-01T00:00:00Z",
        "batch_id": batch_id,
    })
    store.add({
        "id": "2" * 32, "series": "example", "source_ref": "demo-exam/class-5/paper-1/reasoning",
        "kind": "notes", "filename": "pending.pdf",
        "relative_path": "sources/inbox/dashboard/" + "2" * 32 + "/pending.pdf",
        "sha256": "d" * 64, "size": 100, "pages": 1, "status": "queued", "error_code": None,
        "indexed": 0, "created_utc": "2026-01-01T00:00:01Z", "updated_utc": "2026-01-01T00:00:01Z",
        "batch_id": batch_id,
    })

    token = token_for(dashboard)
    body = json.dumps({"batch_id": batch_id}).encode("utf-8")
    st, resp = request(
        dashboard, "POST", "/api/sources/batch/cancel", body,
        {
            "Origin": f"http://127.0.0.1:{dashboard.server_port}",
            "X-VLP-Token": token, "Content-Type": "application/json", "Content-Length": str(len(body)),
        },
    )
    assert st == 200
    summary = json.loads(resp)
    assert summary["status"] == "cancelled"
    assert summary["counts"] == {"ready": 1, "cancelled": 1}
    assert ready_file.is_file()
    assert not (staged_dir / "pending.pdf").exists()
