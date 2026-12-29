from pathlib import Path

import pytest

from vlp.lessons.lesson import LessonError
from vlp.script.template import compose, parse_records

WORD = dict(kind="vocabulary", id="word", language="en", word="Brook", meaning="A small stream.")
READ = dict(kind="reading", id="river", language="en", heading="The river", body=["The brook flows."])
BRIEF = dict(episode={"id": "ex", "topic": "Water"}, language="en", theme="chai_hybrid",
             header={"primary": "Class"}, verified_figures=[])


def test_compose_native_lesson():
    lesson = compose(BRIEF, list(parse_records([WORD, READ]).values()), Path("."))
    hook, word, reading, recap = lesson["slides"]
    assert [s["id"] for s in lesson["slides"]] == ["hook", "word", "river", "recap"]
    assert [hook["chapter"], word["chapter"], recap["chapter"]] == ["Introduction", "Practice", "Recap"]
    assert word["heading"] == "Brook" and word["body"] == ["A small stream."]
    assert reading["body"] == READ["body"]
    assert recap["points"] == ["Brook — A small stream.", "The brook flows."]
    assert lesson["youtube"]["title"] == lesson["thumb"]["primary"] == "Water"
    assert lesson["header"] == BRIEF["header"] and lesson["labels"]["answer"] == "Answer"


def test_figure_inventory_must_match_slide():
    records = list(parse_records([dict(READ, figure="river.png")]).values())
    item = dict(filename="river.png", slide="other", figure_layout="left")
    brief = dict(BRIEF, verified_figures=[item])
    with pytest.raises(LessonError, match="human verification"):
        compose(brief, records, Path("."))
    item["slide"] = "river"
    assert compose(brief, records, Path("."))["slides"][1]["figure"] == "river.png"


@pytest.mark.parametrize("rows", ["prose", ["text"], [], [dict(WORD, kind="essay")], [dict(READ, body="text")],
                                  [dict(READ, figure="../a.png")], [dict(READ, verified=True)],
                                  [WORD, dict(READ, id="word")], [dict(WORD, meaning="")]])
def test_invalid_input(rows):
    with pytest.raises(ValueError):
        parse_records(rows)
