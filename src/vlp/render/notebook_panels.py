"""Deterministic, Devanagari-safe notebook-style visual panels (zero AI, pure Pillow).

Adds three high-clarity visual layouts inspired by bright classroom whiteboard lessons:
- ``diff_table``: shifted difference-arrow strip where each delta sits strictly BETWEEN terms.
- ``answer_hero``: centered large answer-reveal card with expression and optional caption.
- ``corner_grid``: 4-corner pair/factor grid anchored around a clearly labeled center badge.
"""

from __future__ import annotations

from typing import Any

from PIL import Image, ImageDraw

from vlp.render import shapes
from vlp.render.text import fit


def _card_colors(th: Any) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
    """Return (bg_fill, ink, border, muted) respecting both light and dark themes."""
    from vlp.render.v2_layouts import _is_dark

    dark = _is_dark(th)
    if dark:
        return (24, 32, 48), (244, 246, 250), (100, 116, 139), (175, 184, 198)
    return (255, 255, 255), (15, 23, 42), (15, 23, 42), (71, 85, 105)


def draw_diff_table(spec: dict[str, Any], w: int, h: int, ctx: Any) -> Image.Image | None:
    """Render a number-series difference strip with each delta placed strictly BETWEEN terms."""
    terms_raw = spec.get("terms") or []
    diffs_raw = spec.get("diffs") or []
    terms = [str(t).strip() for t in terms_raw if str(t).strip()][:8]
    diffs = [str(d).strip() for d in diffs_raw if str(d).strip()]
    if len(terms) < 2:
        return None

    th = ctx.theme
    bg, ink, border, muted = _card_colors(th)
    accent = th.colour("blue")
    hi = th.colour("orange")
    ok = th.colour("green")

    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shapes.rrect(im, (4, 4, w - 4, h - 4), 24, fill=(*bg, 252), outline=(*border, 225), width=4)
    d = ImageDraw.Draw(im)

    top = 28.0
    title = str(spec.get("title") or "").strip()
    if title:
        tf, tl, _ = fit(ctx.book, title, w - 48, 48, 28, max_lines=1, where="nb-diff-title")
        tf.draw(im, (w / 2, 44), tl[0], accent, "mm")
        d.line([(28, 74), (w - 28, 74)], fill=(*border, 65), width=2)
        top = 92.0

    n = len(terms)
    pad_x = 34.0
    usable_w = w - 2 * pad_x
    slot_w = usable_w / n
    box_w = min(132.0, slot_w * 0.78)
    box_h = min(92.0, (h - top) * 0.30)
    cy = top + (h - top) * 0.42

    centers_x: list[float] = []
    for i, term in enumerate(terms):
        cx = pad_x + slot_w * i + slot_w / 2
        centers_x.append(cx)
        is_target = term == "?" or (i == n - 1 and spec.get("highlight_last"))
        fill_col = (*ok, 48) if is_target else (*hi, 42)
        edge_col = ok if is_target else border
        shapes.rrect(im, (cx - box_w / 2, cy - box_h / 2, cx + box_w / 2, cy + box_h / 2), 16,
                     fill=fill_col, outline=(*edge_col, 240), width=3)
        nf, nl, _ = fit(ctx.book, term, box_w - 14, box_h - 14, 34, max_lines=1, where="nb-diff-term")
        nf.draw(im, (cx, cy), nl[0], ok if is_target else ink, "mm")

    # Draw shifted difference arcs strictly BETWEEN consecutive term boxes.
    arc_top = cy + box_h / 2 + 12
    for i in range(min(len(diffs), n - 1)):
        x0 = centers_x[i]
        x1 = centers_x[i + 1]
        mid_x = (x0 + x1) / 2
        d.line([(x0, arc_top), (x0, arc_top + 28), (x1, arc_top + 28), (x1, arc_top + 4)],
               fill=(*accent, 235), width=3)
        d.polygon([(x1, arc_top), (x1 - 7, arc_top + 12), (x1 + 7, arc_top + 12)], fill=(*accent, 235))
        pill_w = min(84.0, (x1 - x0) * 0.86)
        pill_h = 40.0
        shapes.rrect(im, (mid_x - pill_w / 2, arc_top + 10, mid_x + pill_w / 2, arc_top + 10 + pill_h), 12,
                     fill=(*accent, 245))
        df, dl, _ = fit(ctx.book, diffs[i], pill_w - 8, pill_h - 6, 22, max_lines=1, where="nb-diff-val")
        df.draw(im, (mid_x, arc_top + 10 + pill_h / 2), dl[0], (255, 255, 255), "mm")

    caption = str(spec.get("caption") or "").strip()
    if caption:
        cf, cl, _ = fit(ctx.book, caption, w - 56, 46, 22, max_lines=1, where="nb-diff-cap")
        cf.draw(im, (w / 2, h - 38), cl[0], muted, "mm")
    return im


