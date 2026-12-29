"""Build a lesson's template file from its textbook chapter, by fixed rules. No AI, no typing, no downloads.

Steps: find the chapter (pages stored when the lesson was added from the textbook, else the contents page, matched
by title), read its pages (repaired text layer, or Tesseract OCR with Marathi), keep the story or poem and the
word list, write templates/<episode>.json (reading and vocabulary records) plus templates/<episode>.source.txt.
A template that already exists is never touched. MCQs are never made here: they need an official answer key.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vlp.audio.marathi_numbers import number_words, spell_digits
from vlp.config import Series
from vlp.sources.textbook import (
    Chapter,
    OcrUnavailable,
    TextbookError,
    cached_contents,
    damage,
    ocr_status,
    open_pdf,
    page_text,
    squash,
    title_core,
)

STEPS = {
    "finding": "Finding chapter in textbook",
    "reading": "Reading textbook",
    "preparing": "Preparing exam-focused lesson",
    "checking": "Checking lesson content",
    "slides": "Building slides",
    "narration": "Preparing narration",
    "rendering": "Making video",
    "ready": "Ready for review",
    "kept": "Ready for review",
    "failed": "Could not build from the textbook",
}
_STOP = tuple(squash(s) for s in (
    "शिक्षकांसाठी", "आम्हांला हे समजले", "विचार करा", "चर्चा करू या", "चर्चाचा करू या", "लिहिते होऊ या",
    "खेळू या शब्दांशी", "स्वाध्याय", "आपण समजून घेऊ या", "चला वाचू या", "उपक्रम", "हे करून पाहा", "थोडे आठवूया",
    "शोध घेऊया", "माहीत आहे का तुम्हांला",
))
_VOCAB = tuple(squash(s) for s in ("नवीन शब्द शिकू या", "शब्दार्थ", "शब्दांचे अर्थ", "नवीन शब्द"))
_THINK = (squash("विचार करा"),)
_QUESTION = re.compile(r"^\s*प्र\s*\.")
_QUESTION_NUMBER = re.compile(r"^\s*प्र\s*\.\s*[0-9०-९]+\s*[.)]?\s*")
_PAGE_ONLY = re.compile(r"^[\s0-9०-९.\-–]*$")
_KEEP = re.compile(r"[^\u0900-\u097f0-9\s.,?!;:'\"‘’“”\-–()।]")
_LATIN_TOKEN = re.compile(r"(?<!\S)[A-Za-z\u00c0-\u024f]+(?!\S)")
_SENTENCE = re.compile(r"(?<=[.?!।])\s+")
_WORD_MEANING = re.compile(r"([^\s.\-–][^.\-–]{0,40}?)\s+[-–]\s+([^.]{2,120}?)\.")
_INSTRUCTIONS = {"ऐका", "म्हणा", "वाचा", "गा", "पाहा", "सांगा", "करा", "लिहा"}
MAX_LINE = 95
MAX_LINES = 4
MAX_SLIDE_CHARS = 300
MAX_WORDS = 15
HOOK_AND_RECAP_SECONDS = 25
MAX_QUESTIONS = 3


class TextbookLessonError(Exception):
    """code + a plain sentence for the person."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ChapterText:
    paragraphs: list[list[str]] = field(default_factory=list)  # prose: sentences per paragraph; poem: lines per stanza
    words: list[tuple[str, str]] = field(default_factory=list)
    author: str | None = None
    poem: bool = False
    questions: list[str] = field(default_factory=list)  # the book's own "विचार करा व सांगा" questions (no answers)
    paragraph_pages: list[list[int]] = field(default_factory=list)  # zero-based indexes into the input page list
    word_pages: list[int | None] = field(default_factory=list)  # zero-based indexes into the input page list
    author_page: int | None = None  # zero-based page index where author was matched
    title_page: int | None = None  # zero-based page index where chapter title was matched
    paragraph_line_pages: list[list[int]] = field(default_factory=list)  # per-line zero-based page indexes for poems


# ---------------------------------------------------------------- status shown on the lesson card
def status_path(series: Series, episode: str) -> Path:
    return series.episode_dir(episode) / "textbook.json"


def write_status(series: Series, episode: str, step: str, **extra: Any) -> None:
    path = status_path(series, episode)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"step": step, "label": STEPS[step], "updated_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            **extra}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def read_status(series: Series, episode: str) -> dict[str, Any] | None:
    path = status_path(series, episode)
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ---------------------------------------------------------------- paths
def template_path(series: Series, episode: str) -> Path:
    from vlp.figures.figures import safe_path

    return safe_path(series.subject_dir, f"templates/{episode}.json")


