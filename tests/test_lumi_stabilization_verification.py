"""Lumi stabilization verification tests (Items 2, 3, 5, 7):
- Answer-key verification & negative tests (incorrect answer, missing key, mismatched question ref, unverified integer)
- Syllabus & source verification (registered vs verified local source, evidence levels, reconciled 28 sub-topics, dedup)
- Duration planning (no fabricated sub-topic weights, verified weight + complexity + depth, no padding)
- Task 6 sample 2.2 gate (exact missing inputs reported, render blocked)
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from vlp.config import Project
from vlp.lessons import depth_profiles, exam_lesson
from vlp.qa import educational_qa
from vlp.sources import source_pages, syllabus
from vlp.sources.textbook import deduplicate_episode_entries

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"
KEY_REF = "msce-scholarship/class-4/paper-1/marathi/2026-A"


def _project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    # Local PDFs and keys must not change the evidence available in a fixture.
    for config in (REPO / "sources" / "msce-scholarship").rglob("*.yaml"):
        if config.name in {"exam.yaml", "class.yaml", "paper.yaml"}:
            target = tmp_path / config.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(config, target)
    shutil.copy(REPO / "content" / "series" / f"{SERIES}.yaml", tmp_path / "content" / "series" / f"{SERIES}.yaml")
    return Project(tmp_path)


def _write_key(project: Project, answers: dict) -> Path:
    path = project.series(SERIES).subject_dir / "answer-keys" / "2026-A.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"exam": "MSCE PSE class 4", "year": 2026, "set": "A", "answers": answers}),
        encoding="utf-8",
    )
    return path


def _base_template(mcq_override: dict) -> dict:
    mcq = {
        "q": "पुढीलपैकी विरुद्ध अर्थाच्या शब्दांची योग्य जोडीचा पर्याय निवडा.",
        "options": ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"],
        "answer": 3,
        "method": "प्रत्येक जोडीतील शब्दांचा अर्थ तपासा.",
        "why_right": "विलंब आणि घाई हे विरुद्धार्थी शब्द आहेत.",
        "why_wrong": {
            "1": "कारुण्य आणि ममत्व समानार्थी आहेत.",
            "2": "नियंत्रण आणि संयम समानार्थी आहेत.",
            "4": "भान आणि लक्ष समानार्थी आहेत.",
        },
    }
    mcq.update(mcq_override)
    return {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {"points": ["उलट अर्थ असणारे शब्द"], "explanation": "दोन शब्दांचे अर्थ उलट असल्यास त्यांना विरुद्धार्थी शब्द म्हणतात."},
        "examples": {"items": ["दिवस × रात्र"], "explanation": "दिवस आणि रात्र हे परस्परविरुद्ध अर्थ असणारे शब्द आहेत."},
        "common_mistake": {"points": ["समानार्थी जोडी निवडणे"], "explanation": "समानार्थी जोडी निवडण्याची चूक टाळा."},
        "mcqs": [mcq],
    }


def _row_2_2() -> dict:
    rows = syllabus.official_syllabus_rows("msce-scholarship", "class-4", "paper-1", "marathi")
    return next(r for r in rows if r["id"] == "2.2")


# --- Item 2: Answer-key verification & negative tests ---


def test_integer_answer_in_range_without_verification_blocks_render(tmp_path: Path) -> None:
    project = _project(tmp_path)
    lesson = exam_lesson.build_syllabus_concept_lesson(
        _base_template({"paper_ref": "MSCE PSE April 2026 Set A Q8"}),
        syllabus_row=_row_2_2(),
        source_inventory=[],
        sources_root=project.series(SERIES).sources_root,
    )
    assert lesson["meta"]["render_blocked"] is True
    assert "mcqs[1].answer_verification" in lesson["meta"]["missing_explanations"]
    assert lesson["slides"][3]["answer_verification"]["status"] == "unverified"
    assert exam_lesson.render_block_reason(lesson) is not None
    report = educational_qa.evaluate_educational_qa(lesson=lesson)
    assert report.release_allowed is False
    assert any(f.code == "unverified_answer" for f in report.blocking)


def test_missing_paper_ref_and_question_ref_blocks_render(tmp_path: Path) -> None:
    project = _project(tmp_path)
    lesson = exam_lesson.build_syllabus_concept_lesson(
        _base_template({"answer_verified": True, "verified_by": "teacher"}),
        syllabus_row=_row_2_2(),
        source_inventory=[],
        sources_root=project.series(SERIES).sources_root,
    )
    assert lesson["meta"]["render_blocked"] is True
    assert "mcqs[1].paper_ref" in lesson["meta"]["missing_explanations"]
    report = educational_qa.evaluate_educational_qa(lesson=lesson)
    assert report.release_allowed is False
    assert any(f.code == "missing_paper_ref" for f in report.blocking)


def test_incorrect_answer_contradicting_official_key_blocks_render(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write_key(project, {"8": 3})
    lesson = exam_lesson.build_syllabus_concept_lesson(
        _base_template({
            "answer": 2,
            "paper_ref": "MSCE PSE April 2026 Set A Q8",
            "question_ref": {"key": KEY_REF, "q": 8},
            "why_wrong": {"1": "समानार्थी", "3": "विरुद्धार्थी", "4": "समानार्थी"},
        }),
        syllabus_row=_row_2_2(),
        source_inventory=[],
        sources_root=project.series(SERIES).sources_root,
    )
    assert lesson["meta"]["render_blocked"] is True
    assert "mcqs[1].answer_mismatch" in lesson["meta"]["missing_explanations"]
    assert lesson["slides"][3]["answer_verification"]["status"] == "mismatch"
    report = educational_qa.evaluate_educational_qa(lesson=lesson)
    assert report.release_allowed is False
    assert any(f.code == "answer_key_mismatch" for f in report.blocking)


def test_missing_official_answer_key_file_blocks_render(tmp_path: Path) -> None:
    project = _project(tmp_path)
    lesson = exam_lesson.build_syllabus_concept_lesson(
        _base_template({
            "answer": 3,
            "paper_ref": "MSCE PSE April 2026 Set A Q8",
            "question_ref": {"key": KEY_REF, "q": 8},
        }),
        syllabus_row=_row_2_2(),
        source_inventory=[],
        sources_root=project.series(SERIES).sources_root,
    )
    assert lesson["meta"]["render_blocked"] is True
    assert "mcqs[1].answer_key" in lesson["meta"]["missing_explanations"]
    assert lesson["slides"][3]["answer_verification"]["status"] == "missing_key"


def test_mismatched_question_ref_not_in_key_blocks_render(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write_key(project, {"8": 3})
    lesson = exam_lesson.build_syllabus_concept_lesson(
        _base_template({
            "answer": 3,
            "paper_ref": "MSCE PSE April 2026 Set A Q999",
            "question_ref": {"key": KEY_REF, "q": 999},
        }),
        syllabus_row=_row_2_2(),
        source_inventory=[],
        sources_root=project.series(SERIES).sources_root,
    )
    assert lesson["meta"]["render_blocked"] is True
    assert "mcqs[1].question_ref" in lesson["meta"]["missing_explanations"]
    assert lesson["slides"][3]["answer_verification"]["status"] == "mismatched_question_ref"


def test_official_answer_key_match_preserves_printed_order_and_passes(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write_key(project, {"8": 3})
    lesson = exam_lesson.build_syllabus_concept_lesson(
        _base_template({
            "answer": 3,
            "paper_ref": "MSCE PSE April 2026 Set A Q8",
            "question_ref": {"key": KEY_REF, "q": 8},
        }),
        syllabus_row=_row_2_2(),
        source_inventory=[],
        sources_root=project.series(SERIES).sources_root,
    )
    assert lesson["meta"]["render_blocked"] is False
    mcq = lesson["slides"][3]
    assert mcq["options"] == ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"]
    assert mcq["answer_verification"]["status"] == "verified_official_key"
    assert educational_qa.evaluate_educational_qa(lesson=lesson).release_allowed is True


# --- Item 3: Syllabus and source verification ---


def test_missing_official_pdf_is_registered_only_never_marked_found(tmp_path: Path) -> None:
    project = _project(tmp_path)
    series = project.series(SERIES)
    rows = syllabus.official_syllabus_rows(
        "msce-scholarship", "class-4", "paper-1", "marathi", sources_root=project.series(SERIES).sources_root
    )
    assert all(r["verification_status"] == "registered_only" for r in rows)
    assert all(r["discovered_from_sources"] is False for r in rows)
    row_2_2 = next(r for r in rows if r["id"] == "2.2")
    inv = {e["kind"]: e for e in exam_lesson.syllabus_source_inventory(series, row_2_2, None)}
    assert inv["syllabus"]["status"] == "MISSING"
    assert inv["syllabus"]["evidence_level"] == "registered_only"


def test_source_inventory_distinguishes_available_candidate_and_verified_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pymupdf

    project = _project(tmp_path)
    series = project.series(SERIES)
    syl_pdf = series.subject_dir / "syllabus" / "pse-std4-marathi-medium-first-language-syllabus.pdf"
    prev_pdf = series.subject_dir / "previous-papers" / "2026-A.pdf"
    notes_pdf = series.subject_dir / "notes" / "general.pdf"
    for p in (syl_pdf, prev_pdf, notes_pdf):
        p.parent.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open()
        doc.new_page()
        doc.save(p)
        doc.close()

    def fake_texts(pdf: Path, cache_root: Path, *, ocr_lang: str = "mar") -> list[str]:
        if pdf.name == syl_pdf.name:
            return ["2. विरुद्धार्थी शब्द"]
        if pdf.name == prev_pdf.name:
            return ["p1", "p2", "08. विरुद्धार्थी शब्द"]
        return ["no matching keyword here"]

    monkeypatch.setattr(source_pages, "pdf_page_texts", fake_texts)
    rows = syllabus.official_syllabus_rows(
        "msce-scholarship", "class-4", "paper-1", "marathi", sources_root=project.series(SERIES).sources_root
    )
    assert all(r["verification_status"] == "verified_local_source" for r in rows)
    row_2_2 = next(r for r in rows if r["id"] == "2.2")
    inv = {
        e["kind"]: e
        for e in exam_lesson.syllabus_source_inventory(
            series, row_2_2, None, verified_refs={"syllabus": {"page": 1}}
        )
    }
    assert inv["syllabus"]["evidence_level"] == "verified_evidence"
    assert inv["previous-papers"]["evidence_level"] == "candidate_page_match"
    assert inv["previous-papers"]["candidate_pages"] == [3]
    assert inv["notes"]["evidence_level"] == "available_file"


def test_reconciled_28_marathi_subtopics_and_no_fabricated_subtopic_weights() -> None:
    rows = syllabus.official_syllabus_rows("msce-scholarship", "class-4", "paper-1", "marathi")
    assert len(rows) == 28
    by_id = {r["id"]: r for r in rows}
    assert by_id["2.9"]["objective"] == "अक्षर जुळवून अर्थपूर्ण शब्द तयार करणे"
    assert "अपूर्ण" not in by_id["2.9"]["objective"]
    assert by_id["2.4"]["objective"] == "शब्दसमूहाबद्दल एक शब्द"
    assert by_id["3.2"]["objective"] == "शब्दकोशाप्रमाणे शब्दांचा क्रम लावणे"
    assert all(r["weight"] is None for r in rows)
    assert all(r["weight_source"] == "unit_only" for r in rows)


def test_duplicate_cleanup_and_existing_lesson_not_regenerated(tmp_path: Path) -> None:
    eps = [
        {"id": "lesson-0307", "topic": "आनंदी-आनंद गडे! (कविता)"},
        {"id": "lesson-0308", "topic": "डोंगरदादा"},
        {"id": "lesson-0309", "topic": "आनंदी-आनंद गडे! (कविता)"},
        {"id": "lesson-0310", "topic": "डोंगरदादा"},
    ]
    kept, dropped = deduplicate_episode_entries(eps)
    assert [e["id"] for e in kept] == ["lesson-0307", "lesson-0308"]
    assert [d["dropped_id"] for d in dropped] == ["lesson-0309", "lesson-0310"]

    project = _project(tmp_path)
    series = project.series(SERIES)
    existing = series.lesson_path("st-2-2")
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text(json.dumps({"id": "st-2-2", "meta": {"lesson_mode": "syllabus_concept"}}), encoding="utf-8")
    res = exam_lesson.build_syllabus_episode_lesson(series, "st-2-2", series.episode("st-2-2"), force=False)
    assert res["step"] == "kept"


# --- Item 5: Duration planning ---


def test_duration_budget_uses_verified_subtopic_weight_complexity_and_depth_without_padding() -> None:
    unit_only = depth_profiles.duration_budget_for_syllabus_weight(32.0, None)
    assert unit_only["weight_basis"] == "unit_weight"
    assert unit_only["subtopic_weight_pct"] is None
    assert unit_only["no_padding"] is True

    low_sub = depth_profiles.duration_budget_for_syllabus_weight(32.0, 2.0)
    high_sub = depth_profiles.duration_budget_for_syllabus_weight(32.0, 12.0)
    assert low_sub["weight_basis"] == "verified_subtopic_weight"
    assert high_sub["target_seconds"] > low_sub["target_seconds"]

    low_c = depth_profiles.duration_budget_for_syllabus_weight(24.0, None, concept_complexity="low")
    med_c = depth_profiles.duration_budget_for_syllabus_weight(24.0, None, concept_complexity="medium")
    high_c = depth_profiles.duration_budget_for_syllabus_weight(24.0, None, concept_complexity="high")
    assert low_c["target_seconds"] < med_c["target_seconds"] < high_c["target_seconds"]

    quick_d = depth_profiles.duration_budget_for_syllabus_weight(24.0, None, depth_profile="quick")
    std_d = depth_profiles.duration_budget_for_syllabus_weight(24.0, None, depth_profile="standard")
    deep_d = depth_profiles.duration_budget_for_syllabus_weight(24.0, None, depth_profile="deep")
    assert quick_d["target_seconds"] < std_d["target_seconds"] < deep_d["target_seconds"]
    assert all(b["no_padding"] is True and b["allow_short_without_padding"] is True for b in (quick_d, std_d, deep_d))
