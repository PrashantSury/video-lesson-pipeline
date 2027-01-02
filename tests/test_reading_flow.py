"""Offline synthetic reading and diagram regression. No external source files or providers."""

import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from vlp.cli import main
from vlp.config import Project
from vlp.figures import figures
from vlp.util import atomic_write_json, read_json

pdf = pytest.importorskip("pymupdf")

POEM = ["थेंब थेंब पाऊस आला", "मातीला सुगंध आला", "हिरवे पान हसले", "नवे रोप दिसले"]


def demo(root: Path):
    series_file = root / "content/series/leaves.yaml"
    series_file.parent.mkdir(exist_ok=True, parents=True)
    series_file.write_text(
        """name: leaves
language: en
theme: chai_hybrid
style:
  video: {preset: ultrafast}
  qa: {duration_min: 5, duration_max: 120}
episodes:
  - id: garden
    topic: Reading
""",
        encoding="utf8",
    )
    series = Project(root).series("leaves")
    lesson = series.lesson_path("garden")
    series.sources_root.mkdir(exist_ok=True)
    with pdf.open() as doc:
        page = doc.new_page(width=390, height=360)
        for i, line in enumerate(POEM):
            spare, _ = page.insert_htmlbox((30, 24 + i * 56, 370, 80 + i * 56), f'<div style="font-size:24pt">{line}</div>')
            assert spare >= 0
        page = doc.new_page(width=540, height=300)
        page.insert_text((18, 50), "A raindrop lands on a leaf.\nThe leaf bends gently.", fontsize=22, lineheight=1.7)
        page = doc.new_page(width=300, height=340)
        page.draw_line((150, 75), (150, 240), color=(0.1, 0.4, 0.2), width=8)
        for sign in (-1, 1):
            x = 150 + sign * 56
            page.draw_oval((x - 52, 65, x + 52, 132), color=(0.1, 0.4, 0.2), fill=(0.38, 0.74, 0.36))
            page.draw_line((x, 98), (150, 128), color=(0.1, 0.4, 0.2), width=4)
            for length in (30, 85):
                page.draw_line((150, 240), (150 + sign * length, 312 - length / 3), color=(0.47, 0.28, 0.12), width=6)
        page.draw_line((30, 235), (270, 235), color=(0.66, 0.45, 0.25), width=3)
        doc.save(series.sources_root / "sample.pdf")

    def run(command, *args):
        assert main(["--root", str(root), *command.split(), "--series", "leaves", "garden", *args]) == 0

    def proposal(ident, page, role, purpose, box):
        return dict(
            id=ident, slide=ident, name=ident + ".png", page=page, source="sample.pdf", role=role, purpose=purpose, bbox=box
        )

    figures.save(
        lesson.with_suffix(".figures.json"),
        series.sources_root,
        [
            proposal("poem", 1, "stanza", "reading", [12, 16, 360, 253]),
            proposal("passage", 2, "passage", "explanation", [8, 18, 400, 112]),
            proposal("plant", 3, "diagram", "diagram", [15, 40, 285, 325]),
            dict(id="passage-question", slide="passage-question", name="answer-line.png", page=2,
                 source="sample.pdf", role="passage", purpose="explanation", figure_layout="evidence",
                 anchor_from="A raindrop lands on a leaf."),
        ],
    )
    run("sources crop", "--all")
    run("sources figures preview", "--lines")
    triangle = Image.new("RGB", (600, 460), "white")
    ImageDraw.Draw(triangle).polygon([(300, 40), (60, 420), (540, 420)], fill="#dbeafe", outline="#153e75", width=9)
    triangle.save(lesson.with_suffix(".assets") / "triangle.png")
    slides = [
        dict(
            id="poem",
            kind="text",
            heading="पावसाचे गाणे",
            figure="poem.png",
            figure_layout="full",
            figure_marks=[dict(cue=f"l{i}", line=f"line-{i:02}") for i in range(1, 5)],
            say=["mr: कविता ऐका.", *[f"@l{i} mr: {line}." for i, line in enumerate(POEM, 1)]],
        ),
        dict(
            id="meaning",
            kind="text",
            heading="कवितेचा अर्थ",
            figure="poem.png",
            body=["पावसाने माती ओली झाली.", "नवे रोप दिसू लागले."],
            say=["@b1 mr: पावसाने माती ओली झाली.", "@b2 mr: नवे रोप दिसू लागले."],
        ),
        dict(
            id="passage",
            kind="text",
            heading="The raindrop",
            figure="passage.png",
            body=["थेंब पडल्यावर पान वाकते."],
            say=["@b1 mr: पानावर पावसाचा थेंब पडतो. पान हळूच वाकते."],
        ),
        dict(
            id="plant",
            kind="steps",
            heading="रोपाचे भाग",
            figure="plant.png",
            rows=[{"t": "पाने"}, {"t": "खोड"}, {"t": "मुळे"}],
            figure_marks=[dict(cue="roots", box=[0.1, 0.72, 0.9, 1], style="outline")],
            say=["@r1 mr: ही पाने आहेत.", "@r2 mr: हे खोड आहे.", "@r3 @roots mr: जमिनीखाली मुळे आहेत."],
        ),
        dict(
            id="shape",
            kind="mcq",
            figure="triangle.png",
            label="Practice",
            q="How many sides?",
            options=["Two", "Three", "Four"],
            answer=2,
            why="A triangle has three sides.",
            say=[
                "@q How many sides does this shape have?",
                "@o1 Two.",
                "@o2 Three.",
                "@o3 Four.",
                "~4t",
                "@ans Three.",
                "@why A triangle has three sides.",
            ],
        ),
        dict(
            id="passage-question",
            kind="mcq",
            figure="answer-line.png",
            figure_layout="evidence",
            figure_marks=[dict(cue="ans", line="line-01")],
            q="What does the raindrop land on?",
            options=["The ground", "The leaf"],
            answer=2,
            why="The first line says the raindrop lands on a leaf.",
            say=["@q What does the raindrop land on?", "@o1 The ground.", "@o2 The leaf.", "~4t",
                 "@ans The leaf.", "@why The first line says the raindrop lands on a leaf."],
        ),
    ]
    atomic_write_json(
        lesson,
        dict(
            id="garden",
            title="Rain and leaves",
            language="en",
            slides=slides,
            header=dict(primary="Reading lab", footer="Synthetic lesson"),
            thumb=dict(primary="Rain and leaves"),
            youtube=dict(title="Rain and leaves", intro="A synthetic reading exercise.", tags=["reading"]),
        ),
    )
    run("script", "--offline")
    run("review")
    run("render", "--tts", "silent")
    # A silent render can be inspected but has no speech evidence for G1b.
    assert main(["--root", str(root), "qa", "--series", "leaves", "garden"]) == 1
    return series.episode_dir("garden")


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg")
def test_offline_demo(tmp_path):
    from vlp.pipeline import Pipeline

    out = demo(tmp_path)
    qa = read_json(out / "qa.json")
    assert not qa["_pass"]
    assert {k: v["value"] for k, v in qa.items()
            if isinstance(v, dict) and v.get("pass") is False} == {"g1b_voice_sync": "BLOCKED"}
    report = (out / "review.md").read_text(encoding="utf8")
    assert "triangle.png" in report and "no provenance" in report
    assert "PDF page 1-3" in read_json(out / "metadata.json")["description"]
    layout = read_json(out / "work/layout.json")
    assert not layout["missing_glyphs"] and not layout["overflow"]
    slides = read_json(out / "work/timeline.json")["slides"]
    assert slides[0]["cues"]["l1"] < slides[0]["cues"]["l4"]
    assert slides[3]["cues"]["roots"] == slides[3]["cues"]["r3"]
    assert slides[4]["timers"][0][1] <= slides[4]["cues"]["ans"]
    assert slides[5]["timers"][0][1] <= slides[5]["cues"]["ans"]
    from vlp.figures.figure_marks import resolve_marks
    from vlp.render.figure_layout import Rect
    from vlp.render.layouts import figure_elements
    from vlp.render.theme import Theme

    lesson = Pipeline(Project(tmp_path).series("leaves"), tts_provider="silent").lesson("garden")
    (mark,) = resolve_marks(lesson, lesson.slides[5])
    theme = Theme(None, 640, 360)  # type: ignore[arg-type]
    theme.highlight = (253, 230, 138)
    (element,) = figure_elements([mark], Rect(0, 0, 100, 100), theme, "active")
    cues = slides[5]["cues"]
    reveal = cues["ans"]
    assert element.variant is not None
    assert element.image(element.variant(reveal - 0.01, cues)).getbbox() is None
    assert element.image(element.variant(reveal, cues)).getpixel((0, 0)) == (253, 230, 138, 87)
    assert (out / "contact-sheet.png").is_file() and (out / "figures-lines.png").is_file()
    pipe = Pipeline(Project(tmp_path).series("leaves"), tts_provider="silent")
    assert pipe.status()[0]["state"] == "rendered"
    (path,) = pipe.chunks_export("garden", ["plant"], None)
    update = read_json(path)
    update["slide"]["figure_marks"][0]["style"] = "highlight"
    atomic_write_json(path, update)
    pipe.chunks_apply("garden", [path], render=False)
    assert [row["id"] for row in pipe.chunks_list("garden") if row["status"] == "dirty"] == ["plant"]
    assert pipe.status()[0]["state"] == "reviewed"


