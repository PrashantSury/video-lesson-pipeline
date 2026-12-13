"""Planner-owned crop requests. Never accept workflow state from a planner."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from vlp.lesson import FIGURE_NAME, SLIDE_ID, Lesson, LessonError
from vlp.util import atomic_write_json, is_windows_reserved, read_json

CHOICES = {
    "role": ["passage", "poem", "stanza", "evidence", "diagram", "illustration"],
    "purpose": ["reading", "explanation", "translation", "reference", "diagram"],
    "figure_layout": ["left", "full"],
}
FIELDS = set(CHOICES) | set(
    ["id", "slide", "source", "page", "printed_page", "anchor_from", "anchor_to", "occurrence", "bbox", "name", "notes"]
)


def safe_path(root: Path, relative: str) -> Path:
    path = root
    for part in relative.replace("\\", "/").split("/"):
        if part in ("", ".", "..") or ":" in part or "\0" in part or part.endswith((" ", ".")) or is_windows_reserved(part):
            raise LessonError(f"unsafe relative path: {relative}")
        path /= part
        if path.is_symlink() or path.resolve() != root.resolve() / path.relative_to(root):
            raise LessonError(f"symlink or path escape: {relative}")
    return path


def source_path(root: Path, source: str) -> Path:
    if not isinstance(source, str) or not source.lower().endswith(".pdf"):
        raise LessonError("source must be a relative PDF path")
    try:
        return safe_path(root, source)
    except (OSError, RuntimeError, ValueError) as exc:
        raise LessonError(f"source: {exc}") from exc


def validate_crop(d: dict[str, Any], root: Path) -> None:
    source_path(root, d.get("source", ""))
    name = d.get("name")
    if not isinstance(name, str) or not FIGURE_NAME.fullmatch(name) or is_windows_reserved(name):
        raise LessonError("name must be a safe PNG filename like passage.png")
    for key in ("page", "occurrence"):
        value = d.get(key, 1 if key == "occurrence" else None)
        if type(value) is not int or value < 1:
            raise LessonError(f"{key} must be a positive integer")
    for key in ("anchor_from", "anchor_to", "printed_page", "notes"):
        value = d.get(key)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise LessonError(f"{key} must be a nonempty string")
    box = d.get("bbox")
    if not d.get("anchor_from"):
        for key in ("anchor_to", "occurrence"):
            if key in d:
                raise LessonError(f"{key} requires anchor_from")
    if (box is None) == (not d.get("anchor_from")):
        raise LessonError("provide exactly one of bbox or anchor_from")
    if box is not None and not (
        isinstance(box, list)
        and len(box) == 4
        and all(type(x) in (float, int) and -math.inf < x < math.inf for x in box)
        and box[0] < box[2]
        and box[1] < box[3]
    ):
        raise LessonError("bbox requires four ordered finite PDF coordinates")


class Directives(list[dict[str, Any]]):
    def validate_against_lesson(self, lesson: Lesson) -> None:
        ids = {slide.get("id") for slide in lesson.slides}
        for d in self:
            if d["slide"] not in ids:
                raise LessonError(f"{d['id']}: unknown slide {d['slide']}")


def validate(data: Any, root: Path) -> Directives:
    if not isinstance(data, dict):
        raise LessonError("expected a versioned figures object")
    extra = data.keys() - {"version", "figures"}
    if extra:
        raise LessonError(f"unexpected fields: {sorted(extra)}")
    if type(data.get("version")) is not int or data["version"] != 1:
        raise LessonError("figures version must be 1")
    if not isinstance(data.get("figures"), list):
        raise LessonError("figures must be a list")
    seen: set[str] = set()
    for i, d in enumerate(data["figures"]):
        if not isinstance(d, dict):
            raise LessonError(f"figures[{i}] must be an object")
        if d.keys() - FIELDS:
            raise LessonError(f"figures[{i}] forbidden fields: {sorted(d.keys() - FIELDS)}")
        for key in ("id", "slide"):
            if not isinstance(d.get(key), str) or not SLIDE_ID.fullmatch(d[key]):
                raise LessonError(f"figures[{i}].{key} must be a slide slug")
        for key, choices in CHOICES.items():
            if d.get(key, "left") not in choices:
                raise LessonError(f"{key} must be one of {choices}")
        validate_crop(d, root)
        for key in ("id", "name"):
            value = d[key].casefold()
            if value in seen:
                raise LessonError(f"duplicate {key}: {value}")
            seen.add(value)
    return Directives(data["figures"])


def load(path: Path, root: Path) -> Directives:
    if not path.exists():
        return Directives()
    try:
        data = read_json(path)
    except ValueError as exc:
        raise LessonError(f"{path}: invalid JSON: {exc}") from exc
    return validate(data, root)


def save(path: Path, root: Path, figures: Any) -> None:
    data = {"version": 1, "figures": figures}
    validate(data, root)
    atomic_write_json(path, data)
