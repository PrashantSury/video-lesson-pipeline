"""Slide layouts. Each slide kind becomes a list of Elements that appear on narration cues.

Cues used per kind (set them in `say` with @name):
  hook: title, badge            steps: r1..rN, tip       flow: r1..rN
  mcq/practice: q, o1..oN, ans, why                      recap: p1..pN, next     text: b1..bN
"""

from __future__ import annotations

import re
from collections.abc import Callable
from copy import copy
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw

from vlp.figures.figure_marks import Mark
from vlp.render import shapes
from vlp.render.figure_layout import CAPTION_HEIGHT, FOOTER_SPACE, Rect, fit_caption
from vlp.render.text import draw_markup, fit, markup_width, wrap
from vlp.render.theme import Theme

DEFAULT_LABELS = {
    "answer": "Answer", "option": "Option", "tip": "Tip", "next": "Next",
    "kinds": {"hook": "Intro", "steps": "Subtopic", "flow": "Trick", "mcq": "Exam question",
              "practice": "Practice", "recap": "Recap", "text": ""},
}


def rgba(w: float, h: float) -> Image.Image:
    return Image.new("RGBA", (max(1, int(w)), max(1, int(h))), (0, 0, 0, 0))


def _is_dark_theme(th: Theme) -> bool:
    r, g, b = th.board[:3]
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


@dataclass
class Element:
    name: str
    cue: str | None
    x: float
    y: float
    draw: Callable[[int], Image.Image]
    anim: bool = True
    variant: Callable[[float, dict[str, float]], int] | None = None
    _cache: dict[int, Image.Image] | None = None
    # Optional spoken words this element syncs to: (start_word, later_word). The compositor resolves
    # them against the slide's narration segments into cue times "_sync:<name>" / "_sync:<name>:r".
    sync_words: tuple[str, str] | None = None
    # Optional end cue, used when a question's choices give way to the enlarged evidence.
    until_cue: str | None = None
    # Optional cue-driven motion primitive: "wipe_right", "wipe_down", "draw_stroke", "spotlight".
    motion: str | None = None
    motion_dur: float = 0.45

    def image(self, v: int) -> Image.Image:
        if self._cache is None:
            self._cache = {}
        if v not in self._cache:
            self._cache[v] = self.draw(v)
        return self._cache[v]

    def variant_at(self, t: float, cues: dict[str, float]) -> int:
        return self.variant(t, cues) if self.variant else 0


def fx_pad(th: Theme) -> int:
    """Extra transparent margin around framed elements for themes whose cards glow or cast shadows (0 = none,
    which keeps every element image exactly as it was for the ChaiCode and legacy themes)."""
    return int(getattr(th, "fx_pad", 0))


def framed(th: Theme, w: float, h: float, frame: Callable[[ImageDraw.ImageDraw, int], None],
           content: Image.Image | None = None) -> Image.Image:
    """An element image of size (w, h) with `frame(draw, offset)` drawn first and `content` on top, grown by the
    theme's fx_pad on every side so glows and shadows are not clipped. The caller shifts the Element by -pad."""
    gp = fx_pad(th)
    im = rgba(w + 2 * gp, h + 2 * gp)
    frame(ImageDraw.Draw(im), gp)
    if content is not None:
        im.alpha_composite(content, (gp, gp))
    return im


def latest(cues: dict[str, float], t: float, prefix: str) -> str | None:
    best, best_t = None, -1.0
    for name, ct in cues.items():
        if name.startswith(prefix) and name[len(prefix):].isdigit() and best_t <= ct <= t:
            best, best_t = name, ct
    return best


class Ctx:
    def __init__(self, theme: Theme, labels: dict[str, Any]):
        self.theme = theme
        self.book = theme.book
        self.labels = {**DEFAULT_LABELS, **labels, "kinds": {**DEFAULT_LABELS["kinds"], **labels.get("kinds", {})}}

    @property
    def width(self) -> float:
        return self.theme.X1 - self.theme.X0


def _heading(ctx: Ctx, text: str, y: int = 185) -> Element:
    th = ctx.theme

    def dr(_: int) -> Image.Image:
        font, lines, _lh = fit(ctx.book, text, ctx.width - 40, 100, 70, max_lines=1, where=f"heading '{text[:30]}'")
        im = rgba(ctx.width, 116)
        wd = draw_markup(im, font, ctx.width / 2, 50, lines[0], th.heading_ink, centre=True, **th.mark())
        if not (th.underline_key and "[[" in lines[0]):
            th.underline(ImageDraw.Draw(im), ctx.width / 2 - wd / 2, ctx.width / 2 + wd / 2, 98, th.colour("red"), 6, 21)
        return im
    return Element("heading", None, th.X0, y - 55, dr, anim=False)


def _block(ctx: Ctx, name: str, cue: str | None, text: str, y: float, h: float, *, size: int = 60,
           colour: str = "black", centre: bool = False, frame: str | None = None, prefix: str = "",
           tip: bool = False) -> Element:
    th = ctx.theme
    inner = ctx.width - (90 if frame else 30)

    def dr(_: int) -> Image.Image:
        full = (prefix + " " if prefix else "") + text
        font, lines, lh = fit(ctx.book, full, inner, h - (30 if frame else 10), size, where=f"{name} '{text[:30]}'")
        im = rgba(ctx.width, h + 10)
        d = ImageDraw.Draw(im)
        gp = fx_pad(th) if frame else 0
        if frame and not gp:
            th.card(d, (8, 8, ctx.width - 8, h), th.colour(frame), len(name), tip=tip)
        top = (h - lh * len(lines)) / 2 + lh / 2
        for i, line in enumerate(lines):
            x = ctx.width / 2 if centre else (45 if frame else 15)
            draw_markup(im, font, x, top + i * lh, line, th.colour(colour), centre=centre, **th.mark())
        if gp:
            return framed(th, ctx.width, h + 10, lambda dd, o: th.card(dd, (8 + o, 8 + o, ctx.width - 8 + o, h + o),
                                                                       th.colour(frame), len(name), tip=tip), im)
        return im
    gp = fx_pad(th) if frame else 0
    return Element(name, cue, th.X0 - gp, y - gp, dr)


def _panel(ctx: Ctx, top: float, bottom: float, rows: int) -> list[Element]:
    """A hairline card with row dividers behind a list (ChaiCode themes only; legacy themes have no panels)."""
    th = ctx.theme
    if not getattr(th, "panels", False):
        return []
    pad = 16
    h = bottom - top
    gp = fx_pad(th)

    def dr(_: int) -> Image.Image:
        im = rgba(ctx.width + 2 * pad + 2 * gp, h + 6 + 2 * gp)
        rh = h / max(1, rows)
        th.panel(im, (2 + gp, 2 + gp, ctx.width + 2 * pad - 2 + gp, h - 4 + gp),
                 [2 + gp + i * rh for i in range(1, rows)])
        return im
    return [Element("panel", None, th.X0 - pad - gp, top - 2 - gp, dr, anim=False)]