def test_legacy_lesson(project):
    from vlp.pipeline import Pipeline

    pipe = Pipeline(project.series("example"), tts_provider="silent")
    pipe.script("ex01", provider="manual")
    review = pipe.review("ex01")
    assert not review["errors"] and not review["warnings"]
    assert not any(i["kind"] == "figure" for i in review["needs_review"])
    assert review["sources_note"] == (pipe.lesson("ex01").data["youtube"].get("sources_note") or "")


def test_long_pdf_evidence_reveals_wide_only_at_answer(visual, tmp_path):
    from vlp.figures import figure_quality
    from vlp.lessons.lesson import Lesson
    from vlp.render.compositor import Compositor
    from vlp.render.figure_layout import figure_layout

    text = "The children carried water to the little garden and watered every small plant before returning home together."
    visual.source.unlink()
    with pdf.open() as doc:
        page = doc.new_page(width=600, height=120)
        page.insert_text((10, 40), text, fontsize=10)
        doc.save(visual.source)
    visual.save(dict(id="wide", slide="question", source="demo.pdf", page=1, name="wide.png",
                     role="evidence", purpose="explanation", figure_layout="evidence", anchor_from=text))
    assert visual.run("crop", "--all") == 0
    slide = dict(
        id="question", kind="mcq", figure="wide.png", figure_layout="evidence",
        figure_marks=[dict(cue="ans", line="line-01")], q="What did the children carry?",
        options=["Water", "Sand"], answer=1,
        why_steps=[
            dict(cue="why1", kind="right", label="Why (1) is right", text="The line says they carried water."),
            dict(cue="why2", kind="wrong", option=2, label="Why (2) is wrong", text="Sand is not in the line."),
        ],
        say=["@q What did the children carry?", "@o1 Water.", "@o2 Sand.", "~1t", "@ans Water.",
             "@why1 The line says they carried water.", "@why2 Sand is not in the line."],
    )
    lesson_data = dict(id="ex01", title="Reading", language="en", slides=[slide],
                       header=dict(primary="Reading"), thumb=dict(primary="Reading"),
                       youtube=dict(title="Reading", intro="Synthetic question", tags=[]))
    lesson = Lesson(visual.lesson, lesson_data)
    style = visual.series.style()
    comp = Compositor(lesson, style, "chai_hybrid")
    timing = {"start": 0.0, "end": 5.0,
              "cues": {"q": 0.0, "o1": .5, "o2": 1.0, "ans": 3.0, "why1": 3.5, "why2": 4.2},
              "timers": [(2.0, 3.0)]}
    built = comp.build_slide(0, timing)
    elements = {el.name: el for el in built.elements}
    assert elements["figure"].cue == "ans" and elements["ans"].cue == "ans"
    assert all(elements[key].until_cue == "ans" for key in ("o1", "o2"))
    assert "evidence-arrow" not in elements
    elements["why"].image(1)
    assert not comp.report.overflow
    info = figure_quality.evidence(lesson, slide)
    with Image.open(lesson.figure_path(slide)) as png:
        rect = figure_layout("mcq", "evidence", (comp.W, comp.H), built.theme, png.size).image
        assert elements["figure"].image(0).width - 24 > rect.width
        _, wide, estimate = figure_quality.evidence_placement(info, (comp.W, comp.H), built.theme, png.size, style["qa"])
        assert wide and estimate and estimate["em_px"] >= estimate["threshold_px"]
    from PIL import ImageChops

    before = comp.frame(built, 1.9)
    after = comp.frame(built, 4.0)
    crop_elements = [el for el in built.elements if el.name in {"figure", "figure-mark"}]
    built.elements = [el for el in built.elements if el not in crop_elements]
    assert ImageChops.difference(before.convert("RGB"), comp.frame(built, 1.9).convert("RGB")).getbbox() is None
    assert ImageChops.difference(after.convert("RGB"), comp.frame(built, 4.0).convert("RGB")).getbbox() is not None
    built.elements.extend(crop_elements)
    # Exercise the real compositor chunk path as well as the pixel assertions.
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        output = tmp_path / "wide.mp4"
        comp.render_chunk(0, timing, round(5 * comp.fps), None, output, tmp_path / "frames")
        assert output.is_file() and output.stat().st_size > 0
    # Changing the text-size evidence (not the PNG or line positions) changes the
    # chosen rendering geometry and must invalidate the chunk and stitched key.
    from vlp.pipeline import Pipeline

    atomic_write_json(visual.lesson, lesson_data)
    pipeline = Pipeline(visual.series, tts_provider="silent")
    plan = pipeline._plan("ex01")
    sidecar = lesson.figure_path(slide).with_suffix(".provenance.json")
    info = read_json(sidecar)
    info["lines"][0]["font_size_pt"] = 50
    atomic_write_json(sidecar, info)
    changed = pipeline._plan("ex01")
    assert changed["hashes"] != plan["hashes"] and changed["key"] != plan["key"]
