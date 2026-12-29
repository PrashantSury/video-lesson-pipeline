"""Balbharati Class 4 layouts: legacy fonts, broken 2026 text layers, table / unit.subunit contents, shadow text.

Synthetic PDFs only; the real books are copyrighted and are checked by hand."""

from __future__ import annotations

import json
import sys

import pymupdf
import pytest

from textbook_fixtures import make_book, put
from vlp.sources import textbook
from vlp.sources.textbook import (
    CONTENTS_CACHE_VERSION,
    cached_contents,
    damage,
    legacy_encoded,
    parse_contents,
    parse_subunit_contents,
    parse_table_contents,
    repair_text,
    shadow_free_text,
    tesseract_env,
)

DIGITS = "०१२३४५६७८९"
LEGACY_TOC = [
    "AZwH«$'UH$m",
    "1. {edOÝ‘mnyduMm ‘hmamîQ´> 1",
    "2. g§Vm§Mr H$m‘{Jar 5",
    "3. ‘amR>m gamXma 9",
    "4. {edmOr‘hmamOm§Mo OÝ‘ 14",
]


def dev(number: int) -> str:
    return "".join(DIGITS[int(d)] for d in str(number))


@pytest.mark.parametrize("text", [
    " ".join(LEGACY_TOC),
    "{edOÝ‘mnyduMm ‘hmamîQ´> am‘M§Ðn§V A‘mË¶m§Zr {edmOr ‘hmamOm§À¶m YmoaUm§Mo",
    "d\"kkZaqd\"k.k;k ikBkapk uko i`\"B dzekad",  # KrutiDev style
])
def test_legacy_ascii_devanagari_is_detected_and_counts_as_damaged(text):
    assert legacy_encoded(text)
    assert damage(text) == 1.0


@pytest.mark.parametrize("text", [
    "Listen carefully when the others are speaking. Raise your hand before talking.",
    "The Warli people live in Maharashtra, near the green forests and hills of Palghar.",
    "Unit One: Back to School. Don't forget your homework! (See page 4.)",
    "शिवाजी महाराज हे केवळ महाराष्ट्राचेच नव्हते.",
    "मुले SCERT च्या पाठ्यपुस्तकात वाचतात आणि लिहितात.",
    "",
])
def test_english_and_unicode_marathi_are_not_legacy(text):
    assert not legacy_encoded(text)


def test_corrupted_devanagari_glyphs_are_repaired_or_flagged():
    assert repair_text("दि(लेल्या मंदि(र") == "दिलेल्या मंदिर"
    broken = "पााठ्यपुुस्तक नि\ufffdर्णय"
    assert damage(broken) > 0.04
    assert damage(repair_text(broken)) <= 0.04


def words(rows, block_per_word=False):
    """[(x, y, text)] -> PyMuPDF-like word tuples."""
    return [(x, y, x + 8 * len(text), y + 8, text, i if block_per_word else 0) for i, (x, y, text) in enumerate(rows)]


def test_table_contents_with_bare_numbers_and_page_ranges():
    rows = words([
        (80, 60, "अनुक्रमणिका"),
        (60, 100, "१"), (100, 100, "संख्यांशी"), (160, 100, "खेळू"), (200, 100, "या"), (400, 100, "१-१७"),
        (60, 130, "२"), (100, 130, "बेरीज"), (400, 130, "१८-२६"),
        (60, 160, "३"), (100, 160, "वजाबाकी"), (400, 160, "३०"),
    ])
    entries, ends = parse_table_contents(rows)
    assert entries == [(1, "संख्यांशी खेळू या", 1), (2, "बेरीज", 18), (3, "वजाबाकी", 30)]
    assert ends[1] == 17 and ends[18] == 26
    assert parse_contents(rows)[0] == entries


def test_subunit_contents_in_two_columns_numbers_lessons_in_order():
    rows = words([
        (60, 60, "1.1"), (90, 60, "Back"), (120, 60, "to"), (135, 60, "School"), (200, 60, "1"),
        (300, 60, "3.1"), (330, 60, "Our"), (360, 60, "Helpers"), (440, 60, "50"),
        (60, 90, "1.2"), (90, 90, "Conversation"), (160, 90, "Starters"), (200, 90, "4"),
        (300, 90, "3.2"), (330, 90, "The"), (350, 90, "Clever"), (380, 90, "Fox"), (440, 90, "55"),
    ], block_per_word=True)
    expected = [(1, "Back to School", 1), (2, "Conversation Starters", 4), (3, "Our Helpers", 50),
                (4, "The Clever Fox", 55)]
    assert parse_subunit_contents(rows) == expected
    assert parse_contents(rows)[0] == expected


