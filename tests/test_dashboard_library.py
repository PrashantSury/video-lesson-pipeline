"""Sprint 10.2I Examination Resource Library API, projection, preview, and retry tests."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlencode

import pymupdf
import yaml

from test_dashboard_sources import dashboard, pdf_bytes, request, token_for  # noqa: F401
from vlp.dashboard.source_jobs import SourceStore, source_record
from vlp.dashboard.sources_worker import process
from vlp.sources.fetch import Entry, Item, Run, Scope, Target
from vlp.sources.source_catalog import ProvenanceInput, ScopeSpec, SourceCatalog
from vlp.sources.sources import build_index
from vlp.util import sha256_bytes, sha256_file


def _seed_pdf(path: Path, text: str, *, with_drawing: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=400)
        page.insert_text((36, 48), text)
        if with_drawing:
            page.draw_rect(pymupdf.Rect(60, 80, 220, 200), color=(0, 0, 1), fill=(0.9, 0.9, 1))
        doc.save(path)
    return path


def _configure_scholarship(root: Path) -> None:
    (root / "msce-scholarship/class-4/paper-1").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/class-4/paper-2").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/exam.yaml").write_text(
        yaml.safe_dump({"name": "MSCE Scholarship", "medium": ["marathi", "english"]}),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4/class.yaml").write_text(
        yaml.safe_dump({
            "papers": ["paper-1", "paper-2"],
            "stages": ["prelims"],
            "subjects": ["marathi", "maths", "english", "intelligence"],
            "academic_year": "2025-26",
        }),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4/paper-1/paper.yaml").write_text(
        yaml.safe_dump({"stage": "prelims", "subjects": {"marathi": {}, "maths": {}}, "sets": ["A", "B"]}),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4/paper-2/paper.yaml").write_text(
        yaml.safe_dump({"stage": "prelims", "subjects": {"english": {}, "intelligence": {}}, "sets": ["A", "B"]}),
        encoding="utf-8",
    )


def _api(server, path: str, **params) -> tuple[int, dict]:
    q = f"?{urlencode(params)}" if params else ""
    status, body = request(server, "GET", path + q)
    return status, json.loads(body)


def test_library_views_all_15_filters_combined_identity_and_gaps(project, dashboard):  # noqa: F811
    root = project.root / "sources"
    _configure_scholarship(root)
    cat = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=True)

    # 1. Combined Paper 1 PDF shared across marathi and maths under one source_id
    staged = root / "inbox/tmp-combo.pdf"
    _seed_pdf(staged, "Combined Paper 1 Marathi Maths visual diagram", with_drawing=True)
    combo_rel = (
        "msce-scholarship/class-4/paper-1/previous-papers/year-2026/medium-marathi/set-A/0101_4th_MarathiI-P-1_26_A.pdf"
    )
    combo_res = cat.promote_and_register(
        staged,
        combo_rel,
        original_filename="0101_4th_MarathiI-P-1_26_A.pdf",
        primary_scope=ScopeSpec(
            scope="paper", resource_type="previous-papers", exam="msce-scholarship", level="class-4",
            stage="prelims", paper="paper-1", medium="marathi", exam_year=2026, academic_year="2025-26", set_id="A",
        ),
        scopes=[
            ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-scholarship", level="class-4",
                stage="prelims", paper="paper-1", subject="marathi", medium="marathi",
                exam_year=2026, academic_year="2025-26", set_id="A",
            ),
            ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-scholarship", level="class-4",
                stage="prelims", paper="paper-1", subject="maths", medium="marathi",
                exam_year=2026, academic_year="2025-26", set_id="A",
            ),
        ],
        provenance=ProvenanceInput(
            ingestion_method="fetch", source_authority="exam_authority", channel_ref="fetch-run-1", decision="filed",
        ),
        classification_status="classified",
        verification_status="verified",
    )
    build_index(root / "msce-scholarship/class-4/paper-1")
    cat.update_status(combo_res.source_id, indexing_status="indexed")

    # 2. Unverified answer key + additional resource types for every view
    key_staged = root / "inbox/tmp-key.pdf"
    _seed_pdf(key_staged, "Paper 1 official key 2026 Set A")
    cat.promote_and_register(
        key_staged,
        "msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.pdf",
        original_filename="2026-A.pdf",
        primary_scope=ScopeSpec(
            scope="subject", resource_type="answer-keys", exam="msce-scholarship", level="class-4",
            stage="prelims", paper="paper-1", subject="marathi", medium="marathi",
            exam_year=2026, academic_year="2025-26", set_id="A",
        ),
        provenance=ProvenanceInput(
            ingestion_method="fetch", source_authority="exam_authority", channel_ref="fetch-run-1", decision="filed",
        ),
        verification_status="unverified",
    )
    build_index(root / "msce-scholarship/class-4/paper-1/marathi")

    # Legacy flat local PDF (syllabi) + shared board textbook
    _seed_pdf(root / "msce-scholarship/class-4/paper-1/maths/syllabus/2025-B-marathi-syllabus.pdf", "Maths syllabus")
    _seed_pdf(root / "boards/balbharati/class-4/marathi/maths/Math Book.pdf", "Std 4 Maths textbook")

    # Fetch run history + unresolved Set B gap
    _ = Entry  # keep import clean
    run_id = "20261220-120000"
    run = Run(
        run_id=run_id,
        scope=Scope(exam="msce-scholarship", klass="class-4", medium="marathi", papers=["paper-1"], years=[2026]),
        created="2026-12-20T06:30:00Z",
        gaps=[
            Target("paper-1", "marathi", "previous-papers", 2026, False, "", set_id="B", medium="marathi"),
        ],
        items=[
            Item(
                url="https://official.example/a.pdf", source="msce",
                publisher="MSCE", authority="exam_authority",
                kind_hint="previous-papers", status="filed", destination=combo_rel,
            ),
            Item(
                url="https://official.example/b.pdf", source="msce",
                publisher="MSCE", authority="exam_authority",
                kind_hint="previous-papers", status="pending",
            ),
        ],
    )
    run_file = root / "inbox" / f"fetch-{run_id}" / "run.json"
    run_file.parent.mkdir(parents=True, exist_ok=True)
    run_file.write_text(json.dumps(run.to_json()), encoding="utf-8")

    # Verify combined paper has one identical catalog id under BOTH marathi and maths filters
    st_mr, res_mr = _api(dashboard, "/api/library", subject="marathi", resource_type="previous-papers")
    st_ma, res_ma = _api(dashboard, "/api/library", subject="maths", resource_type="previous-papers")
    assert st_mr == 200 and st_ma == 200
    assert len(res_mr["items"]) == 1 and len(res_ma["items"]) == 1
    assert res_mr["items"][0]["id"] == res_ma["items"][0]["id"] == combo_res.source_id
    assert {s.get("subject") for s in res_mr["items"][0]["scopes"] if s.get("subject")} == {"marathi", "maths"}

    # Verify all 15 metadata filters match simultaneously for the combined paper
    st_all15, res_all15 = _api(
        dashboard,
        "/api/library",
        exam="msce-scholarship",
        level="class-4",
        stage="prelims",
        paper="paper-1",
        subject="maths",
        medium="marathi",
        exam_year="2026",
        academic_year="2025-26",
        set_id="A",
        resource_type="previous-papers",
        source_authority="exam_authority",
        ingestion_method="fetch",
        verification_status="verified",
        classification_status="classified",
        indexing_status="indexed",
    )
    assert st_all15 == 200 and [i["id"] for i in res_all15["items"]] == [combo_res.source_id]

    # Legacy file parsed filename metadata (year=2025, set=B, medium=marathi)
    st_leg, res_leg = _api(dashboard, "/api/library", view="syllabus", exam_year="2025", set_id="B", medium="marathi")
    assert st_leg == 200 and len(res_leg["items"]) == 1
    assert res_leg["items"][0]["name"] == "2025-B-marathi-syllabus.pdf"

    # Check all 12 views execute cleanly
    for view_name in (
        "all", "syllabus", "books", "previous-papers", "answer-keys", "practice-papers",
        "practice-answers", "marking-schemes", "visual", "missing", "review", "history",
    ):
        st, body = _api(dashboard, "/api/library", view=view_name)
        assert st == 200, (view_name, body)

    # Check visual view shows extracted diagram asset, review shows unverified answer key, missing shows Set B gap
    assert _api(dashboard, "/api/library", view="visual")[1]["items"][0]["visuals"] >= 1
    review_names = {i["name"] for i in _api(dashboard, "/api/library", view="review")[1]["items"]}
    assert "2026-A.pdf" in review_names
    missing_items = _api(dashboard, "/api/library", view="missing")[1]["items"]
    assert any(i["status"] == "gap" and "set b" in i["name"].casefold() for i in missing_items)

    # History + active Fetch progress
    hist = _api(dashboard, "/api/library", view="history")[1]
    assert hist["total"] == 1 and hist["active"] is True
    assert hist["runs"] == [{"id": run_id, "done": 1, "total": 2}]

    # Pagination & sorting & invalid queries
    st_pg, p1 = _api(dashboard, "/api/library", page="1", size="2", sort="name")
    _, p2 = _api(dashboard, "/api/library", page="2", size="2", sort="name")
    assert st_pg == 200 and len(p1["items"]) == 2 and p1["items"][0]["id"] != p2["items"][0]["id"]
    assert _api(dashboard, "/api/library", view="badview")[0] == 400
    assert _api(dashboard, "/api/library", size="0")[0] == 400


def test_library_preview_security_reclassify_and_failed_retry(project, dashboard, monkeypatch):  # noqa: F811
    root = project.root / "sources"
    _configure_scholarship(root)
    cat = SourceCatalog(project.output_dir / "source-catalog.sqlite", root, create=True)
    staged_vis = root / "inbox/tmp-vis.pdf"
    _seed_pdf(staged_vis, "Visual PDF page", with_drawing=True)
    vis_res = cat.promote_and_register(
        staged_vis,
        "msce-scholarship/class-4/paper-1/marathi/notes/vis.pdf",
        original_filename="vis.pdf",
        primary_scope=ScopeSpec(
            scope="subject", resource_type="notes", exam="msce-scholarship",
            level="class-4", paper="paper-1", subject="marathi",
        ),
        provenance=ProvenanceInput(ingestion_method="fetch", source_authority="exam_authority", decision="filed"),
        verification_status="verified",
    )
    build_index(root / "msce-scholarship/class-4/paper-1/marathi")
    cat.update_status(vis_res.source_id, indexing_status="indexed")

    # PDF page preview and extracted PNG asset preview
    st_pdf, png_pdf = request(dashboard, "GET", f"/api/library/preview?id={vis_res.source_id}&page=1")
    assert st_pdf == 200 and png_pdf.startswith(b"\x89PNG\r\n\x1a\n")
    st_asset, png_asset = request(dashboard, "GET", f"/api/library/preview?id={vis_res.source_id}&asset=1")
    assert st_asset == 200 and png_asset.startswith(b"\x89PNG\r\n\x1a\n")
    assert request(dashboard, "GET", f"/api/library/preview?id={vis_res.source_id}&page=99")[0] == 404

    # Stage a failed upload, reclassify via /api/sources/preview, and retry via /api/sources/process/<id>/retry
    token = token_for(dashboard)
    staged_id = "9" * 32
    staged_dir = root / "inbox/dashboard" / staged_id
    staged_dir.mkdir(parents=True, exist_ok=True)
    fail_pdf = _seed_pdf(staged_dir / "ambiguous.pdf", "Ambiguous sheet")
    digest = sha256_file(fail_pdf)
    store = SourceStore(project.output_dir / "dashboard-sources.sqlite")
    row = source_record(
        "example", "demo-exam/class-5/paper-1/reasoning", "notes", "ambiguous.pdf",
        f"sources/inbox/dashboard/{staged_id}/ambiguous.pdf", fail_pdf.stat().st_size, 1, digest,
    )
    row["id"] = staged_id
    row["status"] = "failed"
    row["error_code"] = "AMBIGUOUS_CLASSIFICATION"
    store.add(row)

    # Confirm it appears in failed count + Needs Review with editable=True
    _, lib_before = _api(dashboard, "/api/library", view="review")
    assert lib_before["failed"] == 1
    job_row = next(i for i in lib_before["items"] if i.get("job") == staged_id)
    assert job_row["status"] == "failed" and job_row["editable"] is True

    # Reclassify to msce-scholarship class-4 paper-1 maths notes
    headers_json = {
        "Origin": f"http://127.0.0.1:{dashboard.server_port}",
        "X-VLP-Token": token,
        "Content-Type": "application/json",
    }
    prev_body = json.dumps({
        "id": staged_id,
        "overrides": {"exam": "msce-scholarship", "class": "class-4", "paper": "paper-1", "subject": "maths", "kind": "notes"},
    }).encode()
    st_prev, _ = request(
        dashboard, "POST", "/api/sources/preview", prev_body, {**headers_json, "Content-Length": str(len(prev_body))}
    )
    assert st_prev == 200

    # Set back to failed once to exercise /retry count increment & worker execution
    store.update(staged_id, status="failed", error_code="INDEX_FAILED")

    class Finished:
        def poll(self):
            return 0

    def run_worker(argv, **kwargs):
        process(project, staged_id)
        return Finished()

    monkeypatch.setattr("vlp.dashboard.app.subprocess.Popen", run_worker)
    form_headers = {
        "Origin": f"http://127.0.0.1:{dashboard.server_port}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    form = urlencode({"token": token, "id": staged_id, "series": "example"}).encode()
    st_retry, _ = request(
        dashboard, "POST", f"/api/sources/process/{staged_id}/retry",
        form, {**form_headers, "Content-Length": str(len(form))},
    )
    assert st_retry == 202
    after = store.get(staged_id)
    assert after["retry_count"] == 1
    assert (
        project.series("example").sources_root / "msce-scholarship/class-4/paper-1/maths/notes/ambiguous.pdf"
    ).is_file(), (
        after["status"], after["error_code"], after["relative_path"], after["proposed_path"], after["classification_json"]
    )

    # Changed PDF bytes invalidate preview cleanly
    _ = sha256_bytes
    (root / "msce-scholarship/class-4/paper-1/marathi/notes/vis.pdf").write_bytes(pdf_bytes("tampered"))
    assert request(dashboard, "GET", f"/api/library/preview?id={vis_res.source_id}&page=1")[0] == 404
