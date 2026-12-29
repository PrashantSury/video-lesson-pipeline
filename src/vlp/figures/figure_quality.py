"""Advisory estimates only. No inference from resolution or DPI alone."""

from __future__ import annotations

import contextlib
import math
import unicodedata
from pathlib import Path
from statistics import median, median_low
from typing import Any

from PIL import Image

from vlp.figures import figures
from vlp.figures.verification import read_record
from vlp.lessons.lesson import Lesson, LessonError, Speech
from vlp.render.figure_layout import Placement, figure_layout
from vlp.render.text import FontBook
from vlp.render.theme import Theme, make_theme
from vlp.sources import pdf_lines
from vlp.util import sha256_json


def evidence(lesson: Lesson, slide: dict[str, Any]) -> dict[str, Any]:
    try:
        path = lesson.figure_path(slide)
        info, _ = read_record(path.with_suffix(".provenance.json"))
        if info.get("png_sha256") == lesson.figure_digest(slide):
            return info
    except (ValueError, OSError):
        pass
    return {}


def positive(n: Any) -> bool:
    return type(n) in (float, int) and 0 < n < math.inf


def measure(info: dict[str, Any], scale: float, height: int, q: dict[str, Any]) -> dict[str, Any] | None:
    lines = info.get("lines")
    if not isinstance(lines, list):
        return None
    body = [
        line
        for line in lines
        if isinstance(line, dict) and isinstance(line.get("text"), str) and sum(c.isalnum() for c in line["text"]) >= 2
    ]

    def representative(key: str) -> float | None:
        values = [line[key] for line in body if positive(line.get(key))]
        if not values or len(values) * 2 < len(body):
            return None
        typical = median_low(values)
        return median(v for v in values if v <= 1.4 * typical)

    points = representative("font_size_pt")
    pitch = representative("height_px")
    ratio = q.get("figure_line_pitch_to_em", 1.5)
    if (
        points
        and positive(info.get("dpi"))
        and (len(body) == 1 or sum(positive(line.get("font_size_pt")) for line in body) > len(body) / 2)
    ):
        prepared = points * info["dpi"] / 72
        method = "font-size"
    elif pitch and positive(ratio):
        prepared = pitch / ratio
        method = "line-pitch-estimate"
    else:
        return None
    em = prepared * scale
    good, acceptable, warning = [q["figure_" + name + "_px"] * height / 1080 for name in ("good", "acceptable", "warning")]
    band = "good" if em >= good else "acceptable" if em >= acceptable else "warning" if em >= warning else "strong warning"
    return dict(em_px=round(em, 2), method=method, band=band, threshold_px=round(acceptable, 2))


def evidence_placement(
    info: dict[str, Any], canvas: tuple[int, int], theme: Theme, size: tuple[int, int], qa: dict[str, Any]
) -> tuple[Placement, bool, dict[str, Any] | None]:
    """Choose the larger answer reveal only when a measured side panel is undersized."""
    side = figure_layout("mcq", "evidence", canvas, theme, size)
    estimate = measure(info, side.image.height / size[1], canvas[1], qa)
    if not estimate or "warning" not in estimate["band"] or canvas[1] < 900:
        return side, False, estimate
    wide = figure_layout("mcq", "evidence-wide", canvas, theme, size)
    enlarged = measure(info, wide.image.height / size[1], canvas[1], qa)
    if enlarged and enlarged["em_px"] > estimate["em_px"]:
        return wide, True, enlarged
    return side, False, estimate


def words(text: str) -> list[str]:
    clean = pdf_lines.normalize(text).casefold()
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in clean).split()


def mismatch(info: dict[str, Any], purpose: str, narration: str) -> bool:
    minimum = {"reading": 0.3, "explanation": 0.1, "reference": 0.0}.get(purpose)
    text = info.get("extracted_text")
    if minimum is None or not isinstance(text, str) or not text or "legacy font" in str(info.get("warnings")):
        return False
    if pdf_lines.damaged([pdf_lines.Line(text, None, 0)]):
        return False
    lines = info.get("lines")
    if not isinstance(lines, list) or not lines:
        return False
    for line in lines:
        if not isinstance(line, dict):
            return False
        confidence = line.get("confidence")
        ocr = confidence is not None or info.get("method") == "ocr-anchor"
        if ocr and (confidence is None or not positive(confidence) or not 80 <= confidence <= 100):
            return False
    source, spoken = words(text), words(narration)
    if min(len(source), len(spoken)) < (10 if purpose == "reference" else 5):
        return False

    def scripts(tokens: list[str]) -> set[str]:
        return {unicodedata.name(c, "").split(" ")[0] for word in tokens for c in word if c.isalpha()}

    script = scripts(source)
    if len(script) != 1 or script != scripts(spoken):
        return False
    common = set(source).intersection(spoken)
    return not common or len(common) / len(set(source)) < minimum


def advisories(lesson: Lesson, style: dict[str, Any], theme: str, sources_root: Path | None = None) -> list[dict[str, Any]]:
    result = []
    video = style["video"]
    canvas = int(video["width"]), int(video["height"])
    base = None
    purposes = {}
    if sources_root and any("figure" in slide for slide in lesson.slides):
        with contextlib.suppress(LessonError, OSError, ValueError):
            purposes = {
                (d["slide"], d["name"], sha256_json(d)): d["purpose"] for d in figures.proposals(lesson.path, sources_root)
            }
    for i, slide in enumerate(lesson.slides, 1):
        if "figure" not in slide:
            continue
        info = evidence(lesson, slide)
        if not info:
            continue
        purpose = purposes.get((slide.get("id"), slide["figure"], str(info.get("directive_hash"))))
        if purpose:
            narration = " ".join(item.text for item in lesson.items(slide) if isinstance(item, Speech))
            if mismatch(info, purpose, narration):
                result.append(dict(slide=slide["id"], figure=slide["figure"], message="Check that the right lines are shown."))
        if base is None:
            base = make_theme(theme, FontBook(style, theme), *canvas)
        kind = slide["kind"]
        with Image.open(lesson.figure_path(slide)) as png:
            slide_theme = base.for_kind(kind, slide)
            if slide.get("figure_layout") == "evidence":
                _, _, estimate = evidence_placement(info, canvas, slide_theme, png.size, style["qa"])
            else:
                rect = figure_layout(
                    kind, slide.get("figure_layout", "left"), canvas, slide_theme, png.size,
                    caption=bool(slide.get("body")),
                ).image
                estimate = measure(info, rect.height / png.height, canvas[1], style["qa"])
        if estimate and "warning" in estimate["band"]:
            suggestion = "Try a shorter crop or split the passage."
            if kind == "text" and slide.get("figure_layout", "left") == "left":
                suggestion = "Consider figure_layout full or a shorter crop."
            detail = (
                f"{estimate['band']}: {estimate['em_px']} px ({estimate['method']}), "
                f"acceptable from {estimate['threshold_px']} px. {suggestion}"
            )
            result.append(dict(slide=slide.get("id") or str(i), figure=slide["figure"], message=detail, **estimate))
    return result


def describe(row: dict[str, Any]) -> str:
    return f"Slide {row['slide']} ({row['figure']}): {row['message']}"
