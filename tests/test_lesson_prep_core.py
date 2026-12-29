"""Focused tests for VLP 2.0 automated source-driven lesson preparation (Steps B–F)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vlp.config import Project, Series
from vlp.lessons import exam_lesson, lesson_prep, teaching_bank
from vlp.manifest import StateStore
from vlp.sources import source_intelligence


def _make_series(tmp_path: Path, *, subject: str = "marathi", episodes: list[dict[str, Any]] | None = None) -> Series:
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "lessons" / "test-marathi").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    subj_dir = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / subject
    for kind in ("syllabus", "previous-papers", "answer-keys", "practice-papers", "notes", "books", "templates"):
        (subj_dir / kind).mkdir(parents=True, exist_ok=True)
    eps = episodes or [
        {
            "id": "st-2-2",
            "syllabus_objective_id": "2.2",
            "unit": "शब्दसंपत्ती",
            "unit_weight": 40.0,
            "topic": "2.2 विरुद्धार्थी शब्द",
            "subtopic": "विरुद्धार्थी शब्द",
        },
        {
            "id": "st-2-1",
            "syllabus_objective_id": "2.1",
            "unit": "शब्दसंपत्ती",
            "unit_weight": 40.0,
            "topic": "2.1 समानार्थी शब्द",
            "subtopic": "समानार्थी शब्द",
        },
    ]
    series_yaml = tmp_path / "content" / "series" / "test-marathi.yaml"
    import yaml

    series_yaml.write_text(
        yaml.safe_dump(
            {
                "name": "test-marathi",
                "language": "mr",
                "sources": {
                    "exam": "msce-scholarship",
                    "class": "class-4",
                    "paper": "paper-1",
                    "subject": subject,
                },
                "episodes": eps,
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    project = Project(tmp_path)
    return Series.load(project, series_yaml)


def _write_synthetic_paper_and_key(series: Series) -> tuple[Path, Path]:
    paper = series.subject_dir / "previous-papers" / "sample_26_A.txt"
    paper.write_text(
        "08. पुढीलपैकी विरूद्ध अर्थाच्या शब्दांची योग्य जोडीचा पर्याय निवडा.\n"
        "(1) करूण्य > ममत्व (2) नियंत्रण > संयम\n"
        "(3) विलंब > घाई (4) भान > लक्ष\n"
        "09. पुढीलपैकी समानार्थी शब्दाची अचूक जोडी निवडा.\n"
        "(1) दिवस - रात्र (2) सूर्य - रवी\n"
        "(3) उंच - ठेंगू (4) गोड - कडू\n",
        encoding="utf-8",
    )
    key = series.subject_dir / "answer-keys" / "2026-A.json"
    key.write_text(
        json.dumps(
            {
                "exam": "MSCE PSE class 4, April 2026",
                "year": 2026,
                "set": "A",
                "source": "official-key",
                "answers": {"8": 3, "9": 2},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return paper, key


def test_source_discovery_and_checksum_cache_invalidation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    series = _make_series(tmp_path)
    paper, _key = _write_synthetic_paper_and_key(series)
    (series.subject_dir / "books" / "textbook.txt").write_text(
        "उदाहरण: विरुद्धार्थी शब्द — दिन - रात्र, उंच - ठेंगू.\n",
        encoding="utf-8",
    )

    discovered = source_intelligence.discover_subject_source_files(series)
    assert paper in discovered["previous-papers"]
    assert len(discovered["answer-keys"]) == 1
    assert len(discovered["textbook"]) == 1

    rec1 = source_intelligence.extract_source_file(
        paper,
        source_kind="previous-papers",
        cache_root=tmp_path,
        subject_dir=series.subject_dir,
        sources_root=series.sources_root,
        sources_ref=series.sources_ref,
    )
    assert rec1["cache_hit"] is False
    rec2 = source_intelligence.extract_source_file(
        paper,
        source_kind="previous-papers",
        cache_root=tmp_path,
        subject_dir=series.subject_dir,
        sources_root=series.sources_root,
        sources_ref=series.sources_ref,
    )
    assert rec2["cache_hit"] is True

    # Mutate file content -> SHA-256 changes -> cache must invalidate
    paper.write_text(paper.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    rec3 = source_intelligence.extract_source_file(
        paper,
        source_kind="previous-papers",
        cache_root=tmp_path,
        subject_dir=series.subject_dir,
        sources_root=series.sources_root,
        sources_ref=series.sources_ref,
    )
    assert rec3["cache_hit"] is False
    assert rec3["checksum"] != rec1["checksum"]


def test_question_mapping_option_order_and_answer_verification_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    series = _make_series(tmp_path)
    _paper, _key = _write_synthetic_paper_and_key(series)
    # Add a practice-paper question to verify distinction from previous-paper questions
    (series.subject_dir / "practice-papers" / "prac1.txt").write_text(
        "01. विरुद्धार्थी शब्दांची जोडी ओळखा.\n(1) गोड - कडू (2) सूर्य - रवी (3) घर - सदन (4) पाणी - जल\n",
        encoding="utf-8",
    )

    rows = [
        {"id": "2.1", "topic": "शब्दसंपत्ती", "objective": "समानार्थी शब्द"},
        {"id": "2.2", "topic": "शब्दसंपत्ती", "objective": "विरुद्धार्थी शब्द"},
    ]
    ev = source_intelligence.collect_objective_evidence(series, rows, "2.2")
    prev_qs = [q for q in ev["mapped_questions"] if q["kind"] == "previous_paper_question"]
    prac_qs = [q for q in ev["mapped_questions"] if q["kind"] == "practice_question"]
    assert len(prev_qs) == 1
    assert len(prac_qs) == 1

    q8 = prev_qs[0]
    assert q8["provenance"]["question_number"] == 8
    assert q8["provenance"]["verification_status"] == "verified"
    assert q8["answer"] == 3
    assert q8["option_order_preserved"] is True
    # Exact printed option order preserved (never rotated)
    assert q8["options"] == ["करूण्य > ममत्व", "नियंत्रण > संयम", "विलंब > घाई", "भान > लक्ष"]
    # Keyword mapping is strictly candidate, never falsely promoted to verified
    assert q8["objective_mapping"]["mapping_status"] == "candidate"

    # Mismatch / conflicting / ambiguous verification checks
    conflict = source_intelligence.verify_question_answer(
        series.sources_root,
        key_ref=f"{series.sources_ref}/2026-A",
        candidate_key_refs=[f"{series.sources_ref}/2026-A"],
        question_number=8,
        supplied_answer=1,
    )
    assert conflict["verification_status"] == "conflicting"

    missing_q = source_intelligence.verify_question_answer(
        series.sources_root,
        key_ref=f"{series.sources_ref}/2026-A",
        candidate_key_refs=[f"{series.sources_ref}/2026-A"],
        question_number=99,
    )
    assert missing_q["verification_status"] == "mismatch_missing_question"

    ambiguous = source_intelligence.verify_question_answer(
        series.sources_root,
        key_ref=None,
        candidate_key_refs=["a/b/c/d/2026-A", "a/b/c/d/2026-B"],
        question_number=8,
    )
    assert ambiguous["verification_status"] == "ambiguous_key"


def test_teaching_bank_scoping_and_consumer_invalidation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    series = _make_series(tmp_path)
    _write_synthetic_paper_and_key(series)
    bank_path = teaching_bank.default_bank_path(series.sources_root)

    # Draft item must NOT be reused
    teaching_bank.upsert_bank_item(
        bank_path,
        kind="definition",
        concept_family="antonyms",
        language="mr",
        class_level="class-4",
        subject="marathi",
        content={"points": ["draft"], "explanation": "draft"},
        review_status="draft",
        item_id="draft-1",
    )
    assert teaching_bank.find_reusable_items(
        bank_path, concept_family="antonyms", language="mr", class_level="class-4", subject="marathi"
    ) == []

    # Reviewed item in compatible scope IS reused; incompatible class/language/subject is blocked
    up = teaching_bank.upsert_bank_item(
        bank_path,
        kind="definition",
        concept_family="antonyms",
        language="mr",
        class_level="class-4",
        subject="marathi",
        content={"points": ["विरुद्ध अर्थ असलेले शब्द"], "explanation": "एकमेकांचा उलट अर्थ दाखवणारे शब्द म्हणजे विरुद्धार्थी शब्द."},
        review_status="teacher_reviewed",
        reviewer="Prashant",
    )
    item_id = up["item"]["item_id"]
    assert teaching_bank.find_reusable_items(
        bank_path, concept_family="antonyms", language="en", class_level="class-4", subject="marathi"
    ) == []
    assert teaching_bank.find_reusable_items(
        bank_path, concept_family="antonyms", language="mr", class_level="class-7", subject="marathi"
    ) == []
    assert teaching_bank.find_reusable_items(
        bank_path, concept_family="antonyms", language="mr", class_level="class-4", subject="maths"
    ) == []

    rec = lesson_prep.prepare_objective(series, "st-2-2", force=True)
    assert rec["field_statuses"]["concept.explanation"] == "TEACHER_REVIEWED"
    assert any(u["item_id"] == item_id for u in rec["teaching_bank_items_used"])

    # Mark episode approved in state.json, then update bank item -> must invalidate stale approval & record
    store = StateStore(series.out_dir)
    with store.open() as st:
        ep = st.episode("st-2-2")
        ep.data["state"] = "approved"
        ep.data["approval"] = {"by": "Prashant", "at": "2026-12-25T00:00:00Z"}

    up2 = teaching_bank.upsert_bank_item(
        bank_path,
        kind="definition",
        concept_family="antonyms",
        language="mr",
        class_level="class-4",
        subject="marathi",
        content={"points": ["सुधारित मुद्दा"], "explanation": "सुधारित व्याख्या."},
        review_status="teacher_reviewed",
        reviewer="Prashant",
        item_id=item_id,
        project_root=tmp_path,
    )
    assert up2["item"]["version"] == 2
    assert len(up2["invalidated_consumers"]) == 1
    assert up2["invalidated_consumers"][0]["approval_rolled_back"] is True
    assert up2["invalidated_consumers"][0]["prepared_marked_stale"] is True

    with store.open(read_only=True) as st:
        assert st.episode("st-2-2").state == "reviewed"
    reloaded = lesson_prep.load_prepared_objective(series, "st-2-2")
    assert reloaded["stale_bank_items"]
    assert reloaded["review_status"] == "needs_review"


def test_auto_prep_missing_report_teacher_edits_and_optional_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    series = _make_series(tmp_path)
    _write_synthetic_paper_and_key(series)
    # Deliberately leave practice-papers and notes empty (optional sources)

    rec = lesson_prep.prepare_objective(series, "st-2-2", force=True)
    assert rec["render_eligible"] is False
    assert rec["field_statuses"]["mcqs.0.answer"] == "VERIFIED"
    assert rec["field_statuses"]["concept.explanation"] == "MISSING"
    assert "practice-papers" in rec["optional_missing_sources"]
    assert "notes" in rec["optional_missing_sources"]

    # Missing report entries carry exact required keys
    concept_entry = next(m for m in rec["missing_report"] if m["field"] == "concept.explanation")
    for key in ("field", "status", "why_required", "sources_searched", "candidate_content", "teacher_required", "blocks_render"):
        assert key in concept_entry
    assert concept_entry["blocks_render"] is True

    # Optional source entries never block rendering
    opt_entries = [m for m in rec["missing_report"] if m["field"].startswith("source.")]
    assert opt_entries and all(m["blocks_render"] is False for m in opt_entries)

    # Teacher fills all mandatory missing fields via save_teacher_field_edits
    edited = lesson_prep.save_teacher_field_edits(
        series,
        "st-2-2",
        {
            "concept.points": ["उलट अर्थ असणारे शब्द म्हणजे विरुद्धार्थी शब्द."],
            "concept.explanation": "जे दोन शब्द एकमेकांचा अगदी उलट अर्थ दाखवतात त्यांना विरुद्धार्थी शब्द म्हणतात.",
            "examples.items": ["दिन × रात्र", "विलंब × घाई"],
            "examples.explanation": "दिन म्हणजे दिवस आणि रात्र त्याचा उलट अर्थ आहे. विलंब म्हणजे उशीर आणि घाई त्याचा उलट अर्थ आहे.",
            "common_mistake.points": ["समानार्थी जोडी विरुद्धार्थी म्हणून निवडणे."],
            "common_mistake.explanation": "पर्यायांमध्ये अनेकदा समानार्थी जोड्या दिलेल्या असतात, त्यामुळे घाई करू नका.",
            "mcqs.0.method": "प्रत्येक जोडीतील दोन्ही शब्दांचा अर्थ तपासा आणि उलट अर्थ असलेली जोडी निवडा.",
            "mcqs.0.why_right": "विलंब म्हणजे उशीर आणि घाई म्हणजे जलदपणा; हे विरुद्धार्थी आहेत.",
            "mcqs.0.why_wrong.1": "करूण्य आणि ममत्व हे दोन्ही समानार्थी शब्द आहेत.",
            "mcqs.0.why_wrong.2": "नियंत्रण आणि संयम यांचा अर्थ जवळपास सारखाच आहे.",
            "mcqs.0.why_wrong.4": "भान आणि लक्ष हे समानार्थी शब्द आहेत.",
        },
        reviewer="Prashant",
        save_to_bank=True,
    )
    assert edited["render_eligible"] is True
    assert edited["review_status"] == "ready_for_render"
    assert edited["blocking_fields"] == []
    assert len(edited["bank_items_saved"]) == 3

    # Re-preparing with force=True must NEVER overwrite teacher-edited fields
    reprepared = lesson_prep.prepare_objective(series, "st-2-2", force=True)
    assert reprepared["template"]["concept"]["explanation"] == edited["template"]["concept"]["explanation"]
    assert reprepared["field_statuses"]["concept.explanation"] == "TEACHER_REVIEWED"
    assert reprepared["render_eligible"] is True

    # Build lesson via exam_lesson -> must succeed and be unblocked even though practice-papers & notes are missing
    ep = series.episode("st-2-2")
    built = exam_lesson.build_syllabus_episode_lesson(series, "st-2-2", ep, force=True)
    assert built["step"] == "ready"
    assert built["render_blocked"] is False
    lesson_data = json.loads(series.lesson_path("st-2-2").read_text(encoding="utf-8"))
    assert lesson_data["meta"]["authoring_mode"] == "prepared_record"
    assert exam_lesson.render_block_reason(lesson_data) is None


def test_unsupported_concept_and_bulk_prep_resume_and_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    series = _make_series(
        tmp_path,
        episodes=[
            {
                "id": "st-2-2",
                "syllabus_objective_id": "2.2",
                "unit": "शब्दसंपत्ती",
                "unit_weight": 40.0,
                "topic": "2.2 विरुद्धार्थी शब्द",
                "subtopic": "विरुद्धार्थी शब्द",
            },
            {
                "id": "st-9-9",
                "syllabus_objective_id": "9.9",
                "unit": "अज्ञात",
                "unit_weight": 10.0,
                "topic": "9.9 अज्ञात घटक",
                "subtopic": "अज्ञात घटक",
            },
        ],
    )
    _write_synthetic_paper_and_key(series)

    # First bulk run
    bulk1 = lesson_prep.prepare_series_bulk(series, force=False, resume=True)
    assert bulk1["counts"]["total"] == 2
    assert bulk1["counts"]["failed"] == 0
    u_row = next(o for o in bulk1["objectives"] if o["episode_id"] == "st-9-9")
    assert u_row["unsupported_concept"] is True

    rec_unsup = lesson_prep.load_prepared_objective(series, "st-9-9")
    assert rec_unsup["unsupported_concept"] is True
    assert "not registered" in rec_unsup["unsupported_concept_reason"]

    # Second bulk run with resume=True skips already-prepared records
    bulk2 = lesson_prep.prepare_series_bulk(series, force=False, resume=True)
    assert bulk2["counts"]["skipped_resumed"] == 2

    # Per-objective isolation: error in one objective does not crash the batch
    orig_prep = lesson_prep.prepare_objective

    def flaky_prep(s: Series, ep_id: str, *, force: bool = False) -> dict[str, Any]:
        if ep_id == "st-9-9":
            raise RuntimeError("simulated extraction failure")
        return orig_prep(s, ep_id, force=force)

    monkeypatch.setattr(lesson_prep, "prepare_objective", flaky_prep)
    bulk3 = lesson_prep.prepare_series_bulk(series, force=True, resume=False)
    assert bulk3["counts"]["failed"] == 1
    ok_row = next(o for o in bulk3["objectives"] if o["episode_id"] == "st-2-2")
    bad_row = next(o for o in bulk3["objectives"] if o["episode_id"] == "st-9-9")
    assert ok_row["error"] is None
    assert bad_row["error"] == "simulated extraction failure"


@pytest.mark.skipif(
    not (
        Path("/workspace/vlp-six-tasks/sources/msce-scholarship/class-4/paper-1/marathi/previous-papers")
        / "0101_4th_MarathiI-P-1_26_A.pdf"
    ).is_file(),
    reason="Real April 2026 Class 4 Marathi source PDF not present on this machine",
)
def test_real_2026_paper_discovers_and_verifies_q8_for_objective_2_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Read-only verification against real local April 2026 Class 4 Marathi Paper 1 and 2026-A.json."""
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    sources_root = Path("/workspace/vlp-six-tasks/sources")
    subject_dir = sources_root / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    paper = subject_dir / "previous-papers" / "0101_4th_MarathiI-P-1_26_A.pdf"

    rec = source_intelligence.extract_source_file(
        paper,
        source_kind="previous-papers",
        cache_root=tmp_path,
        subject_dir=subject_dir,
        sources_root=sources_root,
        sources_ref="msce-scholarship/class-4/paper-1/marathi",
    )
    qs = [it for it in rec["items"] if it["kind"] == "previous_paper_question"]
    q8 = next((q for q in qs if q["provenance"]["question_number"] == 8), None)
    assert q8 is not None
    assert q8["provenance"]["verification_status"] == "verified"
    assert q8["answer"] == 3
    assert q8["question_ref"] == {"key": "msce-scholarship/class-4/paper-1/marathi/2026-A", "q": 8}
    assert q8["option_order_preserved"] is True
    assert len(q8["options"]) == 4

    # Content-based mapping (not hardcoded) maps Q8 to objective 2.2
    rows = [
        {"id": "2.1", "topic": "शब्दसंपत्ती", "objective": "समानार्थी शब्द"},
        {"id": "2.2", "topic": "शब्दसंपत्ती", "objective": "विरुद्धार्थी शब्द"},
        {"id": "3.6", "topic": "कार्यात्मक व्याकरण", "objective": "काळ"},
    ]
    mappings = source_intelligence.map_item_to_objectives(q8, rows)
    assert mappings and mappings[0]["objective_id"] == "2.2"
    assert mappings[0]["mapping_status"] == "candidate"


