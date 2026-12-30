from unittest.mock import patch

import pytest

from vlp.config import Project
from vlp.lessons.lesson import Lesson
from vlp.lessons.teaching_styles import recommend_teaching_style, resolve_teaching_style
from vlp.qa.educational_qa import check_g1a_numeric_consistency, parse_spoken_numbers
from vlp.render.compositor import Compositor


@pytest.mark.parametrize("exam,grade,subject,expected", [
    ("msce-scholarship", "class-4", "maths", "whiteboard"),
    ("msce-scholarship", "4", "marathi", "storytelling"),
    (" JNVST ", "Class-5", "english", "storytelling"),
    ("jnvst", "5", "mathematics", "whiteboard"),
    ("msce-scholarship", "class-7", "maths", "exam_coaching"),
])
def test_profile_default_and_override(exam, grade, subject, expected):
    args = dict(exam=exam, class_level=grade, subject=subject)
    rec = recommend_teaching_style(**args)
    style, _ = resolve_teaching_style("auto", **args)
    assert rec["recommended_style"] == style.style_id == expected
    assert rec["delivery_policy"] == style.delivery_policy.to_dict()
    assert resolve_teaching_style("quiz", **args)[0].style_id == "quiz"


@pytest.mark.parametrize("exam,grade", [
    ("unknown", "class-7"), ("nmms", "8"), ("msce-scholarship", "5"), ("jnvst", ""), ("", "4"),
])
def test_unmapped_profiles_keep_subject_and_concept_rules(exam, grade):
    for subject, family in [("english", "vocabulary"), ("maths", ""), ("iq", "series")]:
        args = dict(subject=subject, concept_family=family)
        base = recommend_teaching_style(**args)
        rec = recommend_teaching_style(exam=exam, class_level=grade, **args)
        assert rec == {**base, "exam": exam, "class_level": grade}


@pytest.mark.parametrize("language,kind,labels,expected", [
    ("mr", "mcq", {}, "परीक्षा प्रश्न"),
    ("mr", "mcq", {"answer": "उत्तर"}, "परीक्षा प्रश्न"),
    ("mr", "recap", {"kinds": {"recap": "Recap"}}, "उजळणी"),
    ("mr", "recap", {"kinds": {"recap": "सारांश"}}, "सारांश"),
    ("en", "mcq", {}, "Exam question"),
    ("en", "recap", {}, "Recap"),
])
def test_rendered_pill(tmp_path, language, kind, labels, expected):
    slide = {"kind": kind, "heading": "A", "points": ["B"], "question": "Q?",
             "options": ["A", "B", "C", "D"], "answer": 1}
    data = {"language": language, "labels": labels, "slides": [slide]}
    renderer = Compositor(Lesson(tmp_path / "test.json", data), Project.find().style(), "chai_hybrid")
    theme = renderer.theme.for_kind(kind, slide)
    with patch.object(type(theme), "background", autospec=True, side_effect=type(theme).background) as draw:
        renderer.build_slide(0, {"start": 0, "end": 6, "cues": {}, "timers": []})
    assert draw.call_args.args[2] == expected


@pytest.mark.parametrize("shown", ["4204", "४२०४", "4000 + 200 + 4"])
def test_expanded_form_terms_are_checked_individually(shown):
    phrase = "चार हजार + दोनशे + चार"
    assert parse_spoken_numbers(phrase) == ["4000", "200", "4"]
    slide = {"heading": shown, "say": [phrase], "semantic_cues": [{"id": "expand"}]}
    lesson = {"language": "mr", "slides": [slide]}
    assert check_g1a_numeric_consistency(lesson).status == "PASS"
    slide["say"] = ["चार हजार + तीनशे + चार"]
    assert check_g1a_numeric_consistency(lesson).status == "FAIL"
