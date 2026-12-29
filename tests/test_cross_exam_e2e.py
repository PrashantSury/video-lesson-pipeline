"""Sprint 10.2K end-to-end validation across all six examination topologies.

Offline and deterministic: uses fake HTTP responses and synthetic PDFs in tmp_path.
Never touches real sources/, live sites, or human-only verification gates.
"""

from __future__ import annotations

import json
import shutil
from argparse import Namespace
from pathlib import Path
from urllib.parse import quote

import pymupdf
import pytest
import yaml

from test_dashboard_sources import dashboard, request, token_for  # noqa: F401
from vlp.dashboard.library import library
from vlp.lessons.exam_registry import load_level
from vlp.sources import answer_links
from vlp.sources import fetch as F
from vlp.sources.ingest import ingest
from vlp.sources.source_catalog import ProvenanceInput, ScopeSpec, SourceCatalog
from vlp.sources.source_destinations import board_book, resolve_destination
from vlp.sources.source_migration import apply_migration
from vlp.sources.sources import build_index
from vlp.util import read_json


def _make_pdf(path: Path, text: str) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((36, 48), text)
        data = bytes(doc.tobytes())
    path.write_bytes(data)
    return data


class _FakeHttp:
    def __init__(self, responses: dict[str, tuple[int, str, bytes]]):
        self._responses = responses

    def request(self, url: str, *, method: str = "GET", allow=None, data=None, headers=None) -> F.Response:
        if allow is not None and not allow(url):
            raise F.TransportError("redirect_outside_allowed_domains")
        status, ctype, body = self._responses.get(url, (404, "text/plain", b"missing"))
        return F.Response(url, status, ctype, b"" if method == "HEAD" else body)


def _setup_series(project, name: str, exam: str, klass: str, paper: str, subject: str, lang: str = "en") -> None:
    p = project.root / "content/series" / f"{name}.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        yaml.safe_dump({
            "name": name,
            "language": lang,
            "sources": {"exam": exam, "class": klass, "paper": paper, "subject": subject},
            "episodes": [],
        }),
        encoding="utf-8",
    )


def _write_exam(
    root: Path,
    exam: str,
    klass: str,
    *,
    medium: list[str],
    papers: dict[str, dict],
    stages: list[str] | None = None,
    book_sources: list[dict] | None = None,
    catalog_url: str | None = None,
) -> None:
    exam_cfg: dict = {"name": exam, "medium": medium}
    if book_sources:
        exam_cfg["book_sources"] = book_sources
    if catalog_url:
        exam_cfg["official_sources"] = [{
            "id": f"{exam}-official",
            "publisher": f"{exam} authority",
            "authority": "exam_authority",
            "allowed_domains": ["official.example"],
            "adapter": "html_links",
            "document_types": ["previous-papers", "answer-keys", "syllabus"],
            "entry_urls": [{"url": catalog_url, "kinds": ["previous-papers", "answer-keys", "syllabus"], "max_pages": 1}],
        }]
    (root / exam).mkdir(parents=True, exist_ok=True)
    (root / exam / "exam.yaml").write_text(yaml.safe_dump(exam_cfg), encoding="utf-8")
    cls_cfg: dict = {
        "papers": list(papers),
        "subjects": sorted({s for cfg in papers.values() for s in cfg["subjects"]}),
    }
    if stages:
        cls_cfg["stages"] = stages
    (root / exam / klass).mkdir(parents=True, exist_ok=True)
    (root / exam / klass / "class.yaml").write_text(yaml.safe_dump(cls_cfg), encoding="utf-8")
    for pid, cfg in papers.items():
        pdir = root / exam / klass / pid
        pdir.mkdir(parents=True, exist_ok=True)
        pyaml: dict = {"subjects": {s: {} for s in cfg["subjects"]}}
        if cfg.get("stage"):
            pyaml["stage"] = cfg["stage"]
        if cfg.get("sets"):
            pyaml["sets"] = cfg["sets"]
        (pdir / "paper.yaml").write_text(yaml.safe_dump(pyaml), encoding="utf-8")


