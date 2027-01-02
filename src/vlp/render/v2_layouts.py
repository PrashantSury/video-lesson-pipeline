"""VLP 2.0 Sprint 15 contextual visual layouts and pure-Pillow diagram renderer.

100% pure Pillow + FontBook (HarfBuzz/RAQM Devanagari-safe, zero external SVG binaries, Windows & Linux
compatible). Dispatched from ``vlp.render.layouts.build`` when a slide carries a VLP 2.0 ``visual_intent``.
"""

from __future__ import annotations

import itertools
from typing import Any

from PIL import Image, ImageDraw

from vlp.render import shapes
from vlp.render.icons import ICON_KEYS, draw_icon, reading_focus, resolve_callout_icon, resolve_step_icon, resolve_word_icon
from vlp.render.text import draw_markup, fit
from vlp.render.theme import Colour, Theme


def _is_dark(th: Theme) -> bool:
    r, g, b = th.board[:3]
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def _contrast_ink(bg: Colour) -> Colour:
    r, g, b = bg[:3]
    return (22, 26, 36) if (0.299 * r + 0.587 * g + 0.114 * b) > 165 else (255, 255, 255)


def _mix(c1: Colour, c2: Colour, t: float) -> Colour:
    return (
        int(round(c1[0] * (1 - t) + c2[0] * t)),
        int(round(c1[1] * (1 - t) + c2[1] * t)),
        int(round(c1[2] * (1 - t) + c2[2] * t)),
    )


def _surface(th: Theme, accent: Colour, tint: float = 0.08) -> tuple[Colour, Colour]:
    """Return (card_fill_rgb, border_rgb) with clean contrast on both dark and light themes."""
    if _is_dark(th):
        base = _mix(th.board, (255, 255, 255), 0.08)
        fill = _mix(base, accent, tint)
        border = _mix(accent, (255, 255, 255), 0.15)
    else:
        base = (255, 255, 255) if th.board != (255, 255, 255) else (248, 250, 252)
        fill = _mix(base, accent, tint)
        border = _mix(accent, th.board, 0.35)
    return fill, border


def _rgba(w: float, h: float) -> Image.Image:
    return Image.new("RGBA", (max(1, int(w)), max(1, int(h))), (0, 0, 0, 0))


# Themed stage accents: (accent_rgb, card_tint_rgb) for light themes.
STAGE_ACCENTS: dict[str, tuple[Colour, Colour]] = {
    "concept": ((180, 83, 9), (255, 251, 235)),        # warm amber / cream
    "examples": ((180, 83, 9), (255, 251, 235)),       # golden amber
    "common_mistake": ((225, 29, 72), (255, 241, 242)),  # soft coral / rose
    "misconception": ((225, 29, 72), (255, 241, 242)),
    "practice": ((30, 58, 138), (239, 246, 255)),      # crisp navy
    "mcq": ((30, 58, 138), (239, 246, 255)),
    "recap": ((180, 83, 9), (255, 251, 235)),          # warm amber summary
    "revision": ((180, 83, 9), (255, 251, 235)),
}
PAIR_LEFT = ((217, 119, 6), (254, 243, 199), (120, 53, 15))    # golden amber pill, dark amber ink
PAIR_RIGHT = ((67, 56, 202), (224, 231, 255), (30, 27, 75))    # twilight indigo pill, deep indigo ink
# Dark-glass stage styling for the ChaiCode Dark Slate look.
DARK_STAGE_ACCENTS: dict[str, Colour] = {
    "concept": (253, 230, 138),
    "examples": (253, 230, 138),
    "common_mistake": (253, 164, 175),
    "misconception": (253, 164, 175),
    "practice": (147, 197, 253),
    "mcq": (147, 197, 253),
    "recap": (253, 230, 138),
    "revision": (253, 230, 138),
}
DARK_STAGE_TINTS: dict[str, tuple[Colour, float]] = {
    "concept": ((245, 166, 35), 0.16),
    "examples": ((245, 166, 35), 0.12),
    "common_mistake": ((244, 63, 94), 0.14),
    "misconception": ((244, 63, 94), 0.14),
    "practice": ((37, 60, 110), 0.45),
    "mcq": ((37, 60, 110), 0.45),
    "recap": ((245, 166, 35), 0.14),
    "revision": ((245, 166, 35), 0.14),
}
DARK_PAIR_LEFT = ((245, 166, 35), (58, 46, 24), (253, 230, 138))    # amber border, dark amber glass, #FDE68A text
DARK_PAIR_RIGHT = ((99, 102, 241), (32, 36, 70), (199, 210, 254))   # indigo border, dark indigo glass, #C7D2FE text
EMERALD = (74, 222, 128)


def _dark_glass(th: Theme, stage: str, boost: float = 0.0) -> tuple[Colour, Colour, Colour] | None:
    """(fill, border, accent) dark-glass card colours for a stage, or None when the stage has no styling."""
    tint = DARK_STAGE_TINTS.get(stage)
    if tint is None:
        return None
    colour, amount = tint
    fill = _mix(th.board, colour, min(0.85, amount + boost))
    accent = DARK_STAGE_ACCENTS[stage]
    return fill, _mix(accent, th.board, 0.25), accent


def _stage_key(slide: dict[str, Any]) -> str:
    return str(slide.get("pedagogy_stage") or slide.get("stage") or "")


def _stage_accent(slide: dict[str, Any], th: Theme, fallback: Colour) -> Colour:
    if _is_dark(th):
        return DARK_STAGE_ACCENTS.get(_stage_key(slide), fallback)
    found = STAGE_ACCENTS.get(_stage_key(slide))
    return found[0] if found else fallback