def test_passage_source_page_is_independent_of_question_page(tmp_path: Path) -> None:
    items = source_intelligence._extract_paper_items(
        tmp_path / "2026-A-marathi.pdf",
        ["प्रश्न क्र. 15 ते 17\nमुलांनी घरून पाणी आणले.", "15. मुलांनी पाणी कोठून आणले?\n(1) घरून\n(2) शाळेतून"],
        "source-checksum",
        "ocr",
        source_kind="practice-papers",
        subject_dir=tmp_path,
        sources_root=tmp_path,
        sources_ref="",
    )
    question = next(item for item in items if item["kind"] == "practice_question")
    assert question["provenance"]["pdf_page"] == 2
    assert question["supporting_passage_source"]["pdf_page"] == 1
    assert question["supporting_passage_source"]["last_pdf_page"] == 1
    assert question["supporting_passage_source"]["checksum"] == "source-checksum"


def test_evidence_quote_is_tied_to_the_mapped_source_revision(tmp_path: Path) -> None:
    from vlp.lessons.lesson import LessonError
    from vlp.sources.passage_evidence import directive_for_quote
    from vlp.util import sha256_file

    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"source version one")
    question = {
        "evidence_quote": "घरून पाणी आणले",
        "supporting_passage": "मुलांनी घरून पाणी आणले. त्यांनी बागेला पाणी दिले.",
        "supporting_passage_source": {
            "file_path": str(pdf),
            "pdf_page": 4,
            "last_pdf_page": 4,
            "checksum": sha256_file(pdf),
        },
    }
    request = directive_for_quote(tmp_path, "mcq-1", question)
    assert request["page"] == 4 and request["source_sha256"] == sha256_file(pdf)
    assert request["anchor_from"] == question["evidence_quote"]
    with pytest.raises(LessonError, match="unique quote"):
        directive_for_quote(tmp_path, "mcq-1", {**question, "evidence_quote": "पाणी"})
    pdf.write_bytes(b"source version two")
    with pytest.raises(LessonError, match="changed"):
        directive_for_quote(tmp_path, "mcq-1", question)


