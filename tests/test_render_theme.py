"""ChaiCode themes (chai_hybrid default, chai_dark, chai_light) and their legacy-theme compatibility."""

from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from vlp import chunks
from vlp.config import DEFAULT_STYLE, DEFAULT_THEME
from vlp.lesson import Lesson
from vlp.render import chai, shapes
from vlp.render.compositor import Compositor
from vlp.render.layouts import BUILDERS
from vlp.render.text import FontBook, RenderReport, draw_markup
from vlp.render.theme import THEMES, make_theme, theme_shows_progress
from vlp.render.thumbnail import render_thumbnail

CUES = ["title", "badge", "r1", "r2", "r3", "tip", "q", "o1", "o2", "o3", "o4", "p1", "p2", "p3", "next", "b1", "b2",
        "ans", "why"]

LESSON: dict[str, Any] = {
    "id": "anto", "title": "विरुद्धार्थी शब्द · Antonyms", "language": "mr", "theme": "chai_hybrid",
    "header": {"primary": "MSCE · Class 4 · Marathi", "secondary": "Antonyms", "footer": "Scholarship Lessons"},
    "labels": {"answer": "उत्तर", "option": "पर्याय",
               "kinds": {"hook": "Intro", "steps": "Concept", "flow": "Method", "mcq": "Practice", "practice": "Practice",
                         "recap": "Recap", "text": "Passage"}},
    "thumb": {"primary": "[[विरुद्धार्थी]] शब्द", "secondary": "Antonyms · सोपी युक्ती", "badge": "Class 4 · Marathi"},
    "slides": [
        {"kind": "hook", "title": "विरुद्धार्थी शब्द", "subtitle": "Antonyms · उलट अर्थाचे शब्द",
         "badge": "शूर × भित्रा\nbrave × cowardly"},
        {"kind": "steps", "heading": "उलट अर्थाचे शब्द · [[Antonyms]]",
         "rows": [{"pair": ["शूर", "भित्रा"], "note": "brave × cowardly"}, {"pair": ["दिवस", "रात्र"], "circle": True},
                  {"t": "आनंद × दुःख · joy × sorrow", "color": "green"}],
         "tip": "लक्षात ठेवा: प्रश्नात [[विरुद्धार्थी]] शब्द विचारला आहे का?"},
        {"kind": "flow", "heading": "पद्धत · Method",
         "steps": [{"t": "प्रश्न नीट वाचा · Read", "color": "blue"}, {"t": "अर्थ ओळखा · Meaning", "color": "orange"},
                   {"t": "उलट [[शब्द]] निवडा · Pick", "color": "green"}]},
        {"kind": "mcq", "tag": "MSCE 2025 · Q4", "q": "‘शूर’ चा विरुद्धार्थी शब्द कोणता?\nWhich word is the antonym?",
         "options": ["धाडसी · brave", "भित्रा · cowardly", "वीर · hero", "बलवान · strong"], "answer": 2,
         "why": "धाडसी, वीर, बलवान हे [[समानार्थी]] शब्द आहेत."},
        {"kind": "practice", "q": "‘दिवस’ चा उलट? · Opposite of day?", "options": ["रात्र", "सकाळ"], "answer": 1},
        {"kind": "recap", "heading": "थोडक्यात · Recap", "points": ["विरुद्धार्थी = उलट अर्थ", "Read the question twice"],
         "next": "पुढचा धडा · Next: Synonyms"},
        {"kind": "text", "heading": "उतारा · Passage", "body": ["शूर माणूस कधीही घाबरत नाही.", "A brave person is never afraid."]},
    ],
}


def lesson(theme: str = "chai_hybrid", **over: Any) -> Lesson:
    data = copy.deepcopy(LESSON)
    data["theme"] = theme
    data.update(over)
    return Lesson(Path("anto.json"), data)


def timing(**extra: Any) -> dict[str, Any]:
    cues = {k: 0.3 + 0.05 * i for i, k in enumerate(CUES)}
    cues.update(extra)
    return {"start": 0.0, "end": 20.0, "cues": cues, "timers": []}


