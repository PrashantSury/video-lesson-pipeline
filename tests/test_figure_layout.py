from copy import copy

import pytest
from PIL import Image, ImageDraw

from vlp.lesson import Lesson
from vlp.render.compositor import Compositor
from vlp.render.layouts import Ctx, build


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