def draw_answer_hero(spec: dict[str, Any], w: int, h: int, ctx: Any) -> Image.Image | None:
    """Render a bold centered answer-reveal hero card (e.g. expression '62 - 17' -> '45')."""
    answer = str(spec.get("answer") or "").strip()
    if not answer:
        return None
    expression = str(spec.get("expression") or "").strip()
    title = str(spec.get("title") or "").strip()
    caption = str(spec.get("caption") or "").strip()

    th = ctx.theme
    bg, ink, border, muted = _card_colors(th)
    hi = th.colour("orange")
    ok = th.colour("green")

    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shapes.rrect(im, (4, 4, w - 4, h - 4), 24, fill=(*bg, 252), outline=(*border, 225), width=4)

    top = 34.0
    if title:
        tf, tl, _ = fit(ctx.book, title, w - 56, 44, 26, max_lines=1, where="nb-hero-title")
        tf.draw(im, (w / 2, 46), tl[0], muted, "mm")
        top = 90.0

    cy = top + (h - top - (48 if caption else 20)) / 2
    if expression:
        ef, el, _ = fit(ctx.book, expression, w - 64, 66, 44, max_lines=1, where="nb-hero-expr")
        ef.draw(im, (w / 2, cy - 86), el[0], ink, "mm")

    badge_w = min(w - 84, max(200, int(w * 0.56)))
    badge_h = min(156, max(96, int((h - top) * 0.38)))
    by0 = cy - badge_h / 2 + (24 if expression else 0)
    shapes.rrect(im, (w / 2 - badge_w / 2, by0, w / 2 + badge_w / 2, by0 + badge_h), 28,
                 fill=(*hi, 55), outline=(*ok, 245), width=5)
    af, al, _ = fit(ctx.book, answer, badge_w - 32, badge_h - 24, 88, max_lines=1, where="nb-hero-ans")
    af.draw(im, (w / 2, by0 + badge_h / 2), al[0], ink, "mm")

    if caption:
        cf, cl, _ = fit(ctx.book, caption, w - 56, 42, 22, max_lines=1, where="nb-hero-cap")
        cf.draw(im, (w / 2, h - 38), cl[0], muted, "mm")
    return im


def draw_corner_grid(spec: dict[str, Any], w: int, h: int, ctx: Any) -> Image.Image | None:
    """Render a 4-corner factor/pair grid anchored around a clearly labeled center badge."""
    raw_items = spec.get("items") or []
    items = [str(x).strip() for x in raw_items if str(x).strip()][:4]
    if not items:
        return None
    center_label = str(spec.get("center") or "").strip()
    title = str(spec.get("title") or "").strip()

    th = ctx.theme
    bg, ink, border, _muted = _card_colors(th)
    palette = (th.colour("blue"), th.colour("green"), th.colour("orange"), th.colour("red"))

    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shapes.rrect(im, (4, 4, w - 4, h - 4), 24, fill=(*bg, 252), outline=(*border, 225), width=4)

    top = 28.0
    if title:
        tf, tl, _ = fit(ctx.book, title, w - 48, 44, 26, max_lines=1, where="nb-grid-title")
        tf.draw(im, (w / 2, 44), tl[0], th.colour("blue"), "mm")
        top = 82.0

    gap = 20.0
    pad_x = 28.0
    pad_b = 28.0
    cell_w = (w - 2 * pad_x - gap) / 2
    cell_h = (h - top - pad_b - gap) / 2
    d = ImageDraw.Draw(im)
    mid_x, mid_y = w / 2, top + (h - top - pad_b) / 2

    for i, txt in enumerate(items):
        r, c = divmod(i, 2)
        x0 = pad_x + c * (cell_w + gap)
        y0 = top + r * (cell_h + gap)
        col = palette[i % len(palette)]
        shapes.rrect(im, (x0, y0, x0 + cell_w, y0 + cell_h), 20,
                     fill=(*col, 38), outline=(*col, 235), width=4)
        itf, itl, _ = fit(ctx.book, txt, cell_w - 28, cell_h - 24, 42, max_lines=2, where="nb-grid-item")
        itf.draw(im, (x0 + cell_w / 2, y0 + cell_h / 2), "\n".join(itl), ink, "mm")

    if center_label:
        cr = min(64.0, cell_w * 0.28, cell_h * 0.34)
        d.ellipse((mid_x - cr, mid_y - cr, mid_x + cr, mid_y + cr),
                  fill=(*bg, 255), outline=(*border, 240), width=4)
        cf, cl, _ = fit(ctx.book, center_label, cr * 1.65, cr * 1.3, 28, max_lines=1, where="nb-grid-center")
        cf.draw(im, (mid_x, mid_y), cl[0], ink, "mm")
    return im