@pytest.mark.parametrize(
    ("topology", "exam", "klass", "papers", "stages", "target_paper", "target_subject", "medium", "filename"),
    [
        (
            "single_paper", "ioqm-demo", "class-10",
            {"single": {"subjects": ["maths"], "sets": ["A"]}},
            None, "single", "maths", "english",
            "ioqm-demo_class-10_single_maths_2026_A_question_paper.pdf",
        ),
        (
            "multi_paper", "msce-demo", "class-4",
            {"paper-1": {"subjects": ["marathi"], "sets": ["A"]}, "paper-2": {"subjects": ["english"], "sets": ["A"]}},
            None, "paper-2", "english", "marathi",
            "msce-demo_class-4_paper-2_english_2026_A_question_paper.pdf",
        ),
        (
            "subject_specific", "cbse-demo", "class-10",
            {"single": {"subjects": ["science", "maths"], "sets": ["A"]}},
            None, "single", "science", "english",
            "cbse-demo_class-10_single_science_2026_A_question_paper.pdf",
        ),
        (
            "multi_stage", "homi-demo", "class-6",
            {
                "theory": {"subjects": ["science"], "stage": "stage-1", "sets": ["A"]},
                "practical": {"subjects": ["science"], "stage": "stage-2", "sets": ["A"]},
            },
            ["stage-1", "stage-2"], "theory", "science", "marathi",
            "homi-demo_class-6_theory_science_2026_A_question_paper.pdf",
        ),
    ],
)
def test_e2e_single_multi_subject_and_stage_topologies(
    project, dashboard, topology, exam, klass, papers, stages, target_paper, target_subject, medium, filename  # noqa: F811
):
    root = project.root / "sources"
    cat_url = "https://official.example/catalog.html"
    pdf_url = f"https://official.example/{filename}"
    _write_exam(root, exam, klass, medium=[medium], papers=papers, stages=stages, catalog_url=cat_url)
    _setup_series(project, f"{exam}-series", exam, klass, target_paper, target_subject)

    # Validate registry topology
    level = load_level(root, exam, klass)
    assert level.resolve(target_paper, papers[target_paper].get("stage")).id == target_paper

    # Generate deterministic synthetic PDF and fake Fetch response
    tmp_pdf = project.root / f"{topology}.pdf"
    pdf_bytes = _make_pdf(tmp_pdf, f"{exam} {klass} {target_paper} {target_subject} 2026 Set A question paper")
    html = f'<a href="{pdf_url}">{exam} {klass} {target_paper} {target_subject} 2026 Set A question paper</a>'
    client = _FakeHttp({
        cat_url: (200, "text/html", html.encode("utf-8")),
        pdf_url: (200, "application/pdf", pdf_bytes),
    })

    cat_path = project.output_dir / "source-catalog.sqlite"
    catalog = SourceCatalog(cat_path, root, create=True)
    scope = F.Scope(
        exam=exam, klass=klass, medium=medium, papers=[target_paper], subjects=[target_subject],
        years=[2026], sets=["A"], kinds=["previous-papers"],
    )
    res = F.fetch(root, scope, client=client, index=True, catalog=catalog)
    filed_items = [it for it in res.run.items if it.status == "filed"]
    assert len(filed_items) == 1, [(i.status, i.reason) for i in res.run.items]
    sid = filed_items[0].source_id
    assert sid

    # Verify index.json envelope & digest
    subj_dir = root / exam / klass / target_paper / target_subject
    idx = read_json(subj_dir / "index.json")
    assert {"built", "subject_dir", "documents", "answer_keys"}.issubset(idx)
    assert any(d["sha256"] == filed_items[0].sha256 for d in idx["documents"])

    # Channel 2 (CLI ingest) receives renamed copy -> duplicate with same source_id
    inbox = root / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tmp_pdf, inbox / f"renamed-{topology}.pdf")
    ing = ingest(
        root,
        inbox=inbox,
        overrides={
            "exam": exam, "class": klass, "paper": target_paper,
            "subject": target_subject, "kind": "previous-papers",
        },
        catalog=catalog,
    )
    assert ing.items[0].action == "duplicate" and ing.items[0].source_id == sid

    # Channel 3 (Dashboard upload) receives same bytes -> 200 duplicate with same source_id
    token = token_for(dashboard)
    st, body = request(
        dashboard,
        "POST",
        f"/api/sources/upload?series={exam}-series&kind=previous-papers&filename={quote(f'dash-{topology}.pdf')}",
        pdf_bytes,
        {
            "Origin": f"http://127.0.0.1:{dashboard.server_port}",
            "X-VLP-Token": token,
            "Content-Type": "application/pdf",
            "Content-Length": str(len(pdf_bytes)),
        },
    )
    assert st == 200
    payload = json.loads(body)
    assert payload["status"] == "duplicate" and payload["source_id"] == sid

    # Single physical PDF on disk (zero duplication across 3 channels)
    pdfs_under_exam = list((root / exam).rglob("*.pdf"))
    assert len(pdfs_under_exam) == 1

    # Migration idempotency: already registered with zero drift
    rep = apply_migration(root, cat_path, dry_run=True)
    assert rep.plan.counts.get("conflict", 0) == 0

    # Dashboard Resource Library returns the exact same source_id
    lib = library(project, {"exam": [exam], "subject": [target_subject], "resource_type": ["previous-papers"]})
    assert [it["id"] for it in lib["items"]] == [sid]
    methods = {c["ingestion_method"] for c in lib["items"][0]["channels"]}
    assert {"fetch", "cli_ingest", "dashboard_upload"}.issubset(methods)


