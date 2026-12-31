"""Selectable themes, display order, selection precedence and the `vlp themes` gallery."""

from __future__ import annotations

import copy
import io
import json
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from test_render_theme import LESSON, compositor, luminance, timing
from vlp.cli import main
from vlp.config import DEFAULT_STYLE, DEFAULT_THEME, ConfigError
from vlp.delivery import chunks
from vlp.lessons.lesson import Lesson
from vlp.pipeline import Pipeline
from vlp.render import chai, looks
from vlp.render import thumbnail as thumbnail_module
from vlp.render.gallery import SAMPLE_TITLE, contact_sheet, render_scene, table
from vlp.render.text import FontBook, RenderReport
from vlp.render.theme import THEMES, UnknownThemeError, check_theme, make_theme, resolve_theme, theme_names
from vlp.render.thumbnail import render_thumbnail

NEW = ["masterji", "amber_glow", "editorial_cream", "workbook", "classroom", "neon_blue", "chalkboard", "glass_purple"]
STUDY = ["forest_study", "clear_sky", "lilac_notes", "exam_focus"]
ALL = ["chai_hybrid", "chai_dark", "chai_light", "forest_study", "clear_sky", "light_whiteboard",
       "lilac_notes", "exam_focus", *NEW, "whiteboard", "cards"]


# ---------------------------------------------------------------- registry
def test_all_themes_are_registered_in_display_order():
    assert theme_names() == ALL
    assert set(THEMES) == set(ALL)
    assert DEFAULT_THEME == "chai_hybrid" == DEFAULT_STYLE["theme"]
    for name in NEW + STUDY:
        book = FontBook(DEFAULT_STYLE, name, RenderReport())
        assert Path(book.regular).name == "Mukta-Regular.ttf"  # HarfBuzz-shaped Mukta, like the ChaiCode themes
        th = make_theme(name, book, 1920, 1080)
        assert th.name == name and th.shows_progress and th.vibe and th.best_for
        assert th.vibe.isascii() and th.best_for.isascii()


# ---------------------------------------------------------------- every scene type + thumbnail in every new theme
@pytest.mark.parametrize("theme", NEW + STUDY + ["light_whiteboard"])
def test_every_scene_type_renders_in_each_new_theme(theme, tmp_path):
    report = RenderReport()
    comp = compositor(theme, report)
    for i, slide in enumerate(comp.lesson.slides):
        built = comp.build_slide(i, timing())
        for t in (0.0, 15.0):
            fr = comp.frame(built, t)
            assert fr.size == (1920, 1080) and fr.mode == "RGB"
        assert np.asarray(fr).std() > 5, slide["kind"]
        if slide["kind"] in ("mcq", "practice"):
            comp.frame(comp.build_slide(i, timing(ans=2.0)), 15.0)  # answer + eliminated options
            comp.frame(comp.build_slide(i, {**timing(), "timers": [(5.0, 9.0)]}), 6.0)  # countdown timer
    p = render_thumbnail(LESSON, DEFAULT_STYLE, theme, tmp_path / "t.png", None, report)
    with Image.open(p) as im:
        assert im.size == (1280, 720) and p.stat().st_size <= 2 * 1024 * 1024
    assert not report.overflow, report.overflow
    assert not report.missing_glyphs, report.missing_glyphs
    assert "→" not in report.fallback_font_chars  # arrows are vector shapes, never a font glyph


def test_new_themes_have_distinct_canvases_and_brightness():
    seen = {}
    for name in NEW:
        bg = compositor(name).build_slide(0, timing()).background
        seen[name] = np.asarray(bg.resize((96, 54)), dtype=float)
    light = {"editorial_cream", "workbook", "classroom"}
    for name, arr in seen.items():
        assert (arr.mean() > 150) == (name in light), (name, arr.mean())
    names = list(seen)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert np.abs(seen[a] - seen[b]).mean() > 8, (a, b)  # every theme looks different


