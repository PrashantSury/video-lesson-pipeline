"""Cross-series acceptance tests for automatic source-driven lesson preparation.

Verifies that automatic preparation works as a platform-level capability across newly
created or automatically discovered series (Marathi, Mathematics, IQ/Reasoning, English,
and Navodaya/JNVST) without series-specific code or manual JSON authoring.

Honesty note:
- Scenarios A (fixture), B, C, D, E, unsupported-reporting, and checksum-invalidation use
  controlled synthetic fixtures to verify platform wiring and contracts deterministically.
- Scenario A also includes a dedicated read-only real-source test against the local Class 4
  Marathi official paper & answer key when present on this machine. Synthetic fixtures alone
  never claim educational qualification.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from vlp.config import Project
from vlp.dashboard import prep_workspace
from vlp.dashboard.series_setup import discover_series_from_sources, initialize_series_for_preparation
from vlp.lessons import exam_lesson, lesson_prep
from vlp.manifest import StateStore
from vlp.sources import source_intelligence


def _write_exam_scaffold(
    sources: Path,
    *,
    exam: str,
    exam_name: str,
    klass: str,
    class_label: str,
    paper: str,
    subjects: dict[str, str],
) -> None:
    exam_dir = sources / exam
    exam_dir.mkdir(parents=True, exist_ok=True)
    (exam_dir / "exam.yaml").write_text(
        yaml.safe_dump({"name": exam_name, "classes": [klass]}, sort_keys=False),
        encoding="utf-8",
    )
    class_dir = exam_dir / klass
    class_dir.mkdir(parents=True, exist_ok=True)
    (class_dir / "class.yaml").write_text(
        yaml.safe_dump({"label": class_label, "papers": [paper]}, sort_keys=False),
        encoding="utf-8",
    )
    paper_dir = class_dir / paper
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "paper.yaml").write_text(
        yaml.safe_dump(
            {
                "subjects": {
                    slug: {"label": label, "questions": "", "marks": "", "weight_percent": None}
                    for slug, label in subjects.items()
                },
                "topics": {},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    for slug in subjects:
        subj_dir = paper_dir / slug
        for sub in (
            "syllabus",
            "books",
            "previous-papers",
            "answer-keys",
            "practice-papers",
            "notes",
            "teaching-material",
        ):
            (subj_dir / sub).mkdir(parents=True, exist_ok=True)


def _init_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sources").mkdir(parents=True, exist_ok=True)
    return Project(tmp_path)


def _fill_teacher_review_for_all_mcqs(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    concept_points: list[str],
    concept_explanation: str,
    examples_items: list[str],
    examples_explanation: str,
    mistake_points: list[str],
    mistake_explanation: str,
    reviewer: str = "prashant",
) -> dict[str, Any]:
    series = project.series(series_key)
    rec = lesson_prep.load_prepared_objective(series, episode_id)
    edits: dict[str, Any] = {
        "concept.points": concept_points,
        "concept.explanation": concept_explanation,
        "examples.items": examples_items,
        "examples.explanation": examples_explanation,
        "common_mistake.points": mistake_points,
        "common_mistake.explanation": mistake_explanation,
    }
    mcqs = rec["template"].get("mcqs") or []
    for idx, mcq in enumerate(mcqs):
        ans = mcq.get("answer")
        ans_set = set(ans) if isinstance(ans, list) else ({ans} if isinstance(ans, int) else set())
        opts = mcq.get("options") or []
        edits[f"mcqs.{idx}.method"] = f"Teacher-verified step-by-step method for Q{idx + 1}."
        edits[f"mcqs.{idx}.why_right"] = f"Option {ans} matches the verified concept rule."
        for opt_num in range(1, len(opts) + 1):
            if opt_num not in ans_set:
                edits[f"mcqs.{idx}.why_wrong.{opt_num}"] = f"Option {opt_num} does not satisfy the rule."
    return lesson_prep.save_teacher_field_edits(series, episode_id, edits, reviewer=reviewer)


def test_scenario_a_marathi_textbook_based_discovery_and_prep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario A (synthetic fixture): Marathi textbook-based series discovered automatically."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="msce-scholarship",
        exam_name="MSCE Scholarship",
        klass="class-4",
        class_label="Class 4",
        paper="paper-1",
        subjects={"marathi": "Marathi"},
    )
    subj = sources / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    (subj / "syllabus" / "official-syllabus.txt").write_text(
        "# शब्दसंपत्ती\n2. शब्दसंपत्ती\n2.1. समानार्थी शब्द [20%]\n2.2. विरुद्धार्थी शब्द [20%]\n",
        encoding="utf-8",
    )
    (subj / "books" / "marathi-textbook.txt").write_text(
        "व्याख्या: विरुद्धार्थी शब्द म्हणजे उलट अर्थाचे शब्द.\nउदाहरण: दिवस × रात्र, सुख × दुःख.\n",
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    assert len(discovered) == 1
    entry = discovered[0]
    series_key = entry["series"]
    assert entry["created"] is True
    assert entry["initialization"]["source_mode"] == "textbook_based"
    assert entry["initialization"]["strategy_source_mode"] == "textbook"
    assert entry["initialization"]["auto_render_triggered"] is False

    series = project.series(series_key)
    bulk = lesson_prep.prepare_series_bulk(series, resume=True)
    assert bulk["counts"]["total"] == 3
    assert bulk["counts"]["failed"] == 0

    rec = lesson_prep.load_prepared_objective(series, "st-2-2")
    assert rec["source_mode"] == "textbook_based"
    assert rec["concept_family"] == "antonyms"
    assert rec["unsupported_concept"] is False
    assert rec["render_eligible"] is False
    assert any(m["field"] == "concept.explanation" for m in rec["missing_report"])


@pytest.mark.skipif(
    not (
        Path("/workspace/vlp-six-tasks/sources/msce-scholarship/class-4/paper-1/marathi/previous-papers")
        / "0101_4th_MarathiI-P-1_26_A.pdf"
    ).is_file(),
    reason="Real April 2026 Class 4 Marathi source PDF not present on this machine",
)
def test_scenario_a_real_marathi_sources_readonly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario A (real local sources, read-only): verifies real Paper 1 + 2026-A.json extraction."""
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    real_sources = Path("/workspace/vlp-six-tasks/sources")
    subject_dir = real_sources / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    paper = subject_dir / "previous-papers" / "0101_4th_MarathiI-P-1_26_A.pdf"

    rec = source_intelligence.extract_source_file(
        paper,
        source_kind="previous-papers",
        cache_root=tmp_path,
        subject_dir=subject_dir,
        sources_root=real_sources,
        sources_ref="msce-scholarship/class-4/paper-1/marathi",
        ocr_lang="mar",
        force=False,
    )
    cf = source_intelligence.resolve_concept_family("2.2", "विरुद्धार्थी शब्द", subject="marathi")
    assert cf["supported"] is True
    assert cf["concept_family"] == "antonyms"
    q8 = next(
        (i for i in rec["items"] if (i.get("provenance") or {}).get("question_number") == 8),
        None,
    )
    assert q8 is not None
    assert q8["provenance"]["verification_status"] == "verified"


