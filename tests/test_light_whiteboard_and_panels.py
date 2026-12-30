"""Tests for light_whiteboard theme and deterministic notebook visual panels."""

from __future__ import annotations

from vlp.config import Project
from vlp.render.asset_plan import render_plan_diagram
from vlp.render.layouts import Ctx
from vlp.render.text import FontBook
from vlp.render.theme import make_theme


def _make_ctx() -> Ctx:
    style = Project.find().style()
    book = FontBook(style, "chai_hybrid")
    th = make_theme("light_whiteboard", book, 1280, 720)
    return Ctx(th, {})


def test_light_whiteboard_theme_registers_and_draws_grid_canvas() -> None:
    ctx = _make_ctx()
    assert ctx.theme.name == "light_whiteboard"
    assert ctx.theme.mode == "light"
    canvas = ctx.theme.canvas(1280, 720)
    assert canvas.size == (1280, 720)
    assert canvas.getpixel((0, 0)) != canvas.getpixel((12, 12))  # grid line vs paper


def test_notebook_panels_render_diff_table_hero_and_corner_grid() -> None:
    ctx = _make_ctx()

    diff = render_plan_diagram(
        {
            "render_spec": {
                "kind": "diff_table",
                "title": "फरकाचा तक्ता",
                "terms": ["150", "125", "102", "81", "62", "?"],
                "diffs": ["-25", "-23", "-21", "-19", "-17"],
                "caption": "क्रमवार विषम संख्यांची वजाबाकी",
            }
        },
        720,
        420,
        ctx,
    )
    assert diff is not None and diff.size == (720, 420)

    hero = render_plan_diagram(
        {
            "render_spec": {
                "kind": "answer_hero",
                "title": "अचूक उत्तर",
                "expression": "62 − 17 =",
                "answer": "45",
                "caption": "पुढील पद",
            }
        },
        640,
        420,
        ctx,
    )
    assert hero is not None and hero.size == (640, 420)

    grid = render_plan_diagram(
        {
            "render_spec": {
                "kind": "corner_grid",
                "title": "गुणाकार १८ येणाऱ्या जोड्या",
                "items": ["2 × 9", "9 × 2", "3 × 6", "6 × 3"],
                "center": "18 =",
            }
        },
        640,
        420,
        ctx,
    )
    assert grid is not None and grid.size == (640, 420)

    chapter = render_plan_diagram(
        {
            "render_spec": {
                "kind": "chapter_divider",
                "number": 2,
                "title": "पुढचे पद शोधणे",
                "subtitle": "सराव प्रश्न १",
            }
        },
        720,
        360,
        ctx,
    )
    assert chapter is not None and chapter.size == (720, 360)

    agenda = render_plan_diagram(
        {
            "render_spec": {
                "kind": "agenda_tips",
                "title": "आजच्या सत्राचा आढावा",
                "layout": "grid",
                "items": [
                    {"icon": "lightbulb", "text": "संकल्पना आणि नियम"},
                    {"icon": "target", "text": "पुढचे पद शोधणे"},
                    {"icon": "warning_shield", "text": "चुकीचे पद ओळखणे"},
                    {"icon": "magnifier", "text": "अंकांच्या जोड्या"},
                    {"icon": "trophy_star", "text": "वेटेज आणि टिप्स"},
                ],
            }
        },
        760,
        420,
        ctx,
    )
    assert agenda is not None and agenda.size == (760, 420)
