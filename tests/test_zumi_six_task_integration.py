"""End-to-end integration tests for Zumi's VLP 2.0 six-task stabilization (Tasks 4 & 6).

Verifies:
- Connection of build_syllabus_concept_lesson / build_syllabus_episode_lesson to earlier VLP 2.0
  architecture (pedagogy_plan canonical stages, source_mode vocabulary, subject_strategies registry,
  depth_profiles syllabus-weight budget, educational_qa structural & MISSING checks).
- Runtime QA enforcement of educational_qa.check_lesson_structure_and_explanations through
  sprint16_wiring.run_v2_qa_checks and qa.run / Pipeline.qa.
- Complete runtime workflow: CLI (Pipeline.script) and Dashboard (exam_lesson.build_exam_lesson /
  generation_worker) use the exact same syllabus lesson builder; render eligibility blocks MISSING
  or filler lessons; real render (silent TTS) + QA + guarded slide edit + selective chunk re-render
  + restitch + stale approval invalidation on disk without bypassing human approval.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from vlp.config import Project
from vlp.dashboard.editor_workflow import (
    rerender_dirty_chunks_workflow,
    save_slide_edit_workflow,
)
from vlp.dashboard.slide_editor import compute_lesson_revision
from vlp.lessons.exam_lesson import (
    build_exam_lesson,
    build_syllabus_concept_lesson,
    is_exam_prep_target,
    render_block_reason,
)
from vlp.lessons.lesson import PEDAGOGY_STAGES, Lesson, LessonError
from vlp.pipeline import Pipeline
from vlp.qa.timeline_qa_adapter import run_v2_qa_checks
from vlp.sources.source_mode import SOURCE_MODES

REPO = Path(__file__).resolve().parents[1]


def _make_project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    shutil.copytree(REPO / "sources", tmp_path / "sources")
    shutil.copy(
        REPO / "content" / "series" / "class4-scholarship-marathi.yaml",
        tmp_path / "content" / "series" / "class4-scholarship-marathi.yaml",
    )
    return Project(tmp_path)


def _complete_teacher_template() -> dict:
    return {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {
            "heading": "विरुद्धार्थी शब्द म्हणजे काय?",
            "points": ["उलट अर्थाचे शब्द म्हणजे विरुद्धार्थी शब्द.", "जोडीने अर्थ लक्षात ठेवा."],
            "explanation": "ज्या शब्दांचा अर्थ एकमेकांच्या अगदी उलट असतो त्यांना विरुद्धार्थी शब्द म्हणतात.",
        },
        "examples": {
            "heading": "उदाहरणे",
            "items": ["दिवस × रात्र", "मोठा × लहान", "सकाळ × संध्याकाळ"],
            "explanation": "दिवस आणि रात्र तसेच मोठा आणि लहान ही रोजच्या वापरातील सोपी उदाहरणे आहेत.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["समानार्थी आणि विरुद्धार्थी शब्दांत गोंधळ करू नका."],
            "explanation": "अनेक विद्यार्थी घाईत समानार्थी शब्द निवडतात; आधी प्रश्न नीट वाचा.",
        },
        "mcqs": [
            {
                "q": "‘दिवस’ या शब्दाचा विरुद्धार्थी शब्द कोणता?",
                "options": ["सकाळ", "रात्र", "प्रकाश", "सूर्य"],
                "answer": 2,
                # Synthetic fixture evidence only: the combined answer-key gate (Lumi's half) requires a
                # paper reference plus explicit verification. This is not the real 2.2 teacher template.
                "paper_ref": "synthetic-fixture (not an official paper)",
                "answer_verification": {
                    "status": "human_verified",
                    "verified_by": "synthetic-test-fixture",
                },
                "thinking_seconds": 3,
                "method": "‘दिवस’ या शब्दाचा उलट अर्थ असलेला शब्द निवडा.",
                "why_right": "पर्याय २ ‘रात्र’ हा ‘दिवस’ या शब्दाचा अचूक विरुद्धार्थी शब्द आहे.",
                "why_wrong": {
                    "1": "सकाळ हा दिवसाचाच एक भाग आहे, उलट अर्थ नाही.",
                    "3": "प्रकाश दिवसाशी संबंधित गुण आहे, विरुद्ध शब्द नाही.",
                    "4": "सूर्य ही दिवसा दिसणारी खगोलीय वस्तू आहे, विरुद्ध अर्थ नाही.",
                },
            }
        ],
    }


def _write_teacher_template(project: Project, ep_id: str, template: dict) -> Path:
    dest = (
        project.root
        / "sources"
        / "msce-scholarship"
        / "class-4"
        / "paper-1"
        / "marathi"
        / "templates"
        / f"{ep_id}.json"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest


def test_syllabus_lesson_connects_earlier_v2_architecture() -> None:
    row = {
        "id": "2.2",
        "topic": "शब्दसंपत्ती",
        "objective": "विरुद्धार्थी शब्द",
        "unit_weight": 40,
        "weight": 4,
        "episode_id": "st-2-2",
    }
    inventory = [
        {"kind": "syllabus", "status": "FOUND", "file": "syllabus.pdf", "page": "2"},
        {"kind": "textbook", "status": "FOUND", "file": "textbook.pdf", "page": "14"},
    ]
    lesson = build_syllabus_concept_lesson(
        _complete_teacher_template(),
        syllabus_row=row,
        source_inventory=inventory,
        language="mr",
        subject="marathi",
    )
    meta = lesson["meta"]
    assert lesson["source_mode"] in SOURCE_MODES
    assert lesson["source_mode"] == "combined"
    assert meta["source_mode"] == "combined"
    assert meta["depth_profile"] == meta["duration_budget"]["depth_profile"]
    # Marathi vocabulary/grammar topics resolve to the Marathi prose strategy (video-quality update).
    assert meta["strategy_id"] == "marathi_prose"
    # Teaching styles append an independent-practice slide and a revision recap after the MCQ.
    assert meta["pedagogy_stages"] == [
        "concept", "guided_application", "misconception", "practice", "practice", "recap"]
    assert [slide["id"] for slide in lesson["slides"]] == [
        "s01-concept", "s02-examples", "s03-common-mistake", "s04-mcq-1", "s05-practice", "s06-revision"]
    for slide in lesson["slides"]:
        assert slide["pedagogy_stage"] in PEDAGOGY_STAGES
    assert meta["render_blocked"] is False
    assert meta["educational_qa_findings"] == []


def test_syllabus_lesson_blocks_on_banned_filler_heading_and_missing_fields() -> None:
    row = {"id": "2.2", "topic": "शब्दसंपत्ती", "objective": "विरुद्धार्थी शब्द", "unit_weight": 40}
    tpl = _complete_teacher_template()
    tpl["concept"]["heading"] = "परीक्षेत प्रश्न कसे विचारतात?"
    lesson = build_syllabus_concept_lesson(
        tpl,
        syllabus_row=row,
        source_inventory=[{"kind": "syllabus", "status": "FOUND", "file": "s.pdf", "page": "1"}],
        language="mr",
        subject="marathi",
    )
    assert lesson["meta"]["render_blocked"] is True
    assert lesson["source_mode"] == "blocked"
    codes = {f["code"] for f in lesson["meta"]["educational_qa_findings"]}
    assert "filler_slide_present" in codes


def test_cli_and_dashboard_use_same_syllabus_lesson_builder(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    series = project.series("class4-scholarship-marathi")
    _write_teacher_template(project, "st-2-2", _complete_teacher_template())

    assert is_exam_prep_target(series, "st-2-2") is True

    # Dashboard / autopilot path
    dash_res = build_exam_lesson(series, "st-2-2", force=True)
    assert dash_res["step"] == "ready"
    dash_lesson = json.loads(series.lesson_path("st-2-2").read_text(encoding="utf-8"))

    # CLI path (Pipeline.script)
    pipe = Pipeline(series, tts_provider="silent")
    msg = pipe.script("st-2-2", provider="manual")
    assert "syllabus sub-topic lesson" in msg
    cli_lesson = json.loads(series.lesson_path("st-2-2").read_text(encoding="utf-8"))

    assert cli_lesson["meta"]["lesson_mode"] == "syllabus_concept"
    assert cli_lesson["meta"]["generated_by"] == "syllabus_concept"
    assert cli_lesson["slides"] == dash_lesson["slides"]
    assert cli_lesson["meta"]["pedagogy_stages"] == dash_lesson["meta"]["pedagogy_stages"]


def test_missing_template_blocks_render_and_rerender_workflow(unprepared_marathi_project: Project) -> None:
    project = unprepared_marathi_project
    series = project.series("class4-scholarship-marathi")
    res = build_exam_lesson(series, "st-2-2", force=True)
    assert res["render_blocked"] is True

    pipe = Pipeline(series, tts_provider="silent")
    with pytest.raises(LessonError, match="MISSING teacher explanation"):
        pipe.render("st-2-2")

    # Even if rerender_dirty_chunks_workflow is called on a blocked lesson, it returns blocked cleanly
    with pipe.store.open() as st:
        ep = st.episode("st-2-2")
        ep.data["state"] = "reviewed"
        ep.data["hashes"]["lesson"] = Lesson.load(series.lesson_path("st-2-2")).sha256()
    rr = rerender_dirty_chunks_workflow(
        project,
        series.lesson_path("st-2-2"),
        ["s01-concept"],
        series_key="class4-scholarship-marathi",
        episode_id="st-2-2",
        tts_provider="silent",
    )
    assert rr["rerendered"] is False
    assert rr["status"] == "blocked"
    assert rr["approve_enabled"] is False
    assert rr["signoff_enabled"] is False


def test_end_to_end_render_qa_slide_edit_selective_rerender_and_stale_approval(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    series = project.series("class4-scholarship-marathi")
    _write_teacher_template(project, "st-2-2", _complete_teacher_template())

    build_res = build_exam_lesson(series, "st-2-2", force=True)
    assert build_res["step"] == "ready"
    assert build_res["render_blocked"] is False
    lesson_path = series.lesson_path("st-2-2")
    assert render_block_reason(json.loads(lesson_path.read_text(encoding="utf-8"))) is None

    pipe = Pipeline(series, tts_provider="silent")
    script_msg = pipe.script("st-2-2", provider="manual")
    assert "syllabus sub-topic lesson" in script_msg
    rev = pipe.review("st-2-2")
    assert rev["errors"] == [], rev

    render_res = pipe.render("st-2-2")
    assert render_res.get("stitched") is True
    assert (pipe.ep_dir("st-2-2") / "final.mp4").is_file()
    assert (pipe.ep_dir("st-2-2") / "work" / "timeline_cues.json").is_file()

    # Runtime QA includes educational_qa.check_lesson_structure_and_explanations
    qa_report = pipe.qa("st-2-2")
    assert qa_report["_v2_qa"]["lesson_structure"]["passed"] is True
    assert qa_report["lesson_structure"]["pass"] is True

    # Negative QA test: verify run_v2_qa_checks catches banned filler heading on a syllabus lesson
    tampered_data = json.loads(lesson_path.read_text(encoding="utf-8"))
    tampered_data["slides"][0]["heading"] = "परीक्षेत प्रश्न कसे विचारतात?"
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered_data, ensure_ascii=False), encoding="utf-8")
    bad_v2 = run_v2_qa_checks(pipe.ep_dir("st-2-2"), Lesson.load(tampered_path), series.style())
    assert bad_v2["lesson_structure"]["passed"] is False
    assert any(f["code"] == "filler_slide_present" for f in bad_v2["lesson_structure"]["findings"])

    # Guarded slide edit on s01-concept -> dirty chunk is ONLY s01-concept
    before_lesson = json.loads(lesson_path.read_text(encoding="utf-8"))
    rev_before = compute_lesson_revision(before_lesson)
    edit_res = save_slide_edit_workflow(
        lesson_path,
        "s01-concept",
        {"heading": "विरुद्धार्थी शब्द — सोपी ओळख"},
        rev_before,
    )
    assert edit_res["no_op"] is False
    assert "heading" in edit_res["changed_fields"]
    assert edit_res["dirty_chunk_ids"] == ["s01-concept"]
    assert edit_res["unchanged_chunk_ids"] == [
        "s02-examples", "s03-common-mistake", "s04-mcq-1", "s05-practice", "s06-revision"]
    assert edit_res["approval_invalidated"] is True
    assert edit_res["signoff_invalidated"] is True
    assert edit_res["approve_enabled"] is False
    assert edit_res["signoff_enabled"] is False
    assert edit_res["upload_enabled"] is False

    # Re-review and selective chunk re-render + restitch (reusing the 5 unchanged chunks)
    rev2 = pipe.review("st-2-2")
    assert rev2["errors"] == [], rev2
    rr_res = rerender_dirty_chunks_workflow(
        project,
        lesson_path,
        edit_res["dirty_chunk_ids"],
        series_key="class4-scholarship-marathi",
        episode_id="st-2-2",
        tts_provider="silent",
    )
    assert rr_res["rerendered"] is True
    assert rr_res["status"] == "updated"
    assert rr_res["rendered_chunks"] == ["s01-concept"]
    assert rr_res["reused_chunks"] == [
        "s02-examples", "s03-common-mistake", "s04-mcq-1", "s05-practice", "s06-revision"]
    assert rr_res["stitched"] is True
    assert rr_res["approve_enabled"] is False

    # Stale approval invalidation: simulate an approved episode, edit a slide, and confirm
    # rerender_dirty_chunks_workflow persists the StateStore rollback out of 'approved'
    with pipe.store.open() as st:
        ep = st.episode("st-2-2")
        ep.data["state"] = "approved"
        ep.data["hashes"]["lesson"] = Lesson.load(lesson_path).sha256()

    rev_after = compute_lesson_revision(json.loads(lesson_path.read_text(encoding="utf-8")))
    edit_res2 = save_slide_edit_workflow(
        lesson_path,
        "s01-concept",
        {"heading": "विरुद्धार्थी शब्द — सराव"},
        rev_after,
    )
    assert edit_res2["no_op"] is False
    rr_stale = rerender_dirty_chunks_workflow(
        project,
        lesson_path,
        edit_res2["dirty_chunk_ids"],
        series_key="class4-scholarship-marathi",
        episode_id="st-2-2",
        tts_provider="silent",
    )
    assert rr_stale["status"] == "saved_only"
    assert rr_stale["approve_enabled"] is False
    with pipe.store.open(read_only=True) as st:
        assert st.episode("st-2-2").state == "scripted"
