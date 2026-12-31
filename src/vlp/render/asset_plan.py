"""Slide-renderer side of the Visual Asset Router.

Reads slide["visual_asset_plan"] while a slide is built and, when the plan selects a
verified textbook crop or a code-drawn diagram, places that visual in the slide's right-hand
visual panel. Anything missing or unreadable falls back to the themed contextual layout.
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

from vlp.render import shapes
from vlp.render.icons import ICON_KEYS, draw_icon
from vlp.render.layouts import Element

logger = logging.getLogger(__name__)

PANEL_NAMES = ("v2-callout", "v2-diagram")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
BASE_KINDS = ("number_line", "place_value", "fraction_bar", "concept_flow")


def resolve_crop_file(plan: dict[str, Any], lesson_path: Path | None) -> Path | None:
    """Find the crop image: explicit path keys, then <lesson>.assets/<asset_id>.png."""
    crop = plan.get("crop")
    if not isinstance(crop, dict):
        return None
    bases: list[Path] = []
    if lesson_path is not None:
        lp = Path(lesson_path).resolve()
        bases.append(lp.parent)
        bases.extend(lp.parents)
    for key in ("image_path", "crop_path", "asset_path", "file", "path"):
        raw = crop.get(key)
        if not isinstance(raw, str) or not raw.strip():
            continue
        cand = Path(raw)
        options = [cand] if cand.is_absolute() else [b / cand for b in bases]
        for opt in options:
            if opt.suffix.lower() in IMAGE_SUFFIXES and opt.is_file():
                return opt
    asset_id = str(crop.get("asset_id") or "").strip()
    if lesson_path is not None and asset_id and Path(asset_id).name == asset_id:
        folder = Path(lesson_path).with_suffix(".assets")
        for suffix in IMAGE_SUFFIXES:
            opt = folder / (asset_id + suffix)
            if opt.is_file():
                return opt
    return None


def _panel_box(elements: list[Element], width: float, height: float, x0: float) -> tuple[float, float, float, float]:
    for el in elements:
        if el.name in PANEL_NAMES:
            im = el.image(0)
            return el.x, el.y, float(im.width), float(im.height)
    px = x0 + width * 0.62
    return px, 276.0, x0 + width - px, height - 92.0 - 276.0


def _fits_without_overlap(elements: list[Element], box: tuple[float, float, float, float]) -> bool:
    """True when a panel already exists, or no content element intrudes into the right-hand box."""
    if any(el.name in PANEL_NAMES for el in elements):
        return True
    x, y, w, h = box
    for el in elements:
        if el.name in ("v2-stage-badge", "heading"):
            continue
        im = el.image(0)
        if el.x < x + w and el.x + im.width > x + 8 and el.y < y + h and el.y + im.height > y:
            return False
    return True


def _bottom_band_box(
    elements: list[Element], width: float, height: float, x0: float, *, min_h: float = 220.0
) -> tuple[float, float, float, float] | None:
    """Return a free centered horizontal band below existing content when the right panel overlaps."""
    bottom = 276.0
    for el in elements:
        if el.name in ("v2-stage-badge", "heading", *PANEL_NAMES):
            continue
        im = el.image(0)
        bottom = max(bottom, el.y + im.height)
    top = bottom + 20.0
    avail_h = (height - 92.0) - top
    if avail_h < min_h:
        return None
    band_w = min(width, max(360.0, width * 0.78))
    band_h = min(avail_h, 320.0)
    band_x = x0 + (width - band_w) / 2.0
    return band_x, top, band_w, band_h


def _choose_visual_box(
    elements: list[Element], width: float, height: float, x0: float
) -> tuple[float, float, float, float] | None:
    """Prefer the right-hand visual panel; reflow to a free bottom band before dropping."""
    box = _panel_box(elements, width, height, x0)
    if _fits_without_overlap(elements, box):
        return box
    return _bottom_band_box(elements, width, height, x0)


def _framed(content: Image.Image, w: int, h: int) -> Image.Image:
    """White rounded card with a soft shadow; content aspect-fitted inside."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shapes.rrect(shadow, (10, 14, w - 6, h - 4), 22, fill=(15, 23, 42, 70))
    im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(6)))
    shapes.rrect(im, (6, 6, w - 12, h - 12), 22, fill=(255, 255, 255, 255), outline=(203, 213, 225, 255), width=3)
    inner_w, inner_h = max(1, w - 46), max(1, h - 46)
    scale = min(inner_w / content.width, inner_h / content.height)
    fitted = content.resize((max(1, int(content.width * scale)), max(1, int(content.height * scale))),
                            Image.Resampling.LANCZOS)
    mask = Image.new("L", fitted.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fitted.width - 1, fitted.height - 1), radius=12, fill=255)
    px = 6 + ((w - 18) - fitted.width) // 2
    py = 6 + ((h - 18) - fitted.height) // 2
    im.paste(fitted, (px, py), mask)
    return im


