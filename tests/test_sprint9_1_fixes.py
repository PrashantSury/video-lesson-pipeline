"""Sprint 9.1 fixed-scope reproduction and regression tests for Defects 1, 2, and 3."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from textbook_fixtures import make_book
from vlp.audio.tts import Voice
from vlp.config import Project
from vlp.dashboard.planner import Plan
from vlp.dashboard.series_setup import create_series, textbook_chapters
from vlp.lessons import exam_lesson
from vlp.lessons.exam_outline import Chapter, build_outline, validate_outline
from vlp.lessons.lesson import Lesson, validate
from vlp.lessons.textbook_lesson import TextbookLessonError
from vlp.orchestrator.graph import perform, reconcile
from vlp.pipeline import Pipeline
from vlp.qa import qa

REPO_SOURCES = Path(__file__).resolve().parent.parent / "sources"


def _copy_profiles(dest_sources: Path) -> None:
    shutil.copytree(REPO_SOURCES / "subjects", dest_sources / "subjects", dirs_exist_ok=True)
    for rel in (
        "msce-scholarship/exam.yaml",
        "msce-scholarship/class-4/class.yaml",
        "msce-scholarship/class-4/exam-profile.yaml",
        "msce-scholarship/class-4/paper-1/paper.yaml",
        "msce-scholarship/class-4/paper-2/paper.yaml",
        "msce-scholarship/class-7/class.yaml",
        "msce-scholarship/class-7/exam-profile.yaml",
        "msce-scholarship/class-7/paper-1/paper.yaml",
        "boards/board.yaml",
    ):
        src = REPO_SOURCES / rel
        if src.is_file():
            dst = dest_sources / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


STORY_PAGES = {
    1: ["हा पहिला धडा आहे."],
    5: [
        "३. कौतुकाची थाप",
        "आज सकाळी मुसळधार पाऊस आणि जोराचा वारा सुरू झाला.",
        "मीना आणि रवी धावत गेले. त्यांनी दोरीने वासराला सुरक्षित बाहेर काढले.",
        "गावकऱ्यांनी दोघांचे मनापासून कौतुक केले.",
        "- लेखक नाव",
    ],
    6: [
        "नवीन शब्द शिकू या.",
        "कौतुक - स्तुती किंवा शाबासकी.",
        "मुसळधार - खूप जोरदार पडणारा पाऊस.",
        "सुरक्षित - कोणताही धोका नसलेला.",
        "थाप - पाठीवर प्रेमाने दिलेली शाबासकी.",
        "मदत - दुसऱ्याला केलेले साहाय्य.",
    ],
}
CHAPTERS = [(1, "पहिला धडा", 1), (2, "दुसरा धडा", 3), (3, "कौतुकाची थाप", 5)]


@pytest.fixture
def s91_project(project: Project) -> Project:
    for old in (project.root / "content/series/class4-scholarship-marathi.yaml",):
        if old.is_file():
            old.unlink()
    old_lessons = project.root / "content/lessons/class4-scholarship-marathi"
    if old_lessons.exists():
        shutil.rmtree(old_lessons)
    src = project.root / "sources"
    _copy_profiles(src)
    (src / "inbox").mkdir(parents=True, exist_ok=True)
    make_book(src / "boards/balbharati/class-4/marathi/marathi/book.pdf", body=STORY_PAGES, chapters=CHAPTERS)
    (src / "msce-scholarship/class-4/paper-1/marathi").mkdir(parents=True, exist_ok=True)
    return project


def _make_series(project: Project, *, chapter_idx: int = 2):
    key, _, _ = create_series(project, "msce-scholarship", "class-4", "paper-1", "marathi", "mr")
    series = project.series(key)
    chaps = textbook_chapters(series, allow_ocr=False)["chapters"]
    plan = Plan(project, key)
    plan.change({"action": "add_chapters", "chapters": json.dumps([chaps[chapter_idx]["ref"]]), "rev": plan.rev})
    return project.series(key)


# ================================================================ DEFECT 1
def test_defect1_stable_content_id_survives_unrelated_insertion_and_reorder(s91_project: Project):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    prof = exam_lesson.resolve_profiles(series, ep)
    src_meta = {"document_id": "book", "path": "sources/book.pdf", "checksum": "c1", "content_checksum": "c2"}

    base_text = "३. धडा\n\nवासरू पावसात अडकले होते.\n\nमुलांनी वासराला बाहेर काढले."
    inserted_text = "३. धडा\n\nसकाळी शाळेला सुट्टी होती.\n\nवासरू पावसात अडकले होते.\n\nमुलांनी वासराला बाहेर काढले."
    reordered_text = "३. धडा\n\nमुलांनी वासराला बाहेर काढले.\n\nवासरू पावसात अडकले होते."

    def build_kp_map(txt: str):
        ch = Chapter(ep, "धडा", [(1, txt)], source_document_id="book")
        ol = build_outline(ch, prof.exam_profile, prof.subject_profile, prof.subject)
        val = validate_outline(ol)
        data = exam_lesson.outline_to_lesson(
            ol, val, prof, chapter_title="धडा", source_meta=src_meta, series=series, input_digest="d", episode=ep,
        )
        kp_items = next(s.items for s in ol.sections if s.id == "key_points")
        kp_slides = [s for s in data["slides"] if s.get("section_id") == "key_points"]
        return kp_items, kp_slides, data

    items_a, slides_a, data_a = build_kp_map(base_text)
    _, slides_b, _ = build_kp_map(inserted_text)
    _, slides_c, _ = build_kp_map(reordered_text)

    # Stable content_id must match Sprint 8.3 item.slide_id (hash format), NOT positional item.id.
    assert slides_a[1]["content_id"] == items_a[1].slide_id
    assert slides_a[1]["outline_slide_id"] == items_a[1].id
    assert ":" in slides_a[1]["content_id"]
    target_body = slides_a[1]["body"][0]

    # Insertion before target and reordering must NOT alter target's content_id.
    match_b = next(s for s in slides_b if s["body"][0] == target_body)
    match_c = next(s for s in slides_c if s["body"][0] == target_body)
    assert match_b["content_id"] == slides_a[1]["content_id"]
    assert match_c["content_id"] == slides_a[1]["content_id"]

    # Changed educational content gets a new identity; repeated generation keeps identical IDs.
    _, slides_a2, _ = build_kp_map(base_text)
    assert [s["content_id"] for s in slides_a2] == [s["content_id"] for s in slides_a]
    _, slides_changed, _ = build_kp_map("३. धडा\n\nवासरू पावसात अडकले होते.\n\nगावकऱ्यांनी सत्कार केला.")
    assert slides_changed[1]["content_id"] != slides_a[1]["content_id"]

    # Renderer short IDs remain SLIDE_ID compatible; provenance intact.
    for s in data_a["slides"]:
        assert len(s["id"]) <= 40
        if s.get("section_id") == "how_its_asked":
            assert s["provenance"]["source_url"]
        else:
            assert s["provenance"]["document_id"] == "book"


def test_defect1_split_revision_slides_have_deterministic_child_and_parent_ids(s91_project: Project):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    prof = exam_lesson.resolve_profiles(series, ep)
    src_meta = {"document_id": "book", "path": "sources/book.pdf", "checksum": "c1", "content_checksum": "c2"}

    # Construct a chapter with enough key points so quick_revision item needs splitting when localized heading added.
    lines = [
        "३. धडा",
        "मुले शाळेत वेळेवर आनंदात रोज पोहोचली.",
        "सकाळी जोराचा पाऊस अचानक सुरू झाला.",
        "मुलांनी वासराला दोरीने सुरक्षित बाहेर काढले.",
        "गावकऱ्यांनी मुलांचे मनःपूर्वक खूप कौतुक केले.",
    ]
    ch1 = Chapter(ep, "धडा", [(1, "\n\n".join(lines))], source_document_id="book")

    def build_rev(ch, *, prefix_unrelated: bool = False):
        ol = build_outline(ch, prof.exam_profile, prof.subject_profile, prof.subject)
        if prefix_unrelated:
            from vlp.lessons.exam_outline import Item

            kp_sec = next(s for s in ol.sections if s.id == "key_points")
            kp_sec.items.insert(
                0,
                Item(
                    "extra-kp",
                    ["अतिरिक्त ओळ."],
                    kp_sec.items[0].source,
                    heading="अतिरिक्त",
                    slide_id=f"{ep}:key_points:extra001",
                ),
            )
        rev_sec = next(s for s in ol.sections if s.id == "quick_revision")
        # Exactly 25 words in item.lines passes outline check (heading=None), then splits when 'उजळणी' heading is added.
        rev_sec.items[0].heading = None
        rev_sec.items[0].lines = [
            "मुले शाळेत वेळेवर आनंदात रोज पोहोचली.",
            "काल सकाळी मुसळधार पाऊस सुरू झाला.",
            "मुलांनी वासराला दोरीने सुरक्षित बाहेर काढले.",
            "गावकऱ्यांनी मुलांचे मनःपूर्वक खूप चांगले कौतुक केले.",
        ]
        val = validate_outline(ol)
        data = exam_lesson.outline_to_lesson(
            ol, val, prof, chapter_title="धडा", source_meta=src_meta, series=series, input_digest="d", episode=ep,
        )
        return rev_sec.items[0], [s for s in data["slides"] if s.get("section_id") == "quick_revision"]

    parent1, splits1 = build_rev(ch1)
    assert len(splits1) >= 2
    assert len({s["content_id"] for s in splits1}) == len(splits1)
    for child in splits1:
        assert child["parent_content_id"] == parent1.slide_id
        assert child["outline_slide_id"] == parent1.id
        assert child["content_id"] != parent1.slide_id
        assert child["content_id"].startswith(parent1.slide_id + ":")

    # Adding an unrelated slide earlier must NOT alter split child IDs (only parent slide's own content).
    ch_extra = Chapter(ep, "धडा", [(1, "\n\n".join(lines))], source_document_id="book")
    parent_extra, splits_extra = build_rev(ch_extra, prefix_unrelated=True)
    assert [s["content_id"] for s in splits_extra] == [s["content_id"] for s in splits1]
    assert parent_extra.slide_id == parent1.slide_id
    assert splits1[0]["parent_content_id"] == parent1.slide_id


def test_defect1_duplicate_content_id_rejected(s91_project: Project):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    prof = exam_lesson.resolve_profiles(series, ep)
    src_meta = {"document_id": "book", "path": "sources/book.pdf", "checksum": "c1", "content_checksum": "c2"}
    ch = Chapter(ep, "धडा", [(1, "३. धडा\n\nपहिला मुद्दा स्पष्ट आहे.\n\nदुसरा मुद्दा स्पष्ट आहे.")])
    ol = build_outline(ch, prof.exam_profile, prof.subject_profile, prof.subject)
    val = validate_outline(ol)
    kp = next(s for s in ol.sections if s.id == "key_points")
    # Force duplicate stable content_id onto two distinct items.
    kp.items[1].slide_id = kp.items[0].slide_id
    with pytest.raises(TextbookLessonError, match="Duplicate"):
        exam_lesson.outline_to_lesson(
            ol, val, prof, chapter_title="धडा", source_meta=src_meta, series=series, input_digest="d", episode=ep,
        )

    # Direct Lesson validator also blocks duplicate content_id before rendering.
    style = series.style()
    dup_lesson = Lesson(series.lesson_path(ep), {
        "id": ep, "title": "Test", "language": "mr",
        "youtube": {"title": "Test"},
        "slides": [
            {"id": "s01-hook", "content_id": "dup:id:1", "kind": "hook", "title": "अ", "say": ["@title अ"]},
            {"id": "s02-kp", "content_id": "dup:id:1", "kind": "text", "heading": "ब", "body": ["क"], "say": ["@b1 क"]},
        ],
    })
    errs = validate(dup_lesson, style["speech_rules"], style["voices"], style=style)
    assert any("content_id" in e for e in errs)


# ================================================================ DEFECT 2
def test_defect2_answer_keys_invalidate_only_relevant_lessons(s91_project: Project):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    res1 = exam_lesson.build_exam_lesson(series, ep)
    assert res1["step"] == "ready"
    assert exam_lesson.needs_regeneration(series, ep) is False

    # Missing configured official key becomes available -> must invalidate!
    key_path = series.sources_root / "msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(json.dumps({"exam": "msce-scholarship", "year": 2026, "set": "A", "answers": {"2": 1}}),
                        encoding="utf-8")
    assert exam_lesson.needs_regeneration(series, ep) is True

    # Regenerate cleanly with key present.
    res2 = exam_lesson.build_exam_lesson(series, ep)
    assert res2["step"] == "ready"
    assert exam_lesson.needs_regeneration(series, ep) is False

    # Modify key content -> invalidates!
    key_path.write_text(json.dumps({"exam": "msce-scholarship", "year": 2026, "set": "A", "answers": {"2": 3}}),
                        encoding="utf-8")
    assert exam_lesson.needs_regeneration(series, ep) is True
    exam_lesson.build_exam_lesson(series, ep)

    # Unrelated class-7 answer key added/modified must NOT invalidate class-4 lesson!
    unrelated = series.sources_root / "msce-scholarship/class-7/paper-1/marathi/answer-keys/2026-A.json"
    unrelated.parent.mkdir(parents=True, exist_ok=True)
    unrelated.write_text(json.dumps({"exam": "msce-scholarship", "year": 2026, "set": "A", "answers": {"1": 2}}),
                         encoding="utf-8")
    assert exam_lesson.needs_regeneration(series, ep) is False

    # Removing relevant key -> invalidates!
    key_path.unlink()
    assert exam_lesson.needs_regeneration(series, ep) is True


def test_defect2_theme_voice_and_thinking_time_artifact_invalidation(s91_project: Project):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    pipe = Pipeline(series, tts_provider="silent")
    perform(pipe, {"episode": ep, "stage": "script"})
    before_bytes = series.lesson_path(ep).read_bytes()
    perform(pipe, {"episode": ep, "stage": "validate"})
    perform(pipe, {"episode": ep, "stage": "review"})
    plan_before = pipe._plan(ep)
    with pipe.store.open() as st:
        e = st.episode(ep)
        e.data["hashes"]["lesson"] = plan_before["lesson"].sha256()
        e.data["hashes"]["render"] = plan_before["key"]
        e.data["hashes"]["video"] = "fake-sha"
        e.data["render_provenance"] = {"tts_provider": "silent", "tts_providers": ["silent"], "preview_only": True}
        e.data["state"] = "rendered"

    style_file = s91_project.root / "config/style.yaml"
    # 1. Visual theme change must NOT regenerate Lesson JSON, but MUST invalidate render plan & reconcile!
    style_file.write_text("theme: chai_dark\n", encoding="utf-8")
    series2 = Project(s91_project.root).series(series.name)
    assert exam_lesson.needs_regeneration(series2, ep) is False
    assert series2.lesson_path(ep).read_bytes() == before_bytes
    pipe2 = Pipeline(series2, tts_provider="silent")
    plan_theme = pipe2._plan(ep)
    assert plan_theme["theme"] == "chai_dark"
    assert plan_theme["key"] != plan_before["key"]
    decision = reconcile(pipe2, ep)
    assert decision["stage"] == "render"

    # Reset rendered on chai_dark baseline for voice check.
    with pipe2.store.open() as st:
        e = st.episode(ep)
        e.data["hashes"]["render"] = plan_theme["key"]
        e.data["state"] = "rendered"

    # 2. Voice config change (rate/voice) invalidates TTS Voice.key + render key + reconcile without wiping lesson!
    v_old = Voice("edge", "mr-IN-AarohiNeural", rate="+0%")
    v_new = Voice("edge", "mr-IN-AarohiNeural", rate="-10%")
    assert v_old.key("नमस्कार") != v_new.key("नमस्कार")
    style_file.write_text("theme: chai_dark\nvoices:\n  mr:\n    rate: \"-10%\"\n", encoding="utf-8")
    pipe3 = Pipeline(Project(s91_project.root).series(series.name), tts_provider="silent")
    assert exam_lesson.needs_regeneration(pipe3.series, ep) is False
    assert pipe3._plan(ep)["key"] != plan_theme["key"]
    assert reconcile(pipe3, ep)["stage"] == "render"

    # 3. Thinking-time change invalidates Lesson JSON!
    style_file.write_text("theme: chai_dark\nexam_prep:\n  thinking_seconds: 8\n", encoding="utf-8")
    pipe4 = Pipeline(Project(s91_project.root).series(series.name), tts_provider="silent")
    assert exam_lesson.needs_regeneration(pipe4.series, ep) is True
    assert reconcile(pipe4, ep)["stage"] == "script"


def test_defect2_no_stale_legacy_template_fallback_when_source_missing(s91_project: Project):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    stale_tpl = series.subject_dir / "templates" / f"{ep}.json"
    stale_tpl.parent.mkdir(parents=True, exist_ok=True)
    stale_tpl.write_text(json.dumps([{"kind": "reading", "id": "r1", "heading": "STALE", "body": ["OLD"], "language": "mr"}]),
                         encoding="utf-8")
    # Remove required textbook PDF while stale Sprint 7 template exists!
    (s91_project.root / "sources/boards/balbharati/class-4/marathi/marathi/book.pdf").unlink()
    pipe = Pipeline(series)
    with pytest.raises(TextbookLessonError) as exc:
        perform(pipe, {"episode": ep, "stage": "script"})
    assert exc.value.code == "TEXTBOOK_MISSING"
    assert not series.lesson_path(ep).exists()


# ================================================================ DEFECT 3
def _run_controlled_qa(
    project: Project,
    monkeypatch: pytest.MonkeyPatch,
    lesson_data: dict,
    *,
    actual_duration: float,
    timeline_data: dict | None = None,
    chunk_count: int | None = None,
    v2_qa: dict | None = None,
) -> dict:
    series = project.series("class4-qa-test") if (project.root / "content/series/class4-qa-test.yaml").exists() else None
    if series is None:
        key, _, _ = create_series(project, "msce-scholarship", "class-4", "paper-1", "marathi", "mr")
        series = project.series(key)
    ep = "lesson-qa-01"
    ep_dir = series.episode_dir(ep)
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "final.mp4").write_bytes(b"fake-mp4")
    thumb = ep_dir / "thumbnail.png"
    Image.new("RGB", (1280, 720), (30, 30, 30)).save(thumb)
    if timeline_data is not None:
        (ep_dir / "work").mkdir(parents=True, exist_ok=True)
        (ep_dir / "work/timeline.json").write_text(json.dumps(timeline_data), encoding="utf-8")
    if chunk_count is not None:
        (ep_dir / "chunks").mkdir(parents=True, exist_ok=True)
        (ep_dir / "chunks/manifest.json").write_text(
            json.dumps({"chunks": [{"id": f"c{i}"} for i in range(chunk_count)]}), encoding="utf-8",
        )

    lpath = ep_dir / "lesson.json"
    lpath.write_text(json.dumps(lesson_data, ensure_ascii=False), encoding="utf-8")
    lesson = Lesson(lpath, lesson_data)
    style = series.style()
    style["music"]["enabled"] = False
    monkeypatch.setattr(qa, "probe", lambda p: {
        "streams": [{"codec_type": "video", "width": 1920, "height": 1080}, {"codec_type": "audio"}],
        "format": {"duration": str(actual_duration)},
    })
    monkeypatch.setattr(qa, "integrated_loudness", lambda p: (-14.0, -3.0))
    nested_checks = v2_qa or {
        "g1a_numeric": {"status": "NOT_TESTED", "findings": []},
        "g1b_voice_sync": {"status": "PASS", "defects": []},
        "lesson_structure": {"status": "PASS", "passed": True, "findings": []},
    }
    monkeypatch.setattr("vlp.qa.timeline_qa_adapter.run_v2_qa_checks", lambda *_args, **_kwargs: nested_checks)
    meta = {
        "title": lesson_data["youtube"]["title"],
        "description": "Short exam-prep lesson.",
        "tags": ["marathi"],
        "chapters": [(0.0, "प्रास्ताविक"), (12.0, "महत्त्वाचे मुद्दे"), (25.0, "उजळणी")],
    }
    return qa.gate(ep_dir, lesson, meta, {"missing_glyphs": {}, "overflow": []}, {}, style, thumb)


def _valid_short_exam_prep_data(estimated_seconds: float, *, include_mcq: bool = True) -> dict:
    slides = [
        {"id": "s01-hook", "content_id": "ep:hook:1", "kind": "hook", "title": "कौतुकाची थाप",
         "badge": "आजचा पाठ", "chapter": "प्रास्ताविक", "say": ["@title कौतुकाची थाप", "@badge आजचा पाठ"]},
        {"id": "s02-kp", "content_id": "ep:key_points:1", "kind": "text", "heading": "महत्त्वाचे मुद्दे",
         "body": ["मुलांनी वासराला बाहेर काढले."], "chapter": "महत्त्वाचे मुद्दे",
         "say": ["@b1 मुलांनी वासराला बाहेर काढले."]},
    ]
    if include_mcq:
        slides.append({
            "id": "s03-mcq", "content_id": "ep:practice_mcqs:1", "kind": "mcq",
            "q": "'कौतुक' या शब्दाचा अर्थ काय?", "options": ["प्रशंसा", "राग", "भीती", "आवाज"],
            "answer": 1, "thinking_seconds": 6,
            "say": ["@q कौतुक या शब्दाचा अर्थ काय?", "@o1 प्रशंसा", "@o2 राग", "@o3 भीती", "@o4 आवाज",
                    {"timer": 6}, "@ans बरोबर उत्तर पर्याय एक, प्रशंसा."],
        })
    slides.append({
        "id": "s04-recap", "content_id": "ep:quick_revision:1", "kind": "recap", "heading": "उजळणी",
        "points": ["मुलांनी वासराला बाहेर काढले."], "chapter": "उजळणी",
        "say": ["@p1 मुलांनी वासराला बाहेर काढले."],
    })
    return {
        "schema_version": 2,
        "id": "lesson-qa-01",
        "title": "कौतुकाची थाप",
        "language": "mr",
        "slides": slides,
        "youtube": {"title": "कौतुकाची थाप"},
        "meta": {
            "schema_version": 2,
            "generated_by": "exam_prep",
            "lesson_origin": "auto_exam_prep",
            "poem": False,
            "quality_gate": {
                "status": "Ready with warnings", "status_code": "ready_with_warnings",
                "usable": True, "warnings": [],
                "meaningful_content": {"meaningful_items": len(slides) - 1, "has_meaningful_content": True},
            },
            "stats": {
                "slide_count": len(slides),
                "mcq_count": 1 if include_mcq else 0,
                "estimated_seconds": estimated_seconds,
                "duration_short_justified": estimated_seconds < 180,
                "duration_note": (
                    "2 min 30 sec — concise." if estimated_seconds < 180 else "3 min 15 sec — within range."
                ),
            },
        },
    }


def test_defect3_measured_duration_decides_short_qa_regardless_of_estimate(s91_project: Project, monkeypatch: pytest.MonkeyPatch):
    # Scenario A: estimated 150s -> actual 170s -> passes!
    res_a = _run_controlled_qa(s91_project, monkeypatch, _valid_short_exam_prep_data(150.0), actual_duration=170.0)
    assert res_a["_pass"] is True
    assert res_a["duration_180_420s"] == {"pass": True, "value": 170.0}

    # Scenario B: estimated 195s (>180s so pre-render short flag was False!) -> actual 170s -> MUST ALSO PASS!
    res_b = _run_controlled_qa(s91_project, monkeypatch, _valid_short_exam_prep_data(195.0), actual_duration=170.0)
    assert res_b["_pass"] is True
    assert res_b["duration_180_420s"] == {"pass": True, "value": 170.0}
    dur_warnings = [w["detail"] for w in res_b["_warnings"] if w.get("check") == "duration_note"]
    assert dur_warnings and "2 min 50 sec" in dur_warnings[0]

    # Normal range 180..420 passes cleanly without short warning; >420 fails; legacy 170s still fails.
    res_mid = _run_controlled_qa(s91_project, monkeypatch, _valid_short_exam_prep_data(195.0), actual_duration=210.0)
    assert res_mid["_pass"] is True
    res_long = _run_controlled_qa(s91_project, monkeypatch, _valid_short_exam_prep_data(410.0), actual_duration=450.0)
    assert res_long["_pass"] is False and res_long["duration_180_420s"]["pass"] is False

    legacy = {k: v for k, v in _valid_short_exam_prep_data(195.0).items() if k != "schema_version"}
    legacy["meta"] = {"generated_by": "human"}
    res_legacy = _run_controlled_qa(s91_project, monkeypatch, legacy, actual_duration=170.0)
    assert res_legacy["_pass"] is False and res_legacy["duration_180_420s"]["pass"] is False


def test_defect3_incomplete_or_defective_short_video_cannot_use_short_exception(
    s91_project: Project, monkeypatch: pytest.MonkeyPatch,
):
    # 1. Missing narration on a slide cannot be excused by duration warning (even when estimate < 180s).
    no_narr = _valid_short_exam_prep_data(150.0)
    no_narr["slides"][1]["say"] = [{"pause": 2.0}]
    res_no_narr = _run_controlled_qa(s91_project, monkeypatch, no_narr, actual_duration=170.0)
    assert res_no_narr["_pass"] is False
    assert res_no_narr["duration_180_420s"]["pass"] is False

    # 2. Missing MCQ answer reveal (@ans missing) cannot be excused by duration warning.
    no_reveal = _valid_short_exam_prep_data(150.0)
    no_reveal["slides"][2]["say"] = [
        "@q कौतुक या शब्दाचा अर्थ काय?", "@o1 प्रशंसा", "@o2 राग", "@o3 भीती", "@o4 आवाज", {"timer": 6},
    ]
    res_no_rev = _run_controlled_qa(s91_project, monkeypatch, no_reveal, actual_duration=170.0)
    assert res_no_rev["_pass"] is False
    assert res_no_rev["duration_180_420s"]["pass"] is False

    # 3. Incomplete / truncated rendering (timeline ended at 195s while actual MP4 is 170s, or missing chunk).
    truncated = _valid_short_exam_prep_data(150.0)
    tl = {"slides": [{"start": 0.0, "end": 40.0}, {"start": 40.0, "end": 80.0},
                     {"start": 80.0, "end": 140.0}, {"start": 140.0, "end": 195.0}]}
    res_trunc = _run_controlled_qa(s91_project, monkeypatch, truncated, actual_duration=170.0, timeline_data=tl)
    assert res_trunc["_pass"] is False and res_trunc["duration_180_420s"]["pass"] is False

    # 4. Incomplete outline (`usable=False`) fails.
    unusable = _valid_short_exam_prep_data(150.0)
    unusable["meta"]["quality_gate"]["usable"] = False
    res_unusable = _run_controlled_qa(s91_project, monkeypatch, unusable, actual_duration=170.0)
    assert res_unusable["_pass"] is False and res_unusable["duration_180_420s"]["pass"] is False


def test_defect3_planner_and_qa_duration_explanation_consistent(s91_project: Project, monkeypatch: pytest.MonkeyPatch):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    lesson_data = _valid_short_exam_prep_data(195.0, include_mcq=False)
    lesson_data["id"] = ep
    lpath = series.lesson_path(ep)
    lpath.parent.mkdir(parents=True, exist_ok=True)
    lpath.write_text(json.dumps(lesson_data, ensure_ascii=False), encoding="utf-8")

    ep_dir = series.episode_dir(ep)
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "final.mp4").write_bytes(b"fake-mp4")
    thumb = ep_dir / "thumbnail.png"
    Image.new("RGB", (1280, 720), (30, 30, 30)).save(thumb)
    style = series.style()
    style["music"]["enabled"] = False
    monkeypatch.setattr(qa, "probe", lambda p: {
        "streams": [{"codec_type": "video", "width": 1920, "height": 1080}, {"codec_type": "audio"}],
        "format": {"duration": "170.0"},
    })
    monkeypatch.setattr(qa, "integrated_loudness", lambda p: (-14.0, -3.0))
    qa_report = qa.gate(
        ep_dir, Lesson(lpath, lesson_data),
        {"title": lesson_data["youtube"]["title"], "description": "d", "tags": ["mr"],
         "chapters": [(0.0, "a"), (12.0, "b"), (25.0, "c")]},
        {"missing_glyphs": {}, "overflow": []}, {}, style, thumb,
    )
    (ep_dir / "qa.json").write_text(json.dumps(qa_report, ensure_ascii=False), encoding="utf-8")
    qa_note = next(w["detail"] for w in qa_report["_warnings"] if w.get("check") == "duration_note")

    snap = Plan(s91_project, series.name).snapshot()
    row = next(r for r in snap["rows"] if r["episode"] == ep)
    assert row["estimated_seconds"] == pytest.approx(195.0)
    assert row["actual_seconds"] == pytest.approx(170.0)
    assert row["duration_note"] == qa_note


def test_fix1_incomplete_render_planner_and_qa_match_and_legacy_qa_compat(
    s91_project: Project, monkeypatch: pytest.MonkeyPatch,
):
    series = _make_series(s91_project)
    ep = series.data["episodes"][0]["id"]
    lesson_data = _valid_short_exam_prep_data(195.0, include_mcq=True)
    lesson_data["id"] = ep
    lesson_data["meta"]["quality_gate"]["status"] = "Ready"
    lesson_data["meta"]["quality_gate"]["status_code"] = "ready"
    lpath = series.lesson_path(ep)
    lpath.parent.mkdir(parents=True, exist_ok=True)
    lpath.write_text(json.dumps(lesson_data, ensure_ascii=False), encoding="utf-8")

    ep_dir = series.episode_dir(ep)
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "final.mp4").write_bytes(b"fake-mp4")
    thumb = ep_dir / "thumbnail.png"
    Image.new("RGB", (1280, 720), (30, 30, 30)).save(thumb)
    (ep_dir / "work").mkdir(parents=True, exist_ok=True)
    # Truncated render: timeline ends at 195s while actual MP4 is 170s.
    tl = {"slides": [{"start": 0.0, "end": 40.0}, {"start": 40.0, "end": 85.0},
                     {"start": 85.0, "end": 140.0}, {"start": 140.0, "end": 195.0}]}
    (ep_dir / "work/timeline.json").write_text(json.dumps(tl), encoding="utf-8")

    style = series.style()
    style["music"]["enabled"] = False
    monkeypatch.setattr(qa, "probe", lambda p: {
        "streams": [{"codec_type": "video", "width": 1920, "height": 1080}, {"codec_type": "audio"}],
        "format": {"duration": "170.0"},
    })
    monkeypatch.setattr(qa, "integrated_loudness", lambda p: (-14.0, -3.0))
    qa_report = qa.gate(
        ep_dir, Lesson(lpath, lesson_data),
        {"title": lesson_data["youtube"]["title"], "description": "d", "tags": ["mr"],
         "chapters": [(0.0, "a"), (12.0, "b"), (25.0, "c")]},
        {"missing_glyphs": {}, "overflow": []}, {}, style, thumb,
    )
    assert qa_report["_pass"] is False
    assert qa_report["exam_prep_completeness"]["pass"] is False
    assert qa_report["duration_180_420s"]["pass"] is False
    qa_note = next(w["detail"] for w in qa_report["_warnings"] if w.get("check") == "duration_note")
    assert qa_note == "2 min 50 sec — The rendered video is incomplete and needs review."
    assert "concise" not in qa_note

    (ep_dir / "qa.json").write_text(json.dumps(qa_report, ensure_ascii=False), encoding="utf-8")
    row = next(r for r in Plan(s91_project, series.name).snapshot()["rows"] if r["episode"] == ep)
    assert row["duration_note"] == qa_note

    # Legacy QA report without duration_note warning must ALSO honor completeness failure!
    legacy_failed_qa = {
        "duration_180_420s": {"pass": False, "value": 170.0},
        "exam_prep_completeness": {"pass": False, "value": ["rendered video ended before timeline"]},
        "_warnings": [],
        "_pass": False,
    }
    (ep_dir / "qa.json").write_text(json.dumps(legacy_failed_qa), encoding="utf-8")
    row_legacy = exam_lesson.inspect_lesson_row(series, ep)
    assert row_legacy["duration_note"] == "2 min 50 sec — The rendered video is incomplete and needs review."


def test_fix2_marathi_pdf_extraction_preserves_conjuncts(tmp_path: Path):
    import pymupdf

    sample = "इयत्ता ४ थी शिष्यवृत्ती परीक्षा मराठी अभ्यासक्रम"
    pdf_path = tmp_path / "marathi.pdf"
    font = Path(__file__).resolve().parents[1] / "src/vlp/assets/fonts/Mukta-Regular.ttf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="mukta", fontfile=str(font))
    page.insert_text((72, 72), sample, fontname="mukta", fontsize=16)
    doc.save(pdf_path)
    doc.close()

    with pymupdf.open(pdf_path) as opened:
        extracted = opened[0].get_text(sort=True)
    for word in ("इयत्ता", "शिष्यवृत्ती", "परीक्षा", "अभ्यासक्रम"):
        assert word in extracted


@pytest.mark.parametrize(
    ("g1a_status", "g1b_status", "failed_check"),
    [
        ("FAIL", "PASS", "g1a_numeric_consistency"),
        ("PASS", "FAIL", "g1b_voice_sync"),
        ("PASS", "BLOCKED", "g1b_voice_sync"),
    ],
)
def test_root_qa_blocks_nested_numeric_or_voice_gate_failures(
    s91_project: Project,
    monkeypatch: pytest.MonkeyPatch,
    g1a_status: str,
    g1b_status: str,
    failed_check: str,
):
    lesson_data = {
        "id": "hard-gate-regression",
        "title": "QA gate regression",
        "language": "mr",
        "youtube": {"title": "QA gate regression"},
        "slides": [{"id": "s1", "kind": "hook", "title": "धडा", "say": ["धडा सुरू करूया."]}],
    }

    def nested_checks(*_args, **_kwargs):
        return {
            "g1a_numeric": {"status": g1a_status, "findings": []},
            "g1b_voice_sync": {"status": g1b_status, "defects": []},
            "lesson_structure": {"status": "PASS", "passed": True, "findings": []},
        }

    monkeypatch.setattr("vlp.qa.timeline_qa_adapter.run_v2_qa_checks", nested_checks)
    report = _run_controlled_qa(
        s91_project,
        monkeypatch,
        lesson_data,
        actual_duration=70.0,
        v2_qa={
            "g1a_numeric": {"status": g1a_status, "findings": []},
            "g1b_voice_sync": {"status": g1b_status, "defects": []},
            "lesson_structure": {"status": "PASS", "passed": True, "findings": []},
        },
    )

    assert report[failed_check]["pass"] is False
    assert report["_pass"] is False
