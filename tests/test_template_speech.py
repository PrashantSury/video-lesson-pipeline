from pathlib import Path

import pytest

from vlp.config import DEFAULT_STYLE
from vlp.lessons.lesson import Lesson, Pause, parse_say, validate
from vlp.script.template import compose, narration, parse_records


@pytest.mark.parametrize("language,options", [("en", ["@ans", "~5t", "Circle"]), ("mr", ["एक", "दोन", "तीन"])])
def test_speech_order(language, options):
    slide = dict(kind="mcq", q="?", options=options, answer=2, why="!")
    items = parse_say(narration(slide, language), language)
    assert [item.cues for item in items] == [["q"], ["o1"], ["o2"], ["o3"], [], ["ans"], ["why"]]
    assert [item.text for item in items[1:4]] == options
    assert isinstance(items[4], Pause) and items[4].timer
    assert items[5].text.endswith(options[1]) and items[5].lang == language


@pytest.mark.parametrize("text,error", [("दोन", None), ("२", "digits"), ("2", "digits"),
                                        ("quokkaxyz", "Devanagari")])
def test_marathi_speech_rules(text, error):
    rows = [dict(kind="reading", id="a", language="mr", heading="संख्या", body=[text])]
    brief = dict(language="mr", theme="chai_hybrid", episode=dict(id="a", topic="अंक"))
    lesson = Lesson(Path("test.json"), compose(brief, list(parse_records(rows).values()), Path(".")))
    style = DEFAULT_STYLE
    issues = validate(lesson, style["speech_rules"], style["voices"], style)
    if error:
        assert any(error in issue for issue in issues)
    else:
        assert not issues