def _load_crop(path: Path) -> Image.Image | None:
    try:
        with Image.open(path) as src:
            return src.convert("RGBA")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def diagram_spec_from_plan(plan: dict[str, Any]) -> dict[str, Any] | None:
    """Panel spec for a plan that selected a code diagram (render_spec first, then raw diagram)."""
    spec = plan.get("render_spec")
    if isinstance(spec, dict) and spec:
        out = dict(spec)
    else:
        diagram = plan.get("diagram")
        if not isinstance(diagram, dict):
            return None
        raw_params = diagram.get("params")
        params: dict[str, Any] = dict(raw_params) if isinstance(raw_params, dict) else {}
        out = {"kind": diagram.get("kind"), "title": diagram.get("title") or "", **params}
        labels = diagram.get("labels")
        if isinstance(labels, list):
            out.setdefault("nodes", [str(x) for x in labels])
    kind = str(out.get("diagram_kind") or out.get("kind") or "")
    raw_diagram = plan.get("diagram")
    if isinstance(raw_diagram, dict):
        plan_diagram: dict[str, Any] = raw_diagram
        kind = str(plan_diagram.get("kind") or kind)
        plan_params: Any = plan_diagram.get("params")
        if isinstance(plan_params, dict):
            for key, value in plan_params.items():
                out.setdefault(key, value)
        labels = plan_diagram.get("labels")
        if isinstance(labels, list) and labels:
            out["labels"] = [str(x) for x in labels]
    if kind == "science_cycle" and not out.get("nodes") and isinstance(out.get("stages"), list):
        out["nodes"] = [str(x.get("name") if isinstance(x, dict) else x) for x in out["stages"]]
    out["kind"] = {"geometry_figure": "geometry", "science_cycle": "cycle", "process": "cycle",
                   "process_diagram": "cycle"}.get(kind, kind)
    return out


