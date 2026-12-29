"""`vlp themes`: list every selectable theme and render a labelled contact sheet of them all.

The sheet uses the real slide renderer (Compositor + layouts) on a small built-in Marathi + English lesson, so what
you see is exactly what `vlp render --theme <name>` produces.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp.config import DEFAULT_STYLE, DEFAULT_THEME
from vlp.lessons.lesson import Lesson
from vlp.render.compositor import Compositor
from vlp.render.text import FontBook, RenderReport
from vlp.render.theme import THEMES, theme_names

SCENES = ("hook", "steps", "flow", "mcq", "practice", "recap", "text")
SAMPLE_TITLE = "वारांचे गणित — Days of the Week"

SAMPLE: dict[str, Any] = {
    "id": "theme-preview", "title": SAMPLE_TITLE, "language": "mr",
    "header": {"primary": "MSCE · Class 4 · Maths", "secondary": "Days of the Week", "footer": "Scholarship Lessons"},
    "labels": {"answer": "उत्तर", "option": "पर्याय",
               "kinds": {"hook": "Intro", "steps": "Concept", "flow": "Method", "mcq": "Exam question",
                         "practice": "Practice", "recap": "Recap", "text": "Passage"}},
    "thumb": {"primary": "[[वारांचे]] गणित", "secondary": "Days of the Week", "badge": "Class 4 · Maths"},
    "slides": [
        {"kind": "hook", "title": "वारांचे [[गणित]]", "subtitle": "Days of the Week · सोपी युक्ती",
         "badge": "७ वार = १ आठवडा\n7 days = 1 week"},
        {"kind": "steps", "heading": "वारांचे गणित · [[Days of the Week]]",
         "rows": [{"pair": ["सोमवार", "Monday"], "note": "आठवड्याचा पहिला दिवस"},
                  {"pair": ["+ ७ दिवस", "तोच वार"], "circle": True},
                  {"t": "१४ दिवसांनंतर पुन्हा तोच वार · same day again", "color": "green"}],
         "tip": "युक्ती: दिवसांना [[७ ने भागा]], बाकी पाहा"},
        {"kind": "flow", "heading": "पद्धत · [[Method]]",
         "steps": [{"t": "आजचा वार लिहा · Write today", "color": "blue"},
                   {"t": "दिवसांना ७ ने भागा · Divide by 7", "color": "orange"},
                   {"t": "बाकी इतके वार [[पुढे]] मोजा · Count ahead", "color": "green"}]},
        {"kind": "mcq", "tag": "MSCE 2024 · Q12",
         "q": "आज सोमवार आहे. १० दिवसांनी कोणता वार?\nToday is Monday. Which day after 10 days?",
         "options": ["बुधवार · Wednesday", "गुरुवार · Thursday", "शुक्रवार · Friday", "रविवार · Sunday"],
         "answer": 2, "why": "१० ÷ ७ = १ बाकी [[३]], सोमवार + ३ = गुरुवार"},
        {"kind": "practice", "q": "आज रविवार. ७ दिवसांनी? · Sunday + 7 days?", "options": ["रविवार", "सोमवार"],
         "answer": 1},
        {"kind": "recap", "heading": "थोडक्यात · [[Recap]]",
         "points": ["७ दिवसांनी तोच वार येतो", "Divide by 7, count the remainder"], "next": "पुढचा धडा · Calendar"},
        {"kind": "text", "heading": "उतारा · Passage",
         "body": ["एका आठवड्यात सात वार असतात.", "A week has seven days."]},
    ],
}


def sample_lesson(theme: str = DEFAULT_THEME) -> Lesson:
    data = copy.deepcopy(SAMPLE)
    data["theme"] = theme
    return Lesson(Path("theme-preview.json"), data)


def _timing(scene: str) -> dict[str, Any]:
    cues = {"title": .1, "badge": .2, "r1": .3, "r2": .4, "r3": .5, "tip": .6, "q": .3, "o1": .4, "o2": .5, "o3": .6,
            "o4": .7, "ans": 1.0, "why": 1.1, "p1": .3, "p2": .4, "next": .5, "b1": .3, "b2": .4}
    return {"start": 0.0, "end": 10.0, "cues": cues, "timers": []}


def render_scene(theme: str, scene: str = "hook", style: dict[str, Any] | None = None,
                 report: RenderReport | None = None) -> Image.Image:
    """One full-size frame of the sample lesson's `scene` slide in `theme`, with everything revealed."""
    style = style or DEFAULT_STYLE
    les = sample_lesson(theme)
    index = next(i for i, s in enumerate(les.slides) if s["kind"] == scene)
    comp = Compositor(les, style, theme, None, report or RenderReport())
    built = comp.build_slide(index, _timing(scene))
    return comp.frame(built, 9.0)


