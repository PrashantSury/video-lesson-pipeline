"""Tests for VLP 2.0 production pipeline wiring (Sprint 14 content + Sprint 15 layouts + Devanagari fix + Rebuild)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from vlp import textbook, v2_adapter
from vlp.config import DEFAULT_STYLE
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.lesson import Lesson, validate
from vlp.render.compositor import Compositor
from vlp.render.text import FontBook, RenderReport, sanitize_display_text, wrap


def _sample_marathi_lesson() -> tuple[dict, object]:
    story_line = textbook.repair_text("हळूहळू जंगलातील झाडे बहरली. त्यांचा घमघमा   ाट पसरला.")
    lesson = {
        "id": "ep01",
        "title": "डोंगरदादा",
        "schema_version": 2,
        "language": "mr",
        "youtube": {"title": "डोंगरदादा", "description": "डोंगरदादा पाठ"},
        "header": {"primary": "MSCE शिष्यवृत्ती", "secondary": "मराठी · डोंगरदादा", "footer": "VLP 2.0"},
        "slides": [
            {
                "id": "s01-hook", "kind": "hook", "section_id": "hook",
                "title": "डोंगरदादा", "subtitle": "बालभारती इ. ४ थी", "badge": "शिष्यवृत्ती",
                "say": ["@title डोंगरदादा.", "@badge शिष्यवृत्ती."],
            },
            {
                "id": "s02-story", "kind": "text", "section_id": "story_or_poem",
                "heading": "जंगलाचा बहर",
                "body": [story_line, "सारे पक्षी वेगाने आले."],
                "say": [f"@b1 {story_line}", "@b2 सारे पक्षी वेगाने आले."],
            },
            {
                "id": "s03-vocab", "kind": "steps", "section_id": "words_and_meanings",
                "heading": "शब्दार्थ",
                "rows": [
                    {"pair": ["घमघमाट", "सगळीकडे सुगंध पसरणे"], "color": "blue"},
                    {"pair": ["थाट", "रुबाब, ऐट"], "color": "orange"},
                    {"pair": ["झुंबड उडणे", "गर्दी होणे"], "color": "green"},
                ],
                "say": ["@r1 घमघमाट म्हणजे सुगंध.", "@r2 थाट म्हणजे रुबाब.", "@r3 झुंबड उडणे म्हणजे गर्दी."],
            },
            {
                "id": "s04-mcq", "kind": "mcq", "section_id": "practice_mcqs",
                "q": "घमघमाट म्हणजे काय?",
                "options": ["सुगंध पसरणे", "अंधार होणे", "पाऊस पडणे", "वारा सुटणे"],
                "answer": 1,
                "say": [
                    "@q घमघमाट म्हणजे काय?", "@o1 सुगंध पसरणे", "@o2 अंधार होणे",
                    "@o3 पाऊस पडणे", "@o4 वारा सुटणे", {"timer": 6}, "@ans बरोबर उत्तर पर्याय एक.",
                ],
            },
            {
                "id": "s05-recap", "kind": "recap", "section_id": "revision",
                "heading": "उजळणी",
                "points": [story_line, "घमघमाट - सगळीकडे सुगंध पसरणे"],
                "say": ["@p1 जुनी ओळ.", "@p2 जुना शब्दार्थ."],
            },
        ],
    }
    outline = SimpleNamespace(
        chapter_title="डोंगरदादा",
        poem=False,
        sections=[
            SimpleNamespace(
                id="story_or_poem",
                items=[SimpleNamespace(id="i1", heading="जंगलाचा बहर", lines=[story_line], source=SimpleNamespace(page=43))],
            )
        ],
    )
    return lesson, outline


def test_devanagari_split_matra_and_cross_script_repair() -> None:
    assert textbook.repair_text("घमघमा   ाट") == "घमघमाट"
    assert textbook.repair_text("थाट\u2009-\u2009रुबाब. घमघमा   ाट") == "थाट - रुबाब. घमघमाट"
    assert textbook.repair_text("घमघम\u09beट") == "घमघमाट"
    assert textbook.repair_text("क   ाट") == "काट"
    assert sanitize_display_text("त्यांचा घमघमा   ाट पसरला.") == "त्यांचा घमघमाट पसरला."


def test_render_wrap_never_detaches_devanagari_matra() -> None:
    book = FontBook(DEFAULT_STYLE, "chai_hybrid")
    font = book.get(40)
    lines = wrap(font, "त्यांचा घमघमा   ाट सगळीकडे पसरला", 420)
    joined = " ".join(lines)
    assert "घमघमाट" in joined
    assert " ा" not in joined


def test_v2_adapter_enriches_metadata_and_eliminates_verbatim_recap(tmp_path: Path) -> None:
    lesson_data, outline = _sample_marathi_lesson()
    original_story = lesson_data["slides"][1]["body"][0]
    v2_adapter.enrich_exam_lesson_v2(
        lesson_data,
        exam="msce-scholarship",
        class_="class-4",
        subject="marathi",
        language="mr",
        outline=outline,  # type: ignore[arg-type]
        canonical_title="डोंगरदादा",
        pdf_checksum="b" * 64,
        depth_profile="standard",
    )
    assert lesson_data["depth_profile"] == "standard"
    assert lesson_data["source_mode"] == "textbook"
    assert len(lesson_data["provenance_digest"]) == 64
    assert lesson_data["meta"]["pipeline_version"] == "v2"

    recap = lesson_data["slides"][-1]
    assert recap["pedagogy_stage"] == "recap"
    assert recap["visual_intent"]["layout_family"] == "takeaway_checklist"
    assert original_story not in recap["points"]
    assert all(len(str(p).split()) <= 10 for p in recap["points"])

    # Must pass deterministic Lesson validation with zero errors
    lesson = Lesson(tmp_path / "lesson.json", lesson_data)
    errors = validate(lesson, DEFAULT_STYLE.get("speech_rules") or {}, DEFAULT_STYLE.get("voices") or {}, DEFAULT_STYLE)
    assert errors == []


@pytest.mark.parametrize("theme_name", ["chai_hybrid", "chalkboard", "editorial_cream"])
def test_v2_layouts_and_all_diagrams_render_cleanly(tmp_path: Path, theme_name: str) -> None:
    lesson_data, outline = _sample_marathi_lesson()
    v2_adapter.enrich_exam_lesson_v2(
        lesson_data,
        exam="msce-scholarship",
        class_="class-4",
        subject="marathi",
        language="mr",
        outline=outline,  # type: ignore[arg-type]
        canonical_title="डोंगरदादा",
        pdf_checksum="c" * 64,
    )
    # Add worked-step slides exercising all 4 Pillow diagram kinds
    for idx, spec in enumerate([
        {"kind": "place_value", "title": "स्थानिक किंमत", "number": 2456, "language": "mr"},
        {"kind": "number_line", "title": "संख्यारेषा", "min": 0, "max": 20, "highlight": [4, 11, 16]},
        {"kind": "fraction_bar", "title": "अपूर्णांक", "numerator": 3, "denominator": 5},
        {"kind": "concept_flow", "title": "पायऱ्या", "nodes": ["वाचन", "समज", "सराव"]},
    ], 1):
        lesson_data["slides"].append({
            "id": f"s9{idx}-diag",
            "kind": "steps",
            "heading": f"उदाहरण {idx}",
            "rows": [{"t": "पायरी एक", "color": "blue"}, {"t": "पायरी दोन", "color": "green"}],
            "pedagogy_stage": "guided_application",
            "visual_intent": {
                "purpose": "worked_steps",
                "layout_family": "worked_steps",
                "stage_label": "सोडवलेले उदाहरण",
                "accent": "green",
                "diagram_spec": spec,
            },
            "say": ["@r1 पायरी एक.", "@r2 पायरी दोन."],
        })

    lesson = Lesson(tmp_path / "v2.json", lesson_data)
    report = RenderReport()
    comp = Compositor(lesson, DEFAULT_STYLE, theme_name, report=report)
    cues = {**{f"r{k}": 0.1 * k for k in range(1, 6)}, **{f"b{k}": 0.1 * k for k in range(1, 6)},
            **{f"p{k}": 0.1 * k for k in range(1, 6)}, "title": 0.1, "badge": 0.2, "q": 0.1,
            "o1": 0.2, "o2": 0.3, "o3": 0.4, "o4": 0.5, "ans": 0.9}
    for i in range(len(lesson.slides)):
        built = comp.build_slide(i, {"start": 0.0, "end": 5.0, "cues": cues, "timers": []})
        im = comp.frame(built, 4.0)
        assert im.size == (1920, 1080)
    assert report.overflow == []
    assert report.missing_glyphs == {}


def test_generation_store_accepts_rebuild_only_for_textbook(tmp_path: Path) -> None:
    store = GenerationStore(tmp_path / "gen.db")
    job = store.create("marathi-4", ["lesson-01"], "textbook", "rebuild")
    assert job["action"] == "rebuild"
    assert job["provider"] == "textbook"
    with pytest.raises(ValueError):
        store.create("marathi-4", ["lesson-01"], "template", "rebuild")
