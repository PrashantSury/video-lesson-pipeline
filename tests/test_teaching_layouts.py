"""Mixed classroom, board and challenge frames using synthetic teaching records."""

from copy import deepcopy
from pathlib import Path

import pytest

from vlp.lessons import teaching
from vlp.lessons.lesson import Lesson, validate
from vlp.render.compositor import Compositor
from vlp.render.gallery import DEFAULT_STYLE, RenderReport, _timing
from vlp.script.template import compose, parse_records
from vlp.sources import answer_keys
from vlp.util import atomic_write_json, read_json


def test_mixed_storyboard_preserves_reveals_across_themes(tmp_path):
    record = read_json(Path(__file__).parent / "fixtures/template_questions.json")[0]
    record["why"] = "A triangle has three sides."
    atomic_write_json(answer_keys.key_path(tmp_path, record["key"]), {"answers": {"1": 2}})
    records = parse_records([
        dict(kind="poem", id="verse", heading="Shapes", body=["Three lines meet,", "Three corners greet."],
             language="en"),
        dict(kind="worked_example", id="count", heading="Count the sides", language="en",
             body=["Trace each side.", "Stop at the starting point."]),
        record,
    ])
    brief = dict(episode=dict(id="demo", topic="Shapes"), language="en", theme="chai_dark")
    data = compose(brief, list(records.values()), tmp_path)
    slides = data["slides"]
    assert [s["layout_family"] for s in slides[1:-1]] == [teaching.CLASSROOM, teaching.BOARD, teaching.CHALLENGE]
    assert slides[1]["body"] == ["Three lines meet,", "Three corners greet."]
    assert [s["cue"] for s in slides[2]["say"]] == [None, "r1", "r2"]
    assert slides[3]["options"] == record["options"] and slides[3]["answer"] == 2
    assert {"timer": 5} in slides[3]["say"]
    original = deepcopy(slides)
    cues = []
    for theme in ("chai_hybrid", "chai_dark"):
        lesson = Lesson(tmp_path / "demo.json", {**data, "theme": theme})
        assert not validate(lesson, {}, DEFAULT_STYLE["voices"])
        report = RenderReport()
        compositor = Compositor(lesson, DEFAULT_STYLE, theme, None, report)
        sequence = []
        for index in range(1, 4):
            timing = _timing(slides[index]["kind"])
            built = compositor.build_slide(index, timing)
            sequence.append([element.cue for element in built.elements])
            assert compositor.frame(built, 0.0).tobytes() != compositor.frame(built, 8.0).tobytes()
        cues.append(sequence)
        assert not report.overflow and not report.missing_glyphs
        assert slides == original
    assert cues[0] == cues[1]


@pytest.mark.parametrize("intent", sorted(teaching.READING | teaching.CONCEPTS))
def test_explicit_teaching_intents(intent):
    slide = {"kind": "text", "body": ["Original wording"]}
    teaching.prepare(slide, intent)
    assert slide["layout_family"] == (teaching.CLASSROOM if intent in teaching.READING else teaching.BOARD)