def _front_matter_book(path, layout):
    """Cover plus 10 pages of curriculum goals, then the contents, then printed pages 1..8 (offset 12)."""
    doc = pymupdf.open()
    put(doc.new_page(), (60, 80), "मराठी पुस्तक", 20)
    for i in range(10):
        put(doc.new_page(), (60, 80), f"अभ्यासक्रम ध्येय {dev(i + 1)}", 14)
    toc = doc.new_page()
    chapters = [(1, "पहिला धडा", 1), (2, "दुसरा धडा", 3), (3, "तिसरा धडा", 6)]
    english = ["Back to School", "Conversation Starters", "The Clever Answer"]
    if layout == "table":
        put(toc, (220, 60), "अनुक्रमणिका", 16)
        for i, (n, title, p) in enumerate(chapters):
            put(toc, (60, 110 + 30 * i), dev(n))
            put(toc, (100, 110 + 30 * i), title)
            put(toc, (400, 110 + 30 * i), dev(p) + ("-" + dev(p + 1) if i == 0 else ""))
    else:
        toc.insert_text((250, 700), "INDEX", fontsize=16)
        toc.insert_text((60, 80), "UNIT ONE", fontsize=12)
        for i, (n, _title, p) in enumerate(chapters):
            y = 110 + 30 * i
            toc.insert_text((60, y), f"1.{n}", fontsize=11)
            toc.insert_text((100, y), english[i], fontsize=11)
            toc.insert_text((400, y), str(p), fontsize=11)
    for printed in range(1, 9):
        page = doc.new_page()
        for n, title, p in chapters:
            if p == printed:
                if layout == "table":
                    put(page, (80, 70), f"{dev(n)}. {title}", 16)
                else:
                    page.insert_text((80, 70), english[n - 1], fontsize=16)
        page.insert_text((290, 800), str(printed), fontsize=9)
    doc.save(path)
    doc.close()
    return path


@pytest.mark.parametrize("layout", ["table", "subunit"])
def test_contents_after_many_front_pages_is_found(tmp_path, layout):
    book = _front_matter_book(tmp_path / f"{layout}.pdf", layout)
    contents = textbook.read_contents(book, allow_ocr=False)
    assert contents.problem is None, contents.problem
    assert contents.contents_pages == [12]
    assert [c.number for c in contents.chapters] == [1, 2, 3]
    assert [c.page for c in contents.chapters] == [1, 3, 6]
    assert contents.offset == 12
    if layout == "table":
        assert contents.chapters[0].end == 2
    else:
        assert contents.chapters[0].title == "Back to School"


def test_legacy_contents_page_is_not_taken_as_readable_text(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 80), "cover", fontsize=20)
    toc = doc.new_page()
    for i, line in enumerate(LEGACY_TOC):
        toc.insert_text((60, 80 + 24 * i), line, fontsize=12)
    path = tmp_path / "legacy.pdf"
    doc.save(path)
    doc.close()
    text, how = textbook.page_text(pymupdf.open(path), 2, allow_ocr=False)
    assert how == "text" and legacy_encoded(text)
    words_, _how = textbook.page_words(pymupdf.open(path), 2, allow_ocr=False)
    # the chapter reader treats it as damaged and asks for OCR
    assert damage(" ".join(w[4] for w in words_)) > 0.04


def test_shadow_copies_are_removed_but_real_repeats_stay(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for _ in range(2):
        put(page, (60, 80), "ऐका. म्हणा. वाचा.", 14)
    put(page, (60, 140), "धीरे धीरे चला", 14)
    path = tmp_path / "shadow.pdf"
    doc.save(path)
    doc.close()
    text = shadow_free_text(pymupdf.open(path)[0])
    assert text is not None
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    assert lines[0] == "ऐका. म्हणा. वाचा."
    assert lines[1] == "धीरे धीरे चला"


def test_cache_from_older_parser_is_read_again(tmp_path):
    book = make_book(tmp_path / "book.pdf")
    cache = tmp_path / "textbook-contents.json"
    first = cached_contents(book, cache, allow_ocr=False)
    store = json.loads(cache.read_text(encoding="utf-8"))
    assert store[first.sha256]["parser_version"] == CONTENTS_CACHE_VERSION
    store[first.sha256].pop("parser_version")
    store[first.sha256]["chapters"] = []
    store[first.sha256]["problem"] = "The contents page of this textbook could not be found or read."
    cache.write_text(json.dumps(store), encoding="utf-8")
    again = cached_contents(book, cache, allow_ocr=False)
    assert again.problem is None and again.chapters == first.chapters


def test_windows_user_tessdata_is_used_only_when_prefix_is_unset(tmp_path, monkeypatch):
    tessdata = tmp_path / "Tesseract-OCR" / "tessdata"
    tessdata.mkdir(parents=True)
    (tessdata / "mar.traineddata").write_bytes(b"x")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    env = tesseract_env()
    assert env is not None and env["TESSDATA_PREFIX"] == str(tessdata)
    monkeypatch.setenv("TESSDATA_PREFIX", "elsewhere")
    assert tesseract_env() is None


def test_tessdata_env_untouched_elsewhere(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert tesseract_env() is None