def draw_chapter_divider(spec: dict[str, Any], w: int, h: int, ctx: Any) -> Image.Image | None:
    """Render a bold numbered chapter-divider card (1..5) matching bright whiteboard style."""
    title = str(spec.get("title") or "").strip()
    if not title:
        return None
    number = str(spec.get("number") or "1").strip()
    subtitle = str(spec.get("subtitle") or "").strip()

    th = ctx.theme
    bg, ink, border, muted = _card_colors(th)
    accent_palette = (th.colour("orange"), th.colour("blue"), th.colour("green"), th.colour("red"))
    try:
        idx = max(0, int(number) - 1)
    except ValueError:
        idx = 0
    acc = accent_palette[idx % len(accent_palette)]

    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shapes.rrect(im, (4, 4, w - 4, h - 4), 28, fill=(*bg, 252), outline=(*border, 230), width=4)

    # Left bold accent band with giant chapter number
    band_w = max(130, int(w * 0.28))
    shapes.rrect(im, (14, 14, band_w, h - 14), 22, fill=(*acc, 235))
    nf, nl, _ = fit(ctx.book, number, band_w - 30, h - 60, 128, max_lines=1, where="nb-ch-num")
    nf.draw(im, ((14 + band_w) / 2, h / 2), nl[0], (255, 255, 255), "mm")

    # Right title + optional subtitle
    tx0 = band_w + 34
    tw = max(80.0, w - tx0 - 30)
    tf, tl, tlh = fit(ctx.book, title, tw, h * 0.48, 44, max_lines=2, where="nb-ch-title")
    cy = h / 2 - (22 if subtitle else 0)
    y_start = cy - (len(tl) - 1) * tlh / 2
    for i, line in enumerate(tl):
        tf.draw(im, (tx0, y_start + i * tlh), line, ink, "lm")
    if subtitle:
        sf, sl, _ = fit(ctx.book, subtitle, tw, 52, 24, max_lines=1, where="nb-ch-sub")
        sf.draw(im, (tx0, y_start + len(tl) * tlh + 18), sl[0], muted, "lm")
    return im


def draw_agenda_tips(spec: dict[str, Any], w: int, h: int, ctx: Any) -> Image.Image | None:
    """Render icon-paired Agenda or Strategy Tips cards using VLP's built-in vector icons."""
    from vlp.render.icons import ICON_KEYS, draw_icon

    raw_items = spec.get("items") or []
    items: list[tuple[str, str]] = []
    default_icons = ("lightbulb", "target", "warning_shield", "trophy_star", "book_open", "check_badge")
    for i, entry in enumerate(raw_items[:6]):
        if isinstance(entry, dict):
            label = str(entry.get("text") or entry.get("title") or "").strip()
            icon_key = str(entry.get("icon") or default_icons[i % len(default_icons)]).strip()
        else:
            label = str(entry or "").strip()
            icon_key = default_icons[i % len(default_icons)]
        if label:
            if icon_key not in ICON_KEYS:
                icon_key = default_icons[i % len(default_icons)]
            items.append((icon_key, label))
    if not items:
        return None

    th = ctx.theme
    bg, ink, border, _muted = _card_colors(th)
    hi = th.colour("orange")
    accent = th.colour("blue")

    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shapes.rrect(im, (4, 4, w - 4, h - 4), 24, fill=(*bg, 252), outline=(*border, 225), width=4)

    top = 26.0
    title = str(spec.get("title") or "").strip()
    if title:
        tf, tl, _ = fit(ctx.book, title, w - 48, 46, 28, max_lines=1, where="nb-agenda-title")
        tf.draw(im, (w / 2, 42), tl[0], accent, "mm")
        top = 80.0

    pad_x = 24.0
    pad_b = 20.0
    gap = 12.0
    cols = 2 if str(spec.get("layout") or "").lower() == "grid" or len(items) >= 5 else 1
    rows = (len(items) + cols - 1) // cols
    cell_w = (w - 2 * pad_x - gap * (cols - 1)) / cols
    cell_h = max(48.0, (h - top - pad_b - gap * (rows - 1)) / rows)
    icon_sz = int(max(24, min(46, cell_h * 0.62)))

    for i, (icon_key, label) in enumerate(items):
        r, c = divmod(i, cols)
        x0 = pad_x + c * (cell_w + gap)
        y0 = top + r * (cell_h + gap)
        tint = hi if i % 2 == 0 else accent
        shapes.rrect(im, (x0, y0, x0 + cell_w, y0 + cell_h), 16,
                     fill=(*tint, 34), outline=(*border, 200), width=3)
        im.alpha_composite(draw_icon(icon_key, icon_sz), (int(x0 + 14), int(y0 + (cell_h - icon_sz) / 2)))
        tx = x0 + 14 + icon_sz + 14
        tw = max(40.0, x0 + cell_w - tx - 14)
        lf, ll, _ = fit(ctx.book, label, tw, cell_h - 10, 24, max_lines=2, where="nb-agenda-item")
        lf.draw(im, (tx, y0 + cell_h / 2), "\n".join(ll), ink, "lm")
    return im
