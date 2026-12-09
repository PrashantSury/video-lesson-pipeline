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
