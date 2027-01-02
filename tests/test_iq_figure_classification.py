"""Focused regressions for IQ/geometry figure classification prep, routing, rendering, and QA."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from vlp.config import DEFAULT_STYLE
from vlp.lessons.lesson_prep import refine_objective
from vlp.qa.educational_qa import check_mandatory_diagram_coverage
from vlp.render.text import FontBook, RenderReport
from vlp.render.theme import make_theme
from vlp.render.v2_layouts import draw_diagram_panel
from vlp.subject_strategies.iq import solve_classification
from vlp.visuals.visual_asset_router import (
    SOURCE_CODE_DIAGRAM,
    apply_visual_asset_selection,
    build_code_diagram,
    pillow_render_spec,
)


def test_solve_classification_handles_geometric_properties() -> None:
    sol_mr = solve_classification("त्रिकोण, चौकोन, पंचकोन, वर्तुळ")
    assert sol_mr.solved
    assert sol_mr.answer == "वर्तुळ"
    assert "geometry_boundary" in sol_mr.rule
    assert len(sol_mr.steps) == 4

    sol_en = solve_classification("square, rectangle, triangle, quadrilateral")
    assert sol_en.solved
    assert sol_en.answer == "triangle"
    assert sol_en.rule in {"geometry_sides!=3", "geometry_corners!=3"}


def test_refine_objective_builds_multi_figure_diagrams() -> None:
    record = {
        "syllabus_row": {"objective": "वर्गीकरण — आकृत्या"},
        "concept_family": "classification_odd_one_out",
        "field_statuses": {
            "concept.points": "NEEDS_REVIEW",
            "concept.explanation": "NEEDS_REVIEW",
            "examples.items": "NEEDS_REVIEW",
            "examples.explanation": "NEEDS_REVIEW",
            "common_mistake.points": "NEEDS_REVIEW",
            "common_mistake.explanation": "NEEDS_REVIEW",
        },
        "template": {
            "concept": {},
            "examples": {},
            "common_mistake": {},
        },
    }
    refine_objective(record, "intelligence", "mr")
    tpl = record["template"]
    for sec in ("concept", "examples", "common_mistake", "practice"):
        diag = tpl[sec].get("diagram")
        assert isinstance(diag, dict)
        assert diag["kind"] == "figure_group"
        assert len(diag["params"]["figures"]) >= 3


def test_router_retains_geometry_figure_and_figure_group_without_concept_flow() -> None:
    # Single geometry_figure must NOT drop to None or degrade to concept_flow
    norm, rspec, err = build_code_diagram(
        {"kind": "geometry_figure", "title": "त्रिकोण • ३ बाजू", "params": {"shape": "triangle"}},
        subject="intelligence",
        language="mr",
        fallback_title="त्रिकोण",
    )
    assert err == ""
    assert norm is not None
    assert rspec is not None
    assert rspec["kind"] == "geometry_figure"
    assert rspec["shape"] == "triangle"

    # Multi-figure figure_group routes natively
    fg_spec = pillow_render_spec(
        "figure_group",
        {
            "figures": [
                {"shape": "square", "label": "चौरस", "meta": "४ बाजू"},
                {"shape": "triangle", "label": "त्रिकोण", "meta": "३ बाजू", "odd": True},
            ],
            "odd_index": 1,
        },
        "तुलना",
        "mr",
        [],
    )
    assert fg_spec is not None
    assert fg_spec["kind"] == "figure_group"
    assert len(fg_spec["figures"]) == 2

    # apply_visual_asset_selection attaches figure_group on concept when shapes appear
    slides = [
        {"id": "s01-concept", "kind": "text", "stage": "concept", "visual_intent": {"layout_family": "split_callout"}}
    ]
    apply_visual_asset_selection(
        slides,
        template={
            "concept": {"points": ["त्रिकोण, चौकोन आणि वर्तुळ यांची तुलना करा."]},
            "mcqs": [{"q": "वेगळी आकृती?", "options": ["त्रिकोण", "चौकोन", "पंचकोन", "वर्तुळ"]}],
        },
        subject="intelligence",
        language="mr",
        concept_family="classification_odd_one_out",
    )
    plan = slides[0]["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CODE_DIAGRAM
    assert plan["render_spec"]["kind"] == "figure_group"


def test_draw_diagram_panel_renders_figure_group_and_geometry_figure(tmp_path: Path) -> None:
    report = RenderReport()
    book = FontBook(DEFAULT_STYLE, "chai_light", report)
    theme = make_theme("chai_light", book, 1920, 1080)
    ctx = SimpleNamespace(theme=theme, book=book)

    fg_img = draw_diagram_panel(
        {
            "kind": "figure_group",
            "title": "आकृत्यांची तुलना • बाजू व कोपरे",
            "language": "mr",
            "figures": [
                {"shape": "triangle", "label": "त्रिकोण", "meta": "३ बाजू · ३ कोपरे"},
                {"shape": "square", "label": "चौरस", "meta": "४ बाजू · ४ कोपरे"},
                {"shape": "pentagon", "label": "पंचकोन", "meta": "५ बाजू · ५ कोपरे"},
                {"shape": "circle", "label": "वर्तुळ", "meta": "० बाजू · वक्र", "odd": True},
            ],
            "odd_index": 3,
            "caption": "वर्तुळाला बाजू व कोपरे नाहीत — वेगळी आकृती",
        },
        620,
        520,
        ctx,
    )
    assert fg_img.size == (620, 520)
    assert fg_img.getbbox() is not None
    fg_img.save(tmp_path / "figure_group.png")

    geo_img = draw_diagram_panel(
        {
            "kind": "geometry_figure",
            "title": "षट्कोन",
            "shape": "hexagon",
            "label": "षट्कोन",
            "meta": "६ सरळ बाजू · ६ कोपरे",
        },
        480,
        420,
        ctx,
    )
    assert geo_img.size == (480, 420)
    assert geo_img.getbbox() is not None
    assert report.missing_glyphs == {}


def test_check_mandatory_diagram_coverage_rejects_generic_concept_flow() -> None:
    lesson_generic = {
        "title": "आकृत्या",
        "meta": {"visual_asset_plan": {"concept_family": "classification_odd_one_out"}},
        "slides": [
            {
                "id": "s02-examples",
                "visual_asset_plan": {"selected_source": "code_diagram", "render_spec": {"kind": "concept_flow"}},
                "visual_intent": {"diagram_spec": {"kind": "concept_flow"}},
            }
        ],
    }
    findings = check_mandatory_diagram_coverage(lesson_generic)
    assert len(findings) == 1
    assert findings[0].code == "missing_required_diagram"
    assert findings[0].severity == "blocking"

    lesson_real = {
        "title": "आकृत्या",
        "meta": {"visual_asset_plan": {"concept_family": "classification_odd_one_out"}},
        "slides": [
            {
                "id": "s02-examples",
                "visual_asset_plan": {"selected_source": "code_diagram", "render_spec": {"kind": "figure_group"}},
                "visual_intent": {"diagram_spec": {"kind": "figure_group"}},
            }
        ],
    }
    assert check_mandatory_diagram_coverage(lesson_real) == []