def test_scenario_b_mathematics_combined_textbook_and_previous_paper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario B (synthetic fixture): Mathematics with textbook + previous paper + answer key."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="msce-scholarship",
        exam_name="MSCE Scholarship",
        klass="class-4",
        class_label="Class 4",
        paper="paper-1",
        subjects={"maths": "Mathematics"},
    )
    subj = sources / "msce-scholarship" / "class-4" / "paper-1" / "maths"
    (subj / "syllabus" / "maths-syllabus.txt").write_text(
        "# Mathematics\n1. Number Operations\n"
        "1.1. Fractions and Equivalent Fractions [30%]\n"
        "1.2. Geometry Perimeter and Area [20%]\n",
        encoding="utf-8",
    )
    (subj / "books" / "maths-textbook.txt").write_text(
        "Definition: A fraction represents equal parts of a whole.\nWorked example: 2/4 is equivalent to 1/2.\n",
        encoding="utf-8",
    )
    (subj / "previous-papers" / "maths_2026_A.txt").write_text(
        "1. Which fraction is equivalent to 1/2?\n(1) 1/3  (2) 2/4  (3) 2/3  (4) 3/4\n"
        "2. Find the perimeter of a square of side 5 cm in geometry.\n(1) 10 cm  (2) 15 cm  (3) 20 cm  (4) 25 cm\n",
        encoding="utf-8",
    )
    (subj / "answer-keys" / "2026-A.json").write_text(
        json.dumps(
            {
                "year": 2026,
                "set": "A",
                "paper": "paper-1",
                "subject": "maths",
                "answers": {"1": 2, "2": 3},
            }
        ),
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    assert len(discovered) == 1
    series_key = discovered[0]["series"]
    assert discovered[0]["initialization"]["source_mode"] == "combined"
    assert discovered[0]["initialization"]["strategy"] == "mathematics"

    series = project.series(series_key)
    bulk = lesson_prep.prepare_series_bulk(series, resume=True)
    assert bulk["counts"]["total"] == 3
    assert bulk["counts"]["failed"] == 0

    rec = lesson_prep.load_prepared_objective(series, "st-1-1")
    assert rec["source_mode"] == "combined"
    assert rec["strategy"] == "mathematics"
    assert rec["concept_family"] == "fractions"
    assert rec["unsupported_concept"] is False
    assert len(rec["mapped_questions"]) == 1
    assert rec["mapped_questions"][0]["answer"] == 2
    assert rec["field_statuses"]["mcqs.0.answer"] == "VERIFIED"
    assert rec["render_eligible"] is False

    # Teacher review makes objective render-eligible and buildable via exam_lesson
    reviewed = _fill_teacher_review_for_all_mcqs(
        project,
        series_key,
        "st-1-1",
        concept_points=["Equal parts of a whole", "Multiply numerator and denominator by same number"],
        concept_explanation="Equivalent fractions name the same part of a whole.",
        examples_items=["1/2 = 2/4 = 3/6"],
        examples_explanation="Multiplying top and bottom by 2 keeps the value identical.",
        mistake_points=["Adding instead of multiplying numerator and denominator"],
        mistake_explanation="Always multiply or divide both parts by the same non-zero number.",
    )
    assert reviewed["render_eligible"] is True

    ep = series.episode("st-1-1")
    built = exam_lesson.build_syllabus_episode_lesson(series, "st-1-1", ep, force=True)
    assert built["step"] == "ready"
    assert built["render_blocked"] is False


def test_scenario_c_iq_syllabus_and_approved_material_no_textbook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario C (synthetic fixture): Textbook-less IQ series uses syllabus + approved teaching material."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="msce-scholarship",
        exam_name="MSCE Scholarship",
        klass="class-4",
        class_label="Class 4",
        paper="paper-2",
        subjects={"intelligence": "Intelligence"},
    )
    subj = sources / "msce-scholarship" / "class-4" / "paper-2" / "intelligence"
    (subj / "syllabus" / "iq-syllabus.txt").write_text(
        "# Reasoning\n1. Reasoning\n1.1. Number Series Completion [25%]\n1.2. Classification Odd One Out [25%]\n",
        encoding="utf-8",
    )
    (subj / "teaching-material" / "iq-rules.txt").write_text(
        "Rule: In a number series, inspect consecutive differences first.\nExample: 2, 4, 6, 8 increases by +2.\n",
        encoding="utf-8",
    )
    (subj / "previous-papers" / "iq_2026_A.txt").write_text(
        "1. Complete the number series: 3, 6, 9, 12, ?\n(1) 14  (2) 15  (3) 16  (4) 18\n",
        encoding="utf-8",
    )
    (subj / "answer-keys" / "2026-A.json").write_text(
        json.dumps({"year": 2026, "set": "A", "paper": "paper-2", "subject": "intelligence", "answers": {"1": 2}}),
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    assert len(discovered) == 1
    series_key = discovered[0]["series"]
    init = discovered[0]["initialization"]
    assert init["source_mode"] == "syllabus_based"
    assert init["strategy_source_mode"] == "textbookless_iq"
    assert init["strategy"] == "iq"
    assert init["discovered_sources"]["textbook"] == 0
    assert init["discovered_sources"]["teaching-material"] == 1

    series = project.series(series_key)
    rec = lesson_prep.prepare_objective(series, "st-1-1")
    assert rec["source_mode"] == "syllabus_based"
    assert rec["strategy_source_mode"] == "textbookless_iq"
    assert rec["strategy"] == "iq"
    assert rec["concept_family"] == "series_completion"
    assert rec["unsupported_concept"] is False
    # Textbook is not mandatory for textbook-less IQ
    assert "textbook" not in rec["mandatory_missing_sources"]
    # Never fabricates missing teacher explanations
    assert rec["template"]["concept"]["explanation"] == "MISSING"
    assert rec["render_eligible"] is False

    # Dashboard workspace surfaces source_mode and strategy without a separate workflow
    ws_obj = prep_workspace.inspect_objective(project, series_key, "st-1-1")
    assert ws_obj["source_mode"] == "syllabus_based"
    assert ws_obj["strategy"] == "iq"
    assert ws_obj["approve_enabled"] is False
    assert ws_obj["upload_enabled"] is False


def test_scenario_d_english_language_and_subject_strategy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario D (synthetic fixture): English series resolves English language & strategy."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="msce-scholarship",
        exam_name="MSCE Scholarship",
        klass="class-4",
        class_label="Class 4",
        paper="paper-2",
        subjects={"english": "English"},
    )
    subj = sources / "msce-scholarship" / "class-4" / "paper-2" / "english"
    (subj / "syllabus" / "english-syllabus.txt").write_text(
        "# Language Study\n1. Language Study\n"
        "1.1. Vocabulary Synonyms and Antonyms [30%]\n"
        "1.2. Grammar Parts of Speech Nouns [30%]\n",
        encoding="utf-8",
    )
    (subj / "previous-papers" / "english_2026_A.txt").write_text(
        "1. Choose the antonym of the vocabulary word 'bright'.\n(1) shiny  (2) dark  (3) clear  (4) light\n",
        encoding="utf-8",
    )
    (subj / "answer-keys" / "2026-A.json").write_text(
        json.dumps({"year": 2026, "set": "A", "paper": "paper-2", "subject": "english", "answers": {"1": 2}}),
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    assert len(discovered) == 1
    series_key = discovered[0]["series"]
    series = project.series(series_key)
    assert series.language == "en"

    rec_vocab = lesson_prep.prepare_objective(series, "st-1-1")
    rec_grammar = lesson_prep.prepare_objective(series, "st-1-2")
    assert rec_vocab["strategy"] == "english"
    assert rec_vocab["concept_family"] == "vocabulary"
    assert rec_vocab["unsupported_concept"] is False
    assert len(rec_vocab["mapped_questions"]) == 1
    assert rec_vocab["mapped_questions"][0]["answer"] == 2

    assert rec_grammar["strategy"] == "english"
    assert rec_grammar["concept_family"] == "grammar_parts_of_speech"
    assert rec_grammar["unsupported_concept"] is False


def test_scenario_e_navodaya_jnvst_exam_discovery_and_prep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario E (synthetic fixture): Another configured examination (Navodaya / JNVST)."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="jnvst",
        exam_name="Jawahar Navodaya Vidyalaya Selection Test",
        klass="class-5",
        class_label="Class 5",
        paper="single",
        subjects={"mental-ability": "Mental Ability", "arithmetic": "Arithmetic"},
    )
    mat_subj = sources / "jnvst" / "class-5" / "single" / "mental-ability"
    (mat_subj / "syllabus" / "jnvst-mat.txt").write_text(
        "# Mental Ability\n1. Mental Ability\n1.1. Mirror Image Reflection [20%]\n1.2. Odd Man Out Classification [20%]\n",
        encoding="utf-8",
    )
    arith_subj = sources / "jnvst" / "class-5" / "single" / "arithmetic"
    (arith_subj / "syllabus" / "jnvst-arithmetic.txt").write_text(
        "# Arithmetic\n1. Arithmetic\n1.1. LCM and HCF Factors [25%]\n",
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    by_series = {d["series"]: d for d in discovered}
    assert "jnvst-class-5-mental-ability" in by_series
    assert "jnvst-class-5-arithmetic" in by_series

    mat_series = project.series("jnvst-class-5-mental-ability")
    mat_rec = lesson_prep.prepare_objective(mat_series, "st-1-1")
    assert mat_rec["strategy"] == "iq"
    assert mat_rec["source_mode"] == "syllabus_based"
    assert mat_rec["strategy_source_mode"] == "textbookless_iq"
    assert mat_rec["concept_family"] == "mirror_water_reflection"
    assert mat_rec["unsupported_concept"] is False

    arith_series = project.series("jnvst-class-5-arithmetic")
    arith_rec = lesson_prep.prepare_objective(arith_series, "st-1-1")
    assert arith_rec["strategy"] == "mathematics"
    assert arith_rec["concept_family"] == "factors_multiples"
    assert arith_rec["unsupported_concept"] is False


def test_unsupported_subject_and_concept_family_explicit_reporting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unsupported subjects and concept families report explicitly with no silent fallback."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="drawing-elementary",
        exam_name="Drawing Elementary",
        klass="class-7",
        class_label="Class 7",
        paper="single",
        subjects={"drawing": "Drawing"},
    )
    drawing_subj = sources / "drawing-elementary" / "class-7" / "single" / "drawing"
    (drawing_subj / "syllabus" / "drawing.txt").write_text(
        "# Practical\n1. Practical\n1.1. Still Life Shading [50%]\n",
        encoding="utf-8",
    )
    _write_exam_scaffold(
        sources,
        exam="msce-scholarship",
        exam_name="MSCE Scholarship",
        klass="class-4",
        class_label="Class 4",
        paper="paper-1",
        subjects={"maths": "Mathematics"},
    )
    maths_subj = sources / "msce-scholarship" / "class-4" / "paper-1" / "maths"
    (maths_subj / "syllabus" / "maths.txt").write_text(
        "# Unknown\n9. Unknown Unit\n9.9. Quantum Topology [10%]\n",
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    by_series = {d["series"]: d for d in discovered}
    assert by_series["drawing-elementary-class-7-drawing"]["initialization"]["strategy_supported"] is False

    drawing_rec = lesson_prep.prepare_objective(project.series("drawing-elementary-class-7-drawing"), "st-1-1")
    assert drawing_rec["unsupported_concept"] is True
    assert drawing_rec["concept_family_status"] == "unsupported_subject"
    assert drawing_rec["strategy"].startswith("scaffold:")
    assert "no silent fallback" in drawing_rec["unsupported_concept_reason"]

    maths_rec = lesson_prep.prepare_objective(project.series("msce-scholarship-class-4-paper-1-maths"), "st-9-9")
    assert maths_rec["unsupported_concept"] is True
    assert maths_rec["concept_family_status"] == "unsupported_concept_family"
    assert "not registered" in maths_rec["unsupported_concept_reason"]


def test_source_checksum_change_invalidates_stale_prep_and_approval_while_preserving_valid_teacher_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Source/answer-key checksum change invalidates stale prep & approval and preserves valid teacher edits."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="msce-scholarship",
        exam_name="MSCE Scholarship",
        klass="class-4",
        class_label="Class 4",
        paper="paper-1",
        subjects={"maths": "Mathematics"},
    )
    subj = sources / "msce-scholarship" / "class-4" / "paper-1" / "maths"
    (subj / "syllabus" / "maths.txt").write_text(
        "# Number Work\n1. Number Work\n1.1. Fractions Equivalence [30%]\n",
        encoding="utf-8",
    )
    (subj / "previous-papers" / "maths_2026_A.txt").write_text(
        "1. Which of these fractions equals 1/2?\n(1) 1/3  (2) 2/4  (3) 3/6  (4) 3/4\n",
        encoding="utf-8",
    )
    key_path = subj / "answer-keys" / "2026-A.json"
    key_path.write_text(
        json.dumps({"year": 2026, "set": "A", "paper": "paper-1", "subject": "maths", "answers": {"1": 2}}),
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    series_key = discovered[0]["series"]
    series = project.series(series_key)

    # Initial bulk prep + teacher review -> render_eligible
    bulk1 = lesson_prep.prepare_series_bulk(series, resume=True)
    assert bulk1["counts"]["total"] == 2
    assert bulk1["counts"]["invalidated_stale"] == 0

    reviewed = _fill_teacher_review_for_all_mcqs(
        project,
        series_key,
        "st-1-1",
        concept_points=["Equal parts of a whole"],
        concept_explanation="Teacher-authored explanation that must survive source updates.",
        examples_items=["1/2 = 2/4"],
        examples_explanation="Teacher-authored example explanation.",
        mistake_points=["Confusing numerator and denominator"],
        mistake_explanation="Teacher-authored mistake explanation.",
    )
    assert reviewed["render_eligible"] is True

    # Simulate an already-approved video in StateStore
    series.out_dir.mkdir(parents=True, exist_ok=True)
    store = StateStore(series.out_dir)
    with store.open() as st:
        ep_state = st.episode("st-1-1")
        for nxt in ("scripted", "reviewed", "rendered"):
            ep_state.advance(nxt, note="test setup")
        ep_state.advance("qa_passed", note="test setup", video="sha-video-1", lesson="sha-lesson-1")
        ep_state.approve("prashant", "sha-video-1", "sha-lesson-1")

    # Unchanged sources: bulk resume skips cleanly and keeps approval intact
    bulk_same = lesson_prep.prepare_series_bulk(series, resume=True)
    assert bulk_same["counts"]["skipped_resumed"] == 2
    assert bulk_same["counts"]["invalidated_stale"] == 0
    with store.open(read_only=True) as st:
        assert st.episode("st-1-1").state == "approved"

    # Now update official answer key (Q1 answer changes 2 -> 3) AND add a new notes source
    key_path.write_text(
        json.dumps({"year": 2026, "set": "A", "paper": "paper-1", "subject": "maths", "answers": {"1": 3}}),
        encoding="utf-8",
    )
    (subj / "notes" / "extra-notes.txt").write_text(
        "Rule: Equivalent fractions simplify to the same lowest form.\n",
        encoding="utf-8",
    )

    # Bulk resume MUST detect checksum change and invalidate stale prep (not skip!)
    bulk_changed = lesson_prep.prepare_series_bulk(series, resume=True)
    assert bulk_changed["counts"]["skipped_resumed"] == 0
    assert bulk_changed["counts"]["invalidated_stale"] == 2
    obj_summary = next(o for o in bulk_changed["objectives"] if o["episode_id"] == "st-1-1")
    assert obj_summary["invalidated_by_source_change"] is True
    assert obj_summary["approval_invalidated"] is True
    assert any(c["change"] == "modified" and c["path"].endswith("2026-A.json") for c in obj_summary["changed_sources"])
    assert any(c["change"] == "added" and c["path"].endswith("extra-notes.txt") for c in obj_summary["changed_sources"])

    # Stale video approval was rolled back from approved -> reviewed
    with store.open(read_only=True) as st:
        assert st.episode("st-1-1").state == "reviewed"

    # Reload prepared record: teacher concept/examples/mistake preserved; Q1 updated answer=3 & flagged for re-review
    refreshed = lesson_prep.load_prepared_objective(series, "st-1-1")
    assert refreshed["source_change_detected"] is True
    assert refreshed["template"]["concept"]["explanation"] == "Teacher-authored explanation that must survive source updates."
    assert refreshed["field_statuses"]["concept.explanation"] == "TEACHER_REVIEWED"
    assert refreshed["template"]["mcqs"][0]["answer"] == 3
    assert refreshed["template"]["mcqs"][0]["source_change_review_required"] is True
    assert refreshed["field_statuses"]["mcqs.0.method"] == "NEEDS_REVIEW"
    assert refreshed["render_eligible"] is False


def test_series_creation_and_prep_never_auto_trigger_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Creating/discovering or preparing a series never triggers video rendering or bypasses review."""
    project = _init_project(tmp_path, monkeypatch)
    sources = project.root / "sources"
    _write_exam_scaffold(
        sources,
        exam="msce-scholarship",
        exam_name="MSCE Scholarship",
        klass="class-4",
        class_label="Class 4",
        paper="paper-2",
        subjects={"english": "English"},
    )
    subj = sources / "msce-scholarship" / "class-4" / "paper-2" / "english"
    (subj / "syllabus" / "eng.txt").write_text(
        "# Reading\n1. Reading\n1.1. Reading Comprehension Passage [30%]\n",
        encoding="utf-8",
    )

    discovered = discover_series_from_sources(project)
    series_key = discovered[0]["series"]
    init = initialize_series_for_preparation(project, series_key)
    assert init["auto_render_triggered"] is False
    assert init["preparation_enabled"] is True
    assert init["teacher_review_enabled"] is True
    assert init["bulk_preparation_enabled"] is True

    series = project.series(series_key)
    lesson_prep.prepare_series_bulk(series, resume=True)
    # No rendered video, audio, or slide artifacts created
    assert not list(series.out_dir.rglob("*.mp4")) if series.out_dir.exists() else True
    assert not (series.out_dir / "audio").exists()
    assert not (series.out_dir / "slides").exists()
