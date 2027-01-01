"""Focused tests for Studio unified pre-flight checks and safe text auto-healing."""

from __future__ import annotations

from vlp.audio.speech import fallback_latin_to_devanagari, sanitize_devanagari_homoglyphs
from vlp.dashboard.studio import _sanitize_tree_homoglyphs


def test_sanitize_devanagari_homoglyphs_fixes_leaks_only_near_devanagari() -> None:
    # Cyrillic д (U+0434) + а (U+0430) inside Marathi word एखादा
    assert sanitize_devanagari_homoglyphs("एखा\u0434\u0430 विषय") == "एखादा विषय"
    # Armenian ն (U+0576) before Devanagari matra ा
    assert sanitize_devanagari_homoglyphs("\u0576ाव") == "नाव"
    # Pure non-Devanagari string stays untouched
    assert sanitize_devanagari_homoglyphs("да") == "да"


def test_sanitize_tree_homoglyphs_counts_replacements() -> None:
    data = {"a": "एखा\u0434\u0430", "b": ["ok", "\u0576ाव"]}
    cleaned, count = _sanitize_tree_homoglyphs(data)
    assert cleaned == {"a": "एखादा", "b": ["ok", "नाव"]}
    assert count == 2


def test_fallback_latin_to_devanagari_produces_devanagari() -> None:
    out = fallback_latin_to_devanagari("Discount")
    assert out
    assert all("\u0900" <= ch <= "\u097f" for ch in out)
    assert fallback_latin_to_devanagari("coupon") != "coupon"
