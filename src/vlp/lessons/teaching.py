"""Choose teaching structure before any theme, font or colour is resolved."""

from typing import Any

from vlp.lessons.lesson import LessonError

CLASSROOM = "illustrated_classroom"
BOARD = "concept_board"
CHALLENGE = "exam_challenge"
READING = {"reading", "poem", "story", "vocabulary", "comprehension"}
CONCEPTS = {"concept", "worked_example", "demonstration"}


def family(slide: dict[str, Any]) -> str | None:
    kind = slide.get("kind")
    if kind in ("practice", "mcq") or slide.get("layout") == "question":
        return CHALLENGE
    if kind in ("steps", "flow"):
        return BOARD
    if kind == "text":
        return CLASSROOM
    return None


def classify(slide: dict[str, Any]) -> None:
    selected = family(slide)
    if selected:
        slide["layout_family"] = selected


def prepare(slide: dict[str, Any], intent: str) -> None:
    """Project an authored passage to native elements without modifying its source lines."""
    if intent in CONCEPTS:
        if slide.get("figure_layout") == "full":
            raise LessonError("Use a left figure for a concept board so the steps stay visible.")
        slide.update(kind="steps", rows=[{"t": line} for line in slide.pop("body")])
    elif intent not in READING:
        raise LessonError(f"Unsupported teaching intent {intent}.")
    slide["teaching_intent"] = intent
    classify(slide)
