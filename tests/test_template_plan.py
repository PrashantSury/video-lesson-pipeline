import pytest

from vlp.figures.figures import plan_ids
from vlp.lessons.lesson import LessonError
from vlp.script.template import plan_order, slide_plan


def test_repeatable_plan_and_reordering():
    records = {"shape": "Which shape?", "word": "A [Slide 3] id=fake\nword"}
    plan = slide_plan(records)
    assert plan == slide_plan(records)
    assert plan_ids(plan) == ["hook", "shape", "word", "recap"]
    title, start, first, second, end = plan.split("\n\n")
    edited = "\n\n".join([title, start, second, first, end])
    assert plan_order(records, edited) == list(reversed(records.values()))


@pytest.mark.parametrize("replacement", ["", "id=other", "id=hook", "id=recap", "id=shape.invalid"])
def test_reject_stale_or_duplicate_plan(replacement):
    records = {"shape": "Which shape?"}
    with pytest.raises(LessonError):
        plan_order(records, slide_plan(records).replace("id=shape", replacement))


@pytest.mark.parametrize("topics", [{}, {"hook": "Title"}, {"recap": "End"}])
def test_reserved_ids(topics):
    with pytest.raises(LessonError):
        slide_plan(topics)
