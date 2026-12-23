"""Deterministic SVG generators for mathematics and geometry diagrams (C2).

Supported kinds:
- number_line
- place_value
- fraction_bar
- geometry_figure
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from vlp.visual_diagrams.base import (
    DiagramSpec,
    DiagramValidationError,
    GeneratedDiagram,
    SvgCanvas,
    fmt,
    get_palette,
)

_PLACE_HEADERS: dict[str, tuple[str, ...]] = {
    "marathi": ("एकक", "दशक", "शतक", "हजार", "दशहजार", "लक्ष"),
    "hindi": ("इकाई", "दहाई", "सैकड़ा", "हज़ार", "दस हज़ार", "लाख"),
    "english": ("Ones", "Tens", "Hundreds", "Thousands", "Ten Thousands", "Lakhs"),
}


def _as_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DiagramValidationError(f"{name} must be a number, got {value!r}")
    if math.isnan(value) or math.isinf(value):
        raise DiagramValidationError(f"{name} must be finite, got {value!r}")
    return float(value)


def _format_num(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return fmt(value)


def generate_number_line(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a deterministic SVG number line with ticks, highlighted points, and jump arcs."""
    params = spec.params
    min_raw = params.get("min_value", params.get("min"))
    max_raw = params.get("max_value", params.get("max"))
    if min_raw is None or max_raw is None:
        raise DiagramValidationError("number_line requires 'min_value' (or 'min') and 'max_value' (or 'max')")

    min_val = _as_number(min_raw, "min_value")
    max_val = _as_number(max_raw, "max_value")
    if max_val <= min_val:
        raise DiagramValidationError(f"number_line max_value ({max_val}) must be greater than min_value ({min_val})")

    span = max_val - min_val
    step_raw = params.get("step")
    step = (span / 10.0 if span > 10 else 1.0) if step_raw is None else _as_number(step_raw, "step")
    if step <= 0:
        raise DiagramValidationError(f"number_line step must be positive, got {step}")

    tick_count = int(math.floor(span / step + 1e-9)) + 1
    if tick_count > 101:
        raise DiagramValidationError(f"number_line produces too many ticks ({tick_count}); increase step")

    points_raw = params.get("points", [])
    hops_raw = params.get("hops", params.get("jumps", []))
    if not isinstance(points_raw, list) or not isinstance(hops_raw, list):
        raise DiagramValidationError("number_line 'points' and 'hops' must be lists")

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    card_x, card_y = 28.0, top_y + 12.0
    card_w, card_h = spec.width - 56.0, spec.height - top_y - 36.0
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    line_x1 = card_x + 64.0
    line_x2 = card_x + card_w - 64.0
    line_y = card_y + card_h * 0.60

    def to_x(val: float) -> float:
        return line_x1 + ((val - min_val) / span) * (line_x2 - line_x1)

    arrow_end = canvas.add_arrow_marker("nl-arrow", p.ink)
    canvas.line(line_x1 - 24, line_y, line_x2 + 24, line_y, stroke=p.ink, stroke_width=3.0, marker_end=arrow_end)

    for idx in range(tick_count):
        val = min_val + idx * step
        if val > max_val + 1e-9:
            break
        x = to_x(val)
        canvas.line(x, line_y - 12, x, line_y + 12, stroke=p.ink, stroke_width=2.2)
        canvas.text(x, line_y + 34, _format_num(val), size=16, weight="600", fill=p.ink)

    # Render hop arcs above the line
    hop_arrow = canvas.add_arrow_marker("nl-hop-arrow", p.accent)
    for idx, hop in enumerate(hops_raw):
        if not isinstance(hop, Mapping):
            raise DiagramValidationError("Each hop in number_line must be a mapping")
        start = _as_number(hop.get("start"), f"hops[{idx}].start")
        end = _as_number(hop.get("end"), f"hops[{idx}].end")
        if not (min_val - 1e-9 <= start <= max_val + 1e-9) or not (min_val - 1e-9 <= end <= max_val + 1e-9):
            raise DiagramValidationError(f"Hop [{start} -> {end}] is outside number line range [{min_val}, {max_val}]")
        sx, ex = to_x(start), to_x(end)
        mid_x = (sx + ex) / 2.0
        arc_h = min(115.0, max(48.0, abs(ex - sx) * 0.35))
        ctrl_y = line_y - arc_h * 1.65
        canvas.path(
            f"M {fmt(sx)} {fmt(line_y - 12)} Q {fmt(mid_x)} {fmt(ctrl_y)} {fmt(ex)} {fmt(line_y - 14)}",
            stroke=p.accent,
            stroke_width=3.0,
            marker_end=hop_arrow,
        )
        hop_label = str(hop.get("label", "")).strip()
        if hop_label:
            label_y = line_y - arc_h * 0.92 - 14.0
            pill_w = max(56.0, len(hop_label) * 10.5 + 20.0)
            canvas.rect(
                mid_x - pill_w / 2, label_y - 15, pill_w, 30,
                fill=p.accent_soft, stroke=p.accent, stroke_width=1.4, rx=15, ry=15,
            )
            canvas.text(mid_x, label_y, hop_label, size=15, weight="700", fill=p.accent)

    # Render highlighted points
    for idx, pt in enumerate(points_raw):
        if not isinstance(pt, Mapping):
            raise DiagramValidationError("Each point in number_line must be a mapping")
        val = _as_number(pt.get("value"), f"points[{idx}].value")
        if not (min_val - 1e-9 <= val <= max_val + 1e-9):
            raise DiagramValidationError(f"Point value {val} is outside number line range [{min_val}, {max_val}]")
        px = to_x(val)
        color = str(pt.get("color") or p.primary)
        canvas.circle(px, line_y, 9.5, fill=color, stroke=p.surface, stroke_width=2.5)
        pt_label = str(pt.get("label", "")).strip()
        if pt_label:
            badge_y = line_y + 66.0 if idx % 2 == 0 else line_y + 94.0
            bw = max(62.0, len(pt_label) * 10.0 + 22.0)
            canvas.rect(px - bw / 2, badge_y - 14, bw, 28, fill=p.primary_soft, stroke=color, stroke_width=1.4, rx=12, ry=12)
            canvas.text(px, badge_y, pt_label, size=14, weight="700", fill=color)

    unit_label = str(params.get("unit_label", "")).strip()
    if unit_label:
        canvas.text(card_x + card_w / 2, card_y + card_h - 24, unit_label, size=15, weight="600", fill=p.muted)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_place_value(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a deterministic place-value chart with columns, visual beads/blocks, digits, and expanded form."""
    params = spec.params
    columns_in = params.get("columns")
    columns: list[dict[str, Any]] = []

    if columns_in is not None:
        if not isinstance(columns_in, list) or not (1 <= len(columns_in) <= 6):
            raise DiagramValidationError("place_value 'columns' must be a list of 1 to 6 column mappings")
        for idx, col in enumerate(columns_in):
            if not isinstance(col, Mapping):
                raise DiagramValidationError(f"place_value columns[{idx}] must be a mapping")
            name = str(col.get("name", "")).strip()
            digit_raw = col.get("digit")
            if not name:
                raise DiagramValidationError(f"place_value columns[{idx}].name must be non-empty")
            if isinstance(digit_raw, bool) or not isinstance(digit_raw, int) or not (0 <= digit_raw <= 9):
                raise DiagramValidationError(f"place_value columns[{idx}].digit must be an integer 0..9, got {digit_raw!r}")
            columns.append({"name": name, "digit": digit_raw, "value": col.get("value")})
        number_display = "".join(str(c["digit"]) for c in columns)
    else:
        num_raw = params.get("number")
        if isinstance(num_raw, bool) or not isinstance(num_raw, int) or not (0 <= num_raw <= 999999):
            raise DiagramValidationError(f"place_value requires integer 'number' in 0..999999 or 'columns', got {num_raw!r}")
        digits = [int(ch) for ch in str(num_raw)]
        headers = _PLACE_HEADERS[spec.medium]
        custom_labels = params.get("column_labels")
        if isinstance(custom_labels, list) and len(custom_labels) == len(digits):
            col_names = [str(x).strip() for x in custom_labels]
        else:
            col_names = [headers[len(digits) - 1 - i] for i in range(len(digits))]
        for i, d in enumerate(digits):
            place_mult = 10 ** (len(digits) - 1 - i)
            columns.append({"name": col_names[i], "digit": d, "value": d * place_mult})
        number_display = str(num_raw)

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    n_cols = len(columns)
    area_x, area_y = 32.0, top_y + 12.0
    area_w = spec.width - 64.0
    show_expanded = bool(params.get("show_expanded", True))
    area_h = spec.height - top_y - (92.0 if show_expanded else 36.0)
    gap = 16.0
    col_w = (area_w - gap * (n_cols - 1)) / n_cols

    for idx, col in enumerate(columns):
        cx = area_x + idx * (col_w + gap)
        color = p.series[idx % len(p.series)]
        canvas.rect(cx, area_y, col_w, area_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)
        # Header band
        canvas.rect(cx, area_y, col_w, 48, fill=color, rx=12, ry=12)
        canvas.text(cx + col_w / 2, area_y + 24, col["name"], size=17, weight="700", fill="#FFFFFF")

        # Visual beads/blocks (up to 9 arranged in 3x3 grid)
        digit = col["digit"]
        grid_top = area_y + 68.0
        grid_h = area_h - 148.0
        cell_w = min(46.0, (col_w - 36.0) / 3.0)
        cell_h = min(44.0, grid_h / 3.0)
        radius = min(cell_w, cell_h) * 0.34
        start_x = cx + (col_w - cell_w * 3) / 2 + cell_w / 2
        start_y = grid_top + (grid_h - cell_h * 3) / 2 + cell_h / 2
        for b in range(digit):
            r_idx = b // 3
            c_idx = b % 3
            bx = start_x + c_idx * cell_w
            by = start_y + r_idx * cell_h
            canvas.circle(bx, by, radius, fill=color, stroke=p.surface, stroke_width=1.5)

        # Digit tile
        tile_y = area_y + area_h - 68.0
        canvas.rect(cx + 16, tile_y, col_w - 32, 52, fill=p.surface_alt, stroke=color, stroke_width=2.0, rx=10, ry=10)
        canvas.text(cx + col_w / 2, tile_y + 26, str(digit), size=26, weight="700", fill=color)

    if show_expanded:
        terms = [str(c["value"]) for c in columns if c.get("value") is not None]
        expanded = f"{' + '.join(terms)} = {number_display}" if terms else number_display
        bar_y = spec.height - 64.0
        canvas.rect(32, bar_y, spec.width - 64, 46, fill=p.primary_soft, stroke=p.primary, stroke_width=1.5, rx=12, ry=12)
        canvas.text(spec.width / 2, bar_y + 23, expanded, size=19, weight="700", fill=p.primary)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_fraction_bar(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate one or more equal-width horizontal fraction comparison bars."""
    params = spec.params
    bars_raw = params.get("bars")
    if bars_raw is None:
        if "numerator" in params and "denominator" in params:
            bars_raw = [
                {
                    "numerator": params["numerator"],
                    "denominator": params["denominator"],
                    "label": params.get("label", ""),
                }
            ]
        else:
            raise DiagramValidationError("fraction_bar requires 'bars' list or 'numerator'+'denominator'")

    if not isinstance(bars_raw, list) or not (1 <= len(bars_raw) <= 6):
        raise DiagramValidationError("fraction_bar 'bars' must contain between 1 and 6 items")

    parsed_bars: list[dict[str, Any]] = []
    for idx, bar in enumerate(bars_raw):
        if not isinstance(bar, Mapping):
            raise DiagramValidationError(f"fraction_bar bars[{idx}] must be a mapping")
        num = bar.get("numerator")
        den = bar.get("denominator")
        if isinstance(num, bool) or not isinstance(num, int):
            raise DiagramValidationError(f"bars[{idx}].numerator must be an integer, got {num!r}")
        if isinstance(den, bool) or not isinstance(den, int) or not (1 <= den <= 24):
            raise DiagramValidationError(f"bars[{idx}].denominator must be an integer in 1..24, got {den!r}")
        if not (0 <= num <= den):
            raise DiagramValidationError(f"bars[{idx}].numerator ({num}) must satisfy 0 <= numerator <= denominator ({den})")
        parsed_bars.append(
            {
                "numerator": num,
                "denominator": den,
                "label": str(bar.get("label", "")).strip(),
                "color": str(bar.get("color", "")).strip(),
            }
        )

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    note = str(params.get("comparison_note", "")).strip()
    card_x, card_y = 28.0, top_y + 12.0
    card_w = spec.width - 56.0
    card_h = spec.height - top_y - (88.0 if note else 36.0)
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    n = len(parsed_bars)
    bar_x = card_x + 150.0
    bar_w = card_w - 270.0
    slot_h = (card_h - 32.0) / n
    bar_h = min(58.0, slot_h * 0.56)

    for idx, bar in enumerate(parsed_bars):
        cy = card_y + 16.0 + idx * slot_h + slot_h / 2
        by = cy - bar_h / 2
        color = bar["color"] or p.series[idx % len(p.series)]
        frac_str = f"{bar['numerator']}/{bar['denominator']}"

        left_text = bar["label"] or frac_str
        canvas.text(card_x + 132.0, cy, left_text, size=17, weight="700", fill=p.ink, anchor="end")

        seg_w = bar_w / bar["denominator"]
        for s in range(bar["denominator"]):
            sx = bar_x + s * seg_w
            fill = color if s < bar["numerator"] else p.surface_alt
            canvas.rect(sx, by, seg_w, bar_h, fill=fill, stroke=p.ink, stroke_width=1.6)

        canvas.text(bar_x + bar_w + 22.0, cy, frac_str, size=20, weight="700", fill=color, anchor="start")

    if note:
        bar_y = spec.height - 62.0
        canvas.rect(28, bar_y, spec.width - 56, 44, fill=p.accent_soft, stroke=p.accent, stroke_width=1.5, rx=12, ry=12)
        canvas.text(spec.width / 2, bar_y + 22, note, size=18, weight="700", fill=p.accent)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_geometry_figure(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate labeled 2D geometry figures: triangle, rectangle, square, circle, or angle."""
    params = spec.params
    shape = str(params.get("shape", "")).strip().lower()
    if shape not in {"triangle", "rectangle", "square", "circle", "angle"}:
        raise DiagramValidationError(
            f"geometry_figure requires 'shape' in {{'triangle','rectangle','square','circle','angle'}}, got {shape!r}"
        )

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    caption = str(params.get("caption", "")).strip()
    card_x, card_y = 28.0, top_y + 12.0
    card_w = spec.width - 56.0
    card_h = spec.height - top_y - (88.0 if caption else 36.0)
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    cx = card_x + card_w / 2.0
    cy = card_y + card_h / 2.0

    vertices = [str(v).strip() for v in params.get("vertices", [])] if isinstance(params.get("vertices"), list) else []
    sides = params.get("sides", {})

    def _side_label(key: str, idx: int, default: str = "") -> str:
        if isinstance(sides, Mapping):
            val = sides.get(key)
            if val is not None:
                return str(val).strip()
        elif isinstance(sides, list) and idx < len(sides):
            return str(sides[idx]).strip()
        return default

    if shape == "triangle":
        right_angle = bool(params.get("right_angle", False))
        verts = vertices if len(vertices) >= 3 else ["A", "B", "C"]
        if right_angle:
            p1 = (cx - 150.0, cy - 110.0)
            p2 = (cx - 150.0, cy + 110.0)
            p3 = (cx + 160.0, cy + 110.0)
        else:
            p1 = (cx, cy - 120.0)
            p2 = (cx - 165.0, cy + 105.0)
            p3 = (cx + 165.0, cy + 105.0)
        canvas.polygon([p1, p2, p3], fill=p.primary_soft, stroke=p.primary, stroke_width=3.2)
        if right_angle:
            canvas.path(
                f"M {fmt(p2[0])} {fmt(p2[1] - 24)} L {fmt(p2[0] + 24)} {fmt(p2[1] - 24)} L {fmt(p2[0] + 24)} {fmt(p2[1])}",
                stroke=p.accent,
                stroke_width=2.5,
            )
            canvas.text(p2[0] + 42, p2[1] - 32, "90°", size=15, weight="700", fill=p.accent)
        offsets = [(0, -24), (-26, 20), (26, 20)] if not right_angle else [(-22, -16), (-26, 20), (26, 20)]
        for pt, name, (dx, dy) in zip((p1, p2, p3), verts[:3], offsets, strict=True):
            canvas.circle(pt[0], pt[1], 5.5, fill=p.primary)
            canvas.text(pt[0] + dx, pt[1] + dy, name, size=19, weight="700", fill=p.ink)
        side_defs = [
            (f"{verts[0]}{verts[1]}", 0, ((p1[0] + p2[0]) / 2 - 36, (p1[1] + p2[1]) / 2)),
            (f"{verts[1]}{verts[2]}", 1, ((p2[0] + p3[0]) / 2, (p2[1] + p3[1]) / 2 + 28)),
            (f"{verts[0]}{verts[2]}", 2, ((p1[0] + p3[0]) / 2 + 42, (p1[1] + p3[1]) / 2 - 8)),
        ]
        for key, idx, (lx, ly) in side_defs:
            lbl = _side_label(key, idx)
            if lbl:
                canvas.text(lx, ly, lbl, size=17, weight="700", fill=p.secondary)

    elif shape in {"rectangle", "square"}:
        verts = vertices if len(vertices) >= 4 else ["A", "B", "C", "D"]
        if shape == "square":
            side_len = min(220.0, card_h - 110.0)
            rw, rh = side_len, side_len
        else:
            rw, rh = 320.0, 185.0
        x0, y0 = cx - rw / 2, cy - rh / 2
        canvas.rect(x0, y0, rw, rh, fill=p.primary_soft, stroke=p.primary, stroke_width=3.2)
        corners = [(x0, y0), (x0 + rw, y0), (x0 + rw, y0 + rh), (x0, y0 + rh)]
        c_offsets = [(-22, -16), (22, -16), (22, 20), (-22, 20)]
        for pt, name, (dx, dy) in zip(corners, verts[:4], c_offsets, strict=True):
            canvas.circle(pt[0], pt[1], 5.5, fill=p.primary)
            canvas.text(pt[0] + dx, pt[1] + dy, name, size=18, weight="700", fill=p.ink)
        if bool(params.get("right_angle", True)):
            canvas.path(
                f"M {fmt(x0)} {fmt(y0 + rh - 20)} L {fmt(x0 + 20)} {fmt(y0 + rh - 20)} L {fmt(x0 + 20)} {fmt(y0 + rh)}",
                stroke=p.accent,
                stroke_width=2.2,
            )
        top_lbl = str(params.get("width_label") or params.get("side_label") or _side_label(f"{verts[0]}{verts[1]}", 0)).strip()
        right_lbl = str(params.get("height_label") or _side_label(f"{verts[1]}{verts[2]}", 1)).strip()
        if top_lbl:
            canvas.text(cx, y0 - 22, top_lbl, size=18, weight="700", fill=p.secondary)
        if right_lbl:
            canvas.text(x0 + rw + 54, cy, right_lbl, size=18, weight="700", fill=p.secondary)

    elif shape == "circle":
        r = min(122.0, card_h * 0.36)
        canvas.circle(cx, cy, r, fill=p.primary_soft, stroke=p.primary, stroke_width=3.2)
        center_name = vertices[0] if vertices else "O"
        canvas.circle(cx, cy, 5.5, fill=p.accent)
        canvas.text(cx - 16, cy + 20, center_name, size=18, weight="700", fill=p.ink)
        radius_lbl = str(params.get("radius_label", "")).strip()
        diameter_lbl = str(params.get("diameter_label", "")).strip()
        if diameter_lbl:
            canvas.line(cx - r, cy, cx + r, cy, stroke=p.secondary, stroke_width=2.8)
            canvas.text(cx, cy - 18, diameter_lbl, size=17, weight="700", fill=p.secondary)
        if radius_lbl or not diameter_lbl:
            rx = cx + r * math.cos(math.radians(-35))
            ry = cy + r * math.sin(math.radians(-35))
            canvas.line(cx, cy, rx, ry, stroke=p.accent, stroke_width=2.8)
            canvas.circle(rx, ry, 5.0, fill=p.accent)
            if radius_lbl:
                canvas.text((cx + rx) / 2 + 12, (cy + ry) / 2 - 18, radius_lbl, size=17, weight="700", fill=p.accent)

    elif shape == "angle":
        deg = _as_number(params.get("angle_degrees", 60), "angle_degrees")
        if not (1 <= deg <= 180):
            raise DiagramValidationError(f"angle_degrees must be between 1 and 180, got {deg}")
        verts = vertices if len(vertices) >= 3 else ["A", "O", "B"]
        vx, vy = cx - 90.0, cy + 85.0
        ray_len = 220.0
        arrow = canvas.add_arrow_marker("ang-arrow", p.primary)
        end1 = (vx + ray_len, vy)
        rad = math.radians(deg)
        end2 = (vx + ray_len * math.cos(rad), vy - ray_len * math.sin(rad))
        canvas.line(vx, vy, end1[0], end1[1], stroke=p.primary, stroke_width=3.2, marker_end=arrow)
        canvas.line(vx, vy, end2[0], end2[1], stroke=p.primary, stroke_width=3.2, marker_end=arrow)
        canvas.circle(vx, vy, 5.5, fill=p.accent)
        arc_r = 58.0
        ax = vx + arc_r * math.cos(rad)
        ay = vy - arc_r * math.sin(rad)
        large_arc = 1 if deg > 180 else 0
        canvas.path(
            f"M {fmt(vx + arc_r)} {fmt(vy)} A {fmt(arc_r)} {fmt(arc_r)} 0 {large_arc} 0 {fmt(ax)} {fmt(ay)}",
            stroke=p.accent,
            stroke_width=2.8,
        )
        mid_rad = rad / 2.0
        angle_label = str(params.get("angle_label") or f"{_format_num(deg)}°").strip()
        canvas.text(
            vx + (arc_r + 34) * math.cos(mid_rad),
            vy - (arc_r + 34) * math.sin(mid_rad),
            angle_label,
            size=19,
            weight="700",
            fill=p.accent,
        )
        canvas.text(end2[0] - 10, end2[1] - 20, verts[0], size=18, weight="700", fill=p.ink)
        canvas.text(vx - 20, vy + 20, verts[1], size=18, weight="700", fill=p.ink)
        canvas.text(end1[0] + 18, end1[1] + 4, verts[2], size=18, weight="700", fill=p.ink)

    if caption:
        bar_y = spec.height - 62.0
        canvas.rect(28, bar_y, spec.width - 56, 44, fill=p.primary_soft, stroke=p.primary, stroke_width=1.5, rx=12, ry=12)
        canvas.text(spec.width / 2, bar_y + 22, caption, size=18, weight="700", fill=p.primary)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)
