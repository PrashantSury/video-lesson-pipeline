"""Advisory estimates only. No inference from resolution or DPI alone."""

from __future__ import annotations

import math
from statistics import median, median_low
from typing import Any

from PIL import Image

from vlp.lesson import Lesson
from vlp.render.figure_layout import figure_layout
from vlp.render.text import FontBook
from vlp.render.theme import make_theme
from vlp.verification import read_record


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


def advisories(lesson: Lesson, style: dict[str, Any], theme: str) -> list[dict[str, Any]]:
    result = []
    video = style["video"]
    canvas = int(video["width"]), int(video["height"])
    base = None
    for i, slide in enumerate(lesson.slides, 1):
        if "figure" not in slide:
            continue
        info = evidence(lesson, slide)
        if not info:
            continue
        if base is None:
            base = make_theme(theme, FontBook(style, theme), *canvas)
        kind = slide["kind"]
        with Image.open(lesson.figure_path(slide)) as png:
            rect = figure_layout(
                kind,
                slide.get("figure_layout", "left"),
                canvas,
                base.for_kind(kind, slide),
                png.size,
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
