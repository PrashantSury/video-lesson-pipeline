"""VLP 2.0 Sprint 15 contextual visual layouts and pure-Pillow diagram renderer.

100% pure Pillow + FontBook (HarfBuzz/RAQM Devanagari-safe, zero external SVG binaries, Windows & Linux
compatible). Dispatched from ``vlp.render.layouts.build`` when a slide carries a VLP 2.0 ``visual_intent``.
"""

from __future__ import annotations

import itertools
from typing import Any

from PIL import Image, ImageDraw

from vlp.render import shapes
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


def _callout_element(ctx: Any, callout: dict[str, Any], x: float, y: float, w: float, h: float) -> Any:
    from vlp.render.layouts import Element

    th: Theme = ctx.theme
    tone = str(callout.get("tone") or "orange")
    title = str(callout.get("title") or "Tip").strip()
    body = str(callout.get("body") or "").strip()
    accent = th.colour(tone)
    fill, border = _surface(th, accent, tint=0.14)
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink
    badge_sym = "!" if tone == "red" else ("✓" if tone == "green" else "★")

    def dr(_: int) -> Image.Image:
        im = _rgba(w, h)
        shapes.rrect(im, (4, 4, w - 4, h - 4), 22, fill=(*fill, 245), outline=(*border, 230), width=3)
        # Top accent header bar
        header_h = 74
        shapes.rrect(im, (4, 4, w - 4, header_h), 20, fill=(*accent, 235))
        d = ImageDraw.Draw(im)
        d.rectangle((4, header_h - 18, w - 4, header_h), fill=(*accent, 235))
        # Icon circle
        d.ellipse((22, 17, 62, 57), fill=(255, 255, 255, 235))
        ctx.book.get(28, bold=True).draw(im, (42, 37), badge_sym, accent, "mm")
        # Header title
        t_font, t_lines, _t_lh = fit(ctx.book, title, w - 92, 48, 32, max_lines=1, where="v2-callout-title")
        t_font.draw(im, (76, 38), t_lines[0], _contrast_ink(accent), "lm")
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
        digits = list(str(num))
        lang = str(spec.get("language") or "en")
        names_mr = ["एकक", "दशक", "शतक", "हजार", "द.ह."]
        names_en = ["O", "T", "H", "Th", "TTh"]
        col_names = list(reversed((names_mr if lang == "mr" else names_en)[:len(digits)]))
        cols = len(digits)
        pad_x = 24
        gap = 10
        col_w = (w - 2 * pad_x - gap * (cols - 1)) / max(1, cols)
        pv_total = 54 + 10 + 110 + 28 + 68
        hdr_y = top_y + max(12, int((inner_h - pv_total) / 2))
        hdr_h = 54
        cell_y = hdr_y + hdr_h + 10
        cell_h = 110
        palette = [accent, hi_col, ok_col, th.colour("red"), accent]
        for i, (cname, ch) in enumerate(zip(col_names, digits, strict=True)):
            cx = pad_x + i * (col_w + gap)
            cc = palette[i % len(palette)]
            shapes.rrect(im, (cx, hdr_y, cx + col_w, hdr_y + hdr_h), 12, fill=(*cc, 230))
            ctx.book.get(24, bold=True).draw(im, (cx + col_w / 2, hdr_y + hdr_h / 2), cname, _contrast_ink(cc), "mm")
            cfill, cborder = _surface(th, cc, tint=0.14)
            shapes.rrect(im, (cx, cell_y, cx + col_w, cell_y + cell_h), 14, fill=(*cfill, 245), outline=(*cborder, 220), width=3)
            ctx.book.get(48, bold=True).draw(im, (cx + col_w / 2, cell_y + cell_h / 2), ch, ink, "mm")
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

    else:
        nodes = [str(n).strip() for n in (spec.get("nodes") or []) if str(n).strip()][:4]
        if nodes:
            gap = 26
            node_h = min(84, (inner_h - gap * (len(nodes) - 1)) / max(1, len(nodes)))
            cur_y = top_y + (inner_h - (node_h * len(nodes) + gap * (len(nodes) - 1))) / 2
            for i, txt in enumerate(nodes):
                nc = hi_col if i == len(nodes) - 1 else accent
                nfill, nborder = _surface(th, nc, tint=0.14)
                shapes.rrect(im, (28, cur_y, w - 28, cur_y + node_h), 16, fill=(*nfill, 245), outline=(*nborder, 225), width=2)
                d.ellipse((42, cur_y + node_h / 2 - 14, 70, cur_y + node_h / 2 + 14), fill=(*nc, 255))
                ctx.book.get(20, bold=True).draw(im, (56, cur_y + node_h / 2), str(i + 1), _contrast_ink(nc), "mm")
                nf, nl, _ = fit(ctx.book, txt, w - 120, node_h - 14, 28, max_lines=2, where="v2-flow-node")
                nf.draw(im, (84, cur_y + node_h / 2), nl[0], ink, "lm")
                if i < len(nodes) - 1:
                    ay0 = cur_y + node_h + 3
                    ay1 = cur_y + node_h + gap - 5
                    d.line([(w / 2, ay0), (w / 2, ay1)], fill=(*muted, 230), width=3)
                    d.polygon([(w / 2, ay1 + 4), (w / 2 - 7, ay1 - 5), (w / 2 + 7, ay1 - 5)], fill=(*muted, 230))
                cur_y += node_h + gap

    return im