@pytest.mark.parametrize("name", STUDY)
def test_study_theme_circled_answer_preserves_underlying_text(name):
    # The answer is already drawn when the compositor paints the surrounding pill.
    theme = make_theme(name, FontBook(DEFAULT_STYLE, name, RenderReport()), 1920, 1080)
    assert isinstance(theme, chai.StudyTheme)
    assert theme.palette.tip_fill[3] <= 40


def test_signature_details():
    # masterji: orange key-phrase underline, slashed-out wrong options, curved arrows between flow cards
    mj = make_theme("masterji", FontBook(DEFAULT_STYLE, "masterji", RenderReport()), 1920, 1080)
    assert mj.underline_key and mj.highlight_underline == (249, 115, 22) and mj.flow_arrows
    assert mj.option_style(3).strike is not None and mj.option_style(0).strike is None
    comp = compositor("masterji")
    flow = comp.build_slide(2, timing())
    assert sum(el.name.endswith("-arrow") for el in flow.elements) == 2  # 3 flow cards -> 2 connectors
    idle = comp.frame(comp.build_slide(3, timing(ans=99.0)), 15.0)
    ans = comp.frame(comp.build_slide(3, timing(ans=2.0)), 15.0)
    diff = np.abs(np.asarray(idle, dtype=int) - np.asarray(ans, dtype=int)).sum(axis=2)
    assert (diff > 30).sum() > 2000
    # amber_glow / neon_blue: glowing outlines spill outside the card; classroom: banner + white heading
    for name in ("amber_glow", "neon_blue"):
        th = make_theme(name, FontBook(DEFAULT_STYLE, name, RenderReport()), 1920, 1080)
        assert th.glow is not None and th.fx_pad > 0
    cl = compositor("classroom")
    steps, hook = cl.build_slide(1, timing()), cl.build_slide(0, timing())
    assert steps.theme.tall and steps.theme.heading_ink == (255, 255, 255) and not hook.theme.tall
    assert luminance(steps.background, (900, 180, 1000, 200)) < 110  # the indigo banner behind the heading
    assert luminance(hook.background, (900, 180, 1000, 200)) > 200  # hook: short banner only
    # chalkboard: double chalk frame near the edge on a dark green board
    bg = np.asarray(compositor("chalkboard").build_slide(0, timing()).background, dtype=int)
    assert bg[540, 960, 1] > bg[540, 960, 0] and bg[540, 960].mean() < 90
    assert bg[540, 12:26].mean() > bg[540, 40:60].mean() + 10


def test_legacy_and_chai_layouts_get_no_fx_padding():
    for name in ("chai_hybrid", "chai_dark", "chai_light", "whiteboard", "cards", "masterji", "chalkboard"):
        th = make_theme(name, FontBook(DEFAULT_STYLE, name, RenderReport()), 1920, 1080)
        assert getattr(th, "fx_pad", 0) == 0


# ---------------------------------------------------------------- canvas cache
def test_canvas_is_cached_per_theme_and_size():
    looks.canvas.cache_clear()
    for name in NEW:
        comp = compositor(name)
        for _ in range(2):
            for i in range(len(comp.lesson.slides)):
                comp.build_slide(i, timing())
    info = looks.canvas_cache_info()
    assert info.misses == len(NEW) + 1  # classroom has two variants (tall banner for heading slides, short)
    assert info.hits >= 2 * 7 * len(NEW) - info.misses
    a = looks.canvas("chalkboard", 1920, 1080)
    t0 = time.perf_counter()
    assert looks.canvas("chalkboard", 1920, 1080) is a and time.perf_counter() - t0 < 0.01
    built = compositor("chalkboard").build_slide(0, timing())
    assert built.background is not a  # drawing chips never dirties the cache
    assert np.array_equal(np.asarray(looks.canvas("chalkboard", 1920, 1080)), np.asarray(a))
    small = looks.canvas("glass_purple", 1280, 720)
    assert small.size == (1280, 720) and small is not looks.canvas("glass_purple", 1920, 1080)
    with pytest.raises(ValueError, match="no canvas"):
        looks.canvas("nope", 10, 10)
    assert chai.backdrop("dark", 64, 36).size == (64, 36)  # ChaiCode backdrops are untouched


