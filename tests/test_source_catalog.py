"""Tests for R-10.2D unified source catalog, relationships, concurrent intake, and crash recovery."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from vlp.lessons.exam_registry import load_level
from vlp.sources.source_catalog import (
    CatalogConflict,
    CatalogError,
    ProvenanceInput,
    ScopeSpec,
    SourceCatalog,
    scopes_from_destination,
)
from vlp.sources.source_destinations import board_book, resolve_destination
from vlp.util import sha256_bytes


def _write_demo_registry(sources_root: Path) -> None:
    level_dir = sources_root / "msce-scholarship" / "class-4"
    level_dir.mkdir(parents=True)
    (level_dir.parent / "exam.yaml").write_text("medium: marathi\n", encoding="utf-8")
    (level_dir / "class.yaml").write_text("papers: [paper-1]\n", encoding="utf-8")
    (level_dir / "paper-1").mkdir()
    (level_dir / "paper-1" / "paper.yaml").write_text(
        "name: Paper 1\nsets: [A, B]\nsubjects: {marathi: {}, maths: {}}\n",
        encoding="utf-8",
    )


def test_read_only_catalog_does_not_create_db(tmp_path: Path) -> None:
    db_path = tmp_path / "output" / "source-catalog.sqlite"
    sources_root = tmp_path / "sources"
    sources_root.mkdir()
    catalog = SourceCatalog(db_path, sources_root, create=False)
    assert catalog.query(exam="msce-scholarship") == []
    assert catalog.get("a" * 32) is None
    assert catalog.get_by_sha256("0" * 64) is None
    assert catalog.reconcile() == {"reconciled": [], "completed": [], "rolled_back": [], "conflicts": []}
    assert catalog.check_consistency() == {"missing_files": [], "digest_mismatches": [], "pending_promotions": []}
    assert not db_path.exists()


def test_combined_paper_shared_book_and_relationships(tmp_path: Path) -> None:
    sources_root = tmp_path / "sources"
    _write_demo_registry(sources_root)
    level = load_level(sources_root, "msce-scholarship", "class-4")
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", sources_root)

    # Combined Paper 1 covers both marathi and maths in one physical PDF.
    staged_paper = tmp_path / "inbox" / "paper1.pdf"
    staged_paper.parent.mkdir(parents=True)
    staged_paper.write_bytes(b"%PDF-1.4 combined paper 1")
    dest_paper = resolve_destination(
        sources_root,
        level,
        "previous-papers",
        "Paper1_2026_A.PDF",
        scope="paper",
        paper="paper-1",
        subjects=("marathi", "maths"),
        year=2026,
        medium="marathi",
        set_id="A",
    )
    primary, scopes = scopes_from_destination(
        dest_paper,
        scope="paper",
        resource_type="previous-papers",
        exam="msce-scholarship",
        level="class-4",
        paper="paper-1",
        medium="marathi",
        exam_year=2026,
        set_id="A",
    )
    paper_res = catalog.promote_and_register(
        staged_paper,
        dest_paper,
        primary_scope=primary,
        scopes=scopes,
        provenance=ProvenanceInput(
            ingestion_method="fetch",
            source_authority="exam_authority",
            channel_ref="fetch-run-1",
            source_url="https://mscepune.in/paper1.pdf",
        ),
    )
    assert paper_res.outcome == "filed"
    assert not staged_paper.exists()

    # Querying by either subject finds the exact same stable source_id and relative_path.
    marathi_hits = catalog.query(exam="msce-scholarship", level="class-4", paper="paper-1", subject="marathi")
    maths_hits = catalog.query(exam="msce-scholarship", level="class-4", paper="paper-1", subject="maths")
    assert len(marathi_hits) == 1 and len(maths_hits) == 1
    assert marathi_hits[0]["source_id"] == maths_hits[0]["source_id"] == paper_res.source_id
    assert marathi_hits[0]["relative_path"] == dest_paper.relative_path.as_posix()
    assert marathi_hits[0]["subjects"] == ["marathi", "maths"]
    assert marathi_hits[0]["verification_status"] == "unverified"

    # Provisional and final keys link to the paper and supersede each other.
    staged_prov = tmp_path / "inbox" / "prov.pdf"
    staged_prov.write_bytes(b"%PDF-1.4 provisional key")
    dest_prov = resolve_destination(
        sources_root, level, "answer-keys", "key.pdf", scope="paper", paper="paper-1",
        year=2026, medium="marathi", set_id="A", version="provisional",
    )
    prov_res = catalog.promote_and_register(
        staged_prov,
        dest_prov,
        primary_scope=ScopeSpec(
            scope="paper", resource_type="answer-keys", exam="msce-scholarship", level="class-4",
            paper="paper-1", medium="marathi", exam_year=2026, set_id="A", version="provisional",
        ),
        provenance=ProvenanceInput(ingestion_method="dashboard_upload", source_authority="user_upload"),
    )

    staged_final = tmp_path / "inbox" / "final.pdf"
    staged_final.write_bytes(b"%PDF-1.4 final key")
    dest_final = resolve_destination(
        sources_root, level, "answer-keys", "key.pdf", scope="paper", paper="paper-1",
        year=2026, medium="marathi", set_id="A", version="final",
    )
    final_res = catalog.promote_and_register(
        staged_final,
        dest_final,
        primary_scope=ScopeSpec(
            scope="paper", resource_type="answer-keys", exam="msce-scholarship", level="class-4",
            paper="paper-1", medium="marathi", exam_year=2026, set_id="A", version="final",
        ),
        provenance=ProvenanceInput(
            ingestion_method="fetch", source_authority="exam_authority", source_url="https://mscepune.in/final.pdf",
        ),
    )

    # Shared board book linked to two exams via scopes + shared_with relationship.
    staged_book = tmp_path / "inbox" / "math-book.pdf"
    staged_book.write_bytes(b"%PDF-1.4 balbharati maths")
    dest_book = board_book(sources_root, "balbharati", "class-4", "marathi", "maths", "Math Book.pdf")
    book_res = catalog.promote_and_register(
        staged_book,
        dest_book,
        primary_scope=ScopeSpec(
            scope="board", resource_type="books", exam="msce-scholarship", level="class-4",
            subject="maths", medium="marathi",
        ),
        scopes=[
            ScopeSpec(scope="board", resource_type="books", exam="jnvst", level="class-5", subject="maths", medium="marathi"),
        ],
        provenance=ProvenanceInput(ingestion_method="board_fetch", source_authority="textbook_board"),
    )
    assert len(catalog.query(exam="jnvst", resource_type="books", subject="maths")) == 1

    catalog.add_relationship(prov_res.source_id, paper_res.source_id, "answers_for", note="2026 Set A provisional")
    catalog.add_relationship(final_res.source_id, paper_res.source_id, "answers_for", note="2026 Set A final")
    catalog.add_relationship(final_res.source_id, prov_res.source_id, "supersedes")
    catalog.add_relationship(paper_res.source_id, book_res.source_id, "references")

    rels = catalog.relationships_for(final_res.source_id)
    assert {(r["relationship"], r["to_source_id"]) for r in rels} == {
        ("answers_for", paper_res.source_id),
        ("supersedes", prov_res.source_id),
    }


def test_race_identical_bytes_from_two_channels_keeps_one_file_with_both_provenance_events(tmp_path: Path) -> None:
    """Acceptance exercise: race identical bytes from two channels and recover one file with both provenance events."""
    sources_root = tmp_path / "sources"
    _write_demo_registry(sources_root)
    level = load_level(sources_root, "msce-scholarship", "class-4")
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", sources_root)

    pdf_bytes = b"%PDF-1.4 identical bytes from two channels"
    expected_sha = sha256_bytes(pdf_bytes)
    staged_fetch = tmp_path / "inbox" / "fetch" / "p1.pdf"
    staged_upload = tmp_path / "inbox" / "dashboard" / "p1.pdf"
    staged_fetch.parent.mkdir(parents=True)
    staged_upload.parent.mkdir(parents=True)
    staged_fetch.write_bytes(pdf_bytes)
    staged_upload.write_bytes(pdf_bytes)

    dest = resolve_destination(
        sources_root, level, "previous-papers", "2026-A.pdf", scope="paper",
        paper="paper-1", subjects=("marathi", "maths"), year=2026, medium="marathi", set_id="A",
    )

    barrier = Barrier(2)

    def ingest_channel(args: tuple[Path, str, str, str]) -> tuple[str, str]:
        staged, method, authority, ref = args
        barrier.wait(timeout=5)
        res = catalog.promote_and_register(
            staged,
            dest,
            primary_scope=ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-scholarship",
                level="class-4", paper="paper-1", subject="marathi", medium="marathi", exam_year=2026, set_id="A",
            ),
            scopes=[
                ScopeSpec(
                    scope="paper", resource_type="previous-papers", exam="msce-scholarship",
                    level="class-4", paper="paper-1", subject="maths", medium="marathi", exam_year=2026, set_id="A",
                ),
            ],
            provenance=ProvenanceInput(ingestion_method=method, source_authority=authority, channel_ref=ref),
        )
        return res.source_id, res.outcome

    channels = [
        (staged_fetch, "fetch", "exam_authority", "fetch-run-42"),
        (staged_upload, "dashboard_upload", "user_upload", "upload-job-99"),
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(ingest_channel, channels))

    assert len({sid for sid, _ in results}) == 1
    assert sorted(outcome for _, outcome in results) == ["duplicate", "filed"]
    source_id = results[0][0]
    record = catalog.get(source_id)
    assert record is not None
    assert record["sha256"] == expected_sha
    assert {ev["ingestion_method"] for ev in record["provenance"]} == {"fetch", "dashboard_upload"}
    assert {ev["channel_ref"] for ev in record["provenance"]} == {"fetch-run-42", "upload-job-99"}
    assert len(list((sources_root / dest.relative_path).parent.glob("*.pdf"))) == 1
    assert not staged_fetch.exists() and not staged_upload.exists()


def test_reconcile_recovers_interrupted_promotions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sources_root = tmp_path / "sources"
    _write_demo_registry(sources_root)
    level = load_level(sources_root, "msce-scholarship", "class-4")
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", sources_root)

    # Case 1: crash after moving file to target, before SQLite commit.
    staged1 = tmp_path / "inbox" / "crashed-after-move.pdf"
    staged1.parent.mkdir(parents=True)
    staged1.write_bytes(b"%PDF-1.4 crash after move")
    dest1 = resolve_destination(
        sources_root, level, "previous-papers", "c1.pdf", scope="paper", paper="paper-1", year=2025, set_id="A",
    )

    def fail_commit(*args, **kwargs):
        raise RuntimeError("simulated power loss before commit")

    monkeypatch.setattr(catalog, "_commit_promotion", fail_commit)
    with pytest.raises(RuntimeError, match="simulated power loss"):
        catalog.promote_and_register(
            staged1,
            dest1,
            primary_scope=ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-scholarship", level="class-4", paper="paper-1",
            ),
            provenance=ProvenanceInput(ingestion_method="cli_ingest", source_authority="unverified"),
        )
    monkeypatch.undo()
    assert (sources_root / dest1.relative_path).is_file()
    assert catalog.get_by_path(dest1.relative_path) is None
    assert len(catalog.check_consistency()["pending_promotions"]) == 1

    rec1 = catalog.reconcile()
    assert len(rec1["reconciled"]) == 1
    committed1 = catalog.get(rec1["reconciled"][0])
    assert committed1 is not None
    assert [p["decision"] for p in committed1["provenance"]] == ["filed", "reconciled"]
    assert catalog.check_consistency() == {"missing_files": [], "digest_mismatches": [], "pending_promotions": []}

    # Case 2: crash before moving file to target (file remains in staging), plus leftover .part temp file.
    staged2 = tmp_path / "inbox" / "crashed-before-move.pdf"
    staged2.write_bytes(b"%PDF-1.4 crash before move")
    dest2 = resolve_destination(
        sources_root, level, "previous-papers", "c2.pdf", scope="paper", paper="paper-1", year=2024, set_id="B",
    )
    target2 = sources_root / dest2.relative_path
    target2.parent.mkdir(parents=True, exist_ok=True)
    leftover_part = target2.parent / ".promote-stale.part"
    leftover_part.write_bytes(b"partial")

    def fail_move(*args, **kwargs):
        raise OSError("simulated crash during move")

    monkeypatch.setattr(catalog, "_move_to_target", fail_move)
    with pytest.raises(OSError, match="simulated crash"):
        catalog.promote_and_register(
            staged2,
            dest2,
            primary_scope=ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-scholarship", level="class-4", paper="paper-1",
            ),
            provenance=ProvenanceInput(ingestion_method="fetch", source_authority="exam_authority"),
        )
    monkeypatch.undo()
    assert not target2.exists() and staged2.exists()

    rec2 = catalog.reconcile()
    assert len(rec2["completed"]) == 1
    assert target2.is_file() and not staged2.exists() and not leftover_part.exists()

    # Case 3: crash before move and staging vanished -> clean rollback.
    staged3 = tmp_path / "inbox" / "crashed-missing.pdf"
    staged3.write_bytes(b"%PDF-1.4 vanish")
    dest3 = resolve_destination(
        sources_root, level, "previous-papers", "c3.pdf", scope="paper", paper="paper-1", year=2023, set_id="A",
    )
    monkeypatch.setattr(catalog, "_move_to_target", fail_move)
    with pytest.raises(OSError):
        catalog.promote_and_register(
            staged3,
            dest3,
            primary_scope=ScopeSpec(
                scope="paper", resource_type="previous-papers", exam="msce-scholarship", level="class-4", paper="paper-1",
            ),
            provenance=ProvenanceInput(ingestion_method="manual", source_authority="unverified"),
        )
    monkeypatch.undo()
    staged3.unlink()
    rec3 = catalog.reconcile()
    assert len(rec3["rolled_back"]) == 1
    assert catalog.check_consistency() == {"missing_files": [], "digest_mismatches": [], "pending_promotions": []}


def test_conflict_status_updates_and_consistency_drift(tmp_path: Path) -> None:
    sources_root = tmp_path / "sources"
    _write_demo_registry(sources_root)
    level = load_level(sources_root, "msce-scholarship", "class-4")
    catalog = SourceCatalog(tmp_path / "output" / "source-catalog.sqlite", sources_root)

    dest = resolve_destination(
        sources_root, level, "notes", "summary.pdf", scope="subject", paper="paper-1", subjects=("maths",),
    )
    s1 = tmp_path / "inbox" / "a.pdf"
    s1.parent.mkdir(parents=True)
    s1.write_bytes(b"%PDF-1.4 version one")
    first = catalog.promote_and_register(
        s1,
        dest,
        primary_scope=ScopeSpec(
            scope="subject", resource_type="notes", exam="msce-scholarship", level="class-4",
            paper="paper-1", subject="maths",
        ),
        provenance=ProvenanceInput(ingestion_method="manual", source_authority="user_upload"),
    )

    s2 = tmp_path / "inbox" / "b.pdf"
    s2.write_bytes(b"%PDF-1.4 different bytes")
    with pytest.raises(CatalogConflict):
        catalog.promote_and_register(
            s2,
            dest,
            primary_scope=ScopeSpec(
                scope="subject", resource_type="notes", exam="msce-scholarship", level="class-4",
                paper="paper-1", subject="maths",
            ),
            provenance=ProvenanceInput(ingestion_method="manual", source_authority="user_upload"),
        )
    assert (sources_root / dest.relative_path).read_bytes() == b"%PDF-1.4 version one"

    updated = catalog.update_status(first.source_id, verification_status="verified", indexing_status="indexed")
    assert updated["verification_status"] == "verified" and updated["indexing_status"] == "indexed"

    # Mutate file on disk out-of-band -> check_consistency flags digest mismatch.
    (sources_root / dest.relative_path).write_bytes(b"%PDF-1.4 tampered")
    issues = catalog.check_consistency()
    assert len(issues["digest_mismatches"]) == 1
    assert issues["digest_mismatches"][0]["source_id"] == first.source_id

    # Invalid relationship or self-relationship is rejected.
    with pytest.raises(CatalogError):
        catalog.add_relationship(first.source_id, first.source_id, "references")
    with pytest.raises(CatalogError):
        catalog.add_relationship(first.source_id, "b" * 32, "references")


def test_register_existing_and_future_schema_rejection(tmp_path: Path) -> None:
    import sqlite3

    sources_root = tmp_path / "sources"
    _write_demo_registry(sources_root)
    existing_file = sources_root / "msce-scholarship" / "class-4" / "paper-1" / "maths" / "books" / "legacy.pdf"
    existing_file.parent.mkdir(parents=True)
    existing_file.write_bytes(b"%PDF-1.4 legacy book")

    db_path = tmp_path / "output" / "source-catalog.sqlite"
    catalog = SourceCatalog(db_path, sources_root)
    res1 = catalog.register_existing(
        "msce-scholarship/class-4/paper-1/maths/books/legacy.pdf",
        original_filename="legacy.pdf",
        primary_scope=ScopeSpec(
            scope="subject", resource_type="books", exam="msce-scholarship", level="class-4",
            paper="paper-1", subject="maths",
        ),
        provenance=ProvenanceInput(ingestion_method="migration", source_authority="textbook_board"),
    )
    res2 = catalog.register_existing(
        "msce-scholarship/class-4/paper-1/maths/books/legacy.pdf",
        original_filename="legacy.pdf",
        primary_scope=ScopeSpec(
            scope="board", resource_type="books", exam="jnvst", level="class-5", subject="maths",
        ),
        provenance=ProvenanceInput(ingestion_method="cli_ingest", source_authority="textbook_board"),
    )
    assert res1.source_id == res2.source_id
    assert res2.outcome == "duplicate"
    assert len(catalog.query(exam="jnvst", subject="maths")) == 1

    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO migrations VALUES (99, '2026-12-20T00:00:00Z')")
        db.commit()
    with pytest.raises(CatalogError, match="schema"):
        SourceCatalog(db_path, sources_root)
