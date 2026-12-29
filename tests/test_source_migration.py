"""Sprint 10.2J backward-compatible legacy migration and regression tests."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
import yaml

from vlp.cli import main
from vlp.dashboard.library import library
from vlp.sources.source_catalog import ProvenanceInput, ScopeSpec, SourceCatalog
from vlp.sources.source_migration import apply_migration, plan_migration, rollback_migration
from vlp.sources.sources import build_index
from vlp.util import read_json, sha256_file


def _pdf(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((36, 48), text)
        doc.save(path)
    return path


def _snapshot(base: Path) -> dict[str, str]:
    return {
        p.relative_to(base).as_posix(): sha256_file(p)
        for p in sorted(base.rglob("*"))
        if p.is_file()
    }


def _seed_legacy_project(project) -> dict[str, Path]:
    root = project.root / "sources"
    (root / "msce-scholarship/class-4/paper-1/marathi/syllabus").mkdir(parents=True, exist_ok=True)
    (root / "msce-scholarship/exam.yaml").write_text(
        yaml.safe_dump({"name": "MSCE Scholarship", "medium": ["marathi", "english"]}),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4/class.yaml").write_text(
        yaml.safe_dump({"papers": ["paper-1"], "subjects": ["marathi", "maths"]}),
        encoding="utf-8",
    )
    (root / "msce-scholarship/class-4/paper-1/paper.yaml").write_text(
        yaml.safe_dump({"subjects": {"marathi": {}, "maths": {}}, "sets": ["A", "B"]}),
        encoding="utf-8",
    )
    p_syl = _pdf(root / "msce-scholarship/class-4/paper-1/marathi/syllabus/2025-marathi-syllabus.pdf", "Marathi syllabus")
    p_paper = _pdf(root / "msce-scholarship/class-4/paper-1/previous-papers/year-2026/medium-marathi/set-A/combo.pdf",
                   "Combined Paper 1 2026 Set A")
    p_book = _pdf(root / "boards/balbharati/class-4/marathi/maths/Math Book.pdf", "Std 4 Maths textbook")
    # Inbox and hidden files must never be inventoried or touched
    _pdf(root / "inbox/dropped.pdf", "Inbox PDF")
    # Build legacy subject index
    build_index(root / "msce-scholarship/class-4/paper-1/marathi")
    # Human-owned answer key JSON, verification file, lesson JSON, and series config
    key_json = root / "msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json"
    key_json.parent.mkdir(parents=True, exist_ok=True)
    key_json.write_text(json.dumps({"answers": {"1": [2]}}), encoding="utf-8")
    ver_json = project.root / "content/lessons/example/ex01.assets/diagram.verification.json"
    ver_json.parent.mkdir(parents=True, exist_ok=True)
    ver_json.write_text(json.dumps({"status": "verified", "by": "human"}), encoding="utf-8")
    return {"syllabus": p_syl, "combo": p_paper, "book": p_book, "key": key_json, "verification": ver_json}


def test_dry_run_touches_nothing_and_migration_is_idempotent(project, capsys):
    _seed_legacy_project(project)
    root = project.root / "sources"
    catalog_path = project.output_dir / "source-catalog.sqlite"
    before_sources = _snapshot(root)
    before_content = _snapshot(project.root / "content")

    # Dry-run creates no SQLite DB and modifies zero files
    plan = plan_migration(root, catalog_path)
    assert plan.counts == {"register": 3}
    assert not catalog_path.exists()
    rep_dry = apply_migration(root, catalog_path, dry_run=True)
    assert rep_dry.dry_run and not catalog_path.exists()
    assert _snapshot(root) == before_sources
    assert _snapshot(project.root / "content") == before_content

    # First real run registers all 3 PDFs in place
    rep1 = apply_migration(root, catalog_path)
    assert rep1.applied == 3 and rep1.merged == 0 and rep1.unchanged == 0
    assert not rep1.conflicts and rep1.skipped == 0
    assert _snapshot(root) == before_sources
    assert _snapshot(project.root / "content") == before_content
    assert rep1.consistency["missing_files"] == []
    assert rep1.consistency["digest_mismatches"] == []
    assert rep1.consistency["pending_promotions"] == []

    # Second run is strictly idempotent: identical source_ids, zero duplicate provenance
    cat = SourceCatalog(catalog_path, root, create=False)
    prov_before = {sid: len(cat.get(sid)["provenance"]) for sid in rep1.registered_ids.values()}
    rep2 = apply_migration(root, catalog_path)
    assert rep2.applied == 0 and rep2.merged == 0 and rep2.unchanged == 3
    assert rep2.registered_ids == rep1.registered_ids
    prov_after = {sid: len(cat.get(sid)["provenance"]) for sid in rep2.registered_ids.values()}
    assert prov_after == prov_before

    # Backward compatibility: index JSON and Resource Library agree on migrated records
    idx = read_json(root / "msce-scholarship/class-4/paper-1/marathi/index.json")
    assert any(d["path"] == "syllabus/2025-marathi-syllabus.pdf" for d in idx["documents"])
    lib = library(project, {"view": ["all"]})
    lib_ids = {item["id"] for item in lib["items"]}
    assert set(rep1.registered_ids.values()).issubset(lib_ids)

    # CLI --dry-run --json prints valid JSON without errors
    rc = main(["--root", str(project.root), "--dry-run", "sources", "migrate", "--json"])
    assert rc == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["dry_run"] is True and parsed["counts"] == {"already_registered": 3}


def test_migration_interrupt_rollback_and_conflict_preservation(project):
    files = _seed_legacy_project(project)
    root = project.root / "sources"
    catalog_path = project.output_dir / "source-catalog.sqlite"
    before_sources = _snapshot(root)
    before_content = _snapshot(project.root / "content")

    # Pre-seed one unrelated catalog row so we verify rollback restores pre-existing state
    cat = SourceCatalog(catalog_path, root, create=True)
    seed_pdf = _pdf(root / "inbox/seed.pdf", "Pre-existing file")
    pre = cat.promote_and_register(
        seed_pdf,
        "msce-scholarship/class-4/paper-1/maths/notes/existing.pdf",
        original_filename="existing.pdf",
        primary_scope=ScopeSpec(
            scope="subject", resource_type="notes", exam="msce-scholarship",
            level="class-4", paper="paper-1", subject="maths",
        ),
        provenance=ProvenanceInput(ingestion_method="fetch", source_authority="exam_authority", decision="filed"),
    )
    before_with_pre = _snapshot(root)

    # Interrupt migration after 1 item; rollback restores exact pre-migration catalog
    with pytest.raises(RuntimeError, match="interrupted"):
        apply_migration(root, catalog_path, stop_after=1)
    cat_after_fail = SourceCatalog(catalog_path, root, create=False)
    assert cat_after_fail.get(pre.source_id) is not None
    assert len(cat_after_fail.query()) == 1
    assert _snapshot(root) == before_with_pre
    assert _snapshot(project.root / "content") == before_content

    # Explicit conflict test: duplicate bytes at a second legacy path + changed bytes at catalogued path
    dup_bytes = files["syllabus"].read_bytes()
    dup_path = root / "msce-scholarship/class-4/paper-1/maths/syllabus/duplicate-copy.pdf"
    dup_path.parent.mkdir(parents=True, exist_ok=True)
    dup_path.write_bytes(dup_bytes)

    _pdf(root / "msce-scholarship/class-4/paper-1/maths/notes/existing.pdf", "Tampered replacement bytes")

    rep_conf = apply_migration(root, catalog_path)
    reasons = {c["reason"].split(":")[0] for c in rep_conf.conflicts}
    assert "duplicate_bytes_in_legacy_tree" in reasons
    assert "path_digest_mismatch" in reasons
    # Both original and duplicate PDFs remain untouched on disk
    assert files["syllabus"].is_file() and dup_path.is_file()
    assert rep_conf.backup_path is not None

    # Restore catalog from the pre-migration backup via CLI / helper
    assert rollback_migration(catalog_path, Path(rep_conf.backup_path)) is True
    cat_restored = SourceCatalog(catalog_path, root, create=False)
    assert len(cat_restored.query()) == 1
    assert before_sources["msce-scholarship/class-4/paper-1/marathi/syllabus/2025-marathi-syllabus.pdf"] == sha256_file(
        files["syllabus"]
    )
    assert _snapshot(project.root / "content") == before_content
