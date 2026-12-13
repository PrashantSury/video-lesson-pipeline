from copy import copy

import pytest
from PIL import Image, ImageDraw

from vlp.lesson import Lesson, validate
from vlp.render.compositor import Compositor
from vlp.render.figure_layout import figure_layout
from vlp.render.layouts import Ctx, build
from vlp.render.theme import theme_names


def scene(project, size=(1200, 300), theme="cards", **fields):
    path = project.series("example").lesson_path("ex01")
    folder = path.with_suffix(".assets")
    folder.mkdir(exist_ok=True)
    image = Image.new("RGBA", size, "white")
    ImageDraw.Draw(image).line((0, 0, *size), fill=(120, 30, 50, 160), width=5)
    image.save(folder / "demo.png")
    slide = dict(kind="text", heading="Read", figure="demo.png", say=["Read."], body=["Caption"])
    slide.update(fields)
    lesson = Lesson(
        path,
        dict(
            id="demo",
            title="Demo",
            language="en",
            youtube={"title": "Demo"},
            slides=[slide],
            header={"primary": "Lesson", "footer": "Page"},
        ),
    )
    return Compositor(lesson, project.style(), theme)


def timing(**cues):
    return dict(start=0, end=10, timers=[], cues=cues)


@pytest.mark.parametrize("size", [(2211, 630), (601, 2100), (123, 87)])
def test_left_pixels(project, size):
    comp = scene(project, size)
    slide = comp.lesson.slides[0]
    built = comp.build_slide(0, timing())
    th = copy(comp.theme)
    split = th.X0 + round((th.X1 - th.X0) * 0.45)
    panel = Image.new("RGBA", (split - th.X0 - 18, comp.H - 95 - 245), "#F8FAFC")
    ImageDraw.Draw(panel).rounded_rectangle((0, 0, panel.width - 1, panel.height - 1), radius=14, outline="#CBD5E1", width=2)
    with Image.open(comp.lesson.figure_path(slide)) as src:
        old = src.convert("RGBA")
    old.thumbnail((panel.width - 32, panel.height - 32), Image.Resampling.LANCZOS)
    panel.alpha_composite(old, ((panel.width - old.width) // 2, (panel.height - old.height) // 2))
    expected = built.background.copy()
    expected.paste(panel, (th.X0, 245), panel)
    th.X0 = split + 18
    for el in build(slide, Ctx(th, {})):
        expected.paste(el.image(0), (int(el.x), int(el.y)), el.image(0))
    assert comp.frame(built, 1).tobytes() == expected.tobytes()


def errors(comp):
    return validate(comp.lesson, comp.style["speech_rules"], comp.style["voices"], comp.style)


@pytest.mark.parametrize("theme", theme_names())
def test_full(project, theme):
    comp = scene(project, theme=theme, figure_layout="full")
    assert not errors(comp)
    built = comp.build_slide(0, timing(b1=2))
    panel, heading, caption = built.elements
    assert heading.y >= 144 and heading.y + heading.image(0).height <= panel.y
    assert panel.y + panel.image(0).height <= caption.y
    assert caption.y + caption.image(0).height <= comp.H - 95
    assert not comp.report.overflow
    assert (
        comp.frame(built, 1).crop((0, int(caption.y), comp.W, comp.H)).tobytes()
        != comp.frame(built, 2).crop((0, int(caption.y), comp.W, comp.H)).tobytes()
    )
    for size in [(1000, 2900), (2900, 600), (50, 41)]:
        box, png = figure_layout("text", "full", (comp.W, comp.H), built.theme, size)
        assert box.width == built.theme.X1 - built.theme.X0 and box.height > panel.image(0).height
        assert png.width <= size[0] and png.height <= size[1]
        assert abs(png.width - png.height * size[0] / size[1]) <= max(1, size[0] / size[1])
        assert abs(2 * (png.x - box.x) + png.width - box.width) <= 1 and abs(2 * (png.y - box.y) + png.height - box.height) <= 1
        assert png.x >= box.x + 16 and png.y >= box.y + 16
        if size[0] == 50:
            assert png.size == size


def test_caption(project):
    comp = scene(project, figure_layout="full", body=[])
    assert not errors(comp) and len(comp.build_slide(0, timing()).elements) == 2
    slide = comp.lesson.slides[0]
    for bad in (dict(body=["a", "b"]), dict(kind="mcq"), dict(layout="question"), dict(figure_layout="unknown")):
        comp.lesson.data["slides"] = [dict(slide, **bad)]
        assert any("figure_layout" in e for e in errors(comp))
    comp.lesson.data["slides"] = [dict(slide, body=["Very wide " * 100])]
    comp.build_slide(0, timing())
    assert any(o["where"] == "figure caption" for o in comp.report.overflow)


def test_caption_measured_boundary(project):
    comp = scene(project, figure_layout="full")
    font = comp.book.get(comp.book.min_size)
    width = comp.theme.X1 - comp.theme.X0 - 40
    n = int(width / font.length("W"))
    while font.length("W" * n) > width:
        n -= 1
    while font.length("W" * (n + 1)) <= width:
        n += 1
    for extra in (0, 1):
        comp.lesson.slides[0]["body"] = ["W" * (n + extra)]
        comp.build_slide(0, timing())
        assert bool(comp.report.overflow) == bool(extra)
