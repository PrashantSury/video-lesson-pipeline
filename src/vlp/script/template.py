"""Structured paper questions for offline lesson templates."""

import re
from dataclasses import dataclass

from vlp.lesson import SLIDE_ID


@dataclass(frozen=True)
class Question:
    id: str
    key: str
    q: int
    prompt: str
    options: tuple[str, ...]
    language: str
    proposed_answer: int | None = None


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} requires nonempty text")
    return value.strip()


def parse_questions(records: object) -> list[Question]:
    """Validate an ordered JSON array without inferring option positions from prose."""
    if not isinstance(records, list) or not records:
        raise ValueError("expected a nonempty list of questions")
    questions = []
    ids: set[str] = set()
    refs: set[tuple[str, int]] = set()
    for i, row in enumerate(records, 1):
        if not isinstance(row, dict) or set(row) - Question.__annotations__.keys():
            raise ValueError(f"record {i}: expected a question object with known fields")
        sid = _text(row.get("id"), f"record {i} id")
        if not SLIDE_ID.fullmatch(sid) or sid in ids:
            raise ValueError(f"invalid or duplicate id {sid}")
        key = _text(row.get("key"), f"{sid} key")
        if not re.fullmatch(r"(?:[\w-]+/){4}[0-9]{4}-[\w-]+", key):
            raise ValueError(f"{sid}: expected exam/class/paper/subject/YEAR-SET")
        q = row.get("q")
        if type(q) is not int or q < 1 or (key, q) in refs:
            raise ValueError(f"{sid}: invalid or duplicate question reference")
        language = row.get("language")
        if language not in ("en", "mr"):
            raise ValueError(f"{sid}: expected language en or mr")
        raw = row.get("options")
        if not isinstance(raw, list) or len(raw) < 2:
            raise ValueError(f"{sid}: expected at least two ordered options")
        options = tuple(_text(option, f"{sid} option") for option in raw)
        if len({option.casefold() for option in options}) != len(options):
            raise ValueError(f"{sid}: options must be distinct")
        proposed = row.get("proposed_answer")
        if proposed is not None and (type(proposed) is not int or not 1 <= proposed <= len(options)):
            raise ValueError(f"{sid}: proposed_answer must be a one-based option number")
        questions.append(Question(sid, key, q, _text(row.get("prompt"), f"{sid} prompt"),
                                  options, language, proposed))
        ids.add(sid)
        refs.add((key, q))
    return questions