def _extra_diagram(spec: dict[str, Any], w: int, h: int, ctx: Any, icon_keys: list[str]) -> Image.Image | None:
    """Pillow drawings for geometry, bar_chart, cycle/process, comparison and vector_icons."""
    from vlp.render.v2_layouts import _is_dark, _rgba, _surface

    kind = str(spec.get("kind") or "")
    if kind not in ("geometry", "bar_chart", "cycle", "comparison", "vector_icons"):
        return None
    th = ctx.theme
    accent, hi = th.colour("blue"), th.colour("orange")
    fill, border = _surface(th, accent, tint=0.07)
    ink = (244, 246, 250) if _is_dark(th) else th.ink
    im = _rgba(w, h)
    shapes.rrect(im, (4, 4, w - 4, h - 4), 22, fill=(*fill, 248), outline=(*border, 225), width=3)
    d = ImageDraw.Draw(im)
    top = 26.0
    title = str(spec.get("title") or "").strip()
    if title:
        ctx.book.get(30, bold=True).draw(im, (w / 2, 38), title[:60], accent, "mm")
        top = 84.0
    cx, cy = w / 2, top + (h - top - 26) / 2
    lf = ctx.book.get(24, bold=True)

    if kind == "geometry":
        shape = str(spec.get("shape") or "triangle").lower()
        r = min(w * 0.30, (h - top - 60) * 0.40)
        if shape in ("circle", "round"):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*accent, 255), width=5)
        elif shape in ("square", "rectangle"):
            d.rectangle((cx - r, cy - r * 0.75, cx + r, cy + r * 0.75), outline=(*accent, 255), width=5)
        else:
            pts = [(cx, cy - r), (cx - r * 1.1, cy + r * 0.8), (cx + r * 1.1, cy + r * 0.8)]
            d.polygon(pts, fill=(*hi, 60))
            d.line([*pts, pts[0]], fill=(*accent, 255), width=5)
        labels = spec.get("labels") or spec.get("nodes") or []
        if isinstance(labels, list) and labels:
            lf.draw(im, (cx, h - 40), str(labels[0])[:30], ink, "mm")
    elif kind == "bar_chart":
        raw = spec.get("values") or spec.get("bars") or []
        raw = raw if isinstance(raw, list) else []
        vals = [v for v in (_num(x.get("value") if isinstance(x, dict) else x) for x in raw) if v is not None][:6]
        names = [str(x.get("label", "")) if isinstance(x, dict) else "" for x in raw][:len(vals)]
        if not vals:
            return None
        base_y, top_y = h - 70.0, top + 30
        peak = max(abs(v) for v in vals) or 1.0
        slot = (w - 80) / len(vals)
        for i, v in enumerate(vals):
            bh = max(2.0, (base_y - top_y) * abs(v) / peak)
            x0 = 40 + i * slot + slot * 0.18
            x1 = 40 + (i + 1) * slot - slot * 0.18
            shapes.rrect(im, (x0, base_y - bh, x1, base_y), 8, fill=(*(hi if i % 2 == 0 else accent), 235))
            lf.draw(im, ((x0 + x1) / 2, base_y - bh - 16), f"{v:g}", ink, "mm")
            if names[i]:
                lf.draw(im, ((x0 + x1) / 2, base_y + 24), names[i][:12], ink, "mm")
        d.line([(32, base_y), (w - 32, base_y)], fill=(*ink, 220), width=3)
    elif kind == "cycle":
        nodes = [str(n) for n in (spec.get("nodes") or spec.get("steps") or spec.get("labels") or []) if str(n)][:6]
        if not nodes:
            return None
        rx, ry = w * 0.30, (h - top - 40) * 0.34
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=(*border, 220), width=3)
        for i, node in enumerate(nodes):
            a = -math.pi / 2 + 2 * math.pi * i / len(nodes)
            px, py = cx + rx * math.cos(a), cy + ry * math.sin(a)
            nw, nh = min(150.0, w * 0.30), 54.0
            shapes.rrect(im, (px - nw / 2, py - nh / 2, px + nw / 2, py + nh / 2), 14,
                         fill=(*(hi if i == 0 else accent), 230))
            lf.draw(im, (px, py), node[:14], (255, 255, 255), "mm")
    elif kind == "comparison":
        from vlp.render.text import fit as fit_text

        raw_left = spec.get("left") if isinstance(spec.get("left"), list) else spec.get("left_items")
        raw_right = spec.get("right") if isinstance(spec.get("right"), list) else spec.get("right_items")
        left = [str(x) for x in (raw_left or []) if str(x).strip()][:4] if isinstance(raw_left, list) else []
        right = [str(x) for x in (raw_right or []) if str(x).strip()][:4] if isinstance(raw_right, list) else []
        if not left and not right:
            nodes = [str(n) for n in (spec.get("nodes") or []) if str(n).strip()]
            left, right = nodes[0::2][:4], nodes[1::2][:4]
        if not left and not right:
            return None
        mid = w / 2
        wrong_col = th.colour("red")
        right_col = th.colour("green")
        hdr_h = 46.0
        left_title = str(spec.get("left_title") or "×").strip()
        right_title = str(spec.get("right_title") or "✓").strip()
        box_top = top + 10
        box_bot = h - 26
        shapes.rrect(im, (22, box_top, mid - 10, box_bot), 16, fill=(*wrong_col, 42), outline=(*wrong_col, 225), width=3)
        shapes.rrect(im, (mid + 10, box_top, w - 22, box_bot), 16, fill=(*right_col, 38), outline=(*right_col, 225), width=3)
        shapes.rrect(im, (22, box_top, mid - 10, box_top + hdr_h), 14, fill=(*wrong_col, 215))
        shapes.rrect(im, (mid + 10, box_top, w - 22, box_top + hdr_h), 14, fill=(*right_col, 215))
        for title_txt, col_x0, col_x1 in ((left_title, 22, mid - 10), (right_title, mid + 10, w - 22)):
            hf, hl, _ = fit_text(ctx.book, title_txt, col_x1 - col_x0 - 16, hdr_h - 6, 22, max_lines=1, where="vap-cmp-hdr")
            hf.draw(im, ((col_x0 + col_x1) / 2, box_top + hdr_h / 2), hl[0], (255, 255, 255), "mm")
        body_top = box_top + hdr_h + 10
        body_h = max(40.0, box_bot - body_top - 10)
        for items, col_x0, col_x1 in ((left, 22, mid - 10), (right, mid + 10, w - 22)):
            if not items:
                continue
            step = body_h / len(items)
            max_w = max(40.0, col_x1 - col_x0 - 24)
            for i, txt in enumerate(items):
                tf, tl, tlh = fit_text(ctx.book, txt, max_w, max(24.0, step - 8), 22, max_lines=3, where="vap-cmp-item")
                cy_item = body_top + step * i + step / 2
                y_start = cy_item - (len(tl) - 1) * tlh / 2
                for li, line in enumerate(tl):
                    tf.draw(im, ((col_x0 + col_x1) / 2, y_start + li * tlh), line, ink, "mm")
    else:  # vector_icons
        spec_keys = spec.get("icon_keys")
        raw_keys: list[Any] = spec_keys if isinstance(spec_keys, list) else list(icon_keys)
        keys = [str(k) for k in raw_keys if str(k) in ICON_KEYS][:6]
        if not keys:
            return None
        cols = min(3, len(keys))
        rows = (len(keys) + cols - 1) // cols
        cw, ch = (w - 80) / cols, (h - top - 40) / rows
        size = int(max(16, min(cw * 0.7, ch * 0.7, 120)))
        for i, key in enumerate(keys):
            r_, c_ = divmod(i, cols)
            ix = 40 + c_ * cw + (cw - size) / 2
            iy = top + 10 + r_ * ch + (ch - size) / 2
            im.alpha_composite(draw_icon(key, size), (int(ix), int(iy)))
    return im


