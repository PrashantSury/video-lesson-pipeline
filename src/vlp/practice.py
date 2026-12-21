"""Sprint 10.7: Multi-format competitive examination practice without invented options or answers.

Supports six assessment formats across different exams:
- ``mcq``: multiple-choice (requires real options; answer comes from a verified key or stays withheld)
- ``descriptive``: short/long written response with optional model answer
- ``math_solution``: step-by-step worked mathematical solution
- ``practical``: hands-on/lab practical assessment with rubric
- ``drawing``: drawing/art exercise with criterion rubric (never fabricated MCQ options)
- ``model_answer``: reference answer/marking scheme entry

Hard rules:
- Never invent MCQ options for non-choice formats.
- Never fall back to a guessed answer when a question is ``missing`` or ``disputed``.
- Rubric authority stays explicit; anything other than ``exam_authority`` stays ``needs_review``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

CHOICE_FORMATS = frozenset({"mcq"})
NON_CHOICE_FORMATS = frozenset({"descriptive", "math_solution", "practical", "drawing", "model_answer"})
ALL_FORMATS = CHOICE_FORMATS | NON_CHOICE_FORMATS
ANSWER_STATUSES = frozenset({"verified_key", "model_answer", "rubric", "missing", "disputed"})
DIFFICULTIES = frozenset({"easy", "medium", "hard"})
OFFICIAL_AUTHORITY = "exam_authority"

Record = dict[str, Any]


@dataclass(frozen=True)
class PracticeItem:
    id: str
    fmt: str
    topic: str
    prompt: str
    source_kind: str = "practice_set"  # previous_year | practice_set | revision
    answer_status: str = "missing"
    answer: Any = None
    explanation: str | None = None
    options: tuple[str, ...] = ()
    rubric: tuple[str, ...] = ()
    rubric_authority: str = "needs_review"
    difficulty: str | None = None
    weightage: float | None = None
    exam_year: int | None = None
    provenance: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.id.strip():
            errors.append("Practice item ID is required.")
        if self.fmt not in ALL_FORMATS:
            errors.append(f"Unsupported format: {self.fmt}")
        if not self.prompt.strip():
            errors.append(f"{self.id}: prompt text is required.")
        if self.answer_status not in ANSWER_STATUSES:
            errors.append(f"{self.id}: invalid answer_status '{self.answer_status}'.")
        if self.difficulty is not None and self.difficulty not in DIFFICULTIES:
            errors.append(f"{self.id}: invalid difficulty '{self.difficulty}'.")
        if self.weightage is not None and not (0 <= self.weightage <= 100):
            errors.append(f"{self.id}: weightage must be between 0 and 100.")
        if self.fmt in CHOICE_FORMATS:
            if len(self.options) < 2:
                errors.append(f"{self.id}: MCQ requires at least 2 real options.")
        elif self.options:
            errors.append(f"{self.id}: non-choice format '{self.fmt}' must not include invented MCQ options.")
        if self.answer_status == "verified_key" and self.answer is None:
            errors.append(f"{self.id}: verified_key item must supply its verified answer.")
        if self.answer_status == "disputed" and self.answer is not None:
            errors.append(f"{self.id}: disputed item must withhold its answer until resolved.")
        if self.fmt in {"drawing", "practical"} and self.answer_status == "rubric" and not self.rubric:
            errors.append(f"{self.id}: rubric-graded item must list at least one rubric criterion.")
        return errors

    def to_record(self) -> Record:
        """Render a safe, honest JSON record with explicit answer-withholding and review flags."""
        errs = self.validate()
        if errs:
            raise ValueError("; ".join(errs))
        withheld = self.answer_status in {"missing", "disputed"}
        needs_review = (
            withheld
            or (bool(self.rubric) and self.rubric_authority != OFFICIAL_AUTHORITY)
            or (self.answer_status == "model_answer" and self.rubric_authority != OFFICIAL_AUTHORITY)
        )
        return {
            "id": self.id,
            "format": self.fmt,
            "topic": self.topic,
            "prompt": self.prompt,
            "source_kind": self.source_kind,
            "answer_status": self.answer_status,
            "answer_withheld": withheld,
            "answer": None if withheld else self.answer,
            "explanation": None if withheld else self.explanation,
            "options": list(self.options) if self.fmt in CHOICE_FORMATS else [],
            "rubric": list(self.rubric),
            "rubric_authority": self.rubric_authority if self.rubric or self.answer_status == "model_answer" else None,
            "difficulty": self.difficulty,
            "weightage": self.weightage,
            "exam_year": self.exam_year,
            "needs_review": needs_review,
            "provenance": dict(self.provenance),
        }


def select_practice(
    items: list[PracticeItem],
    *,
    topic: str | None = None,
    formats: set[str] | None = None,
    source_kind: str | None = None,
    include_withheld: bool = True,
) -> list[PracticeItem]:
    """Filter practice items deterministically by topic, format, source kind, and answer availability."""
    out: list[PracticeItem] = []
    for item in items:
        if topic and item.topic != topic:
            continue
        if formats and item.fmt not in formats:
            continue
        if source_kind and item.source_kind != source_kind:
            continue
        if not include_withheld and item.answer_status in {"missing", "disputed"}:
            continue
        out.append(item)
    return sorted(out, key=lambda i: (i.exam_year or 0, i.topic, i.id), reverse=True)


def practice_coverage(items: list[PracticeItem]) -> dict[str, Any]:
    """Summarize practice counts honestly across format, answer status, source kind, and review state."""
    records = [item.to_record() for item in items]
    by_format: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_source: dict[str, int] = {}
    topics: dict[str, int] = {}
    for rec in records:
        by_format[rec["format"]] = by_format.get(rec["format"], 0) + 1
        by_status[rec["answer_status"]] = by_status.get(rec["answer_status"], 0) + 1
        by_source[rec["source_kind"]] = by_source.get(rec["source_kind"], 0) + 1
        topics[rec["topic"]] = topics.get(rec["topic"], 0) + 1
    return {
        "total": len(records),
        "verified": by_status.get("verified_key", 0),
        "missing": by_status.get("missing", 0),
        "disputed": by_status.get("disputed", 0),
        "needs_review": sum(1 for rec in records if rec["needs_review"]),
        "by_format": by_format,
        "by_status": by_status,
        "by_source": by_source,
        "by_topic": topics,
    }