def _hook(slide: dict[str, Any], ctx: Ctx) -> list[Element]:
    th = ctx.theme

    def title(_: int) -> Image.Image:
        im = rgba(ctx.width, 420)
        cx = ctx.width / 2
        font, lines, _ = fit(ctx.book, slide.get("title", ""), ctx.width - 60, 140, 120, max_lines=1, where="hook title")
        wd = draw_markup(im, font, cx, 120, lines[0], th.title_ink, centre=True, **th.mark())
        if not (th.underline_key and "[[" in lines[0]):
            th.underline(ImageDraw.Draw(im), cx - wd / 2, cx + wd / 2, 200, th.colour("red"), 7, 31)
        if slide.get("subtitle"):
            f2, l2, _ = fit(ctx.book, slide["subtitle"], ctx.width - 60, 100, 70, max_lines=1, where="hook subtitle")
            draw_markup(im, f2, cx, 310, l2[0], th.subtitle_ink, centre=True, **th.mark())
        return im
    els = [Element("title", "title", th.X0, 200, title)]
    if slide.get("badge"):
        badge_lines = slide["badge"].split("\n")

        def badge(_: int) -> Image.Image:
            f = ctx.book.get(48)
            wmax = min(ctx.width, max(markup_width(f, ln) for ln in badge_lines) + 120)
            h = 40 + 72 * len(badge_lines)
            im = rgba(ctx.width, h + 10)
            x0 = (ctx.width - wmax) / 2
            th.ellipse(ImageDraw.Draw(im), (x0 + 6, 6, x0 + wmax, h), th.colour("orange"), 6, 5)
            for i, ln in enumerate(badge_lines):
                font, lines, _ = fit(ctx.book, ln, wmax - 120, 70, 48, max_lines=1, where="hook badge")
                draw_markup(im, font, ctx.width / 2, 36 + 72 * i + 8, lines[0], th.ink, centre=True, **th.mark())
            return im
        els.append(Element("badge", "badge", th.X0, 680, badge))
    return els


def _steps(slide: dict[str, Any], ctx: Ctx) -> list[Element]:
    th = ctx.theme
    els = [_heading(ctx, slide.get("heading", ""))]
    rows = slide.get("rows", [])
    tip_h = 150 if slide.get("tip") else 0
    top, bottom = 270, ctx.theme.H - 80 - tip_h
    rh = (bottom - top) / max(1, len(rows))
    els += _panel(ctx, top, bottom, len(rows))
    for i, row in enumerate(rows, 1):
        y = top + (i - 1) * rh
        col = row.get("color", "blue")
        if "pair" in row:
            a, b = row["pair"]

            def dr(_: int, a: str = a, b: str = b, row: dict[str, Any] = row, col: str = col, rh: float = rh) -> Image.Image:
                im = rgba(ctx.width, rh + 10)
                d = ImageDraw.Draw(im)
                cy = rh / 2
                size = int(min(row.get("size", 66), rh * 0.7))
                note = row.get("note", "")
                note_w = ctx.width * 0.38 if note else 0
                col_w = (ctx.width - note_w - 160) / 2
                fa, la, _ = fit(ctx.book, a, col_w, rh, size, max_lines=1, where=f"pair '{a}'")
                fb, lb, _ = fit(ctx.book, b, col_w, rh, size, max_lines=1, where=f"pair '{b}'")
                wa = draw_markup(im, fa, 20, cy, la[0], th.ink, **th.mark())
                ax = 20 + wa + 25
                th.arrow(d, (ax, cy), (ax + 90, cy), th.colour(col), 7, 3 + len(a))
                wb = draw_markup(im, fb, ax + 120, cy, lb[0], th.colour(col), **th.mark())
                if row.get("circle"):
                    th.ellipse(d, (ax + 100, cy - size * .75, ax + 140 + wb, cy + size * .75), th.colour("red"), 5, 9)
                if note:
                    fn, ln_, lh = fit(ctx.book, note, note_w - 20, rh - 10, 44, bold=False, where=f"note '{note[:20]}'")
                    for k, line in enumerate(ln_):
                        draw_markup(im, fn, ctx.width - note_w, cy + (k - (len(ln_) - 1) / 2) * lh, line, th.muted)
                return im
            els.append(Element(f"r{i}", f"r{i}", th.X0, y, dr))
        else:
            els.append(_block(ctx, f"r{i}", f"r{i}", row.get("t", ""), y, rh, size=row.get("size", 60), colour=col))
    if slide.get("tip"):
        els.append(_block(ctx, "tip", "tip", slide["tip"], bottom + 10, tip_h - 20, size=46, colour="black",
                          frame="orange", prefix="★", tip=True))
    return els


def _flow(slide: dict[str, Any], ctx: Ctx) -> list[Element]:
    th = ctx.theme
    els = [_heading(ctx, slide.get("heading", ""))]
    steps = slide.get("steps", [])
    layout = slide.get("layout")
    if layout in {"sequence", "comparison"} and 2 <= len(steps) <= 3:
        gap = 64
        width = (ctx.width - gap * (len(steps) - 1)) / len(steps)
        for i, step in enumerate(steps, 1):
            col = copy(th)
            col.X0 = th.X0 + (i - 1) * (width + gap)
            col.X1 = col.X0 + width
            cue = f"r{i}"
            colour = step.get("color", "blue")
            els.append(_block(Ctx(col, ctx.labels), cue, cue, step["t"], 362, 300, size=64,
                              colour=colour, centre=True, frame=colour, tip=layout == "comparison" and i == 2))
            if layout == "sequence" and i > 1:
                arrow = rgba(gap, 40)
                th.arrow(ImageDraw.Draw(arrow), (8, 20), (gap - 8, 20), th.colour("blue"), 4)
                els.append(Element(f"{cue}-arrow", cue, col.X0 - gap, 490, lambda _, im=arrow: im, anim=False))
        return els
    top, bottom = 260, th.H - 90
    gap = 40
    bh = (bottom - top - gap * (len(steps) - 1)) / max(1, len(steps))
    for i, step in enumerate(steps, 1):
        y = top + (i - 1) * (bh + gap)
        label = f"{i}."
        els.append(_block(ctx, f"r{i}", f"r{i}", step.get("t", ""), y, bh, size=step.get("size", 54),
                          colour=step.get("color", "blue"), frame=step.get("color", "blue"), prefix=label))
        if i > 1 and getattr(th, "flow_arrows", False):
            els.append(_connector(ctx, f"r{i}", y - gap - bh / 2, y + bh / 2))
    return els