def test_e2e_combined_paper_shared_book_and_answer_link(project, dashboard):  # noqa: F811
    root = project.root / "sources"
    _write_exam(
        root,
        "msce-combo",
        "class-4",
        medium=["marathi"],
        papers={"paper-1": {"subjects": ["marathi", "maths"], "sets": ["A"]}},
        book_sources=[{"board": "balbharati", "medium": "marathi", "class": ["class-4"], "subjects": ["maths"]}],
    )
    _write_exam(
        root,
        "olympiad-share",
        "class-4",
        medium=["marathi"],
        papers={"single": {"subjects": ["maths"], "sets": ["A"]}},
        book_sources=[{"board": "balbharati", "medium": "marathi", "class": ["class-4"], "subjects": ["maths"]}],
    )
    level = load_level(root, "msce-combo", "class-4")
    cat_path = project.output_dir / "source-catalog.sqlite"
    catalog = SourceCatalog(cat_path, root, create=True)

    # Combined Paper 1 PDF registered once under paper scope with both subjects
    staged_paper = root / "inbox/combo-paper.pdf"
    _make_pdf(staged_paper, "Combined Paper 1 Marathi Maths 2026 Set A")
    paper_dest = resolve_destination(
        root, level, "previous-papers", "2026-A-combo.pdf",
        scope="paper", paper="paper-1", subjects=("marathi", "maths"),
        year=2026, medium="marathi", set_id="A",
    )
    paper_res = catalog.promote_and_register(
        staged_paper,
        paper_dest,
        original_filename="2026-A-combo.pdf",
        primary_scope=ScopeSpec(
            scope="paper", resource_type="previous-papers", exam="msce-combo", level="class-4",
            paper="paper-1", medium="marathi", exam_year=2026, set_id="A",
        ),
        scopes=[
            ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-combo", level="class-4",
                paper="paper-1", subject="marathi", medium="marathi", exam_year=2026, set_id="A",
            ),
            ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-combo", level="class-4",
                paper="paper-1", subject="maths", medium="marathi", exam_year=2026, set_id="A",
            ),
        ],
        provenance=ProvenanceInput(ingestion_method="fetch", source_authority="exam_authority", decision="filed"),
    )
    build_index(root / "msce-combo/class-4/paper-1")
    catalog.update_status(paper_res.source_id, indexing_status="indexed")

    # Official final answer key linked explicitly (stays unverified until human review)
    staged_key = root / "inbox/combo-key.pdf"
    _make_pdf(staged_key, "Official final answer key 2026 Set A")
    key_dest = resolve_destination(
        root, level, "answer-keys", "2026-A-key.pdf",
        scope="paper", paper="paper-1", subjects=("marathi", "maths"),
        year=2026, medium="marathi", set_id="A", version="final",
    )
    key_res = catalog.promote_and_register(
        staged_key,
        key_dest,
        original_filename="2026-A-key.pdf",
        primary_scope=ScopeSpec(
            scope="paper", resource_type="answer-keys", exam="msce-combo", level="class-4",
            paper="paper-1", medium="marathi", exam_year=2026, set_id="A", version="final",
        ),
        scopes=[
            ScopeSpec(
                scope="paper", resource_type="answer-keys", exam="msce-combo", level="class-4",
                paper="paper-1", subject="marathi", medium="marathi", exam_year=2026, set_id="A", version="final",
            ),
            ScopeSpec(
                scope="paper", resource_type="answer-keys", exam="msce-combo", level="class-4",
                paper="paper-1", subject="maths", medium="marathi", exam_year=2026, set_id="A", version="final",
            ),
        ],
        provenance=ProvenanceInput(ingestion_method="fetch", source_authority="exam_authority", decision="filed"),
        verification_status="unverified",
    )
    answer_links.record(
        catalog,
        Namespace(
            action="link", paper_id=paper_res.source_id, document_id=key_res.source_id,
            subject="marathi", by=None, answers=None, dispute=None, replaces=None,
            dry_run=False,
        ),
    )
    assert catalog.get(key_res.source_id)["verification_status"] == "unverified"

    # Shared textbook referenced by two exams lives once under boards/
    staged_book = root / "inbox/maths-book.pdf"
    _make_pdf(staged_book, "Balbharati Class 4 Maths textbook")
    bdest = board_book(root, "balbharati", "class-4", "marathi", "maths", "Math Book.pdf")
    book_res = catalog.promote_and_register(
        staged_book,
        bdest,
        original_filename="Math Book.pdf",
        primary_scope=ScopeSpec(
            scope="board", resource_type="books", level="class-4", medium="marathi", subject="maths",
        ),
        scopes=[
            ScopeSpec(
                scope="board", resource_type="books", exam="msce-combo", level="class-4", medium="marathi", subject="maths",
            ),
            ScopeSpec(
                scope="board", resource_type="books", exam="olympiad-share", level="class-4", medium="marathi", subject="maths",
            ),
        ],
        provenance=ProvenanceInput(ingestion_method="board_fetch", source_authority="textbook_board", decision="filed"),
    )
    assert len(list((root / "boards").rglob("*.pdf"))) == 1

    # Library shows the combined paper under BOTH subjects with ONE source_id, and shared book under both exams
    lib_mr = library(project, {"exam": ["msce-combo"], "subject": ["marathi"], "resource_type": ["previous-papers"]})
    lib_ma = library(project, {"exam": ["msce-combo"], "subject": ["maths"], "resource_type": ["previous-papers"]})
    assert [i["id"] for i in lib_mr["items"]] == [paper_res.source_id]
    assert [i["id"] for i in lib_ma["items"]] == [paper_res.source_id]

    lib_b1 = library(project, {"exam": ["msce-combo"], "resource_type": ["books"]})
    lib_b2 = library(project, {"exam": ["olympiad-share"], "resource_type": ["books"]})
    assert [i["id"] for i in lib_b1["items"]] == [book_res.source_id]
    assert [i["id"] for i in lib_b2["items"]] == [book_res.source_id]

    # Migration dry-run sees zero conflicts across combined paper, linked key, and shared book
    mig = apply_migration(root, cat_path, dry_run=True)
    assert mig.plan.counts.get("conflict", 0) == 0