def _diagram_element(ctx: Any, spec: dict[str, Any], x: float, y: float, w: float, h: float) -> Any:
    from vlp.render.layouts import Element

    def dr(_: int) -> Image.Image:
        return draw_diagram_panel(spec, int(w), int(h), ctx)

    return Element("v2-diagram", None, x, y, dr, anim=True)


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
                    wf, wl, _w_lh = fit(ctx.book, word, card_w - 56, card_h * 0.42, 42, max_lines=1, where="v2-vocab-word")
                    draw_markup(im, wf, 34, card_h * 0.30, wl[0], acc, **th.mark())
                    d = ImageDraw.Draw(im)
                    d.line([(34, card_h * 0.50), (card_w - 28, card_h * 0.50)], fill=(*br, 160), width=2)
                    mf, ml, m_lh = fit(
                        ctx.book, meaning, card_w - 56, card_h * 0.42, 34, bold=False, max_lines=2, where="v2-vocab-meaning",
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
    left_w = ctx.width * 0.60
    right_w = ctx.width - left_w - gap
    right_x = th.X0 + left_w + gap

    accent = th.colour(str(intent.get("accent") or "orange"))
    fill, border = _surface(th, accent, tint=0.06)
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
            shapes.rrect(im, (4, 4, left_w - 4, 52), 20, fill=(*accent, 235))
            shapes.rrect(im, (22, 13, 52, 43), 15, fill=(255, 255, 255, 240))
            f_bang = ctx.book.get(24, True)
            f_bang.draw(im, (37, 29), "!", accent, "mm")
            f_hdr = ctx.book.get(24, True)
            f_hdr.draw(im, (66, 29), trap_title, _contrast_ink(accent), "lm")
        else:
            shapes.rrect(im, (4, 24, 14, avail_h - 24), 5, fill=(*accent, 235))
        return im

    els.append(Element("v2-split-panel", None, th.X0, top, bg_panel, anim=False))

    inner_top = top + header_h + 18.0
    bh = (avail_h - header_h - 36.0) / max(1, len(body))
    cue_total = int(slide.get("cue_count") or 0)
    n_items = max(1, len(body))
    for idx, line_txt in enumerate(body, 1):
        by = inner_top + (idx - 1) * bh
        cue_idx = (1 + ((idx - 1) * cue_total) // n_items) if 0 < cue_total < n_items else idx
        cue_name = f"b{cue_idx}"

        def make_variant(cn: str = cue_name) -> Any:
            def var(t: float, cues: dict[str, float]) -> int:
                return 1 if latest(cues, t, "b") == cn else 0
            return var

        def make_line(txt: str = str(line_txt), row_h: float = bh, i: int = idx) -> Any:
            def dr(v: int) -> Image.Image:
                w = left_w - 48
                im = _rgba(w, row_h)
                if v == 1:
                    shapes.rrect(im, (2, 4, w - 4, row_h - 4), 14, fill=(*hi_fill, 235), outline=(*hi_border, 220), width=2)
                    shapes.rrect(im, (2, 12, 10, row_h - 12), 4, fill=(*accent, 245))
                badge_x = 28
                shapes.rrect(im, (badge_x - 14, row_h / 2 - 14, badge_x + 14, row_h / 2 + 14), 14,
                             fill=(*accent, 240 if v == 1 else 190))
                ctx.book.get(18, True).draw(im, (badge_x, row_h / 2 + 1), "!" if is_trap else str(i),
                                            _contrast_ink(accent), "mm")
                f, ls, lh = fit(ctx.book, txt, w - 78, row_h - 16, 42, where=f"v2-body {txt[:20]}")
                cy = (row_h - lh * len(ls)) / 2 + lh / 2
                for li, ln in enumerate(ls):
                    draw_markup(im, f, 54, cy + li * lh, ln, ink, **th.mark())
                return im
            return dr

        els.append(Element(f"b{idx}", cue_name, th.X0 + 24, by, make_line(), variant=make_variant()))

    diag = intent.get("diagram_spec")
    callout = intent.get("callout")
    if isinstance(diag, dict):
        els.append(_diagram_element(ctx, diag, right_x, top, right_w, avail_h))
    elif isinstance(callout, dict):
        els.append(_callout_element(ctx, callout, right_x, top, right_w, min(avail_h, 460.0)))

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
    from vlp.render.layouts import Element, _block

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
    fill, border = _surface(th, acc, tint=0.10)
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink

    for idx, pt in enumerate(pts, 1):
        py = top + (idx - 1) * (row_h + row_gap)

        def make_pt(text: str = str(pt)) -> Any:
            def dr(_: int) -> Image.Image:
                im = _rgba(left_w, row_h)
                shapes.rrect(im, (4, 4, left_w - 4, row_h - 4), 18, fill=(*fill, 245), outline=(*border, 220), width=2)
                d = ImageDraw.Draw(im)
                cx, cy = 42, row_h / 2
                d.ellipse((cx - 22, cy - 22, cx + 22, cy + 22), fill=(*acc, 255))
                ctx.book.get(28, bold=True).draw(im, (cx, cy), "✓", _contrast_ink(acc), "mm")
                f, ls, lh = fit(ctx.book, text, left_w - 110, row_h - 20, 40, where=f"v2-recap {text[:20]}")
                ty = (row_h - lh * len(ls)) / 2 + lh / 2
                for li, ln in enumerate(ls):
                    draw_markup(im, f, 84, ty + li * lh, ln, ink, **th.mark())
                return im
            return dr

        els.append(Element(f"p{idx}", f"p{idx}", th.X0, py, make_pt()))

    if isinstance(callout, dict):
        right_w = ctx.width - left_w - gap
        els.append(_callout_element(ctx, callout, th.X0 + left_w + gap, top, right_w, min(avail_h, 440.0)))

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
    top = 278.0
    bottom = float(th.H - 96)
    gap_x = 30.0
    gap_y = 22.0
    cw = (ctx.width - gap_x * (cols - 1)) / cols
    ch = min(195.0, (bottom - top - gap_y * max(0, rows_n - 1)) / max(1, rows_n))
    dark = _is_dark(th)
    ink = (245, 247, 250) if dark else th.ink
    accent_names = ("blue", "green", "orange", "purple")

    cue_total = int(slide.get("cue_count") or 0)
    n_items = max(1, len(items))
    for idx, raw_item in enumerate(items, 1):
        r, c = divmod(idx - 1, cols)
        cx = th.X0 + c * (cw + gap_x)
        cy = top + r * (ch + gap_y)
        acc = th.colour(accent_names[(idx - 1) % len(accent_names)])
        fill, border = _surface(th, acc, tint=0.09 if not dark else 0.14)
        hi_fill, hi_border = _surface(th, acc, tint=0.22 if not dark else 0.28)
        pair = _split_pair_item(raw_item)
        cue_idx = (1 + ((idx - 1) * cue_total) // n_items) if 0 < cue_total < n_items else idx
        cue_name = f"b{cue_idx}"

        def make_variant(cn: str = cue_name) -> Any:
            def var(t: float, cues: dict[str, float]) -> int:
                return 1 if latest(cues, t, "b") == cn else 0
            return var

        def make_card(
            item_txt: str = raw_item,
            item_pair: tuple[str, str] | None = pair,
            accent: Colour = acc,
            fl: Colour = fill,
            br: Colour = border,
            hfl: Colour = hi_fill,
            hbr: Colour = hi_border,
        ) -> Any:
            def dr(v: int) -> Image.Image:
                im = _rgba(cw, ch)
                card_fill = hfl if v == 1 else fl
                card_border = hbr if v == 1 else br
                shapes.rrect(im, (4, 4, cw - 4, ch - 4), 22, fill=(*card_fill, 244),
                             outline=(*card_border, 240 if v == 1 else 200), width=4 if v == 1 else 2)
                shapes.rrect(im, (4, 18, 14, ch - 18), 5, fill=(*accent, 245))
                if item_pair is not None:
                    left_txt, right_txt = item_pair
                    mid_x = cw / 2 + 6
                    mid_y = ch / 2
                    pill_w = (cw - 110) / 2
                    pill_h = min(ch - 36, 108.0)
                    py0 = (ch - pill_h) / 2
                    py1 = py0 + pill_h
                    pill_bg = (255, 255, 255, 225) if not dark else (30, 36, 48, 220)
                    # Left word pill
                    lx0, lx1 = 28.0, mid_x - 36.0
                    shapes.rrect(im, (lx0, py0, lx1, py1), 16, fill=pill_bg, outline=(*accent, 140), width=2)
                    f1, ls1, lh1 = fit(
                        ctx.book, left_txt, max(80.0, pill_w - 20), pill_h - 14, 44, max_lines=2, where="pair-left",
                    )
                    y1 = py0 + (pill_h - lh1 * len(ls1)) / 2 + lh1 / 2
                    for li, ln in enumerate(ls1):
                        draw_markup(im, f1, (lx0 + lx1) / 2, y1 + li * lh1, ln, ink, centre=True, **th.mark())
                    # Vector bidirectional arrow between left and right pills (zero glyph dependency)
                    ax0, ax1 = mid_x - 24, mid_x + 24
                    shapes.line(im, [(ax0, mid_y - 7), (ax1, mid_y - 7)], accent, 4)
                    shapes.line(im, [(ax1 - 9, mid_y - 15), (ax1, mid_y - 7), (ax1 - 9, mid_y + 1)], accent, 4)
                    shapes.line(im, [(ax1, mid_y + 7), (ax0, mid_y + 7)], accent, 4)
                    shapes.line(im, [(ax0 + 9, mid_y - 1), (ax0, mid_y + 7), (ax0 + 9, mid_y + 15)], accent, 4)
                    # Right word pill
                    rx0, rx1 = mid_x + 36.0, cw - 20.0
                    shapes.rrect(im, (rx0, py0, rx1, py1), 16, fill=pill_bg, outline=(*accent, 140), width=2)
                    f2, ls2, lh2 = fit(
                        ctx.book, right_txt, max(80.0, pill_w - 20), pill_h - 14, 44, max_lines=2, where="pair-right",
                    )
                    y2 = py0 + (pill_h - lh2 * len(ls2)) / 2 + lh2 / 2
                    for li, ln in enumerate(ls2):
                        draw_markup(im, f2, (rx0 + rx1) / 2, y2 + li * lh2, ln, ink, centre=True, **th.mark())
                else:
                    f, ls, lh = fit(ctx.book, item_txt, cw - 52, ch - 24, 44, max_lines=2, where="pair-fallback")
                    y0 = (ch - lh * len(ls)) / 2 + lh / 2
                    for li, ln in enumerate(ls):
                        draw_markup(im, f, cw / 2, y0 + li * lh, ln, ink, centre=True, **th.mark())
                return im
            return dr

        els.append(Element(f"b{idx}", cue_name, cx, cy, make_card(), variant=make_variant()))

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