def contact_sheet(out: Path, scene: str = "hook", style: dict[str, Any] | None = None, *, cols: int = 4,
                  tile_w: int = 960, report: RenderReport | None = None) -> Path:
    """A labelled grid of every registered theme rendering the same slide."""
    if scene not in SCENES:
        raise ValueError(f"unknown scene '{scene}' (choose from: {', '.join(SCENES)})")
    style = style or DEFAULT_STYLE
    names = theme_names()
    rows = (len(names) + cols - 1) // cols
    tile_h = round(tile_w * 9 / 16)
    gap, label_h, margin, title_h = 28, 64, 48, 110
    W = margin * 2 + cols * tile_w + (cols - 1) * gap
    H = margin * 2 + title_h + rows * (tile_h + label_h) + (rows - 1) * gap
    sheet = Image.new("RGB", (W, H), (24, 23, 22))
    book = FontBook(style, "chai_dark", RenderReport())
    book.get(52).draw(sheet, (margin, margin + 30), f"vlp themes · {scene}", (255, 255, 255), "lm")
    book.get(30, False).draw(sheet, (margin, margin + 82), f"{len(names)} selectable themes · {SAMPLE_TITLE}",
                             (190, 182, 172), "lm")
    d = ImageDraw.Draw(sheet)
    for i, name in enumerate(names):
        r, c = divmod(i, cols)
        x = margin + c * (tile_w + gap)
        y = margin + title_h + r * (tile_h + label_h + gap)
        frame = render_scene(name, scene, style, report).resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        sheet.paste(frame, (x, y))
        d.rectangle([x - 1, y - 1, x + tile_w, y + tile_h], outline=(70, 66, 62), width=1)
        label = name + ("  (default)" if name == DEFAULT_THEME else "")
        book.get(34).draw(sheet, (x, y + tile_h + label_h / 2 + 2), label, (255, 255, 255), "lm")
        vibe = getattr(THEMES[name], "vibe", "")
        if vibe:
            f = book.get(22, False)
            room = tile_w - book.get(34).length(label) - 30
            while vibe and f.length(vibe) > room:
                vibe = vibe[:-1]
            f.draw(sheet, (x + tile_w - f.length(vibe), y + tile_h + label_h / 2 + 2), vibe, (165, 158, 150), "lm")
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, optimize=True)
    return out


def table() -> list[str]:
    """ASCII-only lines (safe on a Windows cp1252 console) describing every theme."""
    names = theme_names()
    w = max(len(n) for n in names) + 2
    vw = max(len(_ascii(getattr(THEMES[n], "vibe", ""))) for n in names)
    bw = max(len(_ascii(getattr(THEMES[n], "best_for", ""))) for n in names)
    lines = [f"{'theme':<{w}}  {'vibe':<{vw}}  best for", "-" * (w + 2 + vw + 2 + bw)]
    for n in names:
        cls = THEMES[n]
        tag = " *" if n == DEFAULT_THEME else ""
        vibe = _ascii(getattr(cls, "vibe", ""))
        lines.append(f"{n + tag:<{w}}  {vibe:<{vw}}  {_ascii(getattr(cls, 'best_for', ''))}".rstrip())
    lines += ["", f"* default ({DEFAULT_THEME}). Pick one: `vlp render --series S EP --theme <name>`, "
              '"theme": "<name>" in the episode JSON, or `theme: <name>` in the series / style.yaml.',
              "Preview them all: vlp themes --preview themes.png [--scene hook|steps|flow|mcq|practice|recap|text]"]
    return lines


def _ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")