def compositor(theme: str, report: RenderReport | None = None) -> Compositor:
    return Compositor(lesson(theme), DEFAULT_STYLE, theme, None, report or RenderReport())


def luminance(im: Image.Image, box: tuple[int, int, int, int]) -> float:
    return float(np.asarray(im.convert("L").crop(box), dtype=float).mean())


# ---------------------------------------------------------------- defaults, registry, scene -> mode routing
def test_chai_hybrid_is_the_default_and_legacy_themes_stay_selectable():
    assert DEFAULT_THEME == "chai_hybrid" == DEFAULT_STYLE["theme"]
    assert {"chai_hybrid", "chai_dark", "chai_light", "whiteboard", "cards"} <= set(THEMES)
    for name in THEMES:
        book = FontBook(DEFAULT_STYLE, name, RenderReport())
        assert make_theme(name, book, 1920, 1080).name == name
        assert Path(book.regular).name.startswith("Mukta") or name in ("cards",)  # chai themes use Mukta (HarfBuzz-shaped)
    with pytest.raises(ValueError, match="unknown theme"):
        make_theme("nope", FontBook(DEFAULT_STYLE, "whiteboard", RenderReport()), 1920, 1080)
    assert theme_shows_progress("chai_hybrid") and not theme_shows_progress("whiteboard")


@pytest.mark.parametrize("kind,mode", [("hook", "dark"), ("steps", "dark"), ("recap", "dark"), ("flow", "light"),
                                       ("mcq", "light"), ("practice", "light"), ("text", "light")])
def test_scene_kind_routes_to_dark_or_light(kind, mode):
    assert chai.mode_for(kind) == mode
    assert (kind in chai.DARK_KINDS) == (mode == "dark")
    assert kind in BUILDERS  # every layout kind is covered by exactly one mode
    assert (kind in chai.DARK_KINDS) != (kind in chai.LIGHT_KINDS)
    th = compositor("chai_hybrid").theme.for_kind(kind)
    assert th.mode == mode and th.name == f"chai_{mode}"


def test_slide_mode_override_and_single_mode_themes():
    assert chai.mode_for("mcq", {"mode": "dark"}) == "dark"
    assert chai.mode_for("hook", {"mode": "light"}) == "light"
    assert chai.mode_for("hook", {"mode": "bogus"}) == "dark"
    book = FontBook(DEFAULT_STYLE, "chai_dark", RenderReport())
    dark, light = make_theme("chai_dark", book, 1920, 1080), make_theme("chai_light", book, 1920, 1080)
    assert dark.for_kind("mcq") is dark and light.for_kind("hook") is light  # single-mode themes never switch
    assert make_theme("whiteboard", book, 1920, 1080).for_kind("mcq").name == "whiteboard"


def test_compositor_draws_each_slide_with_its_mode_background():
    comp = compositor("chai_hybrid")
    seen = {}
    for i, slide in enumerate(comp.lesson.slides):
        built = comp.build_slide(i, timing())
        seen[slide["kind"]] = built.theme.mode
        lum = luminance(built.background, (900, 20, 1000, 40))  # empty canvas at the top centre
        assert (lum < 60) == (built.theme.mode == "dark"), (slide["kind"], lum)
        assert lum < 60 or lum > 200
    assert seen == {"hook": "dark", "steps": "dark", "flow": "light", "mcq": "light", "practice": "light",
                    "recap": "dark", "text": "light"}