def source_text_path(series: Series, episode: str) -> Path:
    from vlp.figures.figures import safe_path

    return safe_path(series.subject_dir, f"templates/{episode}.source.txt")


def has_textbook(series: Series) -> bool:
    """True when the series is linked to a textbook and its PDF is on this PC."""
    from vlp.dashboard.series_setup import textbook_pdfs

    try:
        return bool(textbook_pdfs(series))
    except Exception:  # a status check must never break the Planner
        return False


def can_build(series: Series, episode: str, *, textbook: bool | None = None) -> bool:
    """Cheap check for the Planner: no lesson, no template, and the series' textbook is on this PC."""
    try:
        if series.lesson_path(episode).is_file() or template_path(series, episode).is_file():
            return False
    except (OSError, ValueError):
        return False
    return has_textbook(series) if textbook is None else textbook


# ---------------------------------------------------------------- 1. find the chapter
def find_chapter(series: Series, episode: str) -> tuple[dict[str, Any], Path, Chapter]:
    from vlp.dashboard.series_setup import OCR_LANGS, SetupError, contents_cache, textbook_pdfs

    try:
        books = textbook_pdfs(series)
    except SetupError as exc:
        raise TextbookLessonError("TEXTBOOK_MISSING", str(exc)) from exc
    ep = series.episode(episode)
    topic = str(ep.get("topic", ""))
    if not books:
        raise TextbookLessonError("TEXTBOOK_MISSING", "The textbook for this series isn't on this PC yet. "
                                  "Add it with Add PDF → Textbook.")
    lang = OCR_LANGS.get(series.language, "eng")
    raw = ep.get("textbook")
    stored: dict[str, Any] = raw if isinstance(raw, dict) else {}
    label = books[0][0]["label"]
    for book, path in books:
        rel = f"{book['folder']}/{path.name}"
        if stored.get("file") == rel and isinstance(stored.get("pdf_pages"), list) and len(stored["pdf_pages"]) == 2:
            first, last = (int(x) for x in stored["pdf_pages"])
            pages = stored.get("pages") or [first, last]
            return book, path, Chapter(int(stored.get("chapter") or 0), topic, int(pages[0]), int(pages[1]),
                                       first, last)
    want = squash(title_core(topic))
    for book, path in books:
        try:
            contents = cached_contents(path, contents_cache(series), lang=lang)
        except (TextbookError, SetupError, OSError):
            continue
        for chapter in contents.chapters:
            core = squash(title_core(chapter.title))
            if want and core and (core == want or (min(len(core), len(want)) >= 4 and (core in want or want in core))):
                if chapter.pdf_start is None or chapter.pdf_end is None:
                    raise TextbookLessonError("TEXTBOOK_CHAPTER_NOT_FOUND",
                                              f"“{topic}” is in the contents of the {book['label']} book, but its "
                                              "pages could not be found.")
                return book, path, chapter
    raise TextbookLessonError("TEXTBOOK_CHAPTER_NOT_FOUND", f"Chapter not found in the {label} book: “{topic}”. "
                              "Check that the lesson topic matches the chapter title.")


# ---------------------------------------------------------------- 2. read the pages
LETTERS = re.compile(r"[\u0900-\u097fA-Za-z]")


def _page_kind(text: str) -> str:
    """"text" (usable text layer), "blank" (no letters: a page number, a picture or an empty page) or "damaged"."""
    if not LETTERS.search(text):
        return "blank"
    return "damaged" if damage(text) > 0.04 else "text"


def read_pages(path: Path, chapter: Chapter, lang: str) -> tuple[list[str], str]:
    """Each page's text.

    A page whose text layer is damaged needs OCR. A page with no letters at all (only a page number, a picture,
    or empty) is read by OCR only when it is installed; without OCR it is kept as it is, because chapters often
    end on such a page. Only a chapter with no readable text at all needs OCR then.
    """
    if not chapter.pdf_start or not chapter.pdf_end:
        raise TextbookLessonError("TEXTBOOK_UNREADABLE", "The chapter's pages are not known.")
    missing = TextbookLessonError("TEXTBOOK_OCR_MISSING", "Marathi OCR isn't installed on this PC — "
                                  "install Tesseract with Marathi once.")
    ready = ocr_status(lang)[0]
    doc = open_pdf(path)
    try:
        texts, methods = [], set()
        for number in range(chapter.pdf_start, min(chapter.pdf_end, doc.page_count) + 1):
            text, how = page_text(doc, number, lang=lang, allow_ocr=False)
            kind = _page_kind(text)
            if kind == "damaged" and not ready:
                raise missing
            if kind != "text" and ready:
                text, how = page_text(doc, number, lang=lang, allow_ocr=True)
            texts.append(text)
            methods.add(how)
        if not ready and not any(LETTERS.search(t) for t in texts):
            raise missing
        return texts, "OCR" if "ocr" in methods else "text layer"
    except OcrUnavailable as exc:
        raise TextbookLessonError("TEXTBOOK_OCR_MISSING", str(exc)) from exc
    finally:
        doc.close()