def render_plan_diagram(plan: dict[str, Any], w: int, h: int, ctx: Any) -> Image.Image | None:
    from vlp.render.notebook_panels import (
        draw_agenda_tips,
        draw_answer_hero,
        draw_chapter_divider,
        draw_corner_grid,
        draw_diff_table,
    )
    from vlp.render.v2_layouts import draw_diagram_panel

    spec = diagram_spec_from_plan(plan)
    if spec is None:
        return None
    kind = str(spec.get("kind"))
    if kind == "diff_table":
        return draw_diff_table(spec, w, h, ctx)
    if kind == "answer_hero":
        return draw_answer_hero(spec, w, h, ctx)
    if kind == "corner_grid":
        return draw_corner_grid(spec, w, h, ctx)
    if kind == "chapter_divider":
        return draw_chapter_divider(spec, w, h, ctx)
    if kind == "agenda_tips":
        return draw_agenda_tips(spec, w, h, ctx)
    icons = [str(k) for k in (plan.get("icon_keys") or [])]
    extra = _extra_diagram(spec, w, h, ctx, icons)
    if extra is not None:
        return extra
    if kind in BASE_KINDS:
        return draw_diagram_panel(spec, w, h, ctx)
    nodes = spec.get("nodes")
    if isinstance(nodes, list) and nodes:
        return draw_diagram_panel({**spec, "kind": "concept_flow"}, w, h, ctx)
    return None


def apply_visual_asset_plan(slide: dict[str, Any], elements: list[Element], ctx: Any,
                            lesson_path: Path | None) -> list[Element]:
    """Place the routed textbook crop or code diagram; otherwise return elements unchanged."""
    plan = slide.get("visual_asset_plan")
    if not isinstance(plan, dict) or "figure" in slide:
        return elements
    source = str(plan.get("selected_source") or "")
    if source not in ("textbook_crop", "code_diagram"):
        return elements
    th = ctx.theme

    sid = str(slide.get("id") or "?")
    if source == "textbook_crop":
        path = resolve_crop_file(plan, lesson_path)
        crop = _load_crop(path) if path is not None else None
        if crop is None:
            logger.warning(
                "Dropped textbook_crop on slide %s: crop image missing or unreadable (path=%s).",
                sid, path,
            )
            return elements  # safe fallback: themed contextual layout
        box = _choose_visual_box(elements, float(ctx.width), float(th.H), float(th.X0))
        if box is None:
            logger.warning(
                "Dropped textbook_crop on slide %s: visual panel does not fit without overlapping content.",
                sid,
            )
            return elements  # no free visual panel: keep the contextual layout, never overlap text
        x, y, w, h = box
        panel = _framed(crop, int(w), int(h))
        kept = [el for el in elements if el.name not in PANEL_NAMES]
        return [*kept, Element("vap-textbook-crop", None, x, y, lambda _v: panel, anim=True)]

    existing = next((el for el in elements if el.name == "v2-diagram"), None)
    spec = diagram_spec_from_plan(plan) or {}
    if existing is not None and str(spec.get("kind")) in BASE_KINDS and str(spec.get("diagram_kind") or "") in (
            "", *BASE_KINDS):
        return elements  # already drawn by the contextual layout from visual_intent.diagram_spec
    box = _choose_visual_box(elements, float(ctx.width), float(th.H), float(th.X0))
    if box is None:
        logger.warning(
            "Dropped code_diagram (kind=%s) on slide %s: visual panel does not fit without overlapping content.",
            spec.get("kind"), sid,
        )
        return elements
    x, y, w, h = box
    try:
        diagram = render_plan_diagram(plan, int(w), int(h), ctx)
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        logger.warning(
            "Dropped code_diagram (kind=%s) on slide %s: render failed (%s).",
            spec.get("kind"), sid, exc,
        )
        diagram = None
    if diagram is None:
        logger.warning(
            "Dropped code_diagram (kind=%s) on slide %s: renderer returned no image.",
            spec.get("kind"), sid,
        )
        return elements
    kept = [el for el in elements if el.name not in PANEL_NAMES]
    return [*kept, Element("vap-code-diagram", None, x, y, lambda _v: diagram, anim=True)]