# ---------------------------------------------------------------- backdrop cache and speed
def test_backdrop_is_cached_and_not_recomputed_per_slide():
    chai.backdrop.cache_clear()
    a = chai.backdrop("dark", 1920, 1080)
    t0 = time.perf_counter()
    b = chai.backdrop("dark", 1920, 1080)
    assert b is a and time.perf_counter() - t0 < 0.01
    assert a.size == (1920, 1080) and a.mode == "RGB"
    comp = compositor("chai_hybrid")
    for i in range(len(comp.lesson.slides)):  # building all 7 slides touches only the two cached backdrops
        comp.build_slide(i, timing())
    for i in range(len(comp.lesson.slides)):
        comp.build_slide(i, timing())
    info = chai.backdrop_cache_info()
    assert info.misses == 2 and info.currsize == 2  # one dark + one light, ever
    assert info.hits >= 14
    # the returned background is a copy: drawing chips/footer on it never dirties the cache
    built = comp.build_slide(0, timing())
    assert built.background is not chai.backdrop("dark", 1920, 1080)
    assert np.array_equal(np.asarray(chai.backdrop("dark", 1920, 1080)), np.asarray(a))


def test_backdrop_is_fast_to_build_and_scales_to_other_sizes():
    t0 = time.perf_counter()
    im = chai.backdrop("light", 1280, 720)
    assert im.size == (1280, 720) and time.perf_counter() - t0 < 3
    dark = np.asarray(chai.backdrop("dark", 1280, 720), dtype=float)
    assert dark[:40].mean() > dark[-40:].mean()  # warm top glow fades towards the bottom
    assert dark[-40:].mean() < 30
    with pytest.raises(ValueError, match="unknown chai mode"):
        chai.backdrop("sepia", 100, 100)


# ---------------------------------------------------------------- every scene type with mixed Devanagari + English
@pytest.mark.parametrize("theme", ["chai_hybrid", "chai_dark", "chai_light", "whiteboard", "cards"])
def test_every_scene_type_renders_with_mixed_scripts(theme):
    report = RenderReport()
    comp = compositor(theme, report)
    for i, slide in enumerate(comp.lesson.slides):
        built = comp.build_slide(i, timing())
        for t in (0.0, 15.0):
            fr = comp.frame(built, t)
            assert fr.size == (1920, 1080)
        assert np.asarray(fr).std() > 5, slide["kind"]
        if slide["kind"] in ("mcq", "practice"):  # the answer state with its tick, and the countdown timer
            shown = comp.build_slide(i, timing(ans=2.0))
            comp.frame(shown, 15.0)
            comp.frame(comp.build_slide(i, {**timing(), "timers": [(5.0, 9.0)]}), 6.0)
    assert not report.overflow, report.overflow
    assert not report.missing_glyphs, report.missing_glyphs  # no tofu: every glyph is in Mukta/Noto or drawn
    assert "→" not in report.fallback_font_chars  # pair-row arrows are vector shapes, not font glyphs


def test_option_states_and_tip_cards_differ_in_chai_light():
    comp = compositor("chai_hybrid")
    i = 3  # mcq
    idle = comp.frame(comp.build_slide(i, timing(ans=99.0)), 15.0)
    ans = comp.frame(comp.build_slide(i, timing(ans=2.0)), 15.0)
    assert not np.array_equal(np.asarray(idle), np.asarray(ans))
    st = comp.theme.for_kind("mcq").option_style
    assert st(2).check == chai.LIGHT.green and st(0).check is None and st(3).text == chai.LIGHT.muted


# ---------------------------------------------------------------- markup, shapes
def test_highlight_without_pill_uses_ink_and_pill_uses_fill():
    book = FontBook(DEFAULT_STYLE, "chai_light", RenderReport())
    font = book.get(60)
    for pill, ink in ((None, (243, 223, 184)), ((244, 230, 206), (90, 62, 27))):
        im = Image.new("RGB", (600, 120), (20, 20, 20))
        draw_markup(im, font, 20, 60, "ab [[cd]] ef", (255, 255, 255), highlight=pill, highlight_ink=ink, smooth=True)
        arr = np.asarray(im)
        has_pill = (arr == np.array(pill)).all(axis=2).any() if pill else False
        assert has_pill == (pill is not None)
        assert (np.abs(arr.astype(int) - np.array(ink)).sum(axis=2) < 30).any()  # [[cd]] drawn in the highlight ink


