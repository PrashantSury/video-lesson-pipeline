from pathlib import Path
from typing import Any

import pytest

from vlp.lessons.exam_lesson import _verify_syllabus_mcq_answer
from vlp.qa.truth_verifier import local_answer_evidence


@pytest.mark.parametrize(("question", "options", "answer", "rule"), [
    ("७ × ६ = ?", ["३६", "४२", "४८"], 2, "arithmetic"),
    ("४३२१५ या संख्येत ३ या अंकाची स्थानिक किंमत किती?", ["३००", "३०००", "३"], 2, "place_value"),
    ("४३२१५ या संख्येत ३ या अंकाची दर्शनी किंमत किती?", ["३००", "३०००", "३"], 3, "face_value"),
    ("४०२ या संख्येची विस्तारित मांडणी कोणती?", ["400 + 2", "40 + 2", "400 + 20"], 1, "expanded_form"),
    ("५२३११ या संख्येचे योग्य वाचन काय आहे?", ["बावन्न हजार तीनशे अकरा", "पंचवीस हजार तीनशे अकरा"], 1,
     "number_reading"),
])
def test_local_solution_requires_an_exact_unique_match(
    question: str, options: list[str], answer: int, rule: str,
) -> None:
    item = {"q": question, "options": options, "answer": answer, "paper_ref": "original"}
    check, missing, errors = _verify_syllabus_mcq_answer(item, options, 1, sources_root=None)
    assert not missing and not errors
    assert check["status"] == "machine_validated"
    assert check["local_check"]["rule"] == rule
    assert not local_answer_evidence({**item, "answer": answer % len(options) + 1})
    assert not local_answer_evidence({**item, "options": [*options, options[answer - 1]]})
    assert not local_answer_evidence({**item, "q": "Not " + question})


def test_unkeyed_remains_reviewable_and_cannot_override_key(tmp_path: Path) -> None:
    options = ["5", "7", "9"]
    item: dict[str, Any] = {"q": "3 + 4 = ?", "options": options, "answer": 2,
                            "question_ref": {"key": "school/class/paper/maths/example", "q": 1}}
    record, missing, errors = _verify_syllabus_mcq_answer(item, options, 1, sources_root=tmp_path)
    assert record["status"] == "needs_review" and not missing and not errors
    assert "verified_by" not in record
    assert not local_answer_evidence({**item, "options": ["07", "7", "8"]})
    assert not local_answer_evidence({**item, "q": "3 + 4 = ? + 2"})
    path = tmp_path / "school/class/paper/maths/answer-keys/example.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"answers":{"1":1}}', encoding="utf-8")
    record, missing, errors = _verify_syllabus_mcq_answer(item, options, 1, sources_root=tmp_path)
    assert record["status"] == "mismatch" and missing and errors
