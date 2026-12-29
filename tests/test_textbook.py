"""Rule-based textbook reading: garble repair, contents page, chapter pages, syllabus marks. Synthetic PDFs only."""

import json

import pytest

from textbook_fixtures import make_book
from vlp.sources import textbook
from vlp.sources.textbook import (
    Chapter,
    cached_contents,
    damage,
    garbled,
    match_syllabus,
    parse_contents_rows,
    read_contents,
    repair_text,
    squash,
    title_core,
)


@pytest.mark.parametrize(("broken", "fixed"), [
    ("पााठ्यपुुस्तक", "पाठ्यपुस्तक"),
    ("नि\ufffdर्णणय", "निर्णय"),
    ("वर्षष", "वर्ष"),
    ("शैैक्षणि%क", "शैक्षणिक"),
    ("संंवि7धाान", "संविधान"),
    ("भि\ufffdत्ति\ufffdिपत्रके", "भित्तिपत्रके"),
    ("त्यां च्या", "त्यांच्या"),
    ("हि;सका", "हिसका"),
    ("खिळखिळी      ी होऊन", "खिळखिळी       होऊन"),
    ("असणाऱ््या", "असणाऱ्या"),
    ("ज्\u200d\u200dया", "ज्या"),
])
def test_repair_text_undoes_fixed_damage_patterns(broken, fixed):
    assert repair_text(broken) == fixed


def test_repair_keeps_clean_text_and_numbers():
    clean = "मुले घरी गेली. पान 9 वर पाहा. Chapter 3 is here. ३. कौतुकाची थाप"
    assert repair_text(clean) == clean


def test_damage_and_garbled_detection():
    assert damage("मुले घरी गेली आणि खेळू लागली") == 0
    assert damage("") == 1.0
    assert damage("पााठ्यपुुस्तक नि\ufffdर्णय") > 0.5
    assert garbled("पााठ्यपुुस्तक") and not garbled("पाठ्यपुस्तक")


def words(rows):
    """[(x, y, text)] -> PyMuPDF-like word tuples in block 0."""
    return [(x, y, x + 10, y + 8, text, 0) for x, y, text in rows]


def test_parse_contents_rows_numbers_bullets_wrapped_titles_and_authors():
    rows = words([
        (87, 100, "१."), (111, 100, "हीच"), (130, 100, "प्रार्थना"), (253, 100, "१"),
        (111, 120, "-"), (121, 120, "समीर"), (150, 120, "सामंत"),
        (110, 140, "l"), (122, 140, "माझा"), (150, 140, "पतंग"), (253, 140, "२"),
        (87, 160, "१२."), (111, 160, "मला"), (131, 160, "माझ्या"), (180, 160, "अभिमान"), (253, 160, "५४"),
        (111, 178, "वाटतो."),
        (87, 200, "3."), (111, 200, "Shapes"), (150, 200, "around"), (190, 200, "us"), (253, 200, "17"),
        (104, 240, "सूचना"), (130, 240, ":"), (140, 240, "विशेष"),
    ])
    assert parse_contents_rows(rows) == [
        (1, "हीच प्रार्थना", 1), (None, "माझा पतंग", 2), (12, "मला माझ्या अभिमान वाटतो", 54),
        (3, "Shapes around us", 17),
    ]


def test_title_helpers():
    assert title_core("तिरंगा (कविता)") == "तिरंगा"
    assert squash("आनंदी-आनंद गडे!") == "आनंदीआनंदगडे"


def test_read_contents_finds_chapters_pages_and_offset(tmp_path):
    book = make_book(tmp_path / "book.pdf", garble=True)
    contents = read_contents(book, allow_ocr=False)
    assert contents.problem is None
    assert contents.contents_pages == [2]
    assert contents.offset == 2
    assert [(c.number, c.title, c.pages, c.pdf_start, c.pdf_end) for c in contents.chapters] == [
        (1, "पहिला धडा", "1–2", 3, 4),
        (2, "पावसाची गंमत (कविता)", "3–4", 5, 6),
        (3, "कौतुकाची थाप", "5–8", 7, 10),
    ]


def test_read_contents_without_contents_page_says_so_plainly(tmp_path, monkeypatch):
    monkeypatch.setattr(textbook, "tesseract_command", lambda: None)
    book = make_book(tmp_path / "book.pdf", contents=False)
    contents = read_contents(book)
    assert not contents.chapters
    assert "contents page" in contents.problem and "Tesseract" in contents.problem


def test_cached_contents_reuses_result_by_hash(tmp_path, monkeypatch):
    book = make_book(tmp_path / "book.pdf")
    cache = tmp_path / "out" / "textbook-contents.json"
    first = cached_contents(book, cache, allow_ocr=False)
    assert json.loads(cache.read_text(encoding="utf-8"))[first.sha256]["chapters"][2]["pages"] == "5–8"
    monkeypatch.setattr(textbook, "read_contents", lambda *a, **k: pytest.fail("cache not used"))
    assert cached_contents(book, cache, allow_ocr=False).chapters == first.chapters


def test_ocr_status_reports_missing_tesseract_plainly(monkeypatch):
    monkeypatch.setattr(textbook, "tesseract_command", lambda: None)
    ready, reason = textbook.ocr_status("mar")
    assert not ready
    assert reason == "Marathi OCR isn't installed on this PC. Install Tesseract with Marathi once."


def test_match_syllabus_marks_chapters_and_lists_topics_without_chapter():
    chapters = [Chapter(1, "हीच अमुची प्रार्थना (प्रार्थना)", 1), Chapter(2, "बचत", 5), Chapter(3, "डोंगरदादा", 9)]
    syllabus = "अभ्यासक्रम\n१. हीच अमुची प्रार्थना\n२. डोंगरदादा\n३. समानार्थी शब्द\n- विरुद्धार्थी शब्द\nसाधी ओळ\n"
    on, missing = match_syllabus(chapters, syllabus)
    assert on == {1: True, 2: False, 3: True}
    assert missing == ["समानार्थी शब्द", "विरुद्धार्थी शब्द"]
