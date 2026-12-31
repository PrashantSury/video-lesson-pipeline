"""Synthetic, offline regression coverage for late reveals and unsupported reasoning."""
from pathlib import Path

import pytest

from vlp.ai import ai_enhancer, ollama_explainer
from vlp.config import Project
from vlp.delivery import chunks
from vlp.lessons import exam_lesson
from vlp.lessons.lesson import Lesson
from vlp.qa.educational_qa import check_lesson_structure_and_explanations
from vlp.render.compositor import Compositor, resolve_sync_words
from vlp.render.layouts import Element


def test_noninitial_chunk_word_times_and_fallback():
    segment = {"text": "day night", "t0": 24, "t1": 27,
               "words": [{"word": "day", "t0": 24.2, "t1": 24.6}, {"word": "night", "t0": 26, "t1": 26.5}]}
    local = chunks.local_segment(segment, 23)
    cues = {"b1": 1, "b2": 4, "b3": 12}
    elements = [Element("b1", "b1", 0, 0, lambda _: None, sync_words=("day", "night")),
                Element("b2", "b2", 0, 0, lambda _: None, sync_words=("near", "far"))]
    resolve_sync_words(elements, cues, {"segs": [local]})
    assert (cues["_sync:b1"], cues["_sync:b1:r"], cues["_sync:b2"]) == (1, 3, 4)
    assert local["words"][0]["t0"] == 1.2
    assert segment["words"][0]["t0"] == 24.2


def question(name, place):
    return {"q": f"Where did {name} go?", "options": [place, "School", "Market", "Home"], "answer": 1,
            "supporting_passage": f"{name} went to the {place}. The sun was shining.",
            "paper_ref": "synthetic", "answer_verification": {"status": "human_verified", "verified_by": "fixture"},
            "method": "Find the destination.", "why_right": f"The destination was the {place}.",
            "why_wrong": {str(i): "This destination was not mentioned." for i in (2, 3, 4)}}


def template():
    return {"concept": {"points": ["Find a clue."], "explanation": "Look for the place."},
            "examples": {"items": ["Ada went to the park."], "explanation": "The park is a place."},
            "common_mistake": {"points": ["Guessing"], "explanation": "Read first."},
            "mcqs": [question("Ada", "park"), question("Tom", "lake")]}


def test_question_specific_prompt_and_negative_intent():
    data = template()
    data["mcqs"][1]["q"] = "Where did Tom NOT go?"
    prompt = ollama_explainer.build_prompt(data, [{"field": "mcqs.1.method", "mcq": 1}], "en")
    assert "Tom went to the lake" in prompt and '"negative_stem": true' in prompt
    assert "Ada went to the park. The sun" not in prompt
    sec_prompt = ollama_explainer.build_prompt(data, [{"field": "examples.items", "section": "examples", "key": "items"}], "en")
    assert "Ada went to the park. The sun" in sec_prompt
    # AI auto-drafts evidence_sentences when deterministic keyword matching finds nothing,
    # and rejects any quote that is not verbatim in the passage.
    syn_data = template()
    syn_data["mcqs"][0]["q"] = "Choose synonym:"
    syn_data["mcqs"][0]["options"] = ["Warm", "Cold", "Dark", "Late"]
    syn_slots = ollama_explainer.find_missing_explanations(syn_data)
    assert any(s["field"] == "mcqs.0.evidence_sentences" for s in syn_slots)
    ev_slot = {"mcq": 0, "key": "evidence_sentences", "is_list": True}
    assert not ollama_explainer._set_slot(syn_data, ev_slot, ["Invented sentence."])
    assert ollama_explainer._set_slot(syn_data, ev_slot, ["The sun was shining."])
    assert syn_data["mcqs"][0]["evidence_sentences"] == ["The sun was shining."]
    data["mcqs"][1]["why_right"] = "MISSING"
    assert not ollama_explainer._set_slot(data, {"mcq": 1, "key": "why_right"}, "The lake is correct.")
    assert data["mcqs"][1]["why_right"] == "MISSING"


def test_teacher_override_keeps_only_unambiguous_source():
    from vlp.sources.reading_evidence import material, retain_reading

    prepared = question("Tom", "park")
    teacher = {**prepared, "method": "Teacher's own explanation."}
    teacher.pop("supporting_passage")
    retain_reading(teacher, [prepared, {**prepared, "supporting_passage": "Unrelated."}])
    assert not material(teacher)[1]
    retain_reading(teacher, [prepared])
    assert material(teacher)[1] == prepared["supporting_passage"]
    assert teacher["method"] == "Teacher's own explanation."