def test_shapes_are_anti_aliased_and_keep_transparency():
    im = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    shapes.rrect(im, (10, 10, 190, 90), 20, fill=(255, 245, 235, 9), outline=(46, 41, 37), width=2)
    a = np.asarray(im.getchannel("A"))
    assert a[50, 100] == 9 and a[0, 0] == 0  # translucent fill inside, untouched outside
    assert len(np.unique(a)) > 6  # soft edge pixels, not a hard 1-bit outline
    rgb = Image.new("RGB", (100, 100), "white")
    shapes.arrow(rgb, (10, 50), (90, 50), (0, 0, 0))
    shapes.check(rgb, 50, 50, 20, (0, 128, 0))
    shapes.line(rgb, [(0, 0), (500, 500)], (255, 0, 0), 3)  # partly off-canvas: clipped, no error
    assert (np.asarray(rgb) != 255).any()


# ---------------------------------------------------------------- thumbnail
def test_thumbnail_follows_the_theme(tmp_path):
    logo = tmp_path / "logo.png"
    Image.new("RGB", (300, 300), (201, 138, 69)).save(logo)
    report = RenderReport()
    out = {}
    for theme in ("chai_hybrid", "chai_light", "whiteboard"):
        p = render_thumbnail(LESSON, DEFAULT_STYLE, theme, tmp_path / f"{theme}.png", logo, report)
        out[theme] = Image.open(p)
        assert out[theme].size == (1280, 720) and p.stat().st_size <= 2 * 1024 * 1024
    assert not report.missing_glyphs and not report.overflow
    assert luminance(out["chai_hybrid"], (0, 0, 1280, 720)) < 60  # high-contrast ChaiCode Dark
    assert luminance(out["chai_light"], (0, 0, 1280, 720)) > 150
    assert luminance(out["whiteboard"], (0, 0, 40, 40)) > 200  # legacy thumbnail path untouched
    plain = render_thumbnail({"title": "Only a title · शीर्षक"}, DEFAULT_STYLE, "chai_hybrid", tmp_path / "p.png", None)
    assert plain.is_file()


# ---------------------------------------------------------------- chunk cache: the progress counter depends on position
def test_chunk_hash_includes_position_only_for_progress_themes():
    les = lesson()
    infos = chunks.derive(les.slides)
    for theme, positional in (("chai_hybrid", True), ("whiteboard", False)):
        ctx = chunks.hash_context(les.data, DEFAULT_STYLE, theme, None, "silent")
        assert ("progress" in ctx) == positional
        moved = chunks.ChunkInfo(infos[1].index + 3, infos[1].id, infos[1].kind, infos[1].title, infos[1].slide)
        same = chunks.chunk_hash(moved, ctx, False, False) == chunks.chunk_hash(infos[1], ctx, False, False)
        assert same != positional
    longer = copy.deepcopy(les.data)
    longer["slides"].append({"kind": "text", "heading": "x", "body": "y"})
    a = chunks.hash_context(les.data, DEFAULT_STYLE, "chai_hybrid", None, "silent")
    b = chunks.hash_context(longer, DEFAULT_STYLE, "chai_hybrid", None, "silent")
    assert chunks.chunk_hash(infos[0], a, True, False) != chunks.chunk_hash(infos[0], b, True, False)  # "01 / 07" -> "01 / 08"


# ---------------------------------------------------------------- legacy themes keep their look
def test_legacy_whiteboard_and_cards_are_unchanged():
    wb = compositor("whiteboard")
    built = wb.build_slide(0, timing())
    assert built.theme is wb.theme and built.theme.mode == "legacy"
    px = built.background.getpixel((900, 600))
    assert px[0] > 235 and abs(px[0] - px[1]) < 10  # warm off-white board, no chai glow/lattice
    cards = compositor("cards").build_slide(0, timing())
    assert cards.background.getpixel((900, 60)) == (40, 86, 214)  # the blue header bar