def test_automatic_location_evidence_rejects_repeated_and_negative_answers() -> None:
    from vlp.lessons.lesson import LessonError
    from vlp.sources.passage_evidence import select_direct_quote

    question = {
        "q": "मुलांनी पाणी कोठून आणले?",
        "options": ["घरून", "शाळेतून"],
        "answer": 1,
        "supporting_passage": "मुलांनी घरून पाणी आणले.",
    }
    assert select_direct_quote(question) == "घरून"
    with pytest.raises(LessonError, match="uniquely"):
        select_direct_quote({**question, "supporting_passage": "मुलांनी घरून आणि घरूनच पाणी आणले. घरून आणले."})
    with pytest.raises(LessonError, match="negative"):
        select_direct_quote({**question, "q": "मुलांनी पाणी कोठून आणले नाही?"})


def test_preparation_crops_evidence_and_leaves_verification_pending(tmp_path: Path) -> None:
    from vlp.figures import figures
    from vlp.sources.passage_evidence import directive_for_quote, prepare_slide_crop, select_direct_quote
    from vlp.util import sha256_file

    pdf = pytest.importorskip("pymupdf")
    series = _make_series(tmp_path)
    path = series.subject_dir / "previous-papers" / "sample.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "The children brought water from home.")
        doc.save(path)
    question = {
        "q": "Where did the children bring water from?",
        "options": ["home", "school"],
        "answer": 1,
        "supporting_passage": "The children brought water from home.",
        "supporting_passage_source": {
            "file_path": str(path), "pdf_page": 1, "last_pdf_page": 1, "checksum": sha256_file(path),
        },
    }
    question["evidence_quote"] = select_direct_quote(question)
    request = directive_for_quote(series.sources_root, "mcq-1", question)
    slide: dict[str, Any] = {"id": "mcq-1", "provenance": {}}
    prepare_slide_crop(series, "st-2-2", slide, request)
    crop_path = figures.asset(series.lesson_path("st-2-2"), request["name"])
    assert crop_path.is_file()
    assert "unverified" in slide["provenance"]["evidence_review"]
    assert "figure" not in slide
    before = crop_path.stat().st_mtime_ns
    prepare_slide_crop(series, "st-2-2", slide, request)
    assert crop_path.stat().st_mtime_ns == before