# ---------------------------------------------------------------- 3-level selection
def test_resolve_theme_precedence():
    assert resolve_theme() == DEFAULT_THEME
    assert resolve_theme(style="cards") == "cards"
    assert resolve_theme(series="neon_blue", style="cards") == "neon_blue"
    assert resolve_theme(episode="chalkboard", series="neon_blue", style="cards") == "chalkboard"
    assert resolve_theme("masterji", "chalkboard", "neon_blue", "cards") == "masterji"
    assert resolve_theme(None, "", None, None) == DEFAULT_THEME
    with pytest.raises(UnknownThemeError) as exc:
        resolve_theme(episode="chalkbord")
    msg = str(exc.value)
    assert isinstance(exc.value, ConfigError) and isinstance(exc.value, ValueError)
    assert "Did you mean 'chalkboard'" in msg and "the episode JSON" in msg and msg.isascii()
    for name in ALL:
        assert name in msg
    assert check_theme("glass_purple") == "glass_purple"
    with pytest.raises(ValueError, match="unknown theme"):
        make_theme("nope", FontBook(DEFAULT_STYLE, "cards", RenderReport()), 100, 100)


def _lesson(project, theme=None) -> Lesson:
    path = project.root / "content/lessons/example/ex01.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if theme is None:
        data.pop("theme", None)
    else:
        data["theme"] = theme
    return Lesson(path, data)


def test_pipeline_theme_precedence(project):
    series = project.series("example")
    assert series.data.get("theme") == "chai_hybrid"
    pipe = Pipeline(series)
    assert pipe.theme(_lesson(project)) == "chai_hybrid"  # series theme
    series.data["theme"] = None
    assert pipe.theme(_lesson(project)) == DEFAULT_THEME  # style / default
    series.data["theme"] = "neon_blue"
    assert pipe.theme(_lesson(project)) == "neon_blue"  # series
    assert pipe.theme(_lesson(project, "chalkboard")) == "chalkboard"  # episode beats series
    cli = Pipeline(series, theme="masterji")
    assert cli.theme(_lesson(project, "chalkboard")) == "masterji"  # CLI beats everything
    with pytest.raises(UnknownThemeError, match="--theme"):
        Pipeline(series, theme="purple_rain")
    series.data["theme"] = "nope"
    with pytest.raises(UnknownThemeError, match="series file"):
        pipe.theme(_lesson(project))


def test_switching_theme_changes_every_chunk_hash(project):
    les = Lesson(Path("x.json"), copy.deepcopy(LESSON))
    infos = chunks.derive(les.slides)
    hashes = {}
    for name in ("chai_hybrid", "masterji", "chalkboard", "whiteboard"):
        ctx = chunks.hash_context(les.data, DEFAULT_STYLE, name, None, "silent")
        hashes[name] = [chunks.chunk_hash(i, ctx, k == 0, k == len(infos) - 1) for k, i in enumerate(infos)]
    for a in hashes:
        for b in hashes:
            if a != b:
                assert not set(hashes[a]) & set(hashes[b]), (a, b)
    # end to end: `--theme` flows into the render plan, so cached chunks are never reused across themes
    series = project.series("example")
    base = Pipeline(series)._plan("ex01")
    other = Pipeline(series, theme="classroom")._plan("ex01")
    assert base["theme"] == "chai_hybrid" and other["theme"] == "classroom"
    assert not set(base["hashes"]) & set(other["hashes"]) and base["key"] != other["key"]


