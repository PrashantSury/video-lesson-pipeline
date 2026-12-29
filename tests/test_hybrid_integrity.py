from copy import deepcopy

import pytest

from vlp.lessons.lesson import LessonError
from vlp.script.hybrid import Router


@pytest.mark.parametrize("change", [
    {"answer": 1}, {"q": "other"}, {"options": ["B", "A"]}, {"verification": True},
    {"research_refs": ["W2"]}, {"question_ref": {}}, {"why": "३"}, {"why": "तीन 3"},
])
def test_no_partial_result(change):
    base = {"slides": [{"kind": "mcq", "id": "q", "q": "प्रश्न", "options": ["अ", "ब"], "answer": 2,
                        "research_refs": ["W1"], "say": [{"lang": "mr", "cue": "ans", "text": "ब"}]}]}
    saved = deepcopy(base)
    router = Router({"hybrid": {"creative_explanation": ["ollama", "codex"], "allow_external_processing": True}})
    router.clients["ollama"].generate = lambda p: dict(slide_id="q", input_hash=p["input_hash"], why="उत्तर") | change
    router.clients["codex"].generate = lambda p: pytest.fail("invalid outputs must not trigger fallback")
    with pytest.raises(LessonError, match="INVALID_OUTPUT"):
        router.apply(base)
    assert base == saved
