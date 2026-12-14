import json
from pathlib import Path

import pytest

from vlp.script.template import parse_questions

ROW = json.loads((Path(__file__).parent / "fixtures/template_questions.json").read_text("utf-8"))[0]


def test_preserves_paper_order():
    first, second = parse_questions([ROW, dict(ROW, id="next", q=2, language="mr", prompt="आकार कोणता?")])
    assert first.options == ("Square", "Triangle", "Circle")
    assert (second.id, second.q, second.language) == ("next", 2, "mr")


@pytest.mark.parametrize("change", [
    {"id": "Bad ID"}, {"q": True}, {"q": 0}, {"key": "../class/paper/sub/2025-A"},
    {"options": []}, {"options": ["one"]}, {"options": {"1": "one", "2": "two"}},
    {"options": ["one", " ONE "]}, {"options": ["one", " "]}, {"language": "xx"},
    {"prompt": ""}, {"answer": 1}, {"proposed_answer": 4}, {"proposed_answer": False},
])
def test_invalid_record(change):
    with pytest.raises(ValueError):
        parse_questions([ROW | change])


@pytest.mark.parametrize("records", [[], ROW, [None], [ROW, dict(ROW, q=2)], [ROW, dict(ROW, id="other")]])
def test_ambiguous_or_malformed_batch(records):
    with pytest.raises(ValueError):
        parse_questions(records)
