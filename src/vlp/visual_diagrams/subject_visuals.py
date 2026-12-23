"""Deterministic SVG generators for Science, History/Geography, and Language diagrams (C2).

Supported kinds:
- science_cycle
- timeline
- map_schematic
- language_structure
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

_COMPASS_LABELS: dict[str, tuple[str, str, str, str]] = {
    "marathi": ("उ", "पू", "द", "प"),
    "hindi": ("उ", "पू", "द", "प"),
    "english": ("N", "E", "S", "W"),
}


def generate_science_cycle(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a cyclic scientific process diagram (3..6 stages arranged in a circle with directed arcs)."""
    params = spec.params
    stages_raw = params.get("stages")
    if not isinstance(stages_raw, list) or not (3 <= len(stages_raw) <= 6):
        raise DiagramValidationError("science_cycle requires 'stages' list with 3 to 6 items")

    direction = str(params.get("direction", "clockwise")).strip().lower()
    if direction not in {"clockwise", "counterclockwise"}:
        raise DiagramValidationError(f"science_cycle direction must be 'clockwise' or 'counterclockwise', got {direction!r}")

    parsed_stages: list[dict[str, str]] = []
    for idx, st in enumerate(stages_raw):
        if not isinstance(st, Mapping):
            raise DiagramValidationError(f"science_cycle stages[{idx}] must be a mapping")
        name = str(st.get("name", "")).strip()
        if not name:
            raise DiagramValidationError(f"science_cycle stages[{idx}].name must be non-empty")
        parsed_stages.append(
            {
                "name": name,
                "detail": str(st.get("detail", "")).strip(),
                "color": str(st.get("color", "")).strip(),
            }
        )

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    card_x, card_y = 28.0, top_y + 12.0
    card_w, card_h = spec.width - 56.0, spec.height - top_y - 36.0
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    cx = card_x + card_w / 2.0
    cy = card_y + card_h / 2.0
    rx = min(295.0, card_w * 0.34)
    ry = min(142.0, card_h * 0.34)
    n = len(parsed_stages)

    canvas.ellipse(cx, cy, rx, ry, fill="none", stroke=p.border, stroke_width=1.8)

    center_label = str(params.get("center_label", "")).strip()
    if center_label:
        canvas.circle(cx, cy, 56.0, fill=p.primary_soft, stroke=p.primary, stroke_width=2.2)
        canvas.text(cx, cy, center_label, size=17, weight="700", fill=p.primary)

    sign = 1.0 if direction == "clockwise" else -1.0
    angles = [math.radians(-90.0 + sign * (360.0 / n) * i) for i in range(n)]
    arrow_end = canvas.add_arrow_marker("cycle-arrow", p.accent)

    for i in range(n):
        a1 = angles[i]
        a2 = angles[(i + 1) % n]
        da = a2 - a1
        if direction == "clockwise" and da <= 0:
            da += 2 * math.pi
        if direction == "counterclockwise" and da >= 0:
            da -= 2 * math.pi
        t1 = a1 + da * 0.24
        t2 = a1 + da * 0.76
        tm = a1 + da * 0.50
        x1, y1 = cx + rx * math.cos(t1), cy + ry * math.sin(t1)
        x2, y2 = cx + rx * math.cos(t2), cy + ry * math.sin(t2)
        xm, ym = cx + rx * 1.06 * math.cos(tm), cy + ry * 1.06 * math.sin(tm)
        canvas.path(
            f"M {fmt(x1)} {fmt(y1)} Q {fmt(xm)} {fmt(ym)} {fmt(x2)} {fmt(y2)}",
            stroke=p.accent,
            stroke_width=3.0,
            marker_end=arrow_end,
        )

    box_w = 186.0 if n <= 4 else 164.0
    box_h = 64.0
    for idx, (st, ang) in enumerate(zip(parsed_stages, angles, strict=True)):
        sx = cx + rx * math.cos(ang)
        sy = cy + ry * math.sin(ang)
        color = st["color"] or p.series[idx % len(p.series)]
        canvas.rect(
            sx - box_w / 2, sy - box_h / 2, box_w, box_h,
            fill=p.surface_alt, stroke=color, stroke_width=2.4, rx=12, ry=12,
        )
        if st["detail"]:
            canvas.text(sx, sy - 10, st["name"], size=16, weight="700", fill=color)
            canvas.text(sx, sy + 13, st["detail"], size=13, weight="500", fill=p.muted)
        else:
            canvas.text(sx, sy, st["name"], size=16, weight="700", fill=color)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_timeline(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a chronological horizontal timeline with alternating milestone cards."""
    params = spec.params
    events_raw = params.get("events")
    if not isinstance(events_raw, list) or not (2 <= len(events_raw) <= 7):
        raise DiagramValidationError("timeline requires 'events' list with 2 to 7 items")

    parsed_events: list[dict[str, Any]] = []
    for idx, ev in enumerate(events_raw):
        if not isinstance(ev, Mapping):
            raise DiagramValidationError(f"timeline events[{idx}] must be a mapping")
        date = str(ev.get("date", "")).strip()
        title = str(ev.get("title", "")).strip()
        if not date or not title:
            raise DiagramValidationError(f"timeline events[{idx}] requires non-empty 'date' and 'title'")
        parsed_events.append(
            {
                "date": date,
                "title": title,
                "detail": str(ev.get("detail", "")).strip(),
                "highlight": bool(ev.get("highlight", False)),
            }
        )

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    card_x, card_y = 28.0, top_y + 12.0
    card_w, card_h = spec.width - 56.0, spec.height - top_y - 36.0
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    spine_y = card_y + card_h / 2.0
    x_left = card_x + 76.0
    x_right = card_x + card_w - 76.0
    arrow_end = canvas.add_arrow_marker("tl-arrow", p.primary)
    canvas.line(x_left - 24, spine_y, x_right + 28, spine_y, stroke=p.primary, stroke_width=4.0, marker_end=arrow_end)

    n = len(parsed_events)
    ev_w = min(190.0, (x_right - x_left) / max(1, n - 1) * 0.95) if n > 2 else 220.0
    ev_h = 84.0

    for idx, ev in enumerate(parsed_events):
        ex = x_left + (idx / (n - 1)) * (x_right - x_left)
        color = p.accent if ev["highlight"] else p.series[idx % len(p.series)]
        above = idx % 2 == 0
        stem_end_y = spine_y - 42.0 if above else spine_y + 42.0
        box_y = stem_end_y - ev_h if above else stem_end_y

        canvas.line(ex, spine_y, ex, stem_end_y, stroke=color, stroke_width=2.2)
        canvas.circle(ex, spine_y, 9.0, fill=color, stroke=p.surface, stroke_width=2.5)

        bx = max(card_x + 14.0, min(card_x + card_w - ev_w - 14.0, ex - ev_w / 2.0))
        canvas.rect(bx, box_y, ev_w, ev_h, fill=p.surface_alt, stroke=color, stroke_width=2.0, rx=10, ry=10)
        pill_w = min(ev_w - 20.0, max(72.0, len(ev["date"]) * 10.0 + 18.0))
        canvas.rect(bx + (ev_w - pill_w) / 2, box_y + 8, pill_w, 24, fill=color, rx=12, ry=12)
        canvas.text(bx + ev_w / 2, box_y + 20, ev["date"], size=13, weight="700", fill="#FFFFFF")

        if ev["detail"]:
            canvas.text(bx + ev_w / 2, box_y + 48, ev["title"], size=15, weight="700", fill=p.ink)
            canvas.text(bx + ev_w / 2, box_y + 68, ev["detail"], size=12, weight="500", fill=p.muted)
        else:
            canvas.text(bx + ev_w / 2, box_y + 56, ev["title"], size=15, weight="700", fill=p.ink)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_map_schematic(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a pure-vector schematic regional/concept map with compass rose and legend."""
    params = spec.params
    regions_raw = params.get("regions", [])
    markers_raw = params.get("markers", [])
    if not isinstance(regions_raw, list) or not isinstance(markers_raw, list):
        raise DiagramValidationError("map_schematic 'regions' and 'markers' must be lists")
    if not regions_raw and not markers_raw:
        raise DiagramValidationError("map_schematic requires at least one region or marker")

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    legend_raw = params.get("legend", [])
    has_legend = isinstance(legend_raw, list) and len(legend_raw) > 0
    legend_w = 190.0 if has_legend else 0.0

    map_x, map_y = 28.0, top_y + 12.0
    map_w = spec.width - 56.0 - (legend_w + 16.0 if has_legend else 0.0)
    map_h = spec.height - top_y - 36.0
    canvas.rect(map_x, map_y, map_w, map_h, fill=p.surface, stroke=p.border, stroke_width=1.8, rx=14, ry=14)

    def _to_px(nx: float, ny: float, field: str) -> tuple[float, float]:
        if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
            raise DiagramValidationError(f"map_schematic {field} coordinates ({nx}, {ny}) must be within [0, 1]")
        return map_x + 36.0 + nx * (map_w - 72.0), map_y + 36.0 + ny * (map_h - 72.0)

    for idx, reg in enumerate(regions_raw):
        if not isinstance(reg, Mapping):
            raise DiagramValidationError(f"map_schematic regions[{idx}] must be a mapping")
        name = str(reg.get("name", "")).strip()
        if not name:
            raise DiagramValidationError(f"map_schematic regions[{idx}].name must be non-empty")
        color = str(reg.get("color") or p.series[idx % len(p.series)])
        shape = str(reg.get("shape", "rect")).strip().lower()

        if shape == "polygon" and isinstance(reg.get("points"), list) and len(reg["points"]) >= 3:
            pts = [_to_px(float(pt[0]), float(pt[1]), f"regions[{idx}].points") for pt in reg["points"]]
            canvas.polygon(pts, fill=color, stroke=color, stroke_width=2.2, opacity=0.22)
            canvas.polygon(pts, fill="none", stroke=color, stroke_width=2.2)
            lx = sum(pt[0] for pt in pts) / len(pts)
            ly = sum(pt[1] for pt in pts) / len(pts)
            canvas.text(lx, ly, name, size=15, weight="700", fill=p.ink)
        else:
            rx, ry = _to_px(float(reg.get("x", 0.5)), float(reg.get("y", 0.5)), f"regions[{idx}]")
            rw = max(60.0, float(reg.get("width", 0.24)) * (map_w - 72.0))
            rh = max(44.0, float(reg.get("height", 0.22)) * (map_h - 72.0))
            if shape == "ellipse":
                canvas.ellipse(rx, ry, rw / 2, rh / 2, fill=color, stroke=color, stroke_width=2.2, opacity=0.20)
                canvas.ellipse(rx, ry, rw / 2, rh / 2, fill="none", stroke=color, stroke_width=2.2)
            else:
                canvas.rect(
                    rx - rw / 2, ry - rh / 2, rw, rh,
                    fill=color, stroke=color, stroke_width=2.2, rx=12, ry=12, opacity=0.20,
                )
                canvas.rect(rx - rw / 2, ry - rh / 2, rw, rh, fill="none", stroke=color, stroke_width=2.2, rx=12, ry=12)
            canvas.text(rx, ry, name, size=15, weight="700", fill=p.ink)

    connections_raw = params.get("connections", [])
    if isinstance(connections_raw, list):
        for idx, conn in enumerate(connections_raw):
            if not isinstance(conn, Mapping):
                continue
            x1, y1 = _to_px(float(conn.get("from_x", 0)), float(conn.get("from_y", 0)), f"connections[{idx}].from")
            x2, y2 = _to_px(float(conn.get("to_x", 1)), float(conn.get("to_y", 1)), f"connections[{idx}].to")
            canvas.line(x1, y1, x2, y2, stroke=p.secondary, stroke_width=2.6, dash="6 4")
            clabel = str(conn.get("label", "")).strip()
            if clabel:
                canvas.text((x1 + x2) / 2, (y1 + y2) / 2 - 12, clabel, size=13, weight="700", fill=p.secondary)

    for idx, mk in enumerate(markers_raw):
        if not isinstance(mk, Mapping):
            raise DiagramValidationError(f"map_schematic markers[{idx}] must be a mapping")
        name = str(mk.get("name", "")).strip()
        if not name:
            raise DiagramValidationError(f"map_schematic markers[{idx}].name must be non-empty")
        mx, my = _to_px(float(mk.get("x", 0.5)), float(mk.get("y", 0.5)), f"markers[{idx}]")
        canvas.circle(mx, my, 7.5, fill=p.accent, stroke=p.surface, stroke_width=2.2)
        canvas.text(mx, my - 18, name, size=14, weight="700", fill=p.ink)

    if bool(params.get("show_compass", True)):
        ccx = map_x + map_w - 48.0
        ccy = map_y + 52.0
        cr = 22.0
        n_lbl, e_lbl, s_lbl, w_lbl = _COMPASS_LABELS[spec.medium]
        canvas.circle(ccx, ccy, cr + 10, fill=p.surface_alt, stroke=p.border, stroke_width=1.4)
        canvas.line(ccx, ccy - cr + 4, ccx, ccy + cr - 4, stroke=p.ink, stroke_width=2.0)
        canvas.line(ccx - cr + 4, ccy, ccx + cr - 4, ccy, stroke=p.ink, stroke_width=2.0)
        canvas.text(ccx, ccy - cr - 1, n_lbl, size=12, weight="700", fill=p.accent)
        canvas.text(ccx + cr + 1, ccy, e_lbl, size=11, weight="600", fill=p.muted)
        canvas.text(ccx, ccy + cr + 2, s_lbl, size=11, weight="600", fill=p.muted)
        canvas.text(ccx - cr - 1, ccy, w_lbl, size=11, weight="600", fill=p.muted)

    if has_legend:
        lx = map_x + map_w + 16.0
        canvas.rect(lx, map_y, legend_w, map_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)
        for idx, item in enumerate(legend_raw):
            if not isinstance(item, Mapping):
                continue
            lbl = str(item.get("label", "")).strip()
            if not lbl:
                continue
            col = str(item.get("color") or p.series[idx % len(p.series)])
            iy = map_y + 34.0 + idx * 38.0
            canvas.rect(lx + 16, iy - 9, 18, 18, fill=col, rx=4, ry=4)
            canvas.text(lx + 44, iy, lbl, size=14, weight="600", fill=p.ink, anchor="start")

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)