# ---------------------------------------------------------------- CLI
class Console:
    """A strict cp1252 stdout/stderr, like an old Windows console."""

    def __init__(self) -> None:
        self.raw = io.BytesIO()
        self.stream = io.TextIOWrapper(self.raw, encoding="cp1252", errors="strict", newline="\n", write_through=True)

    def text(self) -> str:
        return self.raw.getvalue().decode("cp1252")


def test_vlp_themes_lists_every_theme_on_a_cp1252_console(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    out, err = Console(), Console()
    monkeypatch.setattr("sys.stdout", out.stream)
    monkeypatch.setattr("sys.stderr", err.stream)
    assert main(["themes"]) == 0
    text = out.text()
    for name in ALL:
        assert f"\n{name}" in text
    assert "chai_hybrid *" in text and "default (chai_hybrid)" in text
    assert not list(tmp_path.iterdir())  # no project needed, nothing written (no output/ or log)
    assert all(line.isascii() for line in table())


def test_vlp_themes_preview_writes_a_contact_sheet(monkeypatch, tmp_path):
    out, err = Console(), Console()
    monkeypatch.setattr("sys.stdout", out.stream)
    monkeypatch.setattr("sys.stderr", err.stream)
    png = tmp_path / "gallery" / "themes.png"
    assert main(["--dry-run", "themes", "--preview", str(png)]) == 0
    assert not png.exists() and "DRY RUN" in out.text()
    assert main(["themes", "--preview", str(png), "--scene", "mcq"]) == 0
    assert png.is_file() and "preview (mcq)" in out.text()
    with Image.open(png) as im:
        assert im.width > im.height > 1500 and im.width >= 3 * 960
    with pytest.raises(SystemExit):
        main(["themes", "--scene", "bogus"])


def test_contact_sheet_tiles_are_real_renders(tmp_path):
    report = RenderReport()
    p = contact_sheet(tmp_path / "s.png", "steps", cols=4, tile_w=320, report=report)
    with Image.open(p) as sheet:
        im = np.asarray(sheet.convert("RGB"), dtype=float)
    tile_h, top, left, gap, label = 180, 48 + 110, 48, 28, 64
    means = []
    for i in range(len(ALL)):
        r, c = divmod(i, 4)
        x, y = left + c * (320 + gap), top + r * (tile_h + label + gap)
        means.append(im[y + 5:y + tile_h - 5, x + 5:x + 315].mean(axis=(0, 1)))
    # Chai Hybrid now draws every slide with its own ChaiCode Dark Slate look, distinct from Chai Dark.
    assert len({tuple(np.round(m)) for m in means}) == len(ALL)
    assert not np.allclose(means[0], means[1]) and not np.allclose(means[0], means[2])
    assert not report.overflow and not report.missing_glyphs
    frame = render_scene("masterji", "mcq")
    assert frame.size == (1920, 1080)
    assert "Days of the Week" in SAMPLE_TITLE
    with pytest.raises(ValueError, match="unknown scene"):
        contact_sheet(tmp_path / "x.png", "intro")


def test_render_and_chunks_accept_theme_and_reject_unknown(project, capsys):
    def run(*args):
        return main(["--root", str(project.root), *args])
    assert run("script", "--series", "example", "ex01", "--offline") == 0
    assert run("review", "--series", "example", "ex01", "--theme", "classroom") == 0
    capsys.readouterr()
    assert run("--dry-run", "render", "--series", "example", "ex01", "--theme", "chalkboard") == 0
    assert "with theme chalkboard" in capsys.readouterr().out
    assert run("--dry-run", "render", "--series", "example", "ex01") == 0
    assert "with theme chai_hybrid" in capsys.readouterr().out
    assert run("--dry-run", "render", "--series", "example", "ex01", "--theme", "rainbow") == 2
    err = capsys.readouterr().err
    assert "unknown theme 'rainbow'" in err and "masterji" in err and "glass_purple" in err
    assert run("chunks", "list", "--series", "example", "ex01", "--theme", "neon_blue") == 0
    assert run("chunks", "list", "--series", "example", "ex01", "--theme", "nope") == 2


def test_manual_scaffold_uses_style_theme(project):
    (project.root / "config/style.yaml").write_text("theme: cards\n", encoding="utf-8")
    series = project.series("example")
    series.data.pop("theme")
    series.episode("ex01")["lesson"] = "draft.json"
    pipe = Pipeline(series)
    pipe.script("ex01", provider="manual", offline=True)
    assert pipe.lesson("ex01").data["theme"] == pipe.theme(pipe.lesson("ex01")) == "cards"


def test_theme_review_detects_slide_overflow(project, capsys):
    args = ["--root", str(project.root)]
    path = project.series("example").lesson_path("ex01")
    lesson = json.loads(path.read_text(encoding="utf-8"))
    lesson["slides"][0]["title"] = "W" * 150
    path.write_text(json.dumps(lesson), encoding="utf-8")
    assert main([*args, "script", "--series", "example", "ex01"]) == 0
    assert main([*args, "review", "--series", "example", "ex01", "--theme", "masterji"]) == 1
    assert "text overflow in theme masterji: hook title" in capsys.readouterr().out


def test_render_summary_on_cp1252_does_not_retry_the_render(project, monkeypatch):
    calls = []
    summary = {"layout": {"drawn_symbols": {"★": 2}}}

    def render(self, episode, **options):
        calls.append(episode)
        return summary

    out = Console()
    monkeypatch.setattr("sys.stdout", out.stream)
    monkeypatch.setattr(Pipeline, "render", render)
    assert main(["--root", str(project.root), "render", "--series", "example", "ex01"]) == 0
    assert calls == ["ex01"]
    assert json.loads(out.text().removeprefix("ex01: ")) == summary


def test_thumbnail_fits_all_words_or_reports_overflow(tmp_path, monkeypatch):
    primary = "Practice with worked examples to understand the rules and solve each question with confidence"
    secondary = "Learn the rules through worked examples and then try the practice questions on your own"
    badge = " ".join(["Practice"] * 7)
    drawn = []
    draw_markup = thumbnail_module.draw_markup

    def record(image, font, x, y, text, *args, **kwargs):
        drawn.append(text)
        return draw_markup(image, font, x, y, text, *args, **kwargs)

    monkeypatch.setattr(thumbnail_module, "draw_markup", record)
    report = RenderReport()
    out = tmp_path / "thumbnail.png"
    render_thumbnail({"thumb": {"primary": primary, "secondary": secondary, "badge": badge}},
                     DEFAULT_STYLE, "chai_hybrid", out, report=report)
    assert " ".join(drawn) == f"{primary} {secondary} {badge}"
    assert not report.overflow

    render_thumbnail({"thumb": {"primary": "One\nTwo\nThree"}}, DEFAULT_STYLE, "chai_hybrid", out, report=report)
    assert report.overflow[0]["where"] == "thumbnail primary"
    assert report.overflow[0]["lines"] == 3


def test_review_detects_slide_overflow_without_theme_override(project, capsys):
    args = ["--root", str(project.root)]
    path = project.series("example").lesson_path("ex01")
    lesson = json.loads(path.read_text(encoding="utf-8"))
    lesson["slides"][0]["title"] = "W" * 150
    path.write_text(json.dumps(lesson), encoding="utf-8")
    assert main([*args, "script", "--series", "example", "ex01"]) == 0
    assert main([*args, "review", "--series", "example", "ex01"]) == 1
    out = capsys.readouterr().out
    assert "text overflow in theme" in out and "hook title" in out


def test_every_command_survives_devanagari_on_cp1252_console(monkeypatch):
    from vlp.cli import _safe_console

    out = Console()
    monkeypatch.setattr("sys.stdout", out.stream)
    _safe_console()
    print("पाठ १ ★ done")
    assert out.text() == "??? ? ? done\n"
