import pytest

from vlp.config import DEFAULT_STYLE
from vlp.figures.figure_quality import measure


@pytest.mark.parametrize(
    ("em", "band"),
    [(36, "good"), (35, "acceptable"), (28, "acceptable"), (27, "warning"), (22, "warning"), (21, "strong warning")],
)
def test_bands(em, band):
    lines = [dict(text="Heading", font_size_pt=120), dict(text="x", font_size_pt=1), dict(text="Body", font_size_pt=em)]
    for height in (540, 1080, 2160):
        data = measure(dict(lines=lines, dpi=144), height / 2160, height, DEFAULT_STYLE["qa"])
        assert data["band"] == band and data["method"] == "font-size"
        assert data["em_px"] == em * height / 1080


def test_estimate():
    q = DEFAULT_STYLE["qa"]
    lines = [dict(text="Body", height_px=v) for v in (30, 33, 36)]
    assert measure(dict(dpi=300), 1, 1080, q) is None
    assert measure(dict(lines=[dict(text="A", height_px=20)]), 1, 1080, q) is None
    result = measure(dict(lines=lines), 1, 1080, q)
    assert result["em_px"] == 22 and result["method"] == "line-pitch-estimate"
    assert measure(dict(lines=lines), 1, 1080, dict(q, figure_line_pitch_to_em=2))["em_px"] == 16.5


def test_advisory(visual, monkeypatch):
    from PIL import Image

    from vlp.lessons.lesson import Lesson
    from vlp.qa import qa
    from vlp.qa.review import review
    from vlp.util import atomic_write_json, read_json

    v = visual
    assert v.run("crop", "--all") == 0
    side = v.png.with_suffix(".provenance.json")
    info = read_json(side)
    info["lines"][0]["font_size_pt"] = 3
    atomic_write_json(side, info)
    lesson = Lesson(
        v.lesson,
        dict(
            id="ex01",
            title="Test",
            language="en",
            youtube={"title": "Test"},
            slides=[dict(kind="text", id="read", heading="Read", figure="piece.png", say=["Read."])],
        ),
    )
    style = v.series.style()
    result = review(lesson, style, v.root, "cards", v.series.project.root)
    assert not result.errors and "strong warning" in result.warnings[0]
    thumb = v.png.parent / "thumb.png"
    Image.new("RGB", (1280, 720)).save(thumb)
    monkeypatch.setattr(
        qa,
        "probe",
        lambda _: dict(
            format=dict(duration=200), streams=[dict(codec_type="video", width=1920, height=1080), dict(codec_type="audio")]
        ),
    )
    monkeypatch.setattr(qa, "integrated_loudness", lambda _: (-14, -2))
    style["music"]["enabled"] = False
    report = qa.gate(v.out, lesson, dict(title="Test", description="", tags=[], chapters=[]), {}, {}, style, thumb, theme="cards")
    def assert_only_missing_voice(report):
        # This fixture mocks the media probe but never renders a voice track.
        assert not report["_pass"]
        assert {key: check["value"] for key, check in report.items()
                if isinstance(check, dict) and check.get("pass") is False} == {"g1b_voice_sync": "BLOCKED"}

    assert_only_missing_voice(report)
    assert report["_warnings"][0]["slide"] == "read"
    assert report["_warnings"][0]["figure"] == "piece.png"

    info["extracted_text"] = "Soft rain falls across the meadow every day"
    atomic_write_json(side, info)
    lesson.slides[0]["say"] = ["@b1 ex:Many stars shine brightly above tall buildings."]
    lesson.slides[0]["body"] = ["Read."]
    result = review(lesson, style, v.root, "cards", v.series.project.root)
    message = "Check that the right lines are shown."
    assert not result.errors and any(message in w for w in result.warnings)
    report = qa.gate(
        v.out,
        lesson,
        dict(title="Test", description="", tags=[], chapters=[]),
        {},
        {},
        style,
        thumb,
        theme="cards",
        sources_root=v.root,
    )
    assert_only_missing_voice(report)
    assert any(w.get("message") == message for w in report["_warnings"])


def test_wide_evidence_selection_is_adaptive():
    from vlp.figures.figure_quality import evidence_placement
    from vlp.render.figure_layout import figure_layout
    from vlp.render.theme import Theme

    canvas = (1920, 1080)
    theme = Theme(None, *canvas)  # type: ignore[arg-type]
    size = (2300, 100)
    info = dict(dpi=300, lines=[dict(text="A long evidence line", font_size_pt=10)])
    side = figure_layout("mcq", "evidence", canvas, theme, size)
    side_estimate = measure(info, side.image.height / size[1], canvas[1], DEFAULT_STYLE["qa"])
    wide, use_wide, estimate = evidence_placement(info, canvas, theme, size, DEFAULT_STYLE["qa"])
    assert side_estimate and "warning" in side_estimate["band"]
    assert use_wide and estimate and estimate["em_px"] >= estimate["threshold_px"]
    assert wide.image.width > side.image.width
    assert not evidence_placement({}, canvas, theme, size, DEFAULT_STYLE["qa"])[1]
    assert not evidence_placement(info, canvas, theme, (700, 100), DEFAULT_STYLE["qa"])[1]
