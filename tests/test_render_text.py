from pathlib import Path

import numpy as np
import pytest
from PIL import Image, features

from vlp.config import DEFAULT_STYLE, deep_merge
from vlp.render.text import FontBook, RenderReport, fit

WORDS = "क्षत्रिय द्वार श्री विद्यार्थी"


def book(backend="auto", report=None):
    style = deep_merge(DEFAULT_STYLE, {"text": {"backend": backend}})
    return FontBook(style, "whiteboard", report or RenderReport())


def draw(b, text):
    im = Image.new("RGB", (1400, 160), "white")
    b.get(64).draw(im, (20, 80), text, (0, 0, 0), "lm")
    return np.asarray(im.convert("L"))


def test_harfbuzz_backend_shapes_conjuncts():
    """The pip-only backend used on Windows must shape Devanagari (not draw broken letters)."""
    b = book("harfbuzz")
    shaped = b.get(64).length(WORDS)
    naive = sum(b.get(64).length(ch) for ch in WORDS)
    assert shaped < naive  # conjuncts and vowel signs combine, so shaped text is narrower
    assert (draw(b, WORDS) < 128).sum() > 1000


@pytest.mark.skipif(not features.check("raqm"), reason="Pillow without raqm")
def test_harfbuzz_matches_raqm():
    a, h = draw(book("raqm"), WORDS), draw(book("harfbuzz"), WORDS)
    assert book("raqm").get(64).length(WORDS) == pytest.approx(book("harfbuzz").get(64).length(WORDS), abs=2)
    assert np.mean(np.abs(a.astype(int) - h.astype(int)) > 64) < 0.01


def test_glyph_fallback_chain_and_drawn_symbols():
    report = RenderReport()
    b = book(report=report)
    im = Image.new("RGB", (900, 120), "white")
    b.get(50).draw(im, (10, 60), "उत्तर → ★ ✓ ✅ ⭐️", (0, 0, 0), "lm")
    assert report.fallback_font_chars.get("→") == "NotoSansSymbols-Regular.ttf"
    assert {"★", "✓"} <= set(report.drawn_symbols)
    assert not report.missing_glyphs
    assert b.missing_in("emoji ✅ ⭐ ok") == []


def test_unknown_glyph_is_reported_missing():
    assert b_missing("x 🐘 y") == ["🐘"]


def b_missing(text):
    return book().missing_in(text)


def test_overflow_is_recorded_not_silently_cut():
    report = RenderReport()
    b = book(report=report)
    _, _lines, _ = fit(b, "खूप लांब वाक्य " * 40, 300, 60, 60, where="test box")
    assert report.overflow and report.overflow[0]["where"] == "test box"
    report2 = RenderReport()
    fit(book(report=report2), "छोटे", 800, 200, 60)
    assert not report2.overflow



# ---- mixed-script shaping on the harfbuzz backend (the pip-only path used on Windows)
MUKTA = str(Path(__file__).resolve().parents[1] / "src/vlp/assets/fonts/Mukta-Bold.ttf")


def hb_glyphs(text):
    """(glyph name, x_advance in px) for every glyph the harfbuzz backend produces for text."""
    from fontTools.ttLib import TTFont

    from vlp.render.text import _HBFont

    order = TTFont(MUKTA).getGlyphOrder()
    infos, positions = _HBFont(MUKTA, 64).shape(text)
    return [(order[i.codepoint], p.x_advance / 64) for i, p in zip(infos, positions, strict=True)]


def contains_sequence(haystack, needle):
    return any(haystack[k:k + len(needle)] == needle for k in range(len(haystack) - len(needle) + 1))


def test_script_runs_split_on_strong_script_change_only():
    from vlp.render.text import script_runs

    assert script_runs("Coward (भित्रा)") == ["Coward (", "भित्रा)"]
    assert script_runs("(भित्रा)") == ["(भित्रा)"]
    assert script_runs("सराव प्रश्न १ — Opposite Words (विरुद्धार्थी शब्द)") == [
        "सराव प्रश्न १ — ", "Opposite Words (", "विरुद्धार्थी शब्द)"]
    assert script_runs("") == []
    assert script_runs("  (1) ") == ["  (1) "]
    for t in ["Coward (भित्रा)", "सराव प्रश्न १ — Opposite Words (विरुद्धार्थी शब्द)"]:
        assert "".join(script_runs(t)) == t  # nothing lost or duplicated


def test_harfbuzz_mixed_latin_then_devanagari_shapes_bhitra():
    """'Coward (भित्रा)': Latin earlier in the line must not switch off Devanagari shaping."""
    alone = hb_glyphs("भित्रा")
    mixed = hb_glyphs("Coward (भित्रा)")
    names = [n for n, _ in alone]
    mixed_names = [n for n, _ in mixed]
    assert contains_sequence(mixed_names, names)  # same Devanagari glyph IDs, same order
    assert len(alone) < len("भित्रा")  # त + ् + र ligate into the त्र conjunct
    assert "TaRa.dv" in names
    assert names.index("matraIfive.dv") < names.index("Bha.dv")  # short-i drawn BEFORE भ
    assert "matraI.dv" not in mixed_names and "Halant.dv" not in mixed_names  # broken, unshaped forms


def test_harfbuzz_mixed_devanagari_latin_devanagari_shapes_viruddharti():
    alone = [n for n, _ in hb_glyphs("विरुद्धार्थी")]
    mixed = [n for n, _ in hb_glyphs("सराव प्रश्न १ — Opposite Words (विरुद्धार्थी शब्द)")]
    assert contains_sequence(mixed, alone)
    # Latin word first, Devanagari later in the same line (the case that used to break)
    latin_first = [n for n, _ in hb_glyphs("Opposite Words (विरुद्धार्थी शब्द)")]
    assert contains_sequence(latin_first, alone)
    assert "Halant.dv" not in latin_first


def test_harfbuzz_mixed_length_is_sum_of_script_runs():
    from vlp.render.text import _HBFont, script_runs

    f = _HBFont(MUKTA, 64)
    for t in ["Coward (भित्रा)", "सराव प्रश्न १ — Opposite Words (विरुद्धार्थी शब्द)",
              "टीप: 'Brave' म्हणजे धाडसी; 'Coward' (भित्रा)."]:
        runs = script_runs(t)
        assert len(runs) > 1
        # each run alone is single-script, so its shaped advance is the reference
        assert f.length(t) == pytest.approx(sum(f.length(r) for r in runs), abs=1e-6)
        assert f.length(t) == pytest.approx(sum(a for _, a in hb_glyphs(t)), abs=1e-6)