def generate_language_structure(spec: DiagramSpec) -> GeneratedDiagram:
    """Generate a sentence/grammar breakdown diagram (e.g., SVO or Marathi कर्ता-कर्म-क्रियापद)."""
    params = spec.params
    sentence = str(params.get("sentence", "")).strip()
    if not sentence:
        raise DiagramValidationError("language_structure requires a non-empty 'sentence'")

    tokens_raw = params.get("tokens", params.get("parts"))
    if not isinstance(tokens_raw, list) or not (2 <= len(tokens_raw) <= 8):
        raise DiagramValidationError("language_structure requires 'tokens' (or 'parts') list with 2 to 8 items")

    parsed_tokens: list[dict[str, str]] = []
    for idx, tok in enumerate(tokens_raw):
        if not isinstance(tok, Mapping):
            raise DiagramValidationError(f"language_structure tokens[{idx}] must be a mapping")
        text = str(tok.get("text", "")).strip()
        role = str(tok.get("role", "")).strip()
        if not text or not role:
            raise DiagramValidationError(f"language_structure tokens[{idx}] requires non-empty 'text' and 'role'")
        parsed_tokens.append(
            {
                "text": text,
                "role": role,
                "note": str(tok.get("note", "")).strip(),
                "color": str(tok.get("color", "")).strip(),
            }
        )

    rule_note = str(params.get("rule_note", "")).strip()

    p = get_palette(spec.theme)
    canvas = SvgCanvas(spec.width, spec.height, p)
    top_y = canvas.render_header(spec.title, badge=spec.subject)

    card_x, card_y = 28.0, top_y + 12.0
    card_w = spec.width - 56.0
    card_h = spec.height - top_y - (88.0 if rule_note else 36.0)
    canvas.rect(card_x, card_y, card_w, card_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=14, ry=14)

    sent_y = card_y + 22.0
    sent_h = 56.0
    canvas.rect(card_x + 28, sent_y, card_w - 56, sent_h, fill=p.surface_alt, stroke=p.primary, stroke_width=2.0, rx=12, ry=12)
    canvas.text(card_x + card_w / 2, sent_y + sent_h / 2, sentence, size=22, weight="700", fill=p.ink)

    n = len(parsed_tokens)
    gap = 16.0
    inner_w = card_w - 56.0
    tok_w = (inner_w - gap * (n - 1)) / n
    tok_y = sent_y + sent_h + 56.0
    tok_h = card_y + card_h - tok_y - 24.0
    trunk_y = sent_y + sent_h + 24.0

    canvas.line(card_x + card_w / 2, sent_y + sent_h, card_x + card_w / 2, trunk_y, stroke=p.muted, stroke_width=2.2)
    first_cx = card_x + 28.0 + tok_w / 2.0
    last_cx = card_x + 28.0 + (n - 1) * (tok_w + gap) + tok_w / 2.0
    canvas.line(first_cx, trunk_y, last_cx, trunk_y, stroke=p.muted, stroke_width=2.2)

    for idx, tok in enumerate(parsed_tokens):
        tx = card_x + 28.0 + idx * (tok_w + gap)
        tcx = tx + tok_w / 2.0
        color = tok["color"] or p.series[idx % len(p.series)]

        canvas.line(tcx, trunk_y, tcx, tok_y, stroke=color, stroke_width=2.4)
        canvas.rect(tx, tok_y, tok_w, tok_h, fill=p.surface_alt, stroke=color, stroke_width=2.2, rx=12, ry=12)
        canvas.rect(tx, tok_y, tok_w, 40, fill=color, rx=10, ry=10)
        canvas.text(tcx, tok_y + 20, tok["role"], size=15, weight="700", fill="#FFFFFF")

        word_y = tok_y + (tok_h - 40) * 0.45 + 40 if tok["note"] else tok_y + (tok_h + 40) / 2.0
        canvas.text(tcx, word_y, tok["text"], size=21, weight="700", fill=p.ink)
        if tok["note"]:
            canvas.text(tcx, tok_y + tok_h - 22, tok["note"], size=13, weight="500", fill=p.muted)

    if rule_note:
        bar_y = spec.height - 62.0
        canvas.rect(28, bar_y, spec.width - 56, 44, fill=p.secondary_soft, stroke=p.secondary, stroke_width=1.5, rx=12, ry=12)
        canvas.text(spec.width / 2, bar_y + 22, rule_note, size=17, weight="700", fill=p.secondary)

    return GeneratedDiagram(svg_markup=canvas.to_svg(), labels=canvas.labels)
