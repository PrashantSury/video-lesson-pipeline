"""Slide renderer reads slide["visual_asset_plan"]: textbook crop pasting and code-diagram switching."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from PIL import Image

from vlp.config import DEFAULT_STYLE
from vlp.lessons.exam_lesson import build_syllabus_concept_lesson
from vlp.lessons.lesson import Lesson
from vlp.render.compositor import Compositor


def _template(title: str = "Fractions") -> dict[str, Any]:
    return {
        "id": "st-x",
        "title": title,
        "concept": {
            "heading": f"{title} - Concept",
            "points": ["Identify the core rule first.", "Check every option carefully."],
            "explanation": "Break the problem into small verified steps before picking an answer.",
        },
        "examples": {
            "heading": "Examples",
            "items": ["Case A -> Step 1", "Case B -> Step 2"],
            "explanation": "Both worked examples apply the same core rule clearly.",
        },
        "common_mistake": {
            "heading": "Common Mistake",
            "points": ["Skipping the verification step."],
            "explanation": "Learners often jump to a familiar option without verifying the rule.",
        },
        "mcqs": [{
            "q": f"Choose the verified answer for {title}.",
            "options": ["Option A", "Option B", "Option C", "Option D"],
            "answer": 2, "answer_verified": True, "verified_by": "teacher", "paper_ref": "SYNTH-2026",
            "method": "Test each option against the core rule.",
            "why_right": "Option B matches the verified rule directly.",
            "why_wrong": {"1": "Option A breaks the rule.", "3": "Option C is unrelated.",
                          "4": "Option D reverses the rule."},
        }],
    }


def _lesson(tmp_path: Path, template: dict[str, Any], subject: str, title: str) -> tuple[Lesson, dict[str, Any]]:
    row = {"id": "1.1", "topic": subject, "objective": title, "unit_weight": 25.0}
    data = build_syllabus_concept_lesson(
        template, syllabus_row=row, source_inventory=[{"kind": "syllabus", "status": "FOUND"}],
        language="en", subject=subject,
    )
    path = tmp_path / "lesson.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return Lesson.load(path), data


def _names(lesson: Lesson, data: dict[str, Any], sid: str) -> list[str]:
    idx = next(i for i, s in enumerate(data["slides"]) if s["id"] == sid)
    comp = Compositor(lesson, copy.deepcopy(DEFAULT_STYLE), "chai_hybrid")
    built = comp.build_slide(idx, {"start": 0.0, "end": 10.0, "cues": {}, "timers": [], "segs": []})
    return [el.name for el in built.elements]


def _crop(**over: Any) -> dict[str, Any]:
    base = {"asset_id": "crop-1", "source_id": "textbook.pdf", "page": 12, "state": "cropped",
            "verified": True, "rights_status": "permitted", "section_id": "concept"}
    base.update(over)
    return base


def test_renderer_pastes_verified_textbook_crop_from_assets_folder(tmp_path: Path) -> None:
    t = _template("Plant Parts")
    t["textbook_crops"] = [_crop()]
    lesson, data = _lesson(tmp_path, t, "science", "Plant Parts")
    assert data["slides"][0]["visual_asset_plan"]["selected_source"] == "textbook_crop"
    assets = tmp_path / "lesson.assets"
    assets.mkdir()
    Image.new("RGB", (640, 400), (40, 160, 90)).save(assets / "crop-1.png")
    names = _names(lesson, data, "s01-concept")
    assert "vap-textbook-crop" in names
    assert "v2-callout" not in names


def test_renderer_pastes_crop_from_explicit_relative_path(tmp_path: Path) -> None:
    (tmp_path / "crops").mkdir()
    Image.new("RGB", (300, 500), (200, 80, 40)).save(tmp_path / "crops" / "leaf.png")
    t = _template("Plant Parts")
    t["textbook_crops"] = [_crop(image_path="crops/leaf.png")]
    lesson, data = _lesson(tmp_path, t, "science", "Plant Parts")
    assert data["slides"][0]["visual_asset_plan"]["crop"]["image_path"] == "crops/leaf.png"
    assert "vap-textbook-crop" in _names(lesson, data, "s01-concept")


def test_missing_or_unreadable_crop_falls_back_to_contextual_layout(tmp_path: Path) -> None:
    t = _template("Plant Parts")
    t["textbook_crops"] = [_crop()]
    lesson, data = _lesson(tmp_path, t, "science", "Plant Parts")
    names = _names(lesson, data, "s01-concept")
    assert "vap-textbook-crop" not in names
    assets = tmp_path / "lesson.assets"
    assets.mkdir()
    (assets / "crop-1.png").write_bytes(b"not an image")
    assert "vap-textbook-crop" not in _names(lesson, data, "s01-concept")


def test_renderer_switches_to_code_diagram_from_plan_only(tmp_path: Path) -> None:
    t = _template("Fractions")
    t["concept"]["diagram"] = {"kind": "fraction_bar", "params": {"numerator": 3, "denominator": 4}}
    lesson, data = _lesson(tmp_path, t, "mathematics", "Fractions")
    slide = data["slides"][0]
    assert slide["visual_asset_plan"]["selected_source"] == "code_diagram"
    # Simulate a lesson where only the plan (not visual_intent.diagram_spec) carries the diagram.
    slide.get("visual_intent", {}).pop("diagram_spec", None)
    lesson.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    lesson = Lesson.load(lesson.path)
    names = _names(lesson, data, "s01-concept")
    assert "vap-code-diagram" in names or "v2-diagram" in names


def test_renderer_draws_geometry_and_cycle_diagrams_from_plan(tmp_path: Path) -> None:
    from vlp.render.asset_plan import diagram_spec_from_plan, render_plan_diagram
    from vlp.render.compositor import Compositor as _C

    for kind, params in (("geometry_figure", {"shape": "triangle"}),
                         ("science_cycle", {"stages": [{"name": "Evaporation"}, {"name": "Condensation"}, {"name": "Rain"}]})):
        t = _template("Diagrams")
        t["concept"]["diagram"] = {"kind": kind, "params": params}
        lesson, data = _lesson(tmp_path, t, "science", "Diagrams")
        plan = data["slides"][0]["visual_asset_plan"]
        assert plan["selected_source"] == "code_diagram"
        spec = diagram_spec_from_plan(plan)
        assert spec is not None
        comp = _C(lesson, copy.deepcopy(DEFAULT_STYLE), "chai_hybrid")
        img = render_plan_diagram(plan, 600, 600, comp.ctx)
        assert img is not None and img.size == (600, 600)
        names = _names(lesson, data, "s01-concept")
        assert "vap-code-diagram" in names or "v2-diagram" in names


def test_contextual_plan_leaves_layout_unchanged(tmp_path: Path) -> None:
    lesson, data = _lesson(tmp_path, _template("Fractions"), "mathematics", "Fractions")
    for s in data["slides"]:
        plan = s.get("visual_asset_plan") or {}
        if plan.get("selected_source") == "contextual_layout":
            names = _names(lesson, data, s["id"])
            assert not any(n.startswith("vap-") for n in names)


def test_asset_plan_reflows_to_bottom_band_when_right_panel_overlaps() -> None:
    from PIL import Image

    from vlp.render.asset_plan import _choose_visual_box
    from vlp.render.layouts import Element

    wide = Image.new("RGBA", (1400, 180), (255, 255, 255, 255))
    elements = [Element("wide-text", None, 100.0, 280.0, lambda _v: wide)]
    box = _choose_visual_box(elements, 1720.0, 1080.0, 100.0)
    assert box is not None
    _bx, by, bw, bh = box
    assert by >= 280.0 + 180.0
    assert by + bh <= 1080.0 - 92.0
    assert bw >= 360.0 and bh >= 220.0

    tall = Image.new("RGBA", (1400, 620), (255, 255, 255, 255))
    crowded = [Element("tall-text", None, 100.0, 280.0, lambda _v: tall)]
    assert _choose_visual_box(crowded, 1720.0, 1080.0, 100.0) is None