# ---------------------------------------------------------------- 3. clean
def clean_line(line: str) -> str:
    line = unicodedata.normalize("NFC", line)
    line = _LATIN_TOKEN.sub(" ", line)
    line = _KEEP.sub(" ", line)
    return " ".join(line.split()).strip()


def _marker(line: str, markers: tuple[str, ...]) -> bool:
    key = squash(line)
    return any((m and key.startswith(m)) or (m and m in key and len(key) <= len(m) + 12) for m in markers)


def clean_chapter(pages: list[str], title: str) -> ChapterText:
    """Keep the chapter's own text (story or poem) and its word list; drop titles, page numbers, exercises."""
    poem = bool(re.search(r"\((कविता|प्रार्थना|गीत|अभंग)\)", title))
    want = squash(title_core(title))
    result = ChapterText(poem=poem)
    mode = "story"
    title_seen = False
    block: list[str] = []
    block_line_pages: list[int] = []
    vocab_text: list[tuple[str, int]] = []
    raw_lines: list[tuple[str, bool, int]] = []  # line, paragraph boundary, zero-based page index
    for page_index, page in enumerate(pages):
        for raw in page.splitlines():
            if not raw.strip() or _PAGE_ONLY.match(raw):
                if raw_lines and not raw.strip():
                    raw_lines.append(("", True, page_index))
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            text = raw.strip()
            heading = squash(re.sub(r"^[\s0-9०-९.)]+", "", text))
            if page_index == 0 and not title_seen and want and heading.startswith(want) and len(heading) <= len(want) + 6:
                title_seen = True
                result.title_page = page_index
                continue  # the chapter title
            if _marker(text, _VOCAB):
                mode = "vocab"
                continue
            if set(re.findall(r"[\u0900-\u097f]+", text)) <= _INSTRUCTIONS:
                continue  # "ऐका. म्हणा. वाचा." and similar instructions
            if _marker(text, _THINK):
                mode = "think"
                continue
            if mode == "think" and _QUESTION.match(text):
                question = clean_line(_QUESTION_NUMBER.sub("", text))
                if question and len(question) <= MAX_LINE:
                    result.questions.append(question)
                continue
            if _marker(text, _STOP) or _QUESTION.match(text):
                mode = "stop"
                continue
            if mode == "vocab":
                vocab_text.append((text, page_index))
                continue
            if mode != "story":
                continue
            author = re.match(r"^[-–]\s*(\S.{1,60})$", text)
            if author and len(author.group(1).split()) <= 6:
                result.author = clean_line(author.group(1))
                result.author_page = page_index
                continue
            raw_lines.append((text, indent >= 3, page_index))
    # paragraphs
    block_pages: set[int] = set()
    for text, new, page_index in raw_lines:
        if not text:
            if block:
                result.paragraphs.append(block)
                result.paragraph_pages.append(sorted(block_pages))
                result.paragraph_line_pages.append(block_line_pages)
                block = []
                block_line_pages = []
                block_pages = set()
            continue
        line = clean_line(text)
        if not line:
            continue
        if poem:
            block.append(line)
            block_line_pages.append(page_index)
            block_pages.add(page_index)
            continue
        if new and block and re.search(r"[.?!।]$", block[-1]):
            result.paragraphs.append(block)
            result.paragraph_pages.append(sorted(block_pages))
            result.paragraph_line_pages.append(block_line_pages)
            block = []
            block_line_pages = []
            block_pages = set()
        if block and block[-1].endswith(("-", "–")):
            block[-1] = block[-1][:-1] + line
        else:
            block.append(line)
            block_line_pages.append(page_index)
        block_pages.add(page_index)
    if block:
        result.paragraphs.append(block)
        result.paragraph_pages.append(sorted(block_pages))
        result.paragraph_line_pages.append(block_line_pages)
    if not poem:
        split_paragraphs = [
            ([s for s in _SENTENCE.split(" ".join(p)) if s.strip()], pages)
            for p, pages in zip(result.paragraphs, result.paragraph_pages, strict=False)
        ]
        result.paragraphs = [paragraph for paragraph, _ in split_paragraphs if paragraph]
        result.paragraph_pages = [pages for paragraph, pages in split_paragraphs if paragraph]
    joined_parts: list[str] = []
    page_ranges: list[tuple[int, int, int]] = []
    for raw, page_index in vocab_text:
        if joined_parts:
            joined_parts.append(" ")
        start = sum(len(part) for part in joined_parts)
        joined_parts.append(raw)
        page_ranges.append((start, start + len(raw), page_index))
    joined = "".join(joined_parts)
    for match in _WORD_MEANING.finditer(joined):
        word, meaning = match.groups()
        word, meaning = clean_line(word), clean_line(meaning)
        if word and meaning and len(word.split()) <= 4 and (word, meaning) not in result.words:
            result.words.append((word, meaning + "."))
            resolved_page_index = next(
                (page for start, end, page in page_ranges if start <= match.start() < end), None
            )
            result.word_pages.append(resolved_page_index)
    return result


