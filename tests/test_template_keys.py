import json
from pathlib import Path

import pytest

from vlp.script.template import parse_questions, resolve_answer
from vlp.sources import answer_keys

ROW = json.loads((Path(__file__).parent / "fixtures/template_questions.json").read_text("utf-8"))[0]
QUESTION = parse_questions([dict(ROW, proposed_answer=1)])[0]


@pytest.fixture
def key_file(tmp_path):
    path = answer_keys.key_path(tmp_path, QUESTION.key)
    path.parent.mkdir(parents=True)
    return path


@pytest.mark.parametrize("official", [2, [2]])
def test_key_wins_over_proposal(tmp_path, key_file, official):
    key_file.write_text(json.dumps({"answers": {"1": official}}), encoding="utf-8")
    result = resolve_answer(tmp_path, QUESTION)
    assert result.answer == 2 and result.needs_review is None
    assert result.question_ref == {"key": QUESTION.key, "q": 1}
    slide = {"question_ref": result.question_ref, "answer": result.answer}
    assert answer_keys.check_slide(tmp_path, slide).status == "match"


@pytest.mark.parametrize("data", [
    None, "invalid", "{}", "[]", '{"answers": {}}',
    *(json.dumps({"answers": {"1": value}}) for value in [0, 4, True, 1.5, [], [1, 2], [2, 4]]),
])
def test_park_without_guessing(tmp_path, key_file, data):
    if data is not None:
        key_file.write_text(data, encoding="utf-8")
    result = resolve_answer(tmp_path, QUESTION)
    assert result.answer is None
    assert result.needs_review
    assert result.question == QUESTION
