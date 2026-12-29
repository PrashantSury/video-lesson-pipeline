from copy import copy

import pytest
from PIL import Image, ImageDraw

from vlp.lessons.lesson import Lesson, validate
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
    assert "does not fit" in str(errors(comp))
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


MARKS = [
    dict(cue="l1", box=[0, 0, 0.5, 0.4], opacity=0.4),
    dict(cue="l1", box=[0.6, 0, 1, 0.4], style="outline"),
    dict(cue="l2", box=[0, 0.6, 1, 1], style="underline"),
]
SAY = ["@l1 First.", {"cue": "l2", "text": "Next."}]


@pytest.mark.parametrize("theme", theme_names())
def test_marks(project, theme):
    from PIL import ImageChops

    comp = scene(project, (3200, 800), theme, body=[], figure_layout="full", figure_marks=MARKS, say=SAY)
    assert not errors(comp)
    built = comp.build_slide(0, timing(l1=1, l2=2))
    rect = figure_layout("text", "full", (comp.W, comp.H), built.theme, (3200, 800)).image
    x, y, w, h = rect
    before = comp.frame(built, 0.99)
    assert before.tobytes() == comp.frame(comp.build_slide(0, timing()), 3).tobytes()
    first = comp.frame(built, 1)
    second = comp.frame(built, 2)

    def diff(frame):
        return ImageChops.difference(before.convert("RGB"), frame.convert("RGB"))

    assert diff(first).getbbox() == (x, y, x + w, y + round(h * 0.4))
    assert first.getpixel((x + 5, y + 20)) != before.getpixel((x + 5, y + 20))
    assert first.getpixel((x + w - 20, y + 20)) == before.getpixel((x + w - 20, y + 20))
    assert first.getpixel((x + w - 1, y + 20)) != before.getpixel((x + w - 1, y + 20))
    a, b, c, d = diff(second).getbbox()
    assert (a, c, d) == (x, x + w, y + h) and b >= y + h - 6
    assert second.tobytes() == comp.frame(built, 4).tobytes()
    comp.lesson.slides[0]["figure_mark_mode"] = "accumulate"
    both = comp.frame(comp.build_slide(0, timing(l1=1, l2=2)), 2)
    assert diff(both).getbbox() == (x, y, x + w, y + h)


def test_line_mark(project):
    from vlp.util import atomic_write_json, sha256_file

    comp = scene(project, (100, 100), figure_marks=[dict(cue="l1", line="line-01")], say=SAY[:1])
    slide = comp.lesson.slides[0]
    path = comp.lesson.figure_path(slide)
    assert "provenance" in str(errors(comp))
    info = dict(png_sha256=sha256_file(path), lines=[dict(id="line-01", box=[0.25, 0.5, 0.75, 1])])
    side = path.with_suffix(".provenance.json")
    atomic_write_json(side, info)
    assert not errors(comp)
    built = comp.build_slide(0, timing(l1=1))
    rect = figure_layout("text", "left", (comp.W, comp.H), built.theme, (100, 100)).image
    assert (built.elements[1].x, built.elements[1].y) == (rect.x + 25, rect.y + 50)
    assert built.elements[1].image(1).size == (50, 50)
    atomic_write_json(side, dict(info, lines=[]))
    assert "unknown line" in str(errors(comp))
    atomic_write_json(side, dict(info, png_sha256="old"))
    assert "png_sha256" in str(errors(comp))


def test_mark_validation(project):
    comp = scene(project, say=SAY)
    slide = comp.lesson.slides[0]
    for invalid in (
        dict(cue="ans"),
        dict(cue="o1"),
        dict(cue="_timers"),
        dict(cue="bad cue"),
        dict(cue="missing"),
        dict(style="other"),
        dict(opacity=1.2),
        dict(line="x"),
        dict(box=[0, 0, 1, 1.1]),
        dict(box=[1, 0, 0, 1]),
        dict(box=[False, 0, 1, 1]),
        dict(box=[0, 0, float("nan"), 1]),
        dict(box=[0, 0, 1, float("inf")]),
    ):
        slide["figure_marks"] = [dict(MARKS[0], **invalid), MARKS[-1]]
        assert "figure_marks" in str(errors(comp))
    slide["figure_marks"] = MARKS
    slide["figure_mark_mode"] = "wrong"
    assert "figure_mark_mode" in str(errors(comp))
    del slide["figure"]
    assert "require a figure" in str(errors(comp))


