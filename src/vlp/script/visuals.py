"""Expose verified facts to the planner without disclosing local filenames of sources or rights notes."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from vlp.figures import figures, verification
from vlp.lessons.lesson import Lesson, LessonError


def reference(info: dict[str, Any]) -> dict[str, Any]:
    result = {"page": info["page"], "type": info.get("source_type", "pdf")}
    for field in ("book_title", "printed_page", "publisher", "edition", "subject", "class", "source_url"):
        value = info.get(field)
        if not isinstance(value, str) or not value.strip() or "\\" in value:
            continue
        if field == "source_url":
            try:
                url = urlsplit(value)
            except ValueError:
                continue
            if url.scheme not in ("http", "https") or not url.hostname or url.username:
                continue
        elif "/" in value or ":" in value[:2]:
            continue
        result[field] = value
    return result


def inventory(path: Path, root: Path) -> list[dict[str, Any]]:
    result = []
    for d in figures.proposals(path, root):
        evidence = verification.inspect(path, root, d)
        if evidence.verification != "verified":
            continue
        info = evidence.info
        result.append(
            dict(
                filename=d["name"],
                slide=d["slide"],
                role=d["role"],
                purpose=d["purpose"],
                line_ids=[line["id"] for line in info["lines"]],
                figure_layout=d.get("figure_layout", "left"),
                source=reference(info),
                warnings=info["warnings"],
            )
        )
    return result


def validate_generated(lesson: Lesson, root: Path, plan: str, provided: list[dict[str, Any]]) -> None:
    directives = figures.proposals(lesson.path, root)
    directives.validate_against_lesson(lesson)
    expected = figures.plan_ids(plan, required=bool(directives)) if plan else []
    if expected and [s.get("id") for s in lesson.slides] != expected:
        raise LessonError("generated slides must preserve saved plan slide IDs in order")
    current = inventory(lesson.path, root)
    for slide in lesson.slides:
        if "figure" not in slide:
            continue
        name = slide["figure"]
        if not any(item["filename"] == name and item["slide"] == slide.get("id") and item in provided for item in current):
            raise LessonError(
                f"figure {name!r} on {slide.get('id')} is unknown, unverified, stale, rejected or for another slide"
            )
        lesson.figure_path(slide)
