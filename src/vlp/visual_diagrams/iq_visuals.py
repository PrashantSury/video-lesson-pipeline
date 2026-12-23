"""Deterministic SVG generators for IQ and non-verbal reasoning diagrams (C2).

Supported kinds:
- iq_pattern_grid
- iq_mirror_water
- iq_series
- iq_venn
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from vlp.visual_diagrams.base import (
    DiagramSpec,
    DiagramValidationError,
    GeneratedDiagram,
    Palette,
    SvgCanvas,
    escape_xml,
    fmt,
    get_palette,
)

_MIRROR_LABELS: dict[str, dict[str, str]] = {
    "marathi": {
        "original": "मूळ आकृती",
        "mirror": "आरशातील प्रतिमा",
        "water": "पाण्यातील प्रतिमा",
        "mirror_axis": "आरसा (MN)",
        "water_axis": "पाण्याची पातळी",
    },
    "hindi": {
        "original": "मूल आकृति",
        "mirror": "दर्पण प्रतिबिंब",
        "water": "जल प्रतिबिंब",
        "mirror_axis": "दर्पण (MN)",
        "water_axis": "जल स्तर",
    },
    "english": {
        "original": "Original",
        "mirror": "Mirror Image",
        "water": "Water Image",
        "mirror_axis": "Mirror (MN)",
        "water_axis": "Water Surface",
    },
}


def _glyph_svg(
    shape: str,
    cx: float,
    cy: float,
    r: float,
    *,
    color: str,
    fill_mode: str = "solid",
    rotation: int = 0,
) -> str:
    """Return an SVG group for a deterministic geometric glyph centered at (cx, cy)."""
    fill = color if fill_mode == "solid" else "none"
    stroke = color
    sw = "3" if fill_mode != "solid" else "2"
    rot = f' transform="rotate({rotation} {fmt(cx)} {fmt(cy)})"' if rotation else ""
    kind = shape.strip().lower()

    if kind == "circle":
        body = (
            f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}" '
            f'fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="{sw}"/>'
        )
    elif kind == "square":
        body = (
            f'<rect x="{fmt(cx - r)}" y="{fmt(cy - r)}" width="{fmt(r * 2)}" height="{fmt(r * 2)}" '
            f'fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="{sw}" rx="3"/>'
        )
    elif kind == "triangle":
        pts = f"{fmt(cx)},{fmt(cy - r)} {fmt(cx - r)},{fmt(cy + r * 0.85)} {fmt(cx + r)},{fmt(cy + r * 0.85)}"
        body = f'<polygon points="{pts}" fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="{sw}"/>'
    elif kind == "diamond":
        pts = f"{fmt(cx)},{fmt(cy - r)} {fmt(cx + r)},{fmt(cy)} {fmt(cx)},{fmt(cy + r)} {fmt(cx - r)},{fmt(cy)}"
        body = f'<polygon points="{pts}" fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="{sw}"/>'
    elif kind == "arrow":
        pts = (
            f"{fmt(cx)},{fmt(cy - r)} {fmt(cx + r * 0.85)},{fmt(cy + r * 0.1)} "
            f"{fmt(cx + r * 0.32)},{fmt(cy + r * 0.1)} {fmt(cx + r * 0.32)},{fmt(cy + r)} "
            f"{fmt(cx - r * 0.32)},{fmt(cy + r)} {fmt(cx - r * 0.32)},{fmt(cy + r * 0.1)} "
            f"{fmt(cx - r * 0.85)},{fmt(cy + r * 0.1)}"
        )
        body = f'<polygon points="{pts}" fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="{sw}"/>'
    elif kind == "star":
        pts_list: list[str] = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            rad = r if i % 2 == 0 else r * 0.45
            pts_list.append(f"{fmt(cx + rad * math.cos(ang))},{fmt(cy + rad * math.sin(ang))}")
        pts_str = " ".join(pts_list)
        body = f'<polygon points="{pts_str}" fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="{sw}"/>'
    elif kind == "l_shape":
        pts = (
            f"{fmt(cx - r * 0.7)},{fmt(cy - r)} {fmt(cx - r * 0.15)},{fmt(cy - r)} "
            f"{fmt(cx - r * 0.15)},{fmt(cy + r * 0.45)} {fmt(cx + r * 0.85)},{fmt(cy + r * 0.45)} "
            f"{fmt(cx + r * 0.85)},{fmt(cy + r)} {fmt(cx - r * 0.7)},{fmt(cy + r)}"
        )
        body = f'<polygon points="{pts}" fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="{sw}"/>'
    elif kind == "flag":
        body = (
            f'<line x1="{fmt(cx - r * 0.5)}" y1="{fmt(cy - r)}" x2="{fmt(cx - r * 0.5)}" y2="{fmt(cy + r)}" '
            f'stroke="{escape_xml(stroke)}" stroke-width="3.5" stroke-linecap="round"/>'
            f'<polygon points="{fmt(cx - r * 0.5)},{fmt(cy - r)} {fmt(cx + r * 0.85)},{fmt(cy - r * 0.5)} '
            f'{fmt(cx - r * 0.5)},{fmt(cy)}" fill="{escape_xml(fill)}" stroke="{escape_xml(stroke)}" stroke-width="2"/>'
        )
    elif kind == "dot":
        body = f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r * 0.48)}" fill="{escape_xml(color)}"/>'
    else:
        raise DiagramValidationError(f"Unsupported IQ glyph shape {shape!r}")

    return f"<g{rot}>{body}</g>" if rot else body


def generate_iq_pattern_grid(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a 2x2..4x4 non-verbal reasoning pattern matrix with a '?' target cell."""
    params = spec.params
    rows = params.get("rows", 3)
    cols = params.get("cols", 3)
    if isinstance(rows, bool) or not isinstance(rows, int) or not (2 <= rows <= 4):
        raise DiagramValidationError(f"iq_pattern_grid rows must be an integer 2..4, got {rows!r}")
    if isinstance(cols, bool) or not isinstance(cols, int) or not (2 <= cols <= 4):
        raise DiagramValidationError(f"iq_pattern_grid cols must be an integer 2..4, got {cols!r}")

    cells_raw = params.get("cells")
    if not isinstance(cells_raw, list) or not cells_raw:
        raise DiagramValidationError("iq_pattern_grid requires a non-empty 'cells' list")

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    caption = str(params.get("caption", "")).strip()
    avail_h = spec.height - top_y - (84.0 if caption else 36.0)
    avail_w = spec.width - 64.0
    gap = 12.0
    cell_size = min((avail_h - gap * (rows - 1) - 24.0) / rows, (avail_w - gap * (cols - 1) - 24.0) / cols, 124.0)
    grid_w = cols * cell_size + (cols - 1) * gap
    grid_h = rows * cell_size + (rows - 1) * gap
    start_x = (spec.width - grid_w) / 2.0
    start_y = top_y + 12.0 + (avail_h - grid_h) / 2.0

    canvas.rect(
        start_x - 16,
        start_y - 16,
        grid_w + 32,
        grid_h + 32,
        fill=p.surface,
        stroke=p.border,
        stroke_width=1.5,
        rx=16,
        ry=16,
    )

    cell_map: dict[tuple[int, int], Mapping[str, Any]] = {}
    for idx, cell in enumerate(cells_raw):
        if not isinstance(cell, Mapping):
            raise DiagramValidationError(f"iq_pattern_grid cells[{idx}] must be a mapping")
        r = cell.get("row", idx // cols)
        c = cell.get("col", idx % cols)
        if isinstance(r, bool) or not isinstance(r, int) or not (0 <= r < rows):
            raise DiagramValidationError(f"cells[{idx}].row ({r}) out of bounds for rows={rows}")
        if isinstance(c, bool) or not isinstance(c, int) or not (0 <= c < cols):
            raise DiagramValidationError(f"cells[{idx}].col ({c}) out of bounds for cols={cols}")
        cell_map[(r, c)] = cell

    for r in range(rows):
        for c in range(cols):
            x = start_x + c * (cell_size + gap)
            y = start_y + r * (cell_size + gap)
            cx = x + cell_size / 2.0
            cy = y + cell_size / 2.0
            cell = cell_map.get((r, c), {})
            is_target = bool(cell.get("is_target", False))

            if is_target:
                canvas.rect(
                    x, y, cell_size, cell_size,
                    fill=p.accent_soft, stroke=p.accent, stroke_width=2.6, rx=12, ry=12, dash="6 4",
                )
                canvas.text(cx, cy, "?", size=38, weight="700", fill=p.accent)
            else:
                canvas.rect(x, y, cell_size, cell_size, fill=p.surface_alt, stroke=p.border, stroke_width=1.6, rx=12, ry=12)
                text_val = str(cell.get("text", "")).strip()
                shape = str(cell.get("shape", "")).strip().lower()
                if text_val and (not shape or shape == "text"):
                    canvas.text(cx, cy, text_val, size=24, weight="700", fill=p.ink)
                elif shape:
                    color = str(cell.get("color") or p.series[(r + c) % len(p.series)])
                    fill_mode = str(cell.get("fill", "solid")).strip().lower()
                    rotation = int(cell.get("rotation", 0))
                    count = int(cell.get("count", 1))
                    if not (1 <= count <= 4):
                        raise DiagramValidationError(f"cells[({r},{c})].count must be 1..4, got {count}")
                    if count == 1:
                        canvas.add_raw(
                            _glyph_svg(shape, cx, cy, cell_size * 0.28, color=color, fill_mode=fill_mode, rotation=rotation)
                        )
                    else:
                        sub_r = cell_size * 0.14
                        spread = cell_size * 0.21
                        offsets = (
                            [(-spread, 0.0), (spread, 0.0)]
                            if count == 2
                            else [(0.0, -spread), (-spread, spread), (spread, spread)]
                            if count == 3
                            else [(-spread, -spread), (spread, -spread), (-spread, spread), (spread, spread)]
                        )
                        for dx, dy in offsets:
                            canvas.add_raw(
                                _glyph_svg(shape, cx + dx, cy + dy, sub_r, color=color, fill_mode=fill_mode, rotation=rotation)
                            )
                if text_val and shape and shape != "text":
                    canvas.text(cx, y + cell_size - 14, text_val, size=13, weight="700", fill=p.muted)

    if caption:
        bar_y = spec.height - 58.0
        canvas.rect(32, bar_y, spec.width - 64, 42, fill=p.primary_soft, stroke=p.primary, stroke_width=1.4, rx=12, ry=12)
        canvas.text(spec.width / 2, bar_y + 21, caption, size=17, weight="700", fill=p.primary)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def _render_box_elements(
    elements: list[Mapping[str, Any]],
    bx: float,
    by: float,
    bw: float,
    bh: float,
    palette: Palette,
    *,
    mirror_x: bool = False,
    mirror_y: bool = False,
) -> list[str]:
    """Render normalized primitive shapes inside a box, optionally reflected across X or Y."""
    fragments: list[str] = []
    cx = bx + bw / 2.0
    cy = by + bh / 2.0
    for idx, el in enumerate(elements):
        ex = float(el.get("x", 0.5))
        ey = float(el.get("y", 0.5))
        if not (0.0 <= ex <= 1.0 and 0.0 <= ey <= 1.0):
            raise DiagramValidationError(f"iq_mirror_water element[{idx}] coordinates must be in [0, 1]")
        size = float(el.get("size", 0.24))
        px = bx + ex * bw
        py = by + ey * bh
        r = min(bw, bh) * max(0.08, min(0.36, size))
        color = str(el.get("color") or palette.series[idx % len(palette.series)])
        shape = str(el.get("shape", "flag")).strip().lower()
        fill_mode = str(el.get("fill", "solid")).strip().lower()
        if shape == "letter":
            ch = str(el.get("text", "F")).strip() or "F"
            fragments.append(
                f'<text x="{fmt(px)}" y="{fmt(py)}" font-family="\'Noto Sans Devanagari\', \'Noto Sans\', sans-serif" '
                f'font-size="{int(r * 2.2)}" font-weight="700" fill="{escape_xml(color)}" '
                f'text-anchor="middle" dominant-baseline="middle">{escape_xml(ch)}</text>'
            )
        else:
            fragments.append(_glyph_svg(shape, px, py, r, color=color, fill_mode=fill_mode))

    if mirror_x:
        return [f'<g transform="translate({fmt(2 * cx)}, 0) scale(-1, 1)">{"".join(fragments)}</g>']
    if mirror_y:
        return [f'<g transform="translate(0, {fmt(2 * cy)}) scale(1, -1)">{"".join(fragments)}</g>']
    return fragments


def generate_iq_mirror_water(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a mirror-image (vertical axis) or water-image (horizontal axis) reflection diagram."""
    params = spec.params
    mode = str(params.get("mode", "mirror")).strip().lower()
    if mode not in {"mirror", "water"}:
        raise DiagramValidationError(f"iq_mirror_water mode must be 'mirror' or 'water', got {mode!r}")

    elements_raw = params.get("elements", params.get("shapes"))
    if not isinstance(elements_raw, list) or not elements_raw:
        raise DiagramValidationError("iq_mirror_water requires a non-empty 'elements' (or 'shapes') list")
    for idx, el in enumerate(elements_raw):
        if not isinstance(el, Mapping):
            raise DiagramValidationError(f"iq_mirror_water elements[{idx}] must be a mapping")

    defaults = _MIRROR_LABELS[spec.medium]
    src_label = str(params.get("source_label") or defaults["original"]).strip()
    ref_label = str(params.get("reflected_label") or defaults[mode]).strip()
    axis_label = str(params.get("axis_label") or defaults[f"{mode}_axis"]).strip()
    show_reflection = bool(params.get("show_reflection", True))

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    card_x, card_y = 28.0, top_y + 12.0
    card_w, card_h = spec.width - 56.0, spec.height - top_y - 36.0
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    if mode == "mirror":
        mid_x = card_x + card_w / 2.0
        box_w = min(280.0, card_w * 0.36)
        box_h = min(260.0, card_h - 104.0)
        box_y = card_y + (card_h - box_h) / 2.0 + 10.0
        left_x = mid_x - 36.0 - box_w
        right_x = mid_x + 36.0

        canvas.text(left_x + box_w / 2, box_y - 22, src_label, size=17, weight="700", fill=p.primary)
        canvas.text(right_x + box_w / 2, box_y - 22, ref_label, size=17, weight="700", fill=p.secondary)

        canvas.rect(left_x, box_y, box_w, box_h, fill=p.surface_alt, stroke=p.primary, stroke_width=2.2, rx=12, ry=12)
        for frag in _render_box_elements(elements_raw, left_x, box_y, box_w, box_h, p):
            canvas.add_raw(frag)

        canvas.line(mid_x, box_y - 10, mid_x, box_y + box_h + 10, stroke=p.accent, stroke_width=3.2, dash="8 5")
        for ty in range(int(box_y), int(box_y + box_h), 18):
            canvas.line(mid_x, float(ty), mid_x + 8.0, float(ty + 8), stroke=p.accent, stroke_width=1.5)
        canvas.text(mid_x, box_y + box_h + 30, axis_label, size=15, weight="700", fill=p.accent)

        if show_reflection:
            canvas.rect(right_x, box_y, box_w, box_h, fill=p.surface_alt, stroke=p.secondary, stroke_width=2.2, rx=12, ry=12)
            for frag in _render_box_elements(elements_raw, right_x, box_y, box_w, box_h, p, mirror_x=True):
                canvas.add_raw(frag)
        else:
            canvas.rect(
                right_x, box_y, box_w, box_h,
                fill=p.accent_soft, stroke=p.accent, stroke_width=2.4, rx=12, ry=12, dash="6 4",
            )
            canvas.text(right_x + box_w / 2, box_y + box_h / 2, "?", size=48, weight="700", fill=p.accent)
    else:
        mid_y = card_y + card_h / 2.0
        box_w = min(340.0, card_w * 0.50)
        box_h = min(145.0, (card_h - 90.0) / 2.0)
        bx = card_x + (card_w - box_w) / 2.0
        top_box_y = mid_y - 24.0 - box_h
        bot_box_y = mid_y + 24.0

        canvas.text(bx - 24, top_box_y + box_h / 2, src_label, size=17, weight="700", fill=p.primary, anchor="end")
        canvas.text(bx - 24, bot_box_y + box_h / 2, ref_label, size=17, weight="700", fill=p.secondary, anchor="end")

        canvas.rect(bx, top_box_y, box_w, box_h, fill=p.surface_alt, stroke=p.primary, stroke_width=2.2, rx=12, ry=12)
        for frag in _render_box_elements(elements_raw, bx, top_box_y, box_w, box_h, p):
            canvas.add_raw(frag)

        canvas.line(bx - 30, mid_y, bx + box_w + 30, mid_y, stroke=p.secondary, stroke_width=3.2, dash="8 5")
        canvas.text(bx + box_w + 46, mid_y, axis_label, size=15, weight="700", fill=p.secondary, anchor="start")

        if show_reflection:
            canvas.rect(bx, bot_box_y, box_w, box_h, fill=p.surface_alt, stroke=p.secondary, stroke_width=2.2, rx=12, ry=12)
            for frag in _render_box_elements(elements_raw, bx, bot_box_y, box_w, box_h, p, mirror_y=True):
                canvas.add_raw(frag)
        else:
            canvas.rect(
                bx, bot_box_y, box_w, box_h,
                fill=p.accent_soft, stroke=p.accent, stroke_width=2.4, rx=12, ry=12, dash="6 4",
            )
            canvas.text(bx + box_w / 2, bot_box_y + box_h / 2, "?", size=44, weight="700", fill=p.accent)

    for el in elements_raw:
        if str(el.get("shape", "")).strip().lower() == "letter":
            ch = str(el.get("text", "")).strip()
            if ch:
                canvas.record_label(ch)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_iq_series(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a horizontal progression series of 2..6 boxes connected by arrows with optional '?' box."""
    params = spec.params
    steps_raw = params.get("steps")
    if not isinstance(steps_raw, list) or not (2 <= len(steps_raw) <= 6):
        raise DiagramValidationError("iq_series requires 'steps' list with 2 to 6 items")

    show_q = bool(params.get("show_question_box", True))
    rule_hint = str(params.get("rule_hint", "")).strip()

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    card_x, card_y = 28.0, top_y + 12.0
    card_w = spec.width - 56.0
    card_h = spec.height - top_y - (88.0 if rule_hint else 36.0)
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    total_boxes = len(steps_raw) + (1 if show_q else 0)
    arrow_gap = 34.0
    inner_w = card_w - 64.0
    box_w = min(132.0, (inner_w - arrow_gap * (total_boxes - 1)) / total_boxes)
    box_h = min(168.0, card_h - 84.0)
    row_w = total_boxes * box_w + (total_boxes - 1) * arrow_gap
    start_x = card_x + (card_w - row_w) / 2.0
    box_y = card_y + (card_h - box_h) / 2.0

    arrow_end = canvas.add_arrow_marker("series-arrow", p.muted)

    for idx, step in enumerate(steps_raw):
        if not isinstance(step, Mapping):
            raise DiagramValidationError(f"iq_series steps[{idx}] must be a mapping")
        bx = start_x + idx * (box_w + arrow_gap)
        cx = bx + box_w / 2.0
        cy = box_y + box_h / 2.0
        color = str(step.get("color") or p.series[idx % len(p.series)])
        highlight = bool(step.get("highlight", False))
        canvas.rect(
            bx,
            box_y,
            box_w,
            box_h,
            fill=p.primary_soft if highlight else p.surface_alt,
            stroke=color,
            stroke_width=2.4 if highlight else 1.8,
            rx=12,
            ry=12,
        )

        label = str(step.get("label", "")).strip()
        if label:
            canvas.text(cx, box_y - 18, label, size=14, weight="700", fill=p.muted)

        shape = str(step.get("shape", "")).strip().lower()
        value = str(step.get("value", "")).strip()
        if shape:
            rot = int(step.get("rotation", 0))
            fill_mode = str(step.get("fill", "solid")).strip().lower()
            count = int(step.get("count", 1))
            if count == 1:
                canvas.add_raw(
                    _glyph_svg(
                        shape, cx, cy - (10 if value else 0), min(box_w, box_h) * 0.25,
                        color=color, fill_mode=fill_mode, rotation=rot,
                    )
                )
            else:
                r_sub = min(box_w, box_h) * 0.11
                cols_g = min(count, 3)
                rows_g = math.ceil(count / cols_g)
                for k in range(count):
                    gr, gc = k // cols_g, k % cols_g
                    gx = cx + (gc - (cols_g - 1) / 2.0) * (r_sub * 2.5)
                    gy = cy + (gr - (rows_g - 1) / 2.0) * (r_sub * 2.5) - (10 if value else 0)
                    canvas.add_raw(_glyph_svg(shape, gx, gy, r_sub, color=color, fill_mode=fill_mode, rotation=rot))
            if value:
                canvas.text(cx, box_y + box_h - 22, value, size=18, weight="700", fill=p.ink)
        elif value:
            canvas.text(cx, cy, value, size=28, weight="700", fill=color)

        if idx < total_boxes - 1:
            ax1 = bx + box_w + 5
            ax2 = bx + box_w + arrow_gap - 6
            canvas.line(ax1, cy, ax2, cy, stroke=p.muted, stroke_width=2.5, marker_end=arrow_end)

    if show_q:
        qx = start_x + len(steps_raw) * (box_w + arrow_gap)
        canvas.rect(qx, box_y, box_w, box_h, fill=p.accent_soft, stroke=p.accent, stroke_width=2.6, rx=12, ry=12, dash="6 4")
        canvas.text(qx + box_w / 2.0, box_y + box_h / 2.0, "?", size=42, weight="700", fill=p.accent)

    if rule_hint:
        bar_y = spec.height - 62.0
        canvas.rect(28, bar_y, spec.width - 56, 44, fill=p.primary_soft, stroke=p.primary, stroke_width=1.5, rx=12, ry=12)
        canvas.text(spec.width / 2, bar_y + 22, rule_hint, size=17, weight="700", fill=p.primary)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_iq_venn(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a 2-circle or 3-circle Venn diagram with set labels and region items."""
    params = spec.params
    sets_raw = params.get("sets")
    if not isinstance(sets_raw, list) or len(sets_raw) not in (2, 3):
        raise DiagramValidationError("iq_venn requires 'sets' list of length 2 or 3")

    parsed_sets: list[dict[str, Any]] = []
    for idx, s in enumerate(sets_raw):
        if not isinstance(s, Mapping):
            raise DiagramValidationError(f"iq_venn sets[{idx}] must be a mapping")
        name = str(s.get("name", "")).strip()
        if not name:
            raise DiagramValidationError(f"iq_venn sets[{idx}].name must be non-empty")
        items = [str(it).strip() for it in s.get("items", []) if str(it).strip()] if isinstance(s.get("items"), list) else []
        parsed_sets.append({"name": name, "items": items, "color": str(s.get("color", "")).strip()})

    intersections = params.get("intersections", {})
    if not isinstance(intersections, Mapping):
        raise DiagramValidationError("iq_venn 'intersections' must be a mapping")

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    card_x, card_y = 28.0, top_y + 12.0
    card_w, card_h = spec.width - 56.0, spec.height - top_y - 36.0
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    univ = str(params.get("universal_label", "")).strip()
    if univ:
        canvas.text(card_x + 22, card_y + 24, univ, size=15, weight="700", fill=p.muted, anchor="start")

    cx = card_x + card_w / 2.0
    cy = card_y + card_h / 2.0 + 10.0

    def _fmt_region(val: Any) -> str:
        if isinstance(val, list):
            return ", ".join(str(x).strip() for x in val if str(x).strip())
        return str(val).strip()

    if len(parsed_sets) == 2:
        r = min(132.0, card_h * 0.36)
        dx = r * 0.62
        centers = [(cx - dx, cy), (cx + dx, cy)]
        label_pos = [(cx - dx - 40, cy - r - 20), (cx + dx + 40, cy - r - 20)]
        item_pos = [(cx - dx - r * 0.35, cy), (cx + dx + r * 0.35, cy)]

        for idx, (s, (sx, sy)) in enumerate(zip(parsed_sets, centers, strict=True)):
            col = s["color"] or p.series[idx % len(p.series)]
            canvas.circle(sx, sy, r, fill=col, stroke=col, stroke_width=3.0, opacity=0.18)
            canvas.circle(sx, sy, r, fill="none", stroke=col, stroke_width=3.0)
            lx, ly = label_pos[idx]
            canvas.text(lx, ly, s["name"], size=18, weight="700", fill=col)
            if s["items"]:
                ix, iy = item_pos[idx]
                canvas.text(ix, iy, ", ".join(s["items"]), size=16, weight="600", fill=p.ink)

        both_val = intersections.get("0_1", intersections.get("both", ""))
        both_text = _fmt_region(both_val)
        if both_text:
            canvas.text(cx, cy, both_text, size=17, weight="700", fill=p.ink)
    else:
        r = min(114.0, card_h * 0.30)
        centers = [
            (cx - r * 0.58, cy - r * 0.30),
            (cx + r * 0.58, cy - r * 0.30),
            (cx, cy + r * 0.56),
        ]
        label_pos = [
            (cx - r * 1.45, cy - r * 1.05),
            (cx + r * 1.45, cy - r * 1.05),
            (cx, cy + r * 1.72),
        ]
        item_pos = [
            (cx - r * 0.92, cy - r * 0.42),
            (cx + r * 0.92, cy - r * 0.42),
            (cx, cy + r * 0.96),
        ]
        for idx, (s, (sx, sy)) in enumerate(zip(parsed_sets, centers, strict=True)):
            col = s["color"] or p.series[idx % len(p.series)]
            canvas.circle(sx, sy, r, fill=col, stroke=col, stroke_width=2.8, opacity=0.16)
            canvas.circle(sx, sy, r, fill="none", stroke=col, stroke_width=2.8)
            lx, ly = label_pos[idx]
            canvas.text(lx, ly, s["name"], size=17, weight="700", fill=col)
            if s["items"]:
                ix, iy = item_pos[idx]
                canvas.text(ix, iy, ", ".join(s["items"]), size=15, weight="600", fill=p.ink)

        region_coords: dict[str, tuple[float, float]] = {
            "0_1": (cx, cy - r * 0.48),
            "0_2": (cx - r * 0.48, cy + r * 0.25),
            "1_2": (cx + r * 0.48, cy + r * 0.25),
            "0_1_2": (cx, cy + r * 0.02),
            "all": (cx, cy + r * 0.02),
        }
        for key, coord in region_coords.items():
            if key in intersections:
                txt = _fmt_region(intersections[key])
                if txt:
                    canvas.text(coord[0], coord[1], txt, size=15, weight="700", fill=p.ink)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)