@pytest.mark.parametrize("kind", ["practice", "mcq", "steps"])
def test_other_kinds(project, kind):
    comp = scene(
        project,
        kind=kind,
        figure_marks=MARKS,
        say=[*SAY, "~2t", "@ans Answer."] if kind != "steps" else SAY,
        options=["One", "Two"],
        q="Which?",
        answer=2,
        rows=[{"t": "One"}],
    )
    assert not errors(comp)
    ts = timing(l1=1, l2=2, ans=5)
    ts["timers"] = [(3, 5)]
    marked = comp.build_slide(0, ts)
    del comp.lesson.slides[0]["figure_marks"]
    plain = comp.build_slide(0, ts)
    for t in (1, 3.5, 5.6):
        area = (comp.W // 2, 0, comp.W, comp.H)
        assert comp.frame(marked, t).crop(area).tobytes() == comp.frame(plain, t).crop(area).tobytes()
    if kind != "steps":
        option = next(e for e in marked.elements if e.name == "o2")
        assert option.variant_at(4, marked.cues) == 0 and option.variant_at(5, marked.cues) == 2


def test_rounding_cue_between_video_frames(project, monkeypatch, tmp_path):
    from vlp.render import compositor

    comp = scene(project, figure_marks=[MARKS[0]], say=SAY[:1])
    ts = timing(l1=1.005)
    captured = []

    def capture(listing, *args):
        for path in sorted(listing.parent.glob("f*.png")):
            with Image.open(path) as image:
                captured.append(image.tobytes())

    monkeypatch.setattr(compositor, "encode_video", capture)
    comp.render_chunk(0, ts, 60, None, tmp_path / "out.mp4", tmp_path / "work")
    built = comp.build_slide(0, ts)
    assert captured[-2] == comp.frame(built, 1).tobytes()
    assert captured[-1] == comp.frame(built, 31 / 30).tobytes() != captured[-2]


def test_visual_cache(project):
    from vlp.pipeline import Pipeline
    from vlp.util import atomic_write_json, sha256_file

    comp = scene(project, figure_layout="full", figure_marks=[dict(cue="l1", line="line-01")], say=SAY[:1])
    lesson = comp.lesson
    slide = lesson.slides[0]
    slide["id"] = "read"
    lesson.data["slides"].append(dict(kind="text", id="other", heading="End", body=["Done"], say=["Done."]))
    png = lesson.figure_path(slide)
    info = dict(png_sha256=sha256_file(png), lines=[dict(id="line-01", box=[0, 0, 1, 1])])
    pipe = Pipeline(project.series("example"))

    def plan():
        atomic_write_json(lesson.path, lesson.data)
        atomic_write_json(png.with_suffix(".provenance.json"), info)
        p = pipe._plan("ex01")
        return (*p["hashes"], p["key"])

    first = plan()
    info["book_title"] = "Edited citation"
    assert plan() == first
    info["lines"][0]["box"][2] = 0.5
    second = plan()
    assert first[0] != second[0] and first[1] == second[1] and first[2] != second[2]
    lesson.data["youtube"]["sources_note"] = "New citation"
    assert plan()[:2] == second[:2]
    slide["figure_marks"][0]["style"] = "outline"
    third = plan()
    assert second[0] != third[0] and second[1] == third[1]
    slide["figure_layout"] = "left"
    assert plan()[0] != third[0]


def test_incremental_visual_edits(project):
    import shutil

    from vlp.delivery.chunks import ChunkError
    from vlp.pipeline import Pipeline
    from vlp.util import atomic_write_json, read_json

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("requires FFmpeg")
    comp = scene(project, figure_layout="full", figure_marks=[dict(cue="l1", box=[0, 0, 1, 1])], say=SAY[:1])
    lesson = comp.lesson
    lesson.slides[0]["id"] = "read"
    lesson.data["slides"].append(dict(kind="text", id="other", heading="End", body=["Done"], say=["Done."]))
    atomic_write_json(lesson.path, lesson.data)
    pipe = Pipeline(project.series("example"), tts_provider="silent", theme="cards")
    pipe.style["video"].update(preset="ultrafast", fps=10, width=1280, height=720)
    pipe.script("ex01", provider="manual")
    assert not pipe.review("ex01")["errors"]
    assert pipe.render("ex01", no_stitch=True)["rendered"] == ["read", "other"]
    png = lesson.figure_path(lesson.slides[0])
    Image.new("RGB", (1200, 300), "yellow").save(png)
    assert not pipe.review("ex01")["errors"]

    def changed_only():
        result = pipe.render("ex01", no_stitch=True)
        assert result["rendered"] == ["read"] and result["reused"] == ["other"]

    changed_only()
    for change in ("mark", "caption", "invalid"):
        (path,) = pipe.chunks_export("ex01", ["read"], None)
        doc = read_json(path)
        if change == "mark":
            doc["slide"]["figure_marks"][0]["box"][2] = 0.7
        else:
            doc["slide"]["body"] = ["Short" if change == "caption" else "Too long " * 100]
        atomic_write_json(path, doc)
        if change == "invalid":
            before = lesson.path.read_bytes()
            with pytest.raises(ChunkError, match="caption"):
                pipe.chunks_apply("ex01", [path], render=False)
            assert lesson.path.read_bytes() == before
        else:
            pipe.chunks_apply("ex01", [path], render=False)
            changed_only()
