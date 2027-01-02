"""Milestone 2 (Steps I-J): bulk preparation across all 28 Marathi objectives + regression.

Deterministic synthetic-fixture tests always run (CI-safe). Real-source checks run only when the
local April 2026 Class 4 Marathi sources exist under /workspace/vlp-six-tasks/sources, and always
work on a temporary copy so the originals are never modified.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from vlp.config import Project, Series
from vlp.dashboard.batches import load_bulk_prep_status, prepare_series_batch
from vlp.lessons import lesson_prep
from vlp.sources import source_intelligence, syllabus

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"
REAL_SOURCES = Path("/workspace/vlp-six-tasks/sources")
REAL_PAPER = (
    REAL_SOURCES
    / "msce-scholarship/class-4/paper-1/marathi/previous-papers/0101_4th_MarathiI-P-1_26_A.pdf"
)
real_sources = pytest.mark.skipif(
    not REAL_PAPER.is_file(), reason="Real April 2026 Class 4 Marathi sources not present"
)

EXPECTED_IDS = [
    "1.1", "1.2", "1.3", "1.4", "1.5",
    "2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7", "2.8", "2.9", "2.10", "2.11", "2.12",
    "3.1", "3.2", "3.3", "3.4", "3.5", "3.6", "3.7", "3.8", "3.9", "3.10",
    "4",
]
EXPECTED_UNITS = {
    "आकलन": 24.0,
    "शब्दसंपत्ती": 40.0,
    "कार्यात्मक व्याकरण": 32.0,
    "भाषाविषयक सामान्यज्ञान": 4.0,
}


def _gates_disabled(payload: dict[str, Any]) -> None:
    assert payload["approve_enabled"] is False
    assert payload["signoff_enabled"] is False
    assert payload["upload_enabled"] is False
    assert payload["auto_render_triggered"] is False


def _series_episodes() -> list[dict[str, Any]]:
    data = yaml.safe_load((REPO / "content" / "series" / f"{SERIES}.yaml").read_text(encoding="utf-8"))
    return [ep for ep in data["episodes"] if isinstance(ep, dict) and ep.get("syllabus_objective_id")]


def _synthetic_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    """Project with the real 28-objective series definition and small synthetic text sources."""
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    shutil.copytree(REPO / "content", tmp_path / "content")
    subj = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    for kind in ("syllabus", "previous-papers", "answer-keys", "practice-papers", "notes", "books", "templates"):
        (subj / kind).mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir()
    lines = ["प्राथमिक शिष्यवृत्ती परीक्षा अभ्यासक्रम"]
    for ep in _series_episodes():
        lines.append(f"{ep['syllabus_objective_id']} {ep['subtopic']}")
    (subj / "syllabus" / "syllabus.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (subj / "previous-papers" / "sample_26_A.txt").write_text(
        "08. पुढीलपैकी विरूद्ध अर्थाच्या शब्दांची योग्य जोडीचा पर्याय निवडा.\n"
        "(1) करूण्य > ममत्व (2) नियंत्रण > संयम\n"
        "(3) विलंब > घाई (4) भान > लक्ष\n"
        "09. पुढीलपैकी समानार्थी शब्दाची अचूक जोडी निवडा.\n"
        "(1) दिवस - रात्र (2) सूर्य - रवी\n"
        "(3) उंच - ठेंगू (4) गोड - कडू\n"
        "10. एकवचन - अनेकवचन यांची अयोग्य जोडी पर्यायांतून निवडा.\n"
        "(1) चूल - चुली (2) भेट - भेटी\n"
        "(3) चूक - चुकी (4) वेल - वेली\n"
        # OCR dropped the leading digit of "11.".
        "1. 'ज, प, व, क, मा, न' या अक्षरांपासून तयार होणाऱ्या अर्थपूर्ण शब्दातील अक्षरे निवडा.\n"
        "() ३ ऱ्या, १ ल्या, ६ व्या (2) १ ल्या, २ ऱ्या, ३ ऱ्या\n"
        "3) ४ थ्या, ५ व्या (4) ४ थ्या, ५ व्या, ६ व्या\n"
        "12. या अर्थाची म्हण असलेला पर्याय निवडा.\n"
        "(1) उधारीचे पोते सव्वा हात रिते. (2) वासरांत लंगडी गाय शहाणी.\n"
        "(3) उथळ पाण्याला खळखळाट फार. (4) 'ओ' म्हणता 'ठो' येईना.\n",
        encoding="utf-8",
    )
    (subj / "answer-keys" / "2026-A.json").write_text(
        json.dumps(
            {"year": 2026, "set": "A", "answers": {"8": 3, "9": 2, "10": 3, "11": 2, "12": 3}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (subj / "books" / "textbook.txt").write_text(
        "विरुद्धार्थी शब्द: दिवस x रात्र, उंच x ठेंगू.\n\nसमानार्थी शब्द: सूर्य - रवी.\n",
        encoding="utf-8",
    )
    return Project(tmp_path)


def _real_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    shutil.copytree(REPO / "content", tmp_path / "content")
    shutil.copytree(REAL_SOURCES, tmp_path / "sources")
    (tmp_path / "output").mkdir()
    return Project(tmp_path)


def _prepared(series: Series) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for ep in series.data["episodes"]:
        if isinstance(ep, dict) and ep.get("syllabus_objective_id"):
            rec = json.loads(lesson_prep.prepared_objective_path(series, ep["id"]).read_text(encoding="utf-8"))
            out[str(rec["syllabus_objective_id"])] = rec
    return out


def _mapped_numbers(rec: dict[str, Any]) -> list[int]:
    return sorted(int(q["provenance"]["question_number"]) for q in rec.get("mapped_questions") or [])


def _id_key(oid: str) -> list[int]:
    return [int(p) for p in oid.split(".")]


def test_series_defines_exactly_28_objectives_in_four_official_units() -> None:
    eps = _series_episodes()
    ids = [str(ep["syllabus_objective_id"]) for ep in eps]
    assert ids == EXPECTED_IDS
    assert len(ids) == 28
    units: dict[str, float] = {}
    for ep in eps:
        units[str(ep["unit"])] = float(ep["unit_weight"])
    assert units == EXPECTED_UNITS
    titles = {str(ep["syllabus_objective_id"]): str(ep["subtopic"]) for ep in eps}
    assert titles["2.4"] == "शब्दसमूहाबद्दल एक शब्द"
    assert titles["2.9"] == "अक्षर जुळवून अर्थपूर्ण शब्द तयार करणे"
    assert titles["3.2"] == "शब्दकोशाप्रमाणे शब्दांचा क्रम लावणे"


def test_synthetic_bulk_prepares_all_28_without_fabrication_or_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _synthetic_project(tmp_path, monkeypatch)
    series = project.series(SERIES)
    summary = prepare_series_batch(project, SERIES)
    raw = lesson_prep.prepare_series_bulk(series, resume=True)

    assert summary["backend_mode"] == "lesson_prep"
    assert summary["total_objectives"] == 28 == raw["counts"]["total"]
    assert summary["prepared"] == 28
    assert summary["failed"] == 0 == raw["counts"]["failed"]
    assert summary["render_ready"] == raw["counts"]["render_ready"] == 0
    assert summary["needs_review"] == 28
    # Synthetic fixture has text sources only, so mandatory PDF sources are reported missing here;
    # the real-source test asserts missing_sources == 0 (optional practice-papers/notes never count).
    assert isinstance(summary["missing_sources"], int)
    assert [i["objective_id"] for i in summary["items"]] == EXPECTED_IDS
    _gates_disabled(summary)
    assert len(summary["blocked_objectives"]) == 28

    records = _prepared(series)
    assert sorted(records, key=_id_key) == EXPECTED_IDS
    for oid, rec in records.items():
        assert rec["render_eligible"] is False, oid
        assert rec["optional_missing_sources"] == ["practice-papers", "notes"], oid
        assert "practice-papers" not in rec["mandatory_missing_sources"], oid
        assert "notes" not in rec["mandatory_missing_sources"], oid
        assert rec["unsupported_concept"] is False, oid
        statuses = set(rec["field_statuses"].values())
        assert statuses <= set(lesson_prep.FIELD_STATUSES), (oid, statuses)
        for mcq in rec["template"].get("mcqs") or []:
            # No explanation is ever generated: teacher explanation fields stay MISSING.
            assert mcq["method"] == "MISSING"
            assert mcq["why_right"] == "MISSING"
            assert all(v == "MISSING" for v in mcq["why_wrong"].values())
        for sec in ("concept", "examples", "common_mistake"):
            assert rec["template"][sec]["explanation"] == "MISSING", (oid, sec)

    # OCR-damaged numbering/markers recovered without inventing text.
    assert _mapped_numbers(records["2.2"]) == [8]
    assert _mapped_numbers(records["2.1"]) == [9]
    assert _mapped_numbers(records["3.5"]) == [10]
    assert _mapped_numbers(records["2.9"]) == [11]
    assert _mapped_numbers(records["2.11"]) == [12]
    q10 = records["3.5"]["template"]["mcqs"][0]
    assert q10["options"] == ["चूल - चुली", "भेट - भेटी", "चूक - चुकी", "वेल - वेली"]
    q11 = records["2.9"]["template"]["mcqs"][0]
    assert len(q11["options"]) == 4
    assert q11["options"][0].startswith("३ ऱ्या")
    assert q11["answer"] == 2
    assert records["2.9"]["field_statuses"]["mcqs.0.answer"] == "VERIFIED"

    status = load_bulk_prep_status(project, SERIES)
    assert status["total_objectives"] == 28
    _gates_disabled(status)


def test_synthetic_resume_force_and_failure_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _synthetic_project(tmp_path, monkeypatch)
    series = project.series(SERIES)
    prepare_series_batch(project, SERIES)

    lesson_prep.save_teacher_field_edits(
        series,
        "st-2-2",
        {"concept.explanation": "शिक्षकांचे स्पष्टीकरण", "mcqs.0.method": "शिक्षकांची पद्धत"},
        reviewer="reviewer",
    )
    path = lesson_prep.prepared_objective_path(series, "st-2-2")
    before = path.read_bytes()

    resumed = prepare_series_batch(project, SERIES, resume=True)
    assert sum(1 for i in resumed["items"] if i.get("skipped_by_resume")) == 28
    assert path.read_bytes() == before

    forced = prepare_series_batch(project, SERIES, force=True)
    assert sum(1 for i in forced["items"] if i.get("skipped_by_resume")) == 0
    rec = json.loads(path.read_text(encoding="utf-8"))
    assert rec["template"]["concept"]["explanation"] == "शिक्षकांचे स्पष्टीकरण"
    assert rec["field_statuses"]["concept.explanation"] == "TEACHER_REVIEWED"
    assert rec["template"]["mcqs"][0]["method"] == "शिक्षकांची पद्धत"
    assert rec["field_statuses"]["mcqs.0.method"] == "TEACHER_REVIEWED"

    original = lesson_prep.prepare_objective

    def flaky(s: Series, ep_id: str, *, force: bool = False) -> dict[str, Any]:
        if ep_id == "st-2-5":
            raise RuntimeError("simulated failure")
        return original(s, ep_id, force=force)

    monkeypatch.setattr(lesson_prep, "prepare_objective", flaky)
    isolated = prepare_series_batch(project, SERIES, force=True)
    assert isolated["failed"] == 1
    assert isolated["prepared"] == 27
    assert isolated["status"] == "completed_with_errors"
    failed = [i for i in isolated["items"] if i.get("error")]
    assert [i["episode_id"] for i in failed] == ["st-2-5"]
    assert failed[0]["render_eligible"] is False
    assert len(isolated["items"]) == 28
    _gates_disabled(isolated)


def test_ocr_recovery_helpers_are_conservative() -> None:
    parse = source_intelligence._parse_options_from_block
    stem, opts = parse(["प्रश्न", "(1) एक (2) दोन", "(3) तीन (4) चार"])
    assert stem == "प्रश्न"
    assert opts == ["एक", "दोन", "तीन", "चार"]
    # A repeated question number that is not the dropped-digit form of the next number is ignored.
    assert source_intelligence._recover_truncated_question_number(1, 1, {1}, None) is None
    assert source_intelligence._recover_truncated_question_number(12, 10, {10}, None) is None
    assert source_intelligence._recover_truncated_question_number(1, None, set(), None) is None
    assert source_intelligence._recover_truncated_question_number(1, 10, {1, 10}, None) == 11
    assert source_intelligence._recover_truncated_question_number(2, 10, {2, 10}, None) is None
    # Long blocks are split, never truncated.
    block = "\n".join(f"ओळ {i} " + "शब्द " * 20 for i in range(20))
    pieces = source_intelligence._split_long_block(block)
    assert len(pieces) > 1
    assert " ".join(pieces).split() == block.split()


def test_generic_title_words_do_not_map_unrelated_items() -> None:
    rows = [
        {"id": "2.8", "objective": "एकाच शब्दाचे भिन्न अर्थ शोधणे"},
        {"id": "3.2", "objective": "शब्दकोशाप्रमाणे शब्दांचा क्रम लावणे"},
    ]
    assert source_intelligence.map_item_to_objectives({"text": "घटनांचा क्रम लिहा."}, rows) == []
    assert source_intelligence.map_item_to_objectives({"text": "शब्दाचा अर्थ सांगा."}, rows) == []
    hits = source_intelligence.map_item_to_objectives({"text": "शब्दकोशातील क्रम"}, rows)
    assert hits and hits[0]["objective_id"] == "3.2"


def test_out_of_range_verified_answer_flags_options_for_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _synthetic_project(tmp_path, monkeypatch)
    series = project.series(SERIES)
    rec = lesson_prep.prepare_objective(series, "st-2-2", force=True)
    assert rec["field_statuses"]["mcqs.0.options"] == "SOURCE_EXTRACTED"

    evidence = source_intelligence.collect_objective_evidence(series, syllabus.curriculum(series), "2.2")
    broken = json.loads(json.dumps(evidence))
    broken["mapped_questions"][0]["options"] = broken["mapped_questions"][0]["options"][:2]
    monkeypatch.setattr(lesson_prep, "collect_objective_evidence", lambda *a, **k: broken)
    rec2 = lesson_prep.prepare_objective(series, "st-2-2", force=True)
    assert rec2["field_statuses"]["mcqs.0.options"] == "NEEDS_REVIEW"
    assert rec2["render_eligible"] is False


def test_backward_compatible_explicit_template_is_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vlp.lessons import exam_lesson

    project = _synthetic_project(tmp_path, monkeypatch)
    series = project.series(SERIES)
    templates = series.subject_dir / "templates"
    (templates / "st-2-1.json").write_text(
        json.dumps(
            {
                "concept": {"heading": "समानार्थी शब्द", "points": ["समान अर्थ"], "explanation": "शिक्षक मजकूर"},
                "examples": {"heading": "उदाहरणे", "items": ["सूर्य - रवी"], "explanation": "शिक्षक उदाहरण"},
                "common_mistake": {"heading": "चूक", "points": ["लक्ष द्या"], "explanation": "शिक्षक सूचना"},
                "mcqs": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rec = lesson_prep.prepare_objective(series, "st-2-1", force=True)
    assert rec["template"]["concept"]["explanation"] == "शिक्षक मजकूर"
    assert rec["field_statuses"]["concept.explanation"] == "TEACHER_SUPPLIED"

    # Existing lesson builder still works for an objective without any prepared record.
    ep = series.episode("st-3-1")
    lesson = exam_lesson.build_syllabus_episode_lesson(series, "st-3-1", ep, force=True)
    assert isinstance(lesson, dict)


def test_terminal_only_gates_remain_disabled_in_bulk_and_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vlp.dashboard import prep_workspace

    project = _synthetic_project(tmp_path, monkeypatch)
    summary = prepare_series_batch(project, SERIES)
    _gates_disabled(summary)
    eligibility = prep_workspace.check_video_production_eligibility(project, SERIES, "st-2-2")
    assert eligibility["eligible"] is True
    assert eligibility["block_reasons"] == []
    for flag in ("approve_enabled", "signoff_enabled", "upload_enabled"):
        if flag in eligibility:
            assert eligibility[flag] is False


@real_sources
def test_real_bulk_prep_all_28_marathi_objectives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _real_project(tmp_path, monkeypatch)
    series = project.series(SERIES)
    summary = prepare_series_batch(project, SERIES)
    raw = lesson_prep.prepare_series_bulk(series, resume=True)

    assert summary["total_objectives"] == 28
    assert raw["counts"]["total"] == 28
    assert summary["prepared"] == 28
    assert summary["failed"] == 0
    assert summary["render_ready"] == 0
    assert summary["missing_sources"] == 0
    _gates_disabled(summary)

    records = _prepared(series)
    assert len(records) == 28
    expected_map = {
        "1.1": [15, 16, 17], "1.2": [18, 19, 20],
        "2.2": [8], "2.3": [22], "2.5": [23], "2.6": [7], "2.8": [2], "2.9": [11, 21],
        "2.11": [12], "2.12": [14],
        "3.2": [4], "3.3": [6, 9], "3.5": [10], "3.6": [24], "3.7": [25], "3.8": [1], "3.10": [3],
        "4": [5],
    }
    mapped_all: list[int] = []
    for oid, rec in records.items():
        assert _mapped_numbers(rec) == expected_map.get(oid, []), oid
        mapped_all.extend(_mapped_numbers(rec))
        assert rec["render_eligible"] is False
        assert rec["mandatory_missing_sources"] == []
        assert rec["optional_missing_sources"] == ["practice-papers", "notes"]
        assert rec["unsupported_concept"] is False
        for q in rec["mapped_questions"]:
            assert q["provenance"]["verification_status"] == "verified"
            assert len(q["options"]) == 4, (oid, q["provenance"]["question_number"])
            assert q["option_order_preserved"] is True
        for mcq in rec["template"].get("mcqs") or []:
            assert mcq["method"] == "MISSING" and mcq["why_right"] == "MISSING"
        syllabus_pages = {
            it["provenance"]["pdf_page"]
            for it in rec["extracted_items"]
            if it["provenance"]["source_document"].endswith("syllabus.pdf")
        }
        assert syllabus_pages == {1}, oid
    # 24 mapped + Q13 (no objective term printed in the question) = all 25 extracted questions.
    assert sorted(mapped_all) == [n for n in range(1, 26) if n != 13]

    q8 = records["2.2"]["template"]["mcqs"][0]
    assert q8["answer"] == 3
    assert q8["options"][2] == "विलंब > घाई"
    q21 = next(q for q in records["2.9"]["mapped_questions"] if q["provenance"]["question_number"] == 21)
    assert q21["options"] == ["चं, प, आ, व", "रू, ओ, वि, अं", "व,द,न, ज", "व,द,धो,न"]


@real_sources
def test_real_bulk_resume_force_and_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _real_project(tmp_path, monkeypatch)
    series = project.series(SERIES)
    prepare_series_batch(project, SERIES)
    lesson_prep.save_teacher_field_edits(
        series, "st-2-2", {"concept.explanation": "शिक्षकांनी लिहिलेले स्पष्टीकरण"}, reviewer="teacher"
    )
    path = lesson_prep.prepared_objective_path(series, "st-2-2")
    before = path.read_bytes()
    resumed = prepare_series_batch(project, SERIES, resume=True)
    assert sum(1 for i in resumed["items"] if i.get("skipped_by_resume")) == 28
    assert path.read_bytes() == before

    forced = prepare_series_batch(project, SERIES, force=True)
    assert forced["prepared"] == 28
    rec = json.loads(path.read_text(encoding="utf-8"))
    assert rec["template"]["concept"]["explanation"] == "शिक्षकांनी लिहिलेले स्पष्टीकरण"
    assert rec["field_statuses"]["concept.explanation"] == "TEACHER_SUPPLIED"

    original = lesson_prep.prepare_objective

    def flaky(s: Series, ep_id: str, *, force: bool = False) -> dict[str, Any]:
        if ep_id == "st-3-4":
            raise RuntimeError("simulated failure")
        return original(s, ep_id, force=force)

    monkeypatch.setattr(lesson_prep, "prepare_objective", flaky)
    isolated = prepare_series_batch(project, SERIES, force=True)
    assert isolated["failed"] == 1
    assert isolated["prepared"] == 27
    assert [i["episode_id"] for i in isolated["items"] if i.get("error")] == ["st-3-4"]
    _gates_disabled(isolated)