def _split_long(sentence: str) -> list[str]:
    if len(sentence) <= MAX_LINE:
        return [sentence]
    parts, current = [], ""
    for piece in re.split(r"(?<=[,;])\s+", sentence):
        if current and len(current) + 1 + len(piece) > MAX_LINE:
            parts.append(current)
            current = piece
        else:
            current = (current + " " + piece).strip()
    if current:
        parts.append(current)
    out = []
    for part in parts:
        while len(part) > MAX_LINE:
            cut = part.rfind(" ", 0, MAX_LINE)
            cut = cut if cut > 20 else MAX_LINE
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        out.append(part)
    return [p for p in out if p]


def slide_bodies(text: ChapterText) -> list[list[str]]:
    """Prose: sentences packed into slides across paragraphs (a sentence is never split over two slides).
    Poems: stanzas, at most four lines per slide."""
    slides: list[list[str]] = []
    current: list[str] = []
    for paragraph in text.paragraphs:
        units = [[line] for line in paragraph] if text.poem else [_split_long(item) for item in paragraph]
        for unit in units:
            if current and (len(current) + len(unit) > MAX_LINES
                            or sum(map(len, current)) + sum(map(len, unit)) > MAX_SLIDE_CHARS):
                slides.append(current)
                current = []
            current.extend(unit)
        if text.poem and current:
            slides.append(current)
            current = []
    if current:
        slides.append(current)
    return slides


def estimate_seconds(lines: list[str]) -> float:
    return sum(len(line) * 0.056 + 0.7 for line in lines)


def _word_seconds(word: str, meaning: str) -> float:
    return estimate_seconds([f"{word} {meaning}"]) + 1.2


def records_for(text: ChapterText, series: Series) -> tuple[list[dict[str, Any]], bool]:
    """Template records (reading + vocabulary) and whether the chapter had to be shortened to fit one video."""
    lang = series.language if series.language in ("mr", "en") else "mr"
    mr = lang == "mr"
    say = spell_digits if mr else (lambda s: s)
    qa = series.style().get("qa", {})
    budget = float(qa.get("duration_max", 420)) * 0.85 - HOOK_AND_RECAP_SECONDS
    shortest = float(qa.get("duration_min", 180)) - HOOK_AND_RECAP_SECONDS
    bodies = slide_bodies(text)
    if text.author and bodies:
        bodies[-1] = [*bodies[-1], ("लेखक: " if mr else "Author: ") + text.author] if len(bodies[-1]) < MAX_LINES \
            else bodies[-1]
    words = text.words[:MAX_WORDS]
    word_time = sum(_word_seconds(w, m) for w, m in words)
    kept: list[list[str]] = []
    used = word_time
    shortened = False
    for body in bodies:
        cost = estimate_seconds(body) + 1.5
        if kept and used + cost > budget:
            shortened = True
            break
        kept.append(body)
        used += cost
    questions = text.questions[:MAX_QUESTIONS]
    if shortened or used + estimate_seconds(questions) + 1.5 > budget:
        questions = []
    else:
        used += estimate_seconds(questions) + 1.5 if questions else 0
    # A short poem is said a second time ("पुन्हा म्हणू या"), the way it is taught in class.
    repeat = text.poem and not shortened and used < shortest and used + sum(
        estimate_seconds(b) + 1.5 for b in kept) <= budget
    label = ("कविता" if text.poem else "पाठ") if mr else ("Poem" if text.poem else "Lesson")
    part = "भाग" if mr else "Part"
    records: list[dict[str, Any]] = []
    for index, body in enumerate(kept, 1):
        heading = label if len(kept) == 1 else f"{label} — {part} {number_words(index) if mr else index}"
        records.append({"kind": "reading", "id": f"part-{index:02d}", "heading": say(heading),
                        "body": [say(line) for line in body], "language": lang})
    if repeat:
        again = "पुन्हा म्हणू या" if mr else "Say it again"
        for index, body in enumerate(kept, 1):
            heading = again if len(kept) == 1 else f"{again} — {part} {number_words(index) if mr else index}"
            records.append({"kind": "reading", "id": f"again-{index:02d}", "heading": say(heading),
                            "body": [say(line) for line in body], "language": lang})
    if questions:
        records.append({"kind": "reading", "id": "think-01", "heading": say("विचार करू या" if mr else "Think about it"),
                        "body": [say(q) for q in questions], "language": lang})
    for index, (word, meaning) in enumerate(words, 1):
        records.append({"kind": "vocabulary", "id": f"word-{index:02d}", "word": say(word), "meaning": say(meaning),
                        "language": lang})
    return records, shortened