def _connector(ctx: Ctx, cue: str, y0: float, y1: float) -> Element:
    """A curved hand-drawn arrow in the left margin from one flow card to the next (MasterJi)."""
    th = ctx.theme
    w = 76

    def dr(_: int) -> Image.Image:
        im = rgba(w, y1 - y0 + 20)
        x = w - 6
        th.flow_arrow(im, (x, 10), (6, (y1 - y0) / 2 + 10), (x, y1 - y0 + 10))
        return im
    return Element(f"{cue}-arrow", cue, th.X0 - w + 4, y0 - 10, dr)


def _truncate_single_line(font: Any, text: str, max_width: float) -> str:
    """Trim text at a word boundary with an ellipsis when it cannot fit on one line."""
    clean = " ".join(str(text).split())
    if not clean or markup_width(font, clean) <= max_width:
        return clean
    words = clean.split(" ")
    while len(words) > 1:
        words.pop()
        candidate = " ".join(words).rstrip("—-–,;: ") + "…"
        if markup_width(font, candidate) <= max_width:
            return candidate
    cut = clean
    while len(cut) > 1 and markup_width(font, cut + "…") > max_width:
        cut = cut[:-1]
    return cut.rstrip() + "…"


def _question(slide: dict[str, Any], ctx: Ctx, *, wide_evidence: bool = False) -> list[Element]:
    th = ctx.theme
    labels = ctx.labels
    els: list[Element] = []
    if slide.get("tag"):
        els.append(_block(ctx, "tag", None, slide["tag"], 150, 80, size=40, colour="purple", centre=True))
    q_text = slide.get("q", "") + ("\n" + slide["q2"] if slide.get("q2") else "")
    evidence = slide.get("figure_layout") == "evidence"
    if not evidence and slide.get("kind") in ("mcq", "practice"):
        q_multiline = "\n" in q_text.strip()
        q_dark = _is_dark_theme(th)
        q_fill = (27, 38, 64, 240) if q_dark else (255, 255, 255, 242)
        q_border = (96, 165, 250, 210) if q_dark else (59, 130, 246, 185)
        q_accent = (96, 165, 250, 255) if q_dark else (37, 99, 235, 255)
        q_w, q_h = ctx.width, 240

        def _draw_q_card(_: int, _t: str = q_text, _w: float = q_w, _h: float = q_h,
                         _ml: bool = q_multiline, _fill: tuple[int, int, int, int] = q_fill,
                         _bd: tuple[int, int, int, int] = q_border,
                         _ac: tuple[int, int, int, int] = q_accent) -> Image.Image:
            im = rgba(_w + 8, _h + 8)
            shapes.rrect(im, (4, 4, _w, _h), 20, fill=_fill, outline=_bd, width=3)
            # Crisp left accent stripe matching Chai/Whiteboard card language
            shapes.rrect(im, (4, 16, 13, _h - 12), 5, fill=_ac)
            pad_x = 44 if _ml else 36
            max_lines = 6 if _ml else 4
            font, lines, lh = fit(ctx.book, _t, _w - pad_x * 2, _h - 32, 54 if _ml else 58,
                                  max_lines=max_lines, where="question")
            y_start = _h / 2 + 4 - (len(lines) - 1) * lh / 2
            for li, ln in enumerate(lines):
                if _ml:
                    draw_markup(im, font, pad_x, y_start + li * lh, ln, th.ink, **th.mark())
                else:
                    lw = markup_width(font, ln)
                    draw_markup(im, font, max(pad_x, (_w - lw) / 2), y_start + li * lh, ln, th.ink, **th.mark())
            return im

        els.append(Element("q", "q", th.X0, 226, _draw_q_card))
    else:
        els.append(_block(ctx, "q", "q", q_text, 235, 230, size=62, colour="black", centre=True))
    options = slide.get("options", [])
    raw_answer = slide.get("answer")
    answers = (
        [raw_answer] if type(raw_answer) is int
        else ([a for a in raw_answer if type(a) is int] if isinstance(raw_answer, list) else [])
    )
    answer_set = set(answers)
    with_figure = "figure" in slide
    cols = 1 if with_figure else (2 if len(options) > 2 else len(options))
    rows = (len(options) + cols - 1) // cols
    ow = (ctx.width - 40 * (cols - 1)) / cols
    oh = min(65 if with_figure else 130, 380 / max(1, rows) - 20)
    raw_why_steps = slide.get("why_steps")
    why_steps: list[dict[str, Any]] = [
        dict(s) for s in raw_why_steps
        if isinstance(s, dict)
        and str(s.get("cue") or "").strip()
        and (
            str(s.get("text") or "").strip()
            or any(str(x).strip() for x in (s.get("items") or s.get("clues") or []) if isinstance(x, str))
        )
    ] if isinstance(raw_why_steps, list) else []

    def _active_why_index(t: float, cues: dict[str, float]) -> int:
        best_idx, best_t = -1, -1.0
        for idx, step in enumerate(why_steps):
            ct = cues.get(str(step["cue"]))
            if ct is not None and best_t <= ct <= t:
                best_idx, best_t = idx, ct
        return best_idx

    for i, opt in enumerate(options, 1):
        r, c = divmod(i - 1, cols)
        x = th.X0 + c * (ow + 40)
        y = (475 + r * (oh + 10)) if with_figure else (490 + r * (oh + 24))

        def variant(t: float, cues: dict[str, float], i: int = i) -> int:
            if cues.get("ans", 1e9) <= t:
                if i in answer_set:
                    return 2
                if why_steps:
                    wi = _active_why_index(t, cues)
                    if wi >= 0 and why_steps[wi].get("kind") == "wrong" and why_steps[wi].get("option") == i:
                        return 4
                return 3
            if any(a <= t for a in cues.get("_timers", [])):
                return 0
            return 1 if latest(cues, t, "o") == f"o{i}" else 0

        def dr(v: int, i: int = i, opt: str = str(opt), ow: float = ow, oh: float = oh) -> Image.Image:
            im = rgba(ow + 10, oh + 10)
            d = ImageDraw.Draw(im)
            if evidence:
                ink = th.colour("green") if v == 2 else th.heading_ink if v == 1 else th.muted if v == 3 else th.ink
                text = f"({i})  {opt}" + ("  ✓" if v == 2 else "")
                font, lines, lh = fit(ctx.book, text, ow - 60, oh - 16, 52, max_lines=2, where=f"option {i}")
                for li, line in enumerate(lines):
                    draw_markup(im, font, 30, oh / 2 + 4 + (li - (len(lines) - 1) / 2) * lh,
                                line, ink, **th.mark())
                if v == 4:
                    shapes.line(im, [(27, oh / 2), (min(ow - 12, 30 + max(markup_width(font, line) for line in lines)),
                                                    oh / 2)], th.colour("red"), 3)
                return im
            if v == 4:
                # Active wrong-option focus during per-option elimination walkthrough
                err_col = th.colour("red")
                st = th.option_style(1)
                fill_col = (*err_col[:3], 38)
                gp = fx_pad(th)
                if not gp:
                    th.box(d, (6, 6, ow, oh), err_col, max(4, st.width), 40 + i, fill=fill_col)
                text = f"({i})  {opt}"
                font, lines, lh = fit(ctx.book, text, ow - 120, oh - 20, 56, max_lines=2, where=f"option {i}")
                if len(lines) == 1:
                    draw_markup(im, font, 30, oh / 2 + 4, lines[0], th.ink, **th.mark())
                else:
                    y0 = oh / 2 + 4 - (len(lines) - 1) * lh / 2
                    for li, ln in enumerate(lines):
                        draw_markup(im, font, 30, y0 + li * lh, ln, th.ink, **th.mark())
                # Crisp vector X badge on the right (zero glyph dependency)
                cx_x, cy_x, rad = ow - 44, oh / 2 + 3, 14
                shapes.line(im, [(cx_x - rad, cy_x - rad), (cx_x + rad, cy_x + rad)], err_col, 5)
                shapes.line(im, [(cx_x + rad, cy_x - rad), (cx_x - rad, cy_x + rad)], err_col, 5)
                if gp:
                    def _err_frame(dd: ImageDraw.ImageDraw, o: int) -> None:
                        th.box(dd, (6 + o, 6 + o, ow + o, oh + o), err_col, max(4, st.width), 40 + i, fill=fill_col)

                    return framed(th, ow + 10, oh + 10, _err_frame, im)
                return im
            st = th.option_style(v)
            gp = fx_pad(th)
            dark_mcq = slide.get("kind") == "mcq" and not gp and _is_dark_theme(th)
            themed = slide.get("kind") == "mcq" and not gp and not _is_dark_theme(th)
            if dark_mcq:
                # Dark Slate MCQ: deep slate-blue cards, emerald reveal for the right answer
                if v == 2:
                    fill_c, stroke_c, width_c = (20, 62, 45, 255), (74, 222, 128), 4
                elif v == 1:
                    fill_c, stroke_c, width_c = (30, 48, 86, 255), (147, 197, 253), 4
                elif v == 3:
                    fill_c, stroke_c, width_c = (24, 30, 42, 255), (71, 85, 105), 2
                else:
                    fill_c, stroke_c, width_c = (27, 38, 64, 255), (71, 95, 150), 2
                shapes.rrect(im, (6, 6, ow, oh), 18, fill=fill_c, outline=(*stroke_c, 240), width=width_c)
            elif themed:
                # Worked MCQ: crisp navy option cards, emerald reveal for the right answer
                navy, emerald = (30, 58, 138), (5, 150, 105)
                if v == 2:
                    fill_c, stroke_c, width_c = (209, 250, 229, 255), emerald, 4
                elif v == 1:
                    fill_c, stroke_c, width_c = (219, 234, 254, 255), navy, 4
                elif v == 3:
                    fill_c, stroke_c, width_c = (248, 250, 252, 255), (148, 163, 184), 2
                else:
                    fill_c, stroke_c, width_c = (239, 246, 255, 255), (96, 125, 190), 2
                shapes.rrect(im, (6, 6, ow, oh), 18, fill=fill_c, outline=(*stroke_c, 240), width=width_c)
            elif not gp:
                th.box(d, (6, 6, ow, oh), st.stroke, st.width, 40 + i, fill=st.fill)
            text = f"({i})  {opt}" + ("  ✓" if v == 2 and st.check is None else "")
            font, lines, lh = fit(ctx.book, text, ow - 60 - (60 if st.check else 0), oh - 20, 56,
                                  max_lines=2, where=f"option {i}")
            text_col = ((71, 85, 105) if v == 3 else (15, 23, 42)) if themed else st.text
            if dark_mcq:
                text_col = (148, 163, 184) if v == 3 else (255, 247, 235)
            if len(lines) == 1:
                draw_markup(im, font, 30, oh / 2 + 4, lines[0], text_col, **th.mark())
            else:
                y0 = oh / 2 + 4 - (len(lines) - 1) * lh / 2
                for li, ln in enumerate(lines):
                    draw_markup(im, font, 30, y0 + li * lh, ln, text_col, **th.mark())
            if v == 2 and st.check is not None:
                shapes.check(im, ow - 50, oh / 2 + 4, 34, st.check, 5)
            if st.strike is not None:  # eliminated option: a hand-drawn diagonal slash
                shapes.line(im, [(ow * .5 - oh * .9, oh - 12), (ow * .5 + oh * .9, 18)], st.strike, 4)
            if gp:
                return framed(th, ow + 10, oh + 10, lambda dd, o: th.box(dd, (6 + o, 6 + o, ow + o, oh + o), st.stroke,
                                                                         st.width, 40 + i, fill=st.fill), im)
            return im
        gp = 0 if evidence else fx_pad(th)
        els.append(Element(f"o{i}", f"o{i}", x - gp, y - gp, dr, variant=variant,
                           until_cue="ans" if wide_evidence else None))
    if answers:
        if len(answers) == 1:
            ans_text = (
                f"✓ {labels['answer']}: {labels['option']} ({answers[0]})  "
                f"{options[answers[0] - 1] if 1 <= answers[0] <= len(options) else ''}"
            )
        else:
            chosen = ", ".join(
                f"({a}) {options[a - 1]}" for a in answers if 1 <= a <= len(options)
            )
            ans_text = f"✓ {labels['answer']}: {chosen}"
        why = slide.get("why", "")
        if not evidence or wide_evidence:
            answer_el = _block(ctx, "ans", "ans", ans_text, 768, 84, size=50, colour="green", centre=True)
            if wide_evidence:
                answer_el.anim = False
            if why_steps:
                # The highlighted option stays visible when the explanation replaces the answer banner.
                answer_el.until_cue = str(why_steps[0]["cue"])
            els.append(answer_el)
        if why_steps:
            first_cue = str(why_steps[0]["cue"])
            full_canvas_reasoning = bool(not evidence and not with_figure and not wide_evidence)

            def why_variant(t: float, cues: dict[str, float]) -> int:
                idx = _active_why_index(t, cues)
                return idx if idx >= 0 else 0

            if full_canvas_reasoning:
                # Clear the compact question + option grid when reasoning begins so the teacher
                # gets the full teaching canvas (~830 px height instead of a 204 px bottom strip).
                for el in els:
                    if el.name == "q" or (el.name.startswith("o") and el.name[1:].isdigit()):
                        el.until_cue = first_cue

                board_y = 148.0
                board_h = 840.0

                def _connector_bar(_: int) -> Image.Image:
                    cw = int(ctx.width - 16)
                    ch = 24
                    cim = rgba(cw, ch)
                    cd = ImageDraw.Draw(cim)
                    acc_b = (96, 165, 250) if _is_dark_theme(th) else (37, 99, 235)
                    cd.line([(12, ch // 2), (cw - 24, ch // 2)], fill=(*acc_b, 235), width=5)
                    cd.polygon(
                        [(cw - 8, ch // 2), (cw - 28, ch // 2 - 9), (cw - 28, ch // 2 + 9)],
                        fill=(*acc_b, 235),
                    )
                    return cim

                def dr_full_why(v: int) -> Image.Image:
                    im = rgba(ctx.width, board_h)
                    d_im = ImageDraw.Draw(im)
                    dark_bg = _is_dark_theme(th)
                    card_white = (30, 36, 52, 245) if dark_bg else (255, 255, 255, 252)
                    q_bg = (36, 44, 64, 245) if dark_bg else (248, 250, 252, 252)
                    border_muted = (71, 85, 105, 190) if dark_bg else (203, 213, 225, 235)
                    muted_ink = (180, 190, 205) if dark_bg else (71, 85, 105)
                    blue_acc = (96, 165, 250) if dark_bg else (37, 99, 235)
                    green_acc = (22, 163, 74) if not dark_bg else (74, 222, 128)
                    red_acc = (225, 29, 72) if not dark_bg else (251, 113, 133)
                    amber_acc = (217, 119, 6) if not dark_bg else (251, 191, 36)

                    # 1. Compact Question Reminder Ribbon (y: 6..86)
                    shapes.rrect(im, (6, 6, ctx.width - 6, 88), 18, fill=q_bg, outline=border_muted, width=2)
                    shapes.rrect(im, (6, 18, 16, 76), 5, fill=(*blue_acc[:3], 255))
                    qf, qls, qlh = fit(
                        ctx.book, str(slide.get("q") or ""), ctx.width - 68, 66, 30,
                        line_gap=1.08, max_lines=2, where="fc_q_reminder",
                    )
                    qcy = 47.0 - (len(qls) - 1) * qlh / 2
                    for li, qln in enumerate(qls):
                        draw_markup(im, qf, 34, qcy + li * qlh, qln, th.ink, **th.mark())

                    # 2. Progressive Reasoning Step Chain (y: 122..646)
                    active_idx = max(0, min(v, len(why_steps) - 1))
                    visible_steps = why_steps[: active_idx + 1]
                    # Flatten structured items/clues inside the active step when present so each clue gets its own node.
                    nodes: list[dict[str, Any]] = []
                    for si, st_obj in enumerate(visible_steps):
                        st_kind = str(st_obj.get("kind") or "method")
                        st_lbl = str(st_obj.get("label") or "").strip()
                        raw_items = st_obj.get("items") or st_obj.get("clues")
                        if isinstance(raw_items, list) and any(str(x).strip() for x in raw_items):
                            for ci, item_txt in enumerate(raw_items):
                                clean_it = str(item_txt).strip()
                                if clean_it:
                                    nodes.append({
                                        "kind": st_kind,
                                        "label": st_lbl or f"Step {ci + 1}",
                                        "text": clean_it,
                                        "option": st_obj.get("option"),
                                        "active": si == active_idx,
                                        "step_idx": si,
                                    })
                        else:
                            nodes.append({
                                "kind": st_kind,
                                "label": st_lbl,
                                "text": str(st_obj.get("text") or "").strip(),
                                "option": st_obj.get("option"),
                                "active": si == active_idx,
                                "step_idx": si,
                            })
                    # Keep the most recent 5 nodes visible so typography stays large & mobile-readable.
                    if len(nodes) > 5:
                        nodes = nodes[-5:]

                    area_top = 108.0
                    area_bottom = 660.0
                    n_nodes = max(1, len(nodes))
                    gap_y = 18.0
                    tx = 122.0
                    tw = ctx.width - tx - 56.0
                    # Reserve the wrapped body and label before sharing spare height.
                    minimum = ctx.book.get(ctx.book.min_size, True)
                    heights = []
                    span = area_bottom - area_top
                    # Keep the board bounded by showing the most recent nodes when 5 nodes cannot
                    # fit at minimum readable height; fit() still reports genuine single-node overflow.
                    while True:
                        heights = []
                        for node in nodes:
                            body = str(node["text"]).strip()
                            label = str(node["label"]).strip()
                            parts = [pt for pt in body.splitlines() if pt.strip()] or [body]
                            lines = max(1, min(6, sum(max(1, len(wrap(minimum, pt, tw))) for pt in parts)))
                            padding = 48 if label and label != body else 20
                            heights.append(padding + max(30.0, lines * max(28.0, float(ctx.book.min_size) * 1.15)))
                        g_cur = max(8.0, min(gap_y, (span - sum(heights)) / (len(nodes) - 1))) if len(nodes) > 1 else 0.0
                        if sum(heights) + g_cur * (len(nodes) - 1) <= span or len(nodes) <= 2:
                            break
                        nodes = nodes[1:]
                    n_nodes = max(1, len(nodes))
                    if n_nodes > 1:
                        gap_y = max(8.0, min(gap_y, (span - sum(heights)) / (n_nodes - 1)))
                    available = span - gap_y * (n_nodes - 1)
                    if sum(heights) > available:
                        # Keep the board bounded. fit() still reports genuine overflow.
                        heights = [h * available / sum(heights) for h in heights]
                    else:
                        extra = (available - sum(heights)) / n_nodes
                        heights = [min(138.0, h + extra) for h in heights]
                    next_y = area_top + (available - sum(heights)) / 2

                    for ni, nd in enumerate(nodes):
                        node_h = heights[ni]
                        ny0 = next_y
                        ny1 = ny0 + node_h
                        next_y = ny1 + gap_y
                        nk = str(nd["kind"])
                        if nk == "right":
                            col = green_acc
                            tint = (20, 62, 40, 235) if dark_bg else (240, 253, 244, 250)
                            badge_sym = "✓"
                        elif nk == "wrong":
                            col = red_acc
                            tint = (68, 28, 38, 235) if dark_bg else (255, 241, 242, 250)
                            badge_sym = "×"
                        elif nk == "evidence":
                            col = amber_acc
                            tint = (72, 52, 20, 235) if dark_bg else (255, 251, 235, 250)
                            badge_sym = "★"
                        else:
                            col = blue_acc
                            tint = (28, 48, 86, 235) if dark_bg else (239, 246, 255, 250)
                            badge_sym = str(ni + 1)

                        is_act = bool(nd["active"])
                        fill_c = tint if is_act else card_white
                        edge_c = (*col[:3], 250) if is_act else (*col[:3], 135)
                        edge_w = 4 if is_act else 2
                        shapes.rrect(im, (24, ny0, ctx.width - 24, ny1), 20,
                                     fill=fill_c, outline=edge_c, width=edge_w)
                        shapes.rrect(im, (24, ny0 + 14, 34, ny1 - 14), 5, fill=(*col[:3], 255))

                        # Circular step badge
                        br = min(26.0, node_h * 0.30)
                        bcx = 76.0
                        bcy = (ny0 + ny1) / 2
                        d_im.ellipse((bcx - br, bcy - br, bcx + br, bcy + br), fill=(*col[:3], 255))
                        bf = ctx.book.get(28, True)
                        bf.draw(im, (bcx, bcy + 1), badge_sym, (255, 255, 255, 255), "mm")

                        # Vertical connector arrow to next node
                        if ni < n_nodes - 1:
                            ax = bcx
                            d_im.line([(ax, ny1 + 2), (ax, ny1 + gap_y - 6)], fill=(*col[:3], 210), width=4)
                            d_im.polygon(
                                [(ax, ny1 + gap_y - 1), (ax - 7, ny1 + gap_y - 11), (ax + 7, ny1 + gap_y - 11)],
                                fill=(*col[:3], 210),
                            )

                        # Label + body text
                        nd_lbl = str(nd.get("label") or "").strip()
                        nd_txt = str(nd.get("text") or "").strip()
                        if nd_lbl and nd_lbl != nd_txt:
                            lf = ctx.book.get(22, True)
                            lf.draw(im, (tx, ny0 + 24), nd_lbl, col if is_act else muted_ink, "lm")
                            body_top = ny0 + 40.0
                        else:
                            body_top = ny0 + 10.0
                        body_h = max(28.0, ny1 - body_top - 8.0)
                        tf, tls, tlh = fit(
                            ctx.book, nd_txt, tw, body_h, 34 if is_act else 30,
                            line_gap=1.08, max_lines=6, where=f"why_step {nd['step_idx']}",
                        )
                        tcy = body_top + (body_h - tlh * len(tls)) / 2 + tlh / 2
                        for li, ln in enumerate(tls):
                            draw_markup(im, tf, tx, tcy + li * tlh, ln, th.ink, **th.mark())

                    # 3. Bottom Hero Answer Callout + Eliminated Option Pill (y: 676..824)
                    hy0, hy1 = 678.0, 822.0
                    cur_step = why_steps[active_idx]
                    show_elim = (
                        cur_step.get("kind") == "wrong"
                        and type(cur_step.get("option")) is int
                        and 1 <= int(cur_step["option"]) <= len(options)
                    )
                    hero_x0 = 24.0
                    is_deva = any("\u0900" <= c <= "\u097f" for c in str(slide.get("q") or ""))
                    if show_elim:
                        elim_opt = int(cur_step["option"])
                        ex0, ex1 = 24.0, ctx.width * 0.44
                        hero_x0 = ex1 + 26.0
                        e_fill = (68, 28, 38, 240) if dark_bg else (255, 241, 242, 252)
                        shapes.rrect(im, (ex0, hy0, ex1, hy1), 22, fill=e_fill, outline=(*red_acc[:3], 245), width=3)
                        elim_lbl = {"mr": "चुकीचा पर्याय", "hi": "गलत विकल्प"}.get(
                            str(slide.get("language") or "mr").lower()[:2],
                            "चुकीचा पर्याय" if is_deva else "Eliminated",
                        )
                        ef_t = ctx.book.get(24, True)
                        ef_t.draw(im, (ex0 + 28, hy0 + 36), f"×  {elim_lbl}", red_acc, "lm")
                        elim_txt = f"({elim_opt}) {options[elim_opt - 1]}"
                        ef_v, els_e, elh_e = fit(ctx.book, elim_txt, ex1 - ex0 - 52, 72, 34,
                                                 max_lines=2, where="fc_elim")
                        ecy = hy0 + 88.0 - (len(els_e) - 1) * elh_e / 2
                        for li, ln in enumerate(els_e):
                            draw_markup(im, ef_v, ex0 + 28, ecy + li * elh_e, ln, th.ink, **th.mark())

                    hx1 = ctx.width - 24.0
                    shapes.rrect(im, (hero_x0, hy0, hx1, hy1), 24,
                                 fill=(22, 163, 74, 255), outline=(21, 128, 61, 255), width=3)
                    shapes.rrect(im, (hero_x0 + 24, hy0 + 10, hx1 - 24, hy0 + 16), 3, fill=(134, 239, 172, 185))
                    hero_label = {"mr": "अचूक उत्तर", "hi": "सही उत्तर"}.get(
                        str(slide.get("language") or "mr").lower()[:2],
                        "अचूक उत्तर" if is_deva else "Correct Answer",
                    )
                    hl_f = ctx.book.get(26, True)
                    hl_f.draw(im, ((hero_x0 + hx1) / 2, hy0 + 44), f"✓  {hero_label}", (220, 252, 231, 255), "mm")
                    ans_summary = ", ".join(
                        f"({a}) {options[a - 1]}" for a in answers if 1 <= a <= len(options)
                    )
                    av_f, av_ls, av_lh = fit(
                        ctx.book, ans_summary, (hx1 - hero_x0) - 56, 72, 42,
                        max_lines=2, where="fc_hero_ans",
                    )
                    avy = hy0 + 96.0 - (len(av_ls) - 1) * av_lh / 2
                    for li, ln in enumerate(av_ls):
                        draw_markup(im, av_f, (hero_x0 + hx1) / 2, avy + li * av_lh, ln,
                                    (255, 255, 255, 255), centre=True)
                    return im

                els.append(Element(
                    "why_connector", first_cue, th.X0 + 8, board_y + 92,
                    _connector_bar, anim=True, motion="draw_stroke", motion_dur=0.52,
                ))
                els.append(Element(
                    "why", first_cue, th.X0, board_y,
                    dr_full_why, variant=why_variant, motion="wipe_down", motion_dur=0.40,
                ))
            else:
                # Evidence / figure-backed MCQ slides keep the source visual visible and use the lower strip.
                box_h = 204.0

                def dr_why(v: int) -> Image.Image:
                    step = why_steps[max(0, min(v, len(why_steps) - 1))]
                    kind = str(step.get("kind") or "right")
                    acc_name = "blue" if kind in {"method", "evidence"} else ("green" if kind == "right" else "red")
                    acc = th.colour(acc_name)
                    im = rgba(ctx.width, box_h)
                    dark_bg = (th.ink[0] + th.ink[1] + th.ink[2]) > 420
                    txt = str(step.get("text") or "").strip()
                    structured_clues = step.get("items") or step.get("clues")
                    if isinstance(structured_clues, list):
                        raw_lines = [str(ln).strip() for ln in structured_clues if str(ln).strip()]
                    else:
                        raw_lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                    if kind == "method" and 2 <= len(raw_lines) <= 4 and not wide_evidence:
                        # C + D Hybrid: Left rich color-coded 2x2 clue grid + Right bold green Answer Hero pill
                        palette_light = (
                            ((37, 99, 235), (239, 246, 255)),   # Royal Blue
                            ((217, 119, 6), (255, 251, 235)),   # Warm Amber
                            ((2, 132, 199), (240, 249, 255)),   # Ocean Sky
                            ((22, 163, 74), (240, 253, 244)),   # Emerald Green
                        )
                        palette_dark = (
                            ((96, 165, 250), (30, 50, 92)),
                            ((251, 191, 36), (78, 52, 18)),
                            ((56, 189, 248), (18, 58, 78)),
                            ((74, 222, 128), (20, 64, 42)),
                        )
                        pal = palette_dark if dark_bg else palette_light
                        d_im = ImageDraw.Draw(im)
                        show_hero = bool(answers and all(1 <= a <= len(options) for a in answers))
                        hero_w = 370.0 if show_hero else 0.0
                        hero_gap = 24.0 if show_hero else 0.0
                        grid_w = ctx.width - hero_w - hero_gap - 8.0
                        gx0, gy0 = 4.0, 10.0
                        grid_h = box_h - 20.0
                        cols_g = 2 if len(raw_lines) > 2 else len(raw_lines)
                        rows_g = (len(raw_lines) + cols_g - 1) // cols_g
                        gx_gap, gy_gap = 18.0, 14.0
                        gw = (grid_w - gx_gap * (cols_g - 1)) / cols_g
                        gh = (grid_h - gy_gap * (rows_g - 1)) / rows_g
                        clean_rows = [re.sub(r"^[0-9०-९]+[.)]\s*", "", ln).strip() or ln for ln in raw_lines]
                        quoted_letters = [
                            (m.group(1) if (m := re.search(r"['‘\"]([\u0905-\u0939A-Za-z])['’\"]", ln)) else "")
                            for ln in clean_rows
                        ]
                        use_letters = all(quoted_letters)
                        # Only use the 2x2 clue grid when every step actually fits in 2 lines;
                        # otherwise clear the probe overflow entries and fall back to the full-width card.
                        fits_grid = True
                        saved_overflow = len(ctx.book.report.overflow)
                        for idx_chk, body_chk in enumerate(clean_rows):
                            fit(ctx.book, body_chk, gw - 98, gh - 14, 30,
                                line_gap=1.08, max_lines=2, where=f"why_clue {idx_chk}")
                        if len(ctx.book.report.overflow) > saved_overflow:
                            del ctx.book.report.overflow[saved_overflow:]
                            fits_grid = False
                        if fits_grid:
                            for idx_g, body_ln in enumerate(clean_rows):
                                rgb, bg_rgb = pal[idx_g % len(pal)]
                                rr, cc = divmod(idx_g, cols_g)
                                gx = gx0 + cc * (gw + gx_gap)
                                gy = gy0 + rr * (gh + gy_gap)
                                shapes.rrect(im, (gx, gy, gx + gw, gy + gh), 18,
                                             fill=(*bg_rgb, 250), outline=(*rgb, 245), width=3)
                                # Rich left accent stripe inside each clue card
                                shapes.rrect(im, (gx, gy + 12, gx + 9, gy + gh - 12), 4, fill=(*rgb, 255))
                                # Consistent badge series: all quoted letters when every row has one, else 1..N
                                badge_txt = quoted_letters[idx_g] if use_letters else str(idx_g + 1)
                                b_rad = 21.0
                                bcx, bcy = gx + 42.0, gy + gh / 2
                                d_im.ellipse((bcx - b_rad, bcy - b_rad, bcx + b_rad, bcy + b_rad), fill=(*rgb, 255))
                                bf = ctx.book.get(28, True)
                                bf.draw(im, (bcx, bcy + 1), badge_txt, (255, 255, 255, 255), "mm")
                                tf, tls, lh_g = fit(ctx.book, body_ln, gw - 98, gh - 14, 30,
                                                    line_gap=1.08, max_lines=2, where=f"why_clue {idx_g}")
                                tcy = gy + (gh - lh_g * len(tls)) / 2 + lh_g / 2
                                for li, ln in enumerate(tls):
                                    draw_markup(im, tf, gx + 80, tcy + li * lh_g, ln, th.ink, **th.mark())
                            if show_hero:
                                hx0 = gx0 + grid_w + hero_gap
                                hx1 = ctx.width - 4.0
                                hy0, hy1 = gy0, gy0 + grid_h
                                shapes.rrect(im, (hx0, hy0, hx1, hy1), 22,
                                             fill=(22, 163, 74, 255), outline=(21, 128, 61, 255), width=3)
                                # Top accent gloss strip for richness
                                shapes.rrect(im, (hx0 + 16, hy0 + 10, hx1 - 16, hy0 + 18), 4,
                                             fill=(134, 239, 172, 180))
                                is_deva = any("\u0900" <= c <= "\u097f" for c in str(slide.get("q") or ""))
                                hero_title = {"mr": "अचूक उत्तर", "hi": "सही उत्तर"}.get(
                                    str(slide.get("language") or "mr").lower()[:2],
                                    "अचूक उत्तर" if is_deva else "Correct Answer",
                                )
                                ht_f = ctx.book.get(28, True)
                                ht_f.draw(im, ((hx0 + hx1) / 2, hy0 + 54), hero_title, (220, 252, 231, 255), "mm")
                                ans_summary = ", ".join(f"({a}) {options[a - 1]}" for a in answers) + "  ✓"
                                av_f, av_ls, av_lh = fit(ctx.book, ans_summary, hero_w - 32, grid_h - 82, 40,
                                                         max_lines=2, where="why_hero_ans")
                                avy = hy0 + 78 + ((grid_h - 86) - av_lh * len(av_ls)) / 2 + av_lh / 2
                                for li, ln in enumerate(av_ls):
                                    draw_markup(im, av_f, (hx0 + hx1) / 2, avy + li * av_lh, ln,
                                                (255, 255, 255, 255), centre=True)
                            return im
                    card_bg = (30, 35, 48, 240) if dark_bg else (255, 255, 255, 242)
                    shapes.rrect(im, (4, 4, ctx.width - 4, box_h - 4), 18, fill=card_bg, outline=(*acc[:3], 220), width=3)
                    shapes.rrect(im, (4, 16, 14, box_h - 16), 5, fill=(*acc[:3], 245))
                    lbl = str(step.get("label") or "").strip()
                    txt = str(step.get("text") or "").strip()
                    text_top = 14.0
                    if lbl:
                        option = step.get("option")
                        if wide_evidence and kind == "wrong" and type(option) is int and 1 <= option <= len(options):
                            lbl += f" — {options[option - 1]}"
                            f_lbl, label_lines, _ = fit(ctx.book, lbl, ctx.width - 68, 40, 26,
                                                        max_lines=1, where=f"why label {v}")
                            lbl = (
                                _truncate_single_line(f_lbl, lbl, ctx.width - 68)
                                if len(label_lines) > 1 else label_lines[0]
                            )
                        else:
                            f_lbl = ctx.book.get(26, True)
                        f_lbl.draw(im, (34, 28), lbl, acc, "lm")
                        text_top = 48.0
                    avail_h = box_h - text_top - 8.0
                    f_txt, lines, lh = fit(
                        ctx.book, txt, ctx.width - 68, avail_h, 36,
                        line_gap=1.06, max_lines=6, where=f"why_step {v}",
                    )
                    cy = text_top + (avail_h - lh * len(lines)) / 2 + lh / 2
                    for li, ln in enumerate(lines):
                        draw_markup(im, f_txt, 34, cy + li * lh, ln, th.ink, **th.mark())
                    return im

                els.append(Element("why", first_cue, th.X0, 804, dr_why, variant=why_variant))
        elif why:
            els.append(_block(ctx, "why", "why", why, 895, 110, size=46, colour="black", centre=True))
    return els


def _recap(slide: dict[str, Any], ctx: Ctx) -> list[Element]:
    th = ctx.theme
    els = [_heading(ctx, slide.get("heading", ""))]
    points = slide.get("points", [])
    nxt_h = 110 if slide.get("next") else 0
    top, bottom = 270, th.H - 90 - nxt_h
    ph = (bottom - top) / max(1, len(points))
    els += _panel(ctx, top, bottom, len(points))
    for i, p in enumerate(points, 1):
        els.append(_block(ctx, f"p{i}", f"p{i}", p, top + (i - 1) * ph, ph, size=54, colour="blue", prefix="✓"))
    if slide.get("next"):
        els.append(_block(ctx, "next", "next", slide["next"], bottom + 5, nxt_h - 10, size=46, colour="purple",
                          centre=True, frame="purple", tip=True))
    return els


def _text(slide: dict[str, Any], ctx: Ctx) -> list[Element]:
    th = ctx.theme
    body = slide.get("body", [])
    body = [body] if isinstance(body, str) else body
    if slide.get("figure_layout") == "full":
        elements = [_heading(ctx, slide["heading"], y=205)]
        if body:
            def caption(_: int) -> Image.Image:
                font, lines, _ = fit_caption(ctx.book, ctx.width, body[0])
                image = rgba(ctx.width, CAPTION_HEIGHT)
                draw_markup(image, font, ctx.width / 2, CAPTION_HEIGHT / 2, lines[0], th.ink, centre=True, **th.mark())
                return image

            elements.append(Element("caption", "b1", th.X0, th.H - FOOTER_SPACE - CAPTION_HEIGHT, caption, anim=False))
        return elements
    if slide.get("layout") == "question":
        els = [_block(ctx, "prompt", None, slide["heading"], 285, 335, size=104, centre=True)]
        for i, line in enumerate(body, 1):
            els.append(_block(ctx, f"b{i}", f"b{i}", line, 660 + (i - 1) * 100, 96,
                              size=54, colour="blue", centre=True))
        return els
    els = [_heading(ctx, slide.get("heading", ""))] if slide.get("heading") else []
    top, bottom = 270, th.H - 90
    bh = (bottom - top) / max(1, len(body))
    for i, b in enumerate(body, 1):
        els.append(_block(ctx, f"b{i}", f"b{i}", b, top + (i - 1) * bh, bh, size=56))
    return els


BUILDERS = {"hook": _hook, "steps": _steps, "flow": _flow, "mcq": _question, "practice": _question,
            "recap": _recap, "text": _text}


def build(slide: dict[str, Any], ctx: Ctx, *, wide_evidence: bool = False) -> list[Element]:
    from vlp.render.v2_layouts import build_v2, stage_badge

    v2_els = None if slide.get("figure_layout") == "evidence" else build_v2(slide, ctx)
    if v2_els is not None:
        return v2_els
    els = _question(slide, ctx, wide_evidence=True) if wide_evidence else BUILDERS[slide["kind"]](slide, ctx)
    intent = slide.get("visual_intent")
    if isinstance(intent, dict) and intent.get("stage_label") and slide.get("kind") in ("hook", "mcq", "practice"):
        badge = stage_badge(ctx, str(intent["stage_label"]), str(intent.get("accent") or "blue"))
        if badge is not None:
            return [badge, *els]
    return els


def figure_elements(marks: list[Mark], image: Rect, theme: Theme, mode: str) -> list[Element]:
    """Use ordinary cue variants, scoped to the fitted image. A missing timing never reveals a mark."""
    names = {m.cue for m in marks}

    def element(mark: Mark) -> Element:
        x0, y0, x1, y1 = mark.box
        x = min(image.width - 1, round(x0 * image.width))
        y = min(image.height - 1, round(y0 * image.height))
        w = max(1, round(x1 * image.width) - x)
        h = max(1, round(y1 * image.height) - y)

        def variant(t: float, cues: dict[str, float]) -> int:
            if mark.cue not in cues or cues[mark.cue] > t:
                return 0
            if mode == "accumulate":
                return 1
            latest_time = max(at for name, at in cues.items() if name in names and at <= t)
            return int(cues[mark.cue] == latest_time)

        def draw(visible: int) -> Image.Image:
            layer = rgba(w, h)
            if visible:
                colour = theme.colour("orange" if mark.style == "highlight" else "blue")
                if mark.cue == "ans" and mark.style == "highlight":
                    colour = theme.highlight or theme.highlight_underline or colour
                # Dark themes can map blue to white. The paper panel is light in every theme.
                if mark.style != "highlight" and sum(colour[:3]) > 600:
                    colour = tuple(round(c * 0.68) for c in theme.colour("orange")[:3])
                fill = (*colour[:3], max(1, round(255 * mark.opacity)))
                pen = ImageDraw.Draw(layer)
                stroke = min(h, w, max(2, round(image.height / 155)))
                if mark.style == "outline":
                    pen.rectangle((0, 0, w - 1, h - 1), outline=fill, width=stroke)
                else:
                    top = h - stroke if mark.style == "underline" else 0
                    pen.rectangle((0, top, w - 1, h - 1), fill=fill)
            return layer

        return Element("figure-mark", mark.cue, image.x + x, image.y + y, draw, anim=False, variant=variant)

    return [element(mark) for mark in marks]