def test_two_sources_render_in_order_and_qa_detects_corruption(tmp_path):
    data = exam_lesson.build_syllabus_concept_lesson(
        template(), syllabus_row={"id": "1.1", "objective": "Passage comprehension",
                                  "concept_family": "comprehension_passage", "unit_weight": 24},
        source_inventory=[], language="en", subject="english")
    scenes = [s for s in data["slides"] if s["stage"] in {"source_material", "mcq"}]
    assert [s["stage"] for s in scenes] == ["source_material", "source_material", "mcq", "mcq"]
    concept = next(i for i, s in enumerate(data["slides"]) if s["stage"] == "concept")
    assert data["slides"][concept + 1:concept + 3] == scenes[:2]
    assert "Ada went to the park." in scenes[0]["body"]
    assert "Tom went to the lake." in scenes[1]["body"]
    assert scenes[2]["why_steps"][0]["text"] == "Ada went to the park."
    assert scenes[3]["why_steps"][0]["text"] == "Tom went to the lake."
    assert not any("evidence" in f.code for f in check_lesson_structure_and_explanations(data))
    data.setdefault("labels", {}).setdefault("kinds", {})
    lesson = Lesson(tmp_path / "synthetic.json", data)
    compositor = Compositor(lesson, Project.find().style(), "chai_hybrid")
    slide = compositor.build_slide(data["slides"].index(scenes[2]), {
        "start": 0, "end": 10, "cues": {"q": 0, "ans": 2, "evidence1": 3, "method": 6}, "timers": []})
    evidence = compositor.frame(slide, 4).crop((150, 865, 1750, 990))
    method = compositor.frame(slide, 7).crop((150, 865, 1750, 990))
    assert evidence.tobytes() != method.tobytes()
    scenes[3]["why_steps"][0]["text"] = "Ada went to the park."
    scenes[3]["options"][2] += " २ %६> ४४६: ४४६)"
    scenes[3]["q"] = "Which is incorrect?"
    codes = {f.code for f in check_lesson_structure_and_explanations(data) if f.severity == "blocking"}
    assert {"ocr_artifact_detected", "missing_visible_evidence", "unexplained_negative_selection"} <= codes


@pytest.mark.parametrize("style", ["auto", "whiteboard"])
def test_local_plan_preserves_selected_style(style, tmp_path: Path, monkeypatch):
    record = {"canonical_subject": "english", "concept_family": "comprehension_passage",
              "template": {**template(), "teaching_style": style}}
    monkeypatch.setattr(ai_enhancer, "_resolve_provider_and_model", lambda *a: ("ollama", "test", ""))
    monkeypatch.setattr(ollama_explainer, "draft_missing_explanations", lambda *a, **kw: {
        "ok": True, "lesson": record, "filled_fields": ["examples.items"]})
    monkeypatch.setattr(ai_enhancer, "recommend_pedagogy_and_visuals", lambda **kw: {
        "ok": True, "recommendations": {"teaching_style": "storytelling"}})
    result = ai_enhancer.draft_missing_lesson_explanations(
        record, objective_id="test", source_digest="fixture", language="en", teaching_style=style,
        authoring_mode="local_hybrid", model="test", cache_dir=tmp_path)
    assert result["lesson_data"]["template"]["teaching_style"] == ("storytelling" if style == "auto" else style)


def test_reviewed_evidence_is_bound_to_current_source():
    from vlp.dashboard.prep_workspace import normalize_edit_keys
    from vlp.lessons.lesson_prep import _preserve_teacher_mcqs
    from vlp.sources.reading_evidence import excerpts

    old = question("Ana", "park")
    quotes = ["Ana went to the park."]
    edits = normalize_edit_keys({"mcqs[1].evidence_sentences": quotes})
    old["evidence_sentences"] = edits["mcqs.0.evidence_sentences"]
    assert excerpts(old["supporting_passage"], old) == quotes
    assert excerpts(old["supporting_passage"], {"evidence_sentences": [*quotes, "Invented."]}) == []
    statuses = {"mcqs.0.evidence_sentences": "TEACHER_REVIEWED", "mcqs.0.why_right": "TEACHER_REVIEWED"}
    current = question("Ana", "park")
    current["supporting_passage"] = "Ana stayed at home."
    updated = {}
    _preserve_teacher_mcqs({"mcqs": [current]}, updated, [old], statuses, sources_changed=True)
    assert "evidence_sentences" not in current
    assert updated["mcqs.0.why_right"] == "NEEDS_REVIEW"


@pytest.mark.parametrize(("subject", "family", "title", "example"), [
    ("marathi", "comprehension_passage", "उतारा आकलन", "झाडावर पक्षी बसला होता."),
    ("marathi", "comprehension_poetry", "कविता आकलन", "चंद्र आला आकाशात"),
    ("marathi", "antonyms", "विरुद्धार्थी शब्द", "दिवस × रात्र"),
    ("english", "grammar", "Action words", "Sam runs."),
    ("mathematics", "arithmetic", "Addition", "Three plus two equals five."),
    ("iq", "series", "Number pattern", "Two, four, six, eight."),
])
def test_six_families_render_visible_content(subject, family, title, example, tmp_path):
    from vlp.render.icons import reading_icons

    tpl = template()
    tpl["examples"]["items"] = [example]
    tpl["examples"]["explanation"] = example
    tpl["mcqs"] = tpl["mcqs"][:1]
    reading = family.startswith("comprehension")
    tpl["mcqs"][0].pop("supporting_passage")
    if reading:
        tpl["poem" if family.endswith("poetry") else "passage"] = example
        assert reading_icons(example)
    data = exam_lesson.build_syllabus_concept_lesson(
        tpl, syllabus_row={"id": "1.1", "objective": title, "concept_family": family, "unit_weight": 24},
        source_inventory=[], language="mr" if subject == "marathi" else "en", subject=subject)
    stage = "source_material" if reading else "examples"
    idx = next(i for i, slide in enumerate(data["slides"]) if slide.get("stage") == stage)
    data.setdefault("labels", {}).setdefault("kinds", {})
    compositor = Compositor(Lesson(tmp_path / "fixture.json", data), Project.find().style(), "chai_hybrid")
    timing = {"start": 0, "end": 6, "cues": {"b1": 0}, "timers": [],
              "segs": [{"text": example, "t0": 0, "t1": 3}]}
    scene = compositor.build_slide(idx, timing)
    frame = compositor.frame(scene, 4).crop((145, 290, 1750, 930)).convert("L")
    low, high = frame.getextrema()
    assert high - low > 70
    assert not compositor.report.overflow