# ---------------------------------------------------------------- 4. build
def build_template(series: Series, episode: str) -> dict[str, Any]:
    """Write templates/<episode>.json from the textbook. Returns the status saved for the lesson card."""
    from vlp.dashboard.series_setup import OCR_LANGS

    target = template_path(series, episode)
    if target.exists():
        status = read_status(series, episode) or {}
        info = {k: status[k] for k in ("chapter", "pages", "book", "method") if k in status}
        write_status(series, episode, "kept", **info,
                     message="A template file already exists, so it was used and not changed.")
        return read_status(series, episode) or {}
    write_status(series, episode, "finding")
    try:
        book, path, chapter = find_chapter(series, episode)
        write_status(series, episode, "reading", chapter=title_core(chapter.title), pages=chapter.pages,
                     book=book["label"])
        lang = OCR_LANGS.get(series.language, "eng")
        pages, method = read_pages(path, chapter, lang)
        text = clean_chapter(pages, chapter.title)
        records, shortened = records_for(text, series)
        if not any(r["kind"] == "reading" for r in records):
            raise TextbookLessonError("TEXTBOOK_UNREADABLE", f"No readable text was found on pages {chapter.pages} "
                                      f"of the {book['label']} book.")
        target.parent.mkdir(parents=True, exist_ok=True)
        source = source_text_path(series, episode)
        header = [f"Book: {book['label']} ({path.name})", f"Chapter: {chapter.title}",
                  *([f"Author: {text.author}"] if text.author else []),
                  f"Pages: {chapter.pages} (PDF pages {chapter.pdf_start}–{chapter.pdf_end}), read from the {method}",
                  "Built by fixed rules from the textbook. Check it against the book.", ""]
        body = ["== Lesson text ==", *("\n".join(p) + "\n" for p in text.paragraphs)]
        if text.words:
            body += ["== Words ==", *(f"{w} - {m}" for w, m in text.words), ""]
        if text.questions:
            body += ["== Questions from the book (no answers) ==", *text.questions, ""]
        body += ["== Text as read from the pages ==", *pages]
        tmp = source.with_suffix(".tmp")
        tmp.write_text("\n".join(header + body), encoding="utf-8")
        os.replace(tmp, source)
        with target.open("x", encoding="utf-8") as handle:  # never replaces a template made in the meantime
            json.dump(records, handle, ensure_ascii=False, indent=1)
        note = "The chapter is long, so this video covers its first part." if shortened else None
        write_status(series, episode, "ready", chapter=title_core(chapter.title), pages=chapter.pages,
                     book=book["label"], method=method, shortened=shortened, message=note,
                     slides=len(records), words=len(text.words))
    except TextbookLessonError as exc:
        write_status(series, episode, "failed", code=exc.code, message=exc.message,
                     **{k: v for k, v in (read_status(series, episode) or {}).items()
                        if k in ("chapter", "pages", "book")})
        raise
    except FileExistsError:
        write_status(series, episode, "kept", message="A template file was added meanwhile, so it was kept.")
    except (TextbookError, OSError) as exc:
        message = str(exc) if isinstance(exc, TextbookError) else "The textbook could not be read."
        write_status(series, episode, "failed", code="TEXTBOOK_UNREADABLE", message=message)
        raise TextbookLessonError("TEXTBOOK_UNREADABLE", message) from exc
    return read_status(series, episode) or {}
