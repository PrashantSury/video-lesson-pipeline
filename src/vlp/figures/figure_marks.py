"""Resolve normalized prepared-PNG marks for validation, rendering and chunk fingerprints."""

from __future__ import annotations

import re
from typing import Any, NamedTuple

from vlp.lessons.lesson import QUESTION_KINDS, Lesson, LessonError
from vlp.util import read_json, sha256_file

_RESERVED = re.compile(r"(?:title|badge|tip|next|q|ans|why|heading|figure|caption|prompt|tag|timer|timers|[ropb]\d+)")
_CUE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


class Mark(NamedTuple):
    cue: str
    box: tuple[float, float, float, float]
    style: str
    opacity: float


def _line_boxes(lesson: Lesson, slide: dict[str, Any]) -> dict[str, Any]:
    png = lesson.figure_path(slide)
    path = png.with_suffix(".provenance.json")
    if path.is_symlink() or not path.is_file():
        raise LessonError(f"line marks require {path.name} beside the PNG")
    try:
        info = read_json(path)
    except (ValueError, OSError) as exc:
        raise LessonError(f"cannot read {path.name}: {exc}") from exc
    if not isinstance(info, dict) or info.get("png_sha256") != sha256_file(png):
        raise LessonError(f"stale {path.name}: png_sha256 does not match {png.name}, re-crop and review")
    if slide.get("figure_layout") == "evidence" and info.get("source_type", "pdf") != "pdf":
        raise LessonError("evidence layout requires a PDF source")
    lines = info.get("lines")
    if not isinstance(lines, list):
        raise LessonError(f"{path.name} needs a lines array")
    result = {}
    for line in lines:
        if not isinstance(line, dict) or not isinstance(line.get("id"), str) or line["id"] in result:
            raise LessonError(f"invalid or duplicate line id in {path.name}")
        result[line["id"]] = line.get("box")
    return result


def resolve_marks(lesson: Lesson, slide: dict[str, Any], used: set[str] | None = None) -> list[Mark]:
    evidence = slide.get("figure_layout") == "evidence"
    if not evidence and "figure_marks" not in slide and "figure_mark_mode" not in slide:
        return []
    if "figure" not in slide:
        raise LessonError("figure_marks and figure_mark_mode require a figure")
    lesson.figure_path(slide)
    if slide.get("figure_mark_mode", "active") not in ("active", "accumulate"):
        raise LessonError("figure_mark_mode must be active or accumulate")
    raw = slide.get("figure_marks", [])
    if not isinstance(raw, list):
        raise LessonError("figure_marks must be a list")
    if used is None:
        used = {cue for item in lesson.items(slide) for cue in item.cues}
    lines = _line_boxes(lesson, slide) if evidence else None
    if evidence and (not lines or len(lines) > 2 or not 1 <= len(raw) <= 2):
        raise LessonError("evidence layout requires a PDF crop of one or two lines and answer marks")
    marks = []
    for i, mark in enumerate(raw):
        field = f"figure_marks[{i}]"
        if not isinstance(mark, dict) or mark.keys() - {"cue", "box", "line", "style", "opacity"}:
            raise LessonError(f"{field} must contain only cue, box or line, style and opacity")
        cue = mark.get("cue")
        if not isinstance(cue, str) or not _CUE.fullmatch(cue):
            raise LessonError(f"{field} invalid or reserved cue {cue!r}")
        answer_line = cue == "ans" and slide.get("kind") in QUESTION_KINDS and "line" in mark
        if evidence and not answer_line:
            raise LessonError(f"{field} must use a provenance line and the @ans cue for evidence layout")
        if _RESERVED.fullmatch(cue) and not answer_line:
            raise LessonError(f"{field} invalid or reserved cue {cue!r}")
        if cue not in used:
            raise LessonError(f"{field} cue @{cue} missing from say")
        if ("box" in mark) == ("line" in mark):
            raise LessonError(f"{field} requires exactly one of box or line")
        if "line" in mark:
            if lines is None:
                lines = _line_boxes(lesson, slide)
            ident = mark["line"]
            if not isinstance(ident, str) or not ident or ident not in lines:
                raise LessonError(f"{field} unknown line id {ident!r}")
            box = lines[ident]
        else:
            box = mark["box"]
        if not (
            isinstance(box, list)
            and len(box) == 4
            and all(type(v) in (float, int) and 0 <= v <= 1 for v in box)
            and box[0] < box[2]
            and box[1] < box[3]
        ):
            raise LessonError(f"{field} box must be finite normalized coordinates with x0<x1 and y0<y1")
        style = mark.get("style", "highlight")
        if style not in ("highlight", "underline", "outline"):
            raise LessonError(f"{field} unsupported style {style!r}")
        limit = 0.6 if style == "highlight" else 1.0
        opacity = mark.get("opacity", 0.34 if style == "highlight" else 0.9)
        if type(opacity) not in (float, int) or not 0 < opacity <= limit:
            raise LessonError(f"{field} opacity must be greater than 0 and at most {limit}")
        marks.append(Mark(cue, (box[0], box[1], box[2], box[3]), style, opacity))
    return marks