def stage_badge(ctx: Any, label: str, accent_name: str = "orange") -> Any:
    """Render a compact rounded pedagogy-stage pill at the top-left of the slide canvas."""
    from vlp.render.layouts import Element

    th: Theme = ctx.theme
    clean = label.strip()
    if not clean:
        return None
    accent = th.colour(accent_name)
    pill_fill, pill_border = _surface(th, accent, tint=0.18)

    def dr(_: int) -> Image.Image:
        font = ctx.book.get(26, bold=True)
        tw = font.length(clean)
        w = int(min(ctx.width * 0.45, tw + 56))
        h = 44
        im = _rgba(w + 4, h + 4)
        shapes.rrect(im, (2, 2, w + 2, h + 2), 20, fill=(*pill_fill, 235), outline=(*pill_border, 220), width=2)
        d = ImageDraw.Draw(im)
        # Accent dot
        d.ellipse((16, h // 2 - 5, 28, h // 2 + 7), fill=(*accent, 255))
        ink = (248, 250, 252) if _is_dark(th) else th.ink
        font.draw(im, (38, h // 2 + 2), clean, ink, "lm")
        return im

    return Element("v2-stage-badge", None, th.X0, 122, dr, anim=False)


def _v2_heading(ctx: Any, text: str, y: int = 205) -> Any:
    from vlp.render.layouts import Element

    th: Theme = ctx.theme

    def dr(_: int) -> Image.Image:
        font, lines, _lh = fit(ctx.book, text, ctx.width - 40, 92, 64, max_lines=1, where=f"v2-heading {text[:24]}")
        im = _rgba(ctx.width, 108)
        wd = draw_markup(im, font, ctx.width / 2, 46, lines[0], th.heading_ink, centre=True, **th.mark())
        if not (th.underline_key and "[[" in lines[0]):
            th.underline(ImageDraw.Draw(im), ctx.width / 2 - wd / 2, ctx.width / 2 + wd / 2, 90, th.colour("orange"), 5, 19)
        return im

    return Element("heading", None, th.X0, y - 48, dr, anim=False)


def _callout_element(
    ctx: Any,
    callout: dict[str, Any],
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    stage: str = "",
    layout_family: str = "",
    purpose: str = "",
    icon_key: str | None = None,
) -> Any:
    from vlp.render.layouts import Element

    th: Theme = ctx.theme
    tone = str(callout.get("tone") or callout.get("accent") or "orange")
    title = str(callout.get("title") or "Tip").strip()
    body = str(callout.get("body") or "").strip()
    accent = th.colour(tone)
    fill, border = _surface(th, accent, tint=0.14)
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink
    resolved_icon = icon_key or str(callout.get("icon") or "") or resolve_callout_icon(
        stage=stage, layout_family=layout_family, purpose=purpose, tone=tone, title=title,
    )

    def dr(_: int) -> Image.Image:
        im = _rgba(w, h)
        shapes.rrect(im, (4, 4, w - 4, h - 4), 22, fill=(*fill, 245), outline=(*border, 230), width=3)
        # Top accent header bar
        header_h = 76
        shapes.rrect(im, (4, 4, w - 4, header_h), 20, fill=(*accent, 235))
        d = ImageDraw.Draw(im)
        d.rectangle((4, header_h - 18, w - 4, header_h), fill=(*accent, 235))
        # Icon circle badge with crisp vector icon
        d.ellipse((18, 14, 66, 62), fill=(255, 255, 255, 245))
        ico = draw_icon(resolved_icon, 38)
        im.alpha_composite(ico, (23, 19))
        # Header title
        t_font, t_lines, _t_lh = fit(ctx.book, title, w - 96, 48, 32, max_lines=1, where="v2-callout-title")
        t_font.draw(im, (78, 39), t_lines[0], _contrast_ink(accent), "lm")
        # Body text
        if body:
            b_font, b_lines, b_lh = fit(
                ctx.book, body, w - 56, h - header_h - 48, 34, bold=False, line_gap=1.38, where="v2-callout-body",
            )
            cy: float = header_h + 36 + b_lh / 2
            for ln in b_lines:
                draw_markup(im, b_font, 28, cy, ln, ink, **th.mark())
                cy += b_lh
        return im

    return Element("v2-callout", None, x, y, dr, anim=True)


def _draw_geo_shape(
    d: ImageDraw.ImageDraw,
    shape: str,
    cx: float,
    cy: float,
    r: float,
    *,
    fill: tuple[int, int, int, int],
    stroke: tuple[int, int, int, int],
    width: int = 4,
    show_corners: bool = True,
) -> None:
    """Draw proportionally accurate 2D geometric shapes with crisp corner markers."""
    import math

    key = str(shape or "triangle").strip().lower()
    pts: list[tuple[float, float]] = []
    if key in {"circle", "round"}:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill, outline=stroke, width=width)
        return
    if key == "oval":
        rx, ry = r * 1.18, r * 0.72
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=fill, outline=stroke, width=width)
        return
    if key == "square":
        s = r * 0.86
        pts = [(cx - s, cy - s), (cx + s, cy - s), (cx + s, cy + s), (cx - s, cy + s)]
    elif key == "rectangle":
        rw, rh = r * 1.16, r * 0.72
        pts = [(cx - rw, cy - rh), (cx + rw, cy - rh), (cx + rw, cy + rh), (cx - rw, cy + rh)]
    elif key == "quadrilateral":
        pts = [
            (cx - r * 0.78, cy - r * 0.72),
            (cx + r * 0.92, cy - r * 0.56),
            (cx + r * 0.72, cy + r * 0.82),
            (cx - r * 0.95, cy + r * 0.62),
        ]
    elif key == "pentagon":
        pts = [
            (cx + r * math.cos(math.radians(-90 + i * 72)), cy + r * math.sin(math.radians(-90 + i * 72)))
            for i in range(5)
        ]
    elif key == "hexagon":
        pts = [
            (cx + r * math.cos(math.radians(-90 + i * 60)), cy + r * math.sin(math.radians(-90 + i * 60)))
            for i in range(6)
        ]
    else:  # triangle
        pts = [
            (cx, cy - r * 0.96),
            (cx - r * 1.02, cy + r * 0.80),
            (cx + r * 1.02, cy + r * 0.80),
        ]
    d.polygon(pts, fill=fill)
    d.line([*pts, pts[0]], fill=stroke, width=width, joint="curve")
    if show_corners:
        dot_r = max(4.0, width * 1.15)
        for px, py in pts:
            d.ellipse((px - dot_r, py - dot_r, px + dot_r, py + dot_r), fill=stroke)


def draw_diagram_panel(spec: dict[str, Any], w: int, h: int, ctx: Any) -> Image.Image:
    """Render a crisp, pure-Pillow visual diagram panel (number_line, place_value, fraction_bar, concept_flow)."""
    th: Theme = ctx.theme
    kind = str(spec.get("kind") or "concept_flow")
    title = str(spec.get("title") or "").strip()
    accent = th.colour("blue")
    hi_col = th.colour("orange")
    ok_col = th.colour("green")
    fill, border = _surface(th, accent, tint=0.07)
    dark = _is_dark(th)
    ink = (244, 246, 250) if dark else th.ink
    muted = (175, 184, 198) if dark else th.muted

    im = _rgba(w, h)
    shapes.rrect(im, (4, 4, w - 4, h - 4), 22, fill=(*fill, 248), outline=(*border, 225), width=3)
    d = ImageDraw.Draw(im)

    top_y = 26
    if title:
        tf, tl, _ = fit(ctx.book, title, w - 48, 46, 30, max_lines=1, where="v2-diagram-title")
        tf.draw(im, (w / 2, 38), tl[0], accent, "mm")
        d.line([(28, 66), (w - 28, 66)], fill=(*border, 180), width=2)
        top_y = 84

    inner_h = h - top_y - 26

    if kind == "number_line":
        lo = int(spec.get("min", 0))
        hi = max(lo + 2, int(spec.get("max", lo + 10)))
        highlights = [int(v) for v in (spec.get("highlight") or []) if lo <= int(v) <= hi]
        y_axis = top_y + int(inner_h * 0.58)
        x0, x1 = 46, w - 46
        d.line([(x0, y_axis), (x1, y_axis)], fill=(*ink, 230), width=4)
        # Arrow heads
        d.polygon([(x1 + 10, y_axis), (x1 - 4, y_axis - 8), (x1 - 4, y_axis + 8)], fill=(*ink, 230))
        d.polygon([(x0 - 10, y_axis), (x0 + 4, y_axis - 8), (x0 + 4, y_axis + 8)], fill=(*ink, 230))
        span = hi - lo
        step = max(1, span // 8)
        tick_vals = list(range(lo, hi + 1, step))
        if tick_vals[-1] != hi:
            tick_vals.append(hi)
        nf = ctx.book.get(22, bold=True)
        for val in tick_vals:
            tx = x0 + (x1 - x0) * ((val - lo) / span)
            d.line([(tx, y_axis - 10), (tx, y_axis + 10)], fill=(*muted, 220), width=3)
            nf.draw(im, (tx, y_axis + 32), str(val), muted, "mm")
        # Jump arcs between consecutive highlighted values
        for a, b in itertools.pairwise(highlights):
            ax = x0 + (x1 - x0) * ((a - lo) / span)
            bx = x0 + (x1 - x0) * ((b - lo) / span)
            arc_h = min(90, max(40, int(abs(bx - ax) * 0.45)))
            d.arc([min(ax, bx), y_axis - arc_h, max(ax, bx), y_axis + arc_h], 180, 360, fill=(*hi_col, 240), width=4)
            delta = b - a
            lbl = f"+{delta}" if delta >= 0 else str(delta)
            ctx.book.get(22, bold=True).draw(im, ((ax + bx) / 2, y_axis - arc_h - 14), lbl, hi_col, "mm")
        for val in highlights:
            tx = x0 + (x1 - x0) * ((val - lo) / span)
            d.ellipse((tx - 13, y_axis - 13, tx + 13, y_axis + 13), fill=(*hi_col, 255), outline=(255, 255, 255, 255), width=3)
            ctx.book.get(24, bold=True).draw(im, (tx, y_axis + 62), str(val), hi_col, "mm")

    elif kind == "place_value":
        num = abs(int(spec.get("number", 1234)))
        if num > 999999:
            raise ValueError(f"place_value supports numbers 0..999999, got {num}")
        digits = list(str(num))
        lang = str(spec.get("language") or "en").strip().lower()[:2]
        pv_names: dict[str, list[str]] = {
            "mr": ["एकक", "दशक", "शतक", "हजार", "द.ह.", "लक्ष"],
            "hi": ["इकाई", "दहाई", "सैकड़ा", "हज़ार", "द.ह.", "लाख"],
            "en": ["O", "T", "H", "Th", "TTh", "L"],
        }
        names = pv_names.get(lang, pv_names["en"])
        col_names = list(reversed(names[:len(digits)]))
        cols = len(digits)
        pad_x = 24
        gap = 10
        col_w = (w - 2 * pad_x - gap * (cols - 1)) / max(1, cols)
        pv_total = 54 + 10 + 110 + 28 + 68
        hdr_y = top_y + max(12, int((inner_h - pv_total) / 2))
        hdr_h = 54
        cell_y = hdr_y + hdr_h + 10
        cell_h = 110
        palette = [accent, hi_col, ok_col, th.colour("red"), accent, hi_col]
        for i, (cname, ch) in enumerate(zip(col_names, digits, strict=True)):
            cx = pad_x + i * (col_w + gap)
            cc = palette[i % len(palette)]
            shapes.rrect(im, (cx, hdr_y, cx + col_w, hdr_y + hdr_h), 12, fill=(*cc, 230))
            hf, hl, _ = fit(
                ctx.book, cname, max(16.0, col_w - 8.0), hdr_h - 8.0, 24,
                max_lines=1, where="v2-pv-header",
            )
            hf.draw(im, (cx + col_w / 2, hdr_y + hdr_h / 2), hl[0], _contrast_ink(cc), "mm")
            cfill, cborder = _surface(th, cc, tint=0.14)
            shapes.rrect(im, (cx, cell_y, cx + col_w, cell_y + cell_h), 14, fill=(*cfill, 245), outline=(*cborder, 220), width=3)
            df, dl, _ = fit(
                ctx.book, ch, max(16.0, col_w - 8.0), cell_h - 12.0, 48,
                max_lines=1, where="v2-pv-digit",
            )
            df.draw(im, (cx + col_w / 2, cell_y + cell_h / 2), dl[0], ink, "mm")
        # Expanded form footer bar
        parts = []
        for idx_d, ch in enumerate(digits):
            pv = int(ch) * (10 ** (len(digits) - 1 - idx_d))
            if pv:
                parts.append(str(pv))
        expanded = " + ".join(parts) if parts else "0"
        bar_y = cell_y + cell_h + 24
        bar_y1 = min(h - 22, bar_y + 68)
        shapes.rrect(im, (pad_x, bar_y, w - pad_x, bar_y1), 14, fill=(*hi_col, 40), outline=(*hi_col, 200), width=2)
        ef, el, _ = fit(ctx.book, expanded, w - 2 * pad_x - 24, 52, 28, max_lines=1, where="v2-pv-expanded")
        ef.draw(im, (w / 2, min(h - 22, bar_y + 68) - 34), el[0], ink, "mm")

    elif kind == "fraction_bar":
        num = max(1, int(spec.get("numerator", 1)))
        den = max(num, int(spec.get("denominator", 4)))
        bar_x0, bar_x1 = 36, w - 36
        bar_y = top_y + int(inner_h * 0.28)
        bar_h = 96
        seg_w = (bar_x1 - bar_x0) / den
        for i in range(den):
            sx0 = bar_x0 + i * seg_w
            sx1 = sx0 + seg_w - 4
            seg_fill = (*hi_col, 225) if i < num else (*fill, 240)
            shapes.rrect(im, (sx0, bar_y, sx1, bar_y + bar_h), 10, fill=seg_fill, outline=(*border, 235), width=3)
        # Large fraction badge below
        fy = bar_y + bar_h + 62
        ctx.book.get(44, bold=True).draw(im, (w / 2, fy - 24), str(num), hi_col, "mm")
        d.line([(w / 2 - 42, fy), (w / 2 + 42, fy)], fill=(*ink, 240), width=4)
        ctx.book.get(44, bold=True).draw(im, (w / 2, fy + 28), str(den), ink, "mm")

    elif kind == "geometry_figure":
        shape = str(spec.get("shape") or "triangle").strip().lower()
        lbl = str(spec.get("label") or "").strip()
        meta_txt = str(spec.get("meta") or "").strip()
        cap_txt = str(spec.get("caption") or "").strip()
        reserved_bottom = (54 if cap_txt else 16) + (62 if (lbl or meta_txt) else 0)
        fig_r = max(36.0, min((w - 100) * 0.30, (inner_h - reserved_bottom) * 0.42))
        fcx = w / 2.0
        fcy = top_y + (inner_h - reserved_bottom) * 0.50
        _draw_geo_shape(d, shape, fcx, fcy, fig_r, fill=(*accent, 42), stroke=(*accent, 245), width=5)
        if lbl:
            lf, ll, _ = fit(ctx.book, lbl, w - 56, 38, 28, max_lines=1, where="v2-geo-label")
            lf.draw(im, (fcx, fcy + fig_r + 28), ll[0], ink, "mm")
        if meta_txt:
            mf, ml, _ = fit(ctx.book, meta_txt, w - 56, 32, 22, max_lines=1, where="v2-geo-meta")
            mf.draw(im, (fcx, fcy + fig_r + 58), ml[0], muted, "mm")
        if cap_txt:
            cf, cl, _ = fit(ctx.book, cap_txt, w - 48, 40, 20, max_lines=1, where="v2-geo-cap")
            cf.draw(im, (w / 2.0, h - 32), cl[0], hi_col, "mm")

    elif kind == "figure_group":
        figs_raw = spec.get("figures") or []
        figs = [f for f in figs_raw if isinstance(f, dict) and str(f.get("shape") or "").strip()][:4]
        if figs:
            cap_txt = str(spec.get("caption") or "").strip()
            odd_idx_raw = spec.get("odd_index")
            odd_idx = odd_idx_raw if isinstance(odd_idx_raw, int) and not isinstance(odd_idx_raw, bool) else -1
            cols_f = 2 if len(figs) == 4 else len(figs)
            rows_f = (len(figs) + cols_f - 1) // cols_f
            fg_pad_x, fg_pad_b = 22.0, (54.0 if cap_txt else 18.0)
            gx_gap, gy_gap = 16.0, 14.0
            cell_w = (w - 2 * fg_pad_x - gx_gap * (cols_f - 1)) / max(1, cols_f)
            fg_avail_h = max(120.0, h - top_y - fg_pad_b)
            fg_cell_h = (fg_avail_h - gy_gap * (rows_f - 1)) / max(1, rows_f)
            pal_colors: tuple[Colour, ...] = (
                (37, 99, 235),
                (217, 119, 6),
                (2, 132, 199),
                (22, 163, 74),
            )
            odd_col: Colour = (251, 113, 133) if dark else (225, 29, 72)
            is_mr = str(spec.get("language") or "mr").lower().startswith("mr")
            for idx_f, fig in enumerate(figs):
                r_i, c_i = divmod(idx_f, cols_f)
                fg_x0 = fg_pad_x + c_i * (cell_w + gx_gap)
                y0 = top_y + r_i * (fg_cell_h + gy_gap)
                is_odd = bool(fig.get("odd")) or idx_f == odd_idx
                fc = odd_col if is_odd else pal_colors[idx_f % len(pal_colors)]
                cfill, cborder = _surface(th, fc, tint=0.14 if is_odd else 0.08)
                shapes.rrect(
                    im, (fg_x0, y0, fg_x0 + cell_w, y0 + fg_cell_h), 16,
                    fill=(*cfill, 250), outline=(*fc, 245) if is_odd else (*cborder, 220),
                    width=4 if is_odd else 2,
                )
                if is_odd:
                    pill_txt = "वेगळी" if is_mr else "Odd"
                    pw = min(cell_w - 18, 92.0)
                    shapes.rrect(im, (fg_x0 + cell_w - pw - 8, y0 + 8, fg_x0 + cell_w - 8, y0 + 40), 10,
                                 fill=(*odd_col, 245))
                    pf, pl, _ = fit(ctx.book, pill_txt, pw - 10, 28, 18, max_lines=1, where="v2-fg-odd")
                    pf.draw(im, (fg_x0 + cell_w - pw / 2 - 8, y0 + 24), pl[0], _contrast_ink(odd_col), "mm")
                label_space = 64.0
                fig_r = max(24.0, min((cell_w - 36) * 0.36, (fg_cell_h - label_space - 24) * 0.44))
                fcx = fg_x0 + cell_w / 2.0
                fcy = y0 + 18.0 + (fg_cell_h - label_space - 18.0) / 2.0
                _draw_geo_shape(
                    d, str(fig.get("shape") or "triangle"), fcx, fcy, fig_r,
                    fill=(*fc, 48), stroke=(*fc, 245), width=4,
                )
                flbl = str(fig.get("label") or "").strip()
                fmeta = str(fig.get("meta") or "").strip()
                if flbl:
                    lf, ll, _ = fit(ctx.book, flbl, cell_w - 16, 32, 24, max_lines=1, where=f"v2-fg-lbl-{idx_f}")
                    lf.draw(im, (fcx, y0 + fg_cell_h - 44), ll[0], ink, "mm")
                if fmeta:
                    mf, ml, _ = fit(ctx.book, fmeta, cell_w - 16, 26, 18, max_lines=1, where=f"v2-fg-meta-{idx_f}")
                    mf.draw(im, (fcx, y0 + fg_cell_h - 18), ml[0], odd_col if is_odd else muted, "mm")
            if cap_txt:
                shapes.rrect(im, (22, h - 48, w - 22, h - 10), 12, fill=(*hi_col, 32), outline=(*hi_col, 160), width=2)
                cf, cl, _ = fit(ctx.book, cap_txt, w - 68, 30, 19, max_lines=1, where="v2-fg-cap")
                cf.draw(im, (w / 2.0, h - 29), cl[0], ink, "mm")

    elif kind == "advertisement_card":
        headline = str(spec.get("headline") or "").strip()
        fields_raw = spec.get("fields")
        fields = (
            [f for f in fields_raw if isinstance(f, dict) and str(f.get("value") or "").strip()]
            if isinstance(fields_raw, list)
            else []
        )
        role_colours: dict[str, Colour] = {
            "date": accent,
            "time": (14, 165, 233),
            "place": ok_col,
            "offer": hi_col,
            "condition": th.colour("red"),
            "contact": (124, 58, 237),
            "info": accent,
        }
        pad_x = 22
        y_cur: float = float(top_y)
        if headline:
            hdr_h = min(92, max(62, int(inner_h * 0.22)))
            shapes.rrect(im, (pad_x, y_cur, w - pad_x, y_cur + hdr_h), 16, fill=(*hi_col, 240))
            hf, hl, hlh = fit(ctx.book, headline, w - 2 * pad_x - 32, hdr_h - 14, 30, max_lines=2, where="v2-ad-headline")
            hy0 = y_cur + hdr_h / 2 - (hlh * (len(hl) - 1)) / 2
            for li, line in enumerate(hl):
                hf.draw(im, (w / 2, hy0 + li * hlh), line, _contrast_ink(hi_col), "mm")
            y_cur += hdr_h + 16
        rem_h = max(60.0, float(h - 22) - y_cur)
        shown = fields[:6]
        if shown:
            row_gap = 10
            row_h = min(76.0, max(38.0, (rem_h - row_gap * (len(shown) - 1)) / len(shown)))
            for f_item in shown:
                role = str(f_item.get("role") or "info").lower()
                rc = role_colours.get(role, accent)
                label = str(f_item.get("label") or "").strip()
                value = str(f_item.get("value") or "").strip()
                is_offer = role == "offer"
                rfill, rborder = _surface(th, rc, tint=0.22 if is_offer else 0.12)
                shapes.rrect(
                    im, (pad_x, y_cur, w - pad_x, y_cur + row_h), 12,
                    fill=(*rfill, 248), outline=(*rborder, 240), width=3 if is_offer else 2,
                )
                shapes.rrect(im, (pad_x, y_cur + 6, pad_x + 8, y_cur + row_h - 6), 4, fill=(*rc, 255))
                text_x = pad_x + 22
                text_w = float(w - 2 * pad_x - 34)
                if label:
                    badge_w = min(int(text_w * 0.30), max(92, len(label) * 14 + 26))
                    shapes.rrect(im, (text_x, y_cur + 8, text_x + badge_w, y_cur + row_h - 8), 8, fill=(*rc, 235))
                    lf, ll, _ = fit(ctx.book, label, badge_w - 14, row_h - 20, 20, max_lines=1, where="v2-ad-label")
                    lf.draw(im, (text_x + badge_w / 2, y_cur + row_h / 2), ll[0], _contrast_ink(rc), "mm")
                    text_x += badge_w + 14
                    text_w = max(80.0, float(w - pad_x - 16 - text_x))
                vf, vl, vlh = fit(ctx.book, value, text_w, row_h - 10, 24, max_lines=2, where="v2-ad-value")
                vy0 = y_cur + row_h / 2 - (vlh * (len(vl) - 1)) / 2
                for li, line in enumerate(vl):
                    vf.draw(im, (text_x, vy0 + li * vlh), line, ink, "lm")
                y_cur += row_h + row_gap

    else:
        nodes = [str(n).strip() for n in (spec.get("nodes") or []) if str(n).strip()][:4]
        if nodes:
            step_palette: tuple[Colour, ...] = (
                th.colour("blue"),
                hi_col,
                (56, 189, 248),
                th.colour("green"),
            )
            gap = 28
            node_icons = spec.get("node_icons")
            node_h = min(112, (inner_h - gap * (len(nodes) - 1)) / max(1, len(nodes)))
            cur_y = top_y + (inner_h - (node_h * len(nodes) + gap * (len(nodes) - 1))) / 2
            icon_sz = max(36, min(64, int(node_h - 22)))
            visible = spec.get("_visible_nodes", len(nodes))
            for i, txt in enumerate(nodes):
                if i >= visible:
                    break
                nc = step_palette[-1] if i == len(nodes) - 1 else step_palette[i % len(step_palette)]
                nfill, nborder = _surface(th, nc, tint=0.16)
                if spec.get("_active_node") == i:
                    nfill, nborder = _surface(th, hi_col, tint=0.36)
                    nc = hi_col
                # Card body + colored left accent rail
                shapes.rrect(im, (24, cur_y, w - 24, cur_y + node_h), 18, fill=(*nfill, 248), outline=(*nborder, 235), width=2)
                shapes.rrect(im, (24, cur_y + 8, 34, cur_y + node_h - 8), 5, fill=(*nc, 255))
                # Numbered step badge
                cy = cur_y + node_h / 2
                d.ellipse((46, cy - 17, 80, cy + 17), fill=(*nc, 255))
                ctx.book.get(22, bold=True).draw(im, (63, cy), str(i + 1), _contrast_ink(nc), "mm")
                # Keep every label readable. A single small illustration follows the active cue.
                explicit = node_icons[i] if isinstance(node_icons, list) and i < len(node_icons) else None
                icon = None
                if isinstance(explicit, list):
                    if spec.get("_active_node") == i and explicit and explicit[0] in ICON_KEYS:
                        icon = explicit[0]
                elif not node_icons:
                    icon = resolve_step_icon(txt, i)
                ix = w - 40
                if icon:
                    ix -= icon_sz
                    im.alpha_composite(draw_icon(icon, icon_sz), (ix, int(cy - icon_sz / 2)))
                text_w = max(80.0, float(ix - 102))
                nf, nl, nlh = fit(ctx.book, txt, text_w, node_h - 14, 30, max_lines=2, where="v2-flow-node")
                ty0 = cy - (nlh * (len(nl) - 1)) / 2
                for li, line in enumerate(nl):
                    nf.draw(im, (96, ty0 + li * nlh), line, ink, "lm")
                if i < min(visible, len(nodes)) - 1:
                    ay0 = cur_y + node_h + 4
                    ay1 = cur_y + node_h + gap - 6
                    d.line([(w / 2, ay0), (w / 2, ay1)], fill=(*hi_col, 245), width=4)
                    d.polygon([(w / 2, ay1 + 5), (w / 2 - 9, ay1 - 6), (w / 2 + 9, ay1 - 6)], fill=(*hi_col, 245))
                cur_y += node_h + gap

    return im


def _diagram_element(ctx: Any, spec: dict[str, Any], x: float, y: float, w: float, h: float) -> Any:
    from vlp.render.layouts import Element

    node_cues = spec.get("node_cues")

    def active(t: float, cues: dict[str, float]) -> int:
        if not isinstance(node_cues, list) or not all(isinstance(c, str) and c in cues for c in node_cues):
            return 0  # No timing data: retain the complete static diagram.
        return max((i for i, cue in enumerate(node_cues, 1) if cues[cue] <= t), default=-1)

    def dr(v: int) -> Image.Image:
        current = {**spec, "_active_node": v - 1, "_visible_nodes": max(0, v)} if v else spec
        return draw_diagram_panel(current, int(w), int(h), ctx)

    return Element("v2-diagram", None, x, y, dr, anim=True, variant=active if node_cues else None)


def _vocab_card_grid(slide: dict[str, Any], ctx: Any, intent: dict[str, Any]) -> list[Any]:
    from vlp.render.layouts import Element, _block

    th: Theme = ctx.theme
    els: list[Any] = []
    badge = stage_badge(ctx, str(intent.get("stage_label") or ""), str(intent.get("accent") or "blue"))
    if badge is not None:
        els.append(badge)
    els.append(_v2_heading(ctx, slide["heading"]))

    rows = slide.get("rows") or []
    has_tip = bool(slide.get("tip"))
    top = 276.0
    bottom = float(th.H - (190 if has_tip else 92))
    cols = 2 if len(rows) >= 2 else 1
    n_rows = max(1, (len(rows) + cols - 1) // cols)
    gap_x, gap_y = 26.0, 22.0
    card_w = (ctx.width - gap_x * (cols - 1)) / cols
    card_h = min(210.0, (bottom - top - gap_y * (n_rows - 1)) / n_rows)
    total_h = card_h * n_rows + gap_y * (n_rows - 1)
    start_y = top + max(0.0, (bottom - top - total_h) / 2)

    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink
    palette = ["blue", "orange", "green", "red"]

    for idx, row in enumerate(rows, 1):
        c = (idx - 1) % cols
        r = (idx - 1) // cols
        cx = th.X0 + c * (card_w + gap_x)
        cy = start_y + r * (card_h + gap_y)
        col_name = row.get("color") or palette[(idx - 1) % len(palette)]
        accent = th.colour(col_name)
        fill, border = _surface(th, accent, tint=0.10)

        def make_card(row_data: dict[str, Any] = row, acc: Colour = accent, fl: Colour = fill, br: Colour = border) -> Any:
            def dr(_: int) -> Image.Image:
                im = _rgba(card_w, card_h)
                shapes.rrect(im, (4, 4, card_w - 4, card_h - 4), 20, fill=(*fl, 245), outline=(*br, 220), width=3)
                # Left vertical accent bar
                shapes.rrect(im, (4, 4, 16, card_h - 4), 8, fill=(*acc, 245))
                if "pair" in row_data and isinstance(row_data["pair"], list) and len(row_data["pair"]) == 2:
                    word, meaning = str(row_data["pair"][0]), str(row_data["pair"][1])
                    key = resolve_word_icon(word)
                    size = int(min(108, card_h * 0.68)) if key else 0
                    right = int(card_w - 28 - (size + 18 if key else 0))
                    if key:
                        im.alpha_composite(draw_icon(key, size), (int(card_w - 28 - size), int((card_h - size) / 2)))
                    wf, wl, _w_lh = fit(ctx.book, word, right - 34, card_h * 0.42, 42, max_lines=1, where="v2-vocab-word")
                    draw_markup(im, wf, 34, card_h * 0.30, wl[0], acc, **th.mark())
                    d = ImageDraw.Draw(im)
                    d.line([(34, card_h * 0.50), (right, card_h * 0.50)], fill=(*br, 160), width=2)
                    mf, ml, m_lh = fit(
                        ctx.book, meaning, right - 34, card_h * 0.42, 34, bold=False, max_lines=2, where="v2-vocab-meaning",
                    )
                    my: float = card_h * 0.62 + (0.0 if len(ml) > 1 else m_lh * 0.12)
                    for li, line in enumerate(ml):
                        draw_markup(im, mf, 34, my + li * m_lh, line, ink, **th.mark())
                else:
                    txt = str(row_data.get("t") or "")
                    tf, tl, tlh = fit(ctx.book, txt, card_w - 56, card_h - 28, 38, where="v2-vocab-text")
                    ty = (card_h - tlh * len(tl)) / 2 + tlh / 2
                    for li, line in enumerate(tl):
                        draw_markup(im, tf, 34, ty + li * tlh, line, ink, **th.mark())
                return im
            return dr

        els.append(Element(f"r{idx}", f"r{idx}", cx, cy, make_card()))

    if has_tip:
        els.append(_block(ctx, "tip", "tip", slide["tip"], th.H - 175, 108, size=38, colour="red",
                          frame="orange", prefix=f"{ctx.labels['tip']}:", tip=True))
    return els


def _split_callout_layout(slide: dict[str, Any], ctx: Any, intent: dict[str, Any]) -> list[Any]:
    from vlp.render.layouts import Element

    th: Theme = ctx.theme
    els: list[Any] = []
    badge = stage_badge(ctx, str(intent.get("stage_label") or ""), str(intent.get("accent") or "orange"))
    if badge is not None:
        els.append(badge)
    if slide.get("heading"):
        els.append(_v2_heading(ctx, slide["heading"]))

    raw_body = slide.get("body", [])
    body = [raw_body] if isinstance(raw_body, str) else list(raw_body)
    top = 276.0
    bottom = float(th.H - 92)
    avail_h = bottom - top
    gap = 28.0
    full_reading = slide.get("stage") == "source_material" and not (intent.get("diagram_spec") or intent.get("callout"))
    passage_crop = (
        slide.get("stage") == "source_material"
        and (slide.get("visual_asset_plan") or {}).get("selected_source") == "textbook_crop"
    )
    focus = reading_focus([str(line) for line in body]) if (full_reading or passage_crop) and "figure" not in slide else {}
    left_w = ctx.width if full_reading and not passage_crop else ctx.width * 0.60
    right_w = ctx.width - left_w - gap
    right_x = th.X0 + left_w + gap

    accent = _stage_accent(slide, th, th.colour(str(intent.get("accent") or "orange")))
    fill, border = _surface(th, accent, tint=0.06)
    if not _is_dark(th) and _stage_key(slide) in STAGE_ACCENTS:
        fill = STAGE_ACCENTS[_stage_key(slide)][1]
        border = _mix(accent, (255, 255, 255), 0.45)
    glass = _dark_glass(th, _stage_key(slide)) if _is_dark(th) else None
    if glass is not None:
        fill, border, _acc = glass
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink

    from vlp.render.layouts import latest

    is_trap = str(intent.get("layout_family") or intent.get("purpose") or "") == "exam_trap_callout"
    header_h = 54.0 if is_trap else 0.0
    default_trap = "सावधान! परीक्षेतील सामान्य चूक" if slide.get("language") == "mr" else "Exam Trap Alert"
    trap_title = str(intent.get("panel_title") or default_trap)
    hi_fill, hi_border = _surface(th, accent, tint=0.18 if not dark else 0.24)

    # Static left container panel
    def bg_panel(_: int) -> Image.Image:
        im = _rgba(left_w, avail_h)
        shapes.rrect(
            im, (4, 4, left_w - 4, avail_h - 4), 22,
            fill=(*fill, 238), outline=(*border, 210), width=3 if is_trap else 2,
        )
        if is_trap:
            shapes.rrect(im, (4, 4, left_w - 4, 54), 20, fill=(*accent, 235))
            shapes.rrect(im, (18, 9, 54, 45), 18, fill=(255, 255, 255, 245))
            im.alpha_composite(draw_icon("warning_shield", 28), (22, 13))
            f_hdr = ctx.book.get(24, True)
            f_hdr.draw(im, (66, 29), trap_title, _contrast_ink(accent), "lm")
        else:
            shapes.rrect(im, (4, 24, 14, avail_h - 24), 5, fill=(*accent, 235))
        return im

    els.append(Element("v2-split-panel", None, th.X0, top, bg_panel, anim=False))

    reveal_raw = slide.get("reveal_body")
    reveal_list = [str(x) for x in reveal_raw] if isinstance(reveal_raw, list) else []
    reveal_cue = str(slide.get("reveal_cue") or "").strip()
    ok_col = th.colour("green")
    ok_fill, ok_border = _surface(th, ok_col, tint=0.18 if not dark else 0.24)
    practice_theme = not dark and _stage_key(slide) == "practice"
    if practice_theme:
        hi_fill, hi_border = (219, 234, 254), (30, 58, 138)
        ok_col = (5, 150, 105)
        ok_fill, ok_border = (209, 250, 229), (5, 150, 105)
    if dark and glass is not None:
        hi_fill = _mix(fill, accent, 0.16)
        hi_border = accent
    if dark and _stage_key(slide) == "practice":
        practice_theme = True
        ok_col = EMERALD
        ok_fill, ok_border = _mix(th.board, (22, 101, 52), 0.55), EMERALD

    inner_top = top + header_h + 18.0
    bh = (avail_h - header_h - 36.0) / max(1, len(body))
    cue_total = int(slide.get("cue_count") or 0)
    n_items = max(1, len(body))
    for idx, line_txt in enumerate(body, 1):
        by = inner_top + (idx - 1) * bh
        cue_idx = (1 + ((idx - 1) * cue_total) // n_items) if 0 < cue_total < n_items else idx
        cue_name = f"b{cue_idx}"
        rev_txt = reveal_list[idx - 1] if idx - 1 < len(reveal_list) else ""

        def make_variant(cn: str = cue_name, rc: str = reveal_cue, has_rev: bool = bool(rev_txt)) -> Any:
            def var(t: float, cues: dict[str, float]) -> int:
                if has_rev and rc and rc in cues and t >= float(cues[rc]):
                    return 2
                return 1 if latest(cues, t, "b") == cn else 0
            return var

        def make_line(
            txt: str = str(line_txt),
            r_txt: str = rev_txt,
            row_h: float = bh,
            i: int = idx,
        ) -> Any:
            def dr(v: int) -> Image.Image:
                w = left_w - 48
                im = _rgba(w, row_h)
                active_txt = r_txt if (v == 2 and r_txt) else txt
                if v == 2:
                    shapes.rrect(im, (2, 6, w - 4, row_h - 6), 16, fill=(*ok_fill, 242), outline=(*ok_border, 240), width=3)
                    shapes.rrect(im, (2, 16, 11, row_h - 16), 4, fill=(*ok_col, 250))
                elif v == 1:
                    shapes.rrect(im, (2, 6, w - 4, row_h - 6), 16, fill=(*hi_fill, 240), outline=(*hi_border, 235), width=3)
                    shapes.rrect(im, (2, 16, 11, row_h - 16), 4, fill=(*accent, 250))
                elif not dark:
                    idle_fill = _mix((255, 255, 255), accent, 0.07)
                    shapes.rrect(im, (2, 6, w - 4, row_h - 6), 16, fill=(*idle_fill, 225),
                                 outline=(*_mix(accent, (255, 255, 255), 0.55), 210), width=2)
                badge_x = 30
                if v == 2:
                    im.alpha_composite(draw_icon("check_badge", 34), (badge_x - 17, int(row_h / 2 - 17)))
                else:
                    shapes.rrect(im, (badge_x - 15, row_h / 2 - 15, badge_x + 15, row_h / 2 + 15), 15,
                                 fill=(*accent, 245 if v == 1 else 195))
                    ctx.book.get(18, True).draw(im, (badge_x, row_h / 2 + 1), "!" if is_trap else str(i),
                                                _contrast_ink(accent), "mm")

                pair = _split_pair_item(active_txt) if (r_txt or slide.get("stage") == "practice") else None
                if pair is not None:
                    left_w_txt, right_w_txt = pair
                    li_key = resolve_word_icon(left_w_txt)
                    ri_key = resolve_word_icon(right_w_txt)
                    px0 = 60.0
                    inner_w = w - px0 - 18.0
                    mid_x = px0 + inner_w / 2
                    pill_w = (inner_w - 64.0) / 2
                    pill_h = min(row_h - 32.0, 140.0)
                    py0 = (row_h - pill_h) / 2
                    py1 = py0 + pill_h
                    pill_bg = (255, 255, 255, 235) if not dark else (30, 36, 48, 225)
                    if dark and practice_theme:
                        pill_bg = (27, 38, 64, 240)  # deep slate-blue practice pills
                    p_outline = (*ok_col, 200) if v == 2 else (*accent, 175)
                    if dark and practice_theme and v != 2:
                        p_outline = (96, 125, 190, 230)
                    # Left pill
                    lx0, lx1 = px0, mid_x - 32.0
                    shapes.rrect(im, (lx0, py0, lx1, py1), 16, fill=pill_bg, outline=p_outline, width=2)
                    ico_sz = min(48, max(34, int(pill_h * 0.36)))
                    if li_key:
                        im.alpha_composite(draw_icon(li_key, ico_sz), (int((lx0 + lx1 - ico_sz) / 2), int(py0 + 8)))
                        t_top = py0 + ico_sz + 10
                        f1, ls1, lh1 = fit(
                            ctx.book, left_w_txt, max(70.0, pill_w - 16),
                            max(34.0, py1 - t_top - 6), 36, max_lines=2, where="practice-left",
                        )
                        y1 = t_top + (py1 - t_top - 6 - lh1 * len(ls1)) / 2 + lh1 / 2
                    else:
                        f1, ls1, lh1 = fit(
                            ctx.book, left_w_txt, max(70.0, pill_w - 16),
                            pill_h - 14, 38, max_lines=2, where="practice-left",
                        )
                        y1 = py0 + (pill_h - lh1 * len(ls1)) / 2 + lh1 / 2
                    for li, ln in enumerate(ls1):
                        draw_markup(im, f1, (lx0 + lx1) / 2, y1 + li * lh1, ln, ink, centre=True, **th.mark())
                    # Vector arrow between pills
                    arr_col = ok_col if v == 2 else accent
                    ax0, ax1, mid_y = mid_x - 20, mid_x + 20, row_h / 2
                    shapes.line(im, [(ax0, mid_y - 6), (ax1, mid_y - 6)], arr_col, 4)
                    shapes.line(im, [(ax1 - 8, mid_y - 13), (ax1, mid_y - 6), (ax1 - 8, mid_y + 1)], arr_col, 4)
                    shapes.line(im, [(ax1, mid_y + 6), (ax0, mid_y + 6)], arr_col, 4)
                    shapes.line(im, [(ax0 + 8, mid_y - 1), (ax0, mid_y + 6), (ax0 + 8, mid_y + 13)], arr_col, 4)
                    # Right pill
                    rx0, rx1 = mid_x + 32.0, w - 18.0
                    r_bg = (20, 62, 45, 245) if (v == 2 and dark and practice_theme) else (
                        (240, 253, 244, 240) if (v == 2 and not dark) else (
                        (255, 251, 235, 235) if ("_" in right_w_txt and not dark) else pill_bg
                    )
                    )
                    shapes.rrect(im, (rx0, py0, rx1, py1), 16, fill=r_bg, outline=p_outline, width=2)
                    if ri_key:
                        im.alpha_composite(draw_icon(ri_key, ico_sz), (int((rx0 + rx1 - ico_sz) / 2), int(py0 + 8)))
                        t_top = py0 + ico_sz + 10
                        f2, ls2, lh2 = fit(
                            ctx.book, right_w_txt, max(70.0, pill_w - 16),
                            max(34.0, py1 - t_top - 6), 36, max_lines=2, where="practice-right",
                        )
                        y2 = t_top + (py1 - t_top - 6 - lh2 * len(ls2)) / 2 + lh2 / 2
                    else:
                        f2, ls2, lh2 = fit(
                            ctx.book, right_w_txt, max(70.0, pill_w - 16),
                            pill_h - 14, 38, max_lines=2, where="practice-right",
                        )
                        y2 = py0 + (pill_h - lh2 * len(ls2)) / 2 + lh2 / 2
                    for li, ln in enumerate(ls2):
                        draw_markup(im, f2, (rx0 + rx1) / 2, y2 + li * lh2, ln, ink, centre=True, **th.mark())
                    return im

                obj = focus.get(i - 1)
                size = min(80, int(row_h - 30))
                reserved = size + 18 if obj and size >= 40 else 0
                if obj and reserved and v == 1:
                    im.alpha_composite(draw_icon(obj, size), (int(w - reserved), int((row_h - size) / 2)))
                f, ls, lh = fit(ctx.book, active_txt, w - 82 - reserved, row_h - 16, 42, where=f"v2-body {active_txt[:20]}")
                cy = (row_h - lh * len(ls)) / 2 + lh / 2
                for li, ln in enumerate(ls):
                    draw_markup(im, f, 58, cy + li * lh, ln, ink, **th.mark())
                return im
            return dr

        entrance = None if full_reading and idx == 1 else cue_name
        els.append(Element(f"b{idx}", entrance, th.X0 + 24, by, make_line(), variant=make_variant()))

    diag = intent.get("diagram_spec")
    callout = intent.get("callout")
    if isinstance(diag, dict):
        els.append(_diagram_element(ctx, diag, right_x, top, right_w, avail_h))
    elif isinstance(callout, dict):
        els.append(_callout_element(
            ctx, callout, right_x, top, right_w, min(avail_h, 460.0),
            stage=str(slide.get("stage") or slide.get("pedagogy_stage") or ""),
            layout_family=str(intent.get("layout_family") or ""),
            purpose=str(intent.get("purpose") or ""),
        ))

    return els


def _worked_steps_layout(slide: dict[str, Any], ctx: Any, intent: dict[str, Any]) -> list[Any]:
    from vlp.render.layouts import Element, _block

    th: Theme = ctx.theme
    els: list[Any] = []
    badge = stage_badge(ctx, str(intent.get("stage_label") or ""), str(intent.get("accent") or "green"))
    if badge is not None:
        els.append(badge)
    els.append(_v2_heading(ctx, slide["heading"]))

    rows = slide.get("rows") or []
    has_tip = bool(slide.get("tip"))
    diag = intent.get("diagram_spec")
    has_diag = isinstance(diag, dict)
    top = 276.0
    bottom = float(th.H - (190 if has_tip else 92))
    avail_h = bottom - top
    gap = 26.0
    left_w = ctx.width * 0.58 if has_diag else ctx.width
    row_gap = 16.0
    row_h = min(140.0, (avail_h - row_gap * max(0, len(rows) - 1)) / max(1, len(rows)))
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink

    for idx, row in enumerate(rows, 1):
        ry = top + (idx - 1) * (row_h + row_gap)
        acc = th.colour(row.get("color") or "green")
        fill, border = _surface(th, acc, tint=0.10)
        txt = str(row.get("t") or "")

        def make_step(step_no: int = idx, text: str = txt, a: Colour = acc, fl: Colour = fill, br: Colour = border) -> Any:
            def dr(_: int) -> Image.Image:
                im = _rgba(left_w, row_h)
                shapes.rrect(im, (4, 4, left_w - 4, row_h - 4), 18, fill=(*fl, 245), outline=(*br, 220), width=2)
                d = ImageDraw.Draw(im)
                r_rad = min(26, int(row_h * 0.28))
                cx, cy = 42, row_h / 2
                d.ellipse((cx - r_rad, cy - r_rad, cx + r_rad, cy + r_rad), fill=(*a, 255))
                ctx.book.get(28, bold=True).draw(im, (cx, cy), str(step_no), _contrast_ink(a), "mm")
                f, ls, lh = fit(ctx.book, text, left_w - 110, row_h - 20, 40, where=f"v2-step {step_no}")
                ty = (row_h - lh * len(ls)) / 2 + lh / 2
                for li, ln in enumerate(ls):
                    draw_markup(im, f, 86, ty + li * lh, ln, ink, **th.mark())
                return im
            return dr

        els.append(Element(f"r{idx}", f"r{idx}", th.X0, ry, make_step()))

    if isinstance(diag, dict):
        right_w = ctx.width - left_w - gap
        els.append(_diagram_element(ctx, diag, th.X0 + left_w + gap, top, right_w, avail_h))

    if has_tip:
        els.append(_block(ctx, "tip", "tip", slide["tip"], th.H - 175, 108, size=38, colour="red",
                          frame="orange", prefix=f"{ctx.labels['tip']}:", tip=True))
    return els


def _takeaway_checklist_layout(slide: dict[str, Any], ctx: Any, intent: dict[str, Any]) -> list[Any]:
    from vlp.render.layouts import Element, _block, latest

    th: Theme = ctx.theme
    els: list[Any] = []
    badge = stage_badge(ctx, str(intent.get("stage_label") or ""), str(intent.get("accent") or "green"))
    if badge is not None:
        els.append(badge)
    els.append(_v2_heading(ctx, slide["heading"]))

    pts = list(slide.get("points") or [])
    has_next = bool(slide.get("next"))
    callout = intent.get("callout")
    has_callout = isinstance(callout, dict)
    top = 276.0
    bottom = float(th.H - (190 if has_next else 92))
    avail_h = bottom - top
    gap = 28.0
    left_w = ctx.width * 0.60 if has_callout else ctx.width
    row_gap = 20.0
    row_h = min(145.0, (avail_h - row_gap * max(0, len(pts) - 1)) / max(1, len(pts)))
    acc = th.colour("green")
    fill, border = _surface(th, acc, tint=0.09)
    hi_fill, hi_border = _surface(th, acc, tint=0.22 if not _is_dark(th) else 0.28)
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink
    if not dark:
        acc = STAGE_ACCENTS["recap"][0]
        fill, border = (255, 251, 235), (217, 168, 92)
        hi_fill, hi_border = (254, 243, 199), (180, 83, 9)
    elif _stage_key(slide) in ("recap", "revision"):
        acc = (253, 230, 138)
        fill, border = _mix(th.board, (245, 166, 35), 0.14), _mix(acc, th.board, 0.35)
        hi_fill, hi_border = _mix(th.board, (245, 166, 35), 0.26), acc
        hi_fill, hi_border = _mix(th.board, acc, 0.22), acc

    for idx, pt in enumerate(pts, 1):
        py = top + (idx - 1) * (row_h + row_gap)
        cn = f"p{idx}"

        def make_variant(cue_n: str = cn) -> Any:
            def var(t: float, cues: dict[str, float]) -> int:
                return 1 if latest(cues, t, "p") == cue_n else 0
            return var

        def make_pt(text: str = str(pt)) -> Any:
            def dr(v: int) -> Image.Image:
                im = _rgba(left_w, row_h)
                c_fill = hi_fill if v == 1 else fill
                c_border = hi_border if v == 1 else border
                shapes.rrect(im, (4, 4, left_w - 4, row_h - 4), 18, fill=(*c_fill, 245),
                             outline=(*c_border, 240 if v == 1 else 210), width=4 if v == 1 else 2)
                if v == 1:
                    shapes.rrect(im, (4, 16, 13, row_h - 16), 4, fill=(*acc, 250))
                im.alpha_composite(draw_icon("check_badge", 42), (24, int(row_h / 2 - 21)))
                f, ls, lh = fit(ctx.book, text, left_w - 110, row_h - 20, 40, where=f"v2-recap {text[:20]}")
                ty = (row_h - lh * len(ls)) / 2 + lh / 2
                for li, ln in enumerate(ls):
                    draw_markup(im, f, 84, ty + li * lh, ln, ink, **th.mark())
                return im
            return dr

        els.append(Element(cn, cn, th.X0, py, make_pt(), variant=make_variant()))

    if isinstance(callout, dict):
        right_w = ctx.width - left_w - gap
        els.append(_callout_element(
            ctx, callout, th.X0 + left_w + gap, top, right_w, min(avail_h, 440.0),
            stage=str(slide.get("stage") or "revision"),
            layout_family="takeaway_checklist",
            purpose=str(intent.get("purpose") or "revision"),
        ))

    if has_next:
        els.append(_block(ctx, "next", "next", slide["next"], th.H - 175, 108, size=38, colour="blue",
                          frame="blue", prefix=f"{ctx.labels['next']}:"))
    return els



def _split_pair_item(text: str) -> tuple[str, str] | None:
    """Split a comparison/antonym pair like 'दिवस × रात्र' or 'hot - cold' into (left, right)."""
    for sep in (" × ", "×", " ⇄ ", "⇄", " ↔ ", "↔", " – ", " — ", " - ", " : "):
        if sep in text:
            left, right = text.split(sep, 1)
            left, right = left.strip(), right.strip()
            if left and right:
                return left, right
    return None


def _pair_card_grid(slide: dict[str, Any], ctx: Any, intent: dict[str, Any]) -> list[Any]:
    """2-column visual comparison/antonym pair cards with vector bidirectional arrows and cue highlights."""
    from vlp.render.layouts import Element, latest

    th: Theme = ctx.theme
    els: list[Any] = []
    badge = stage_badge(ctx, str(intent.get("stage_label") or ""), str(intent.get("accent") or "green"))
    if badge is not None:
        els.append(badge)
    if slide.get("heading"):
        els.append(_v2_heading(ctx, slide["heading"]))

    raw_body = slide.get("body") or slide.get("points") or []
    items = [str(x).strip() for x in (raw_body if isinstance(raw_body, list) else [raw_body]) if str(x).strip()]
    if not items:
        return els

    cols = 2 if len(items) > 2 else 1
    rows_n = (len(items) + cols - 1) // cols
    top = 270.0
    bottom = float(th.H - 84)
    gap_x = 28.0
    gap_y = 18.0
    cw = (ctx.width - gap_x * (cols - 1)) / cols
    ch = min(214.0, (bottom - top - gap_y * max(0, rows_n - 1)) / max(1, rows_n))
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink
    accent_names = ("blue", "green", "orange", "purple")
    reveal_raw = slide.get("reveal_body")
    reveal_list = [str(x).strip() for x in reveal_raw] if isinstance(reveal_raw, list) else []
    reveal_cue = str(slide.get("reveal_cue") or "").strip()
    ok_col = th.colour("green")
    ok_fill, ok_border = _surface(th, ok_col, tint=0.20 if not dark else 0.26)

    cue_total = int(slide.get("cue_count") or 0)
    n_items = max(1, len(items))
    for idx, raw_item in enumerate(items, 1):
        r, c = divmod(idx - 1, cols)
        cx = th.X0 + c * (cw + gap_x)
        cy = top + r * (ch + gap_y)
        acc = th.colour(accent_names[(idx - 1) % len(accent_names)])
        themed = True
        if not dark:
            acc = STAGE_ACCENTS["examples"][0]
        fill, border = _surface(th, acc, tint=0.09 if not dark else 0.14)
        hi_fill, hi_border = _surface(th, acc, tint=0.22 if not dark else 0.28)
        if not dark:
            fill, border = (255, 251, 235), (217, 168, 92)
            hi_fill, hi_border = (254, 243, 199), (180, 83, 9)
        else:
            acc = (253, 230, 138)
            fill, border = _mix(th.board, (255, 255, 255), 0.04), (51, 65, 85)
            hi_fill, hi_border = _mix(th.board, (245, 166, 35), 0.12), (180, 140, 70)
        rev_item = reveal_list[idx - 1] if idx - 1 < len(reveal_list) else ""
        cue_idx = (1 + ((idx - 1) * cue_total) // n_items) if 0 < cue_total < n_items else idx
        cue_name = f"b{cue_idx}"

        pair_words = _split_pair_item(raw_item)
        sync = pair_words if (pair_words is not None and not rev_item) else None
        sync_name = f"b{idx}"

        def make_variant(cn: str = cue_name, rc: str = reveal_cue, has_rev: bool = bool(rev_item),
                         nm: str = sync_name, synced: bool = sync is not None) -> Any:
            def var(t: float, cues: dict[str, float]) -> int:
                if has_rev and rc and rc in cues and t >= float(cues[rc]):
                    return 2
                if synced:
                    right_t = cues.get("_sync:" + nm + ":r")
                    # 0 = left word only, 1 = both words (right word spoken), 3 = both, no longer active
                    if right_t is None or t < float(right_t):
                        return 0
                    later = [float(v) for k, v in cues.items()
                             if k.startswith("_sync:") and not k.endswith(":r") and float(right_t) < float(v) <= t]
                    return 3 if later else 1
                return 1 if latest(cues, t, "b") == cn else 0
            return var

        def make_card(
            item_txt: str = raw_item,
            rev_txt: str = rev_item,
            accent: Colour = acc,
            fl: Colour = fill,
            br: Colour = border,
            hfl: Colour = hi_fill,
            hbr: Colour = hi_border,
            synced: bool = sync is not None,
            is_themed: bool = themed,
        ) -> Any:
            def dr(v: int) -> Image.Image:
                im = _rgba(cw, ch)
                cur_txt = rev_txt if (v == 2 and rev_txt) else item_txt
                cur_pair = _split_pair_item(cur_txt)
                show_right = not (synced and v == 0)
                active = v in (1, 2) or (synced and v == 0)
                card_accent = ok_col if v == 2 else accent
                card_fill = ok_fill if v == 2 else (hfl if active else fl)
                card_border = ok_border if v == 2 else (hbr if active else br)
                if v == 2 and is_themed and not dark:
                    card_accent, card_fill, card_border = (5, 150, 105), (209, 250, 229), (5, 150, 105)
                elif v == 2 and is_themed:
                    card_accent, card_fill, card_border = EMERALD, _mix(th.board, (22, 101, 52), 0.55), EMERALD
                shapes.rrect(im, (4, 4, cw - 4, ch - 4), 22, fill=(*card_fill, 246),
                             outline=(*card_border, 245 if active else 205), width=4 if active else 2)
                shapes.rrect(im, (4, 18, 14, ch - 18), 5, fill=(*card_accent, 250))
                if cur_pair is not None:
                    left_txt, right_txt = cur_pair
                    mid_x = cw / 2 + 6
                    mid_y = ch / 2
                    pill_w = (cw - 110) / 2
                    pill_h = min(ch - 26.0, 178.0)
                    py0 = (ch - pill_h) / 2
                    py1 = py0 + pill_h
                    pill_bg = (255, 255, 255, 236) if not dark else (30, 36, 48, 226)
                    pill_outline = (*card_accent, 210 if v in (1, 2) else 145)
                    ico_sz = min(58, max(42, int(pill_h * 0.36)))

                    def _draw_word_pill(x0: float, x1: float, word: str, where: str) -> None:
                        p_bg, p_outline, p_ink = pill_bg, pill_outline, ink
                        if is_themed and v != 2:
                            if dark:
                                side = DARK_PAIR_LEFT if where == "pair-left" else DARK_PAIR_RIGHT
                                p_bg, p_outline, p_ink = (*side[1], 235), (*side[0], 235), side[2]
                            else:
                                side = PAIR_LEFT if where == "pair-left" else PAIR_RIGHT
                                p_bg, p_outline, p_ink = (*side[1], 250), (*side[0], 235), side[2]
                        shapes.rrect(im, (x0, py0, x1, py1), 16, fill=p_bg, outline=p_outline, width=3 if is_themed else 2)
                        icon_key = resolve_word_icon(word)
                        if icon_key is not None:
                            ico = draw_icon(icon_key, ico_sz)
                            ix = int((x0 + x1 - ico_sz) / 2)
                            iy = int(py0 + 10)
                            im.alpha_composite(ico, (ix, iy))
                            text_top = py0 + ico_sz + 14.0
                            text_h = max(42.0, py1 - text_top - 8.0)
                            f_w, ls_w, lh_w = fit(
                                ctx.book, word, max(80.0, pill_w - 18), text_h, 40, max_lines=2, where=where,
                            )
                            yw = text_top + (text_h - lh_w * len(ls_w)) / 2 + lh_w / 2
                        else:
                            f_w, ls_w, lh_w = fit(
                                ctx.book, word, max(80.0, pill_w - 20), pill_h - 14, 44, max_lines=2, where=where,
                            )
                            yw = py0 + (pill_h - lh_w * len(ls_w)) / 2 + lh_w / 2
                        for li, ln in enumerate(ls_w):
                            draw_markup(im, f_w, (x0 + x1) / 2, yw + li * lh_w, ln, p_ink, centre=True, **th.mark())

                    _draw_word_pill(28.0, mid_x - 36.0, left_txt, "pair-left")
                    # Vector bidirectional arrow between left and right pills (zero glyph dependency)
                    ax0, ax1 = mid_x - 24, mid_x + 24
                    shapes.line(im, [(ax0, mid_y - 7), (ax1, mid_y - 7)], card_accent, 4)
                    shapes.line(im, [(ax1 - 9, mid_y - 15), (ax1, mid_y - 7), (ax1 - 9, mid_y + 1)], card_accent, 4)
                    shapes.line(im, [(ax1, mid_y + 7), (ax0, mid_y + 7)], card_accent, 4)
                    shapes.line(im, [(ax0 + 9, mid_y - 1), (ax0, mid_y + 7), (ax0 + 9, mid_y + 15)], card_accent, 4)
                    if show_right:
                        _draw_word_pill(mid_x + 36.0, cw - 20.0, right_txt, "pair-right")
                    else:
                        if dark:
                            shapes.rrect(im, (mid_x + 36.0, py0, cw - 20.0, py1), 16, fill=(30, 36, 52, 220),
                                         outline=(100, 116, 139, 220), width=2)
                        else:
                            shapes.rrect(im, (mid_x + 36.0, py0, cw - 20.0, py1), 16, fill=(248, 250, 252, 200),
                                         outline=(148, 163, 184, 200), width=2)
                        f_q = ctx.book.get(44, True)
                        f_q.draw(im, ((mid_x + 36.0 + cw - 20.0) / 2, (py0 + py1) / 2), "?",
                                 (148, 163, 184) if dark else (100, 116, 139), "mm")
                else:
                    f, ls, lh = fit(ctx.book, cur_txt, cw - 52, ch - 24, 44, max_lines=2, where="pair-fallback")
                    y0 = (ch - lh * len(ls)) / 2 + lh / 2
                    for li, ln in enumerate(ls):
                        draw_markup(im, f, cw / 2, y0 + li * lh, ln, ink, centre=True, **th.mark())
                return im
            return dr

        el = Element(f"b{idx}", cue_name, cx, cy, make_card(), variant=make_variant())
        if sync is not None:
            el.sync_words = sync
        els.append(el)

    return els


def build_v2(slide: dict[str, Any], ctx: Any) -> list[Any] | None:
    """Dispatch VLP 2.0 contextual layouts when ``visual_intent`` is present; return None for legacy fallback."""
    intent = slide.get("visual_intent")
    if not isinstance(intent, dict):
        return None
    # Keep full-bleed figure layouts on the dedicated figure renderer.
    if "figure" in slide and slide.get("figure_layout") == "full":
        return None
    kind = str(slide.get("kind") or "")
    family = str(intent.get("layout_family") or intent.get("purpose") or "")

    if family == "vocab_card_grid" and kind == "steps":
        return _vocab_card_grid(slide, ctx, intent)
    if family == "pair_card_grid" and kind == "text" and slide.get("layout") != "question":
        return _pair_card_grid(slide, ctx, intent)
    if family in ("split_callout", "exam_trap_callout") and kind == "text" and slide.get("layout") != "question":
        return _split_callout_layout(slide, ctx, intent)
    if family == "worked_steps" and kind == "steps":
        return _worked_steps_layout(slide, ctx, intent)
    if family == "takeaway_checklist" and kind == "recap":
        return _takeaway_checklist_layout(slide, ctx, intent)
    return None
