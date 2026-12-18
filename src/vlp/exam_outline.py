"""Exam-prep lesson outlines from a textbook chapter, by fixed rules. No AI.

Input: the chapter's pages (text per PDF page), the exam profile, the subject profile, and verified questions
(official past questions whose answer is in an official answer key). Output: ordered sections and slides in the
shared structure Hook, Key points, Words and meanings, Poem notes (poems only), How it's asked, Practice MCQs,
Quick revision. A section with nothing real to show is left out, never filled.

Rules: at most 25 visible words per slide, one idea per slide, no copied paragraphs, no cut-off sentences.
Every item records where it came from (PDF page, printed page, paragraph or stanza). Content that cannot be
extracted becomes a warning. MCQs come only from verified answer keys matched to the chapter, or from the book's
own word list (word -> meaning exactly as printed). The same input always gives the same output.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from vlp import answer_keys
from vlp.exam_profiles import (
    QUESTION_TYPE_TITLES_MR,
    SECTION_TITLES,
    SECTION_TITLES_MR,
    ExamProfile,
    SubjectProfile,
    sections_for,
)
from vlp.marathi_numbers import number_words
from vlp.textbook import squash
from vlp.textbook_lesson import ChapterText, clean_chapter

MAX_WORDS = 25
MAX_KEY_POINTS = 6
MAX_KEY_POINT_WORDS = 12
MAX_MCQS = 6
MAX_EXAM_MCQS = 2
POEM_TITLE = re.compile(r"\((कविता|प्रार्थना|गीत|अभंग)\)")
_REFRAIN = re.compile(r"॥\s*(ध्रु|धृ)\.?\s*॥")
_STANZA_END = re.compile(r"॥\s*[०-९0-9]+\s*॥")
_SENT_END = re.compile(r"[.?!।]$")
_INSTRUCTION_PREFIX = re.compile(r"^(?:(?:ऐका|म्हणा|वाचा|गा|पाहा)[.\s]*)+")
_TOKEN = re.compile(r"[\u0900-\u097fA-Za-z]+")
LABELS = {
    "mr": {"hook_poem": "आजची कविता", "hook_story": "आजचा पाठ", "poet": "कवी", "writer": "लेखक",
           "word_q": "'{word}' या शब्दाचा अर्थ काय?", "exam_q": "परीक्षेत आलेला प्रश्न",
           "arithmetic_q": "गणना करा: {expression}"},
    "en": {"hook_poem": "Today's poem", "hook_story": "Today's lesson", "poet": "Poet", "writer": "Author",
           "word_q": "What does '{word}' mean?", "exam_q": "Question from the exam",
           "arithmetic_q": "Calculate: {expression}"},
}
_ARITHMETIC_EXPRESSION = re.compile(
    r"(?<![\d०-९])(?P<left>[\d०-९]+)\s*(?P<op>[+＋\-−×÷])\s*"
    r"(?P<right>[\d०-९]+)\s*=\s*(?P<answer>[\d०-९]+|\?)"
)
LANGUAGE_ALIASES = {"mr": "mr", "marathi": "mr", "en": "en", "english": "en"}


@dataclass
class Source:
    pdf_page: int | None = None
    printed_page: int | None = None
    paragraph: int | None = None
    stanza: int | None = None
    note: str | None = None
    document_id: str | None = None
    source_path: str | None = None
    checksum: str | None = None
    content_checksum: str | None = None
    source_url: str | None = None
    related_urls: list[str] = field(default_factory=list)
    exact_anchor: str | None = None
    content_type: str | None = None
    extraction_method: str | None = None
    verification_status: str = "source_text"
    derived_from: list[str] = field(default_factory=list)
    pdf_pages: list[int] = field(default_factory=list)


@dataclass
class CoverageReport:
    """Coverage counts prose paragraphs or poem stanzas as structural units."""

    total_paragraphs: int
    paragraphs_represented: int
    important_anchors_represented: int
    important_anchors_not_represented: list[str]
    beginning_covered: bool
    middle_covered: bool
    ending_covered: bool
    exercise_references: list[str]
    extraction_warnings: list[str]
    structural_only: bool = True


@dataclass
class Item:
    id: str
    lines: list[str]
    source: Source
    heading: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    slide_id: str | None = None
    narration: list[str] = field(default_factory=list)

    def words(self) -> int:
        return visible_words([self.heading or "", *self.lines])


@dataclass
class Section:
    id: str
    title: str
    items: list[Item]


@dataclass
class Chapter:
    lesson_id: str
    title: str
    pages: list[tuple[int, str]]  # (1-based PDF page, text)
    printed_offset: int | None = None  # printed page = pdf page - offset
    language: str = "mr"
    source_document_id: str | None = None
    source_path: str | None = None
    extraction_method: str = "text layer"
    source_checksum: str | None = None


@dataclass
class VerifiedQuestion:
    key: str
    q: int
    prompt: str
    options: list[str]
    answer: list[int]  # accepted options, 1-based
    source: str
    type: str | None = None
    question_source: str | None = None


@dataclass
class Outline:
    lesson_id: str
    exam_profile: str
    subject_profile: str
    poem: bool
    sections: list[Section]
    warnings: list[str]
    coverage: CoverageReport | None = None
    schema_version: int = 1
    title: str = ""
    language: str = "mr"
    learning_objectives: list[str] = field(default_factory=list)

    @property
    def slide_count(self) -> int:
        return sum(len(s.items) for s in self.sections)

    def to_json(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "lesson_id": self.lesson_id, "title": self.title,
                "language": self.language, "learning_objectives": list(self.learning_objectives),
                "exam_profile": self.exam_profile, "subject_profile": self.subject_profile,
                "poem": self.poem, "sections": [asdict(s) for s in self.sections], "warnings": list(self.warnings),
                "coverage": asdict(self.coverage) if self.coverage else None}


def visible_words(lines: list[str]) -> int:
    return sum(len(line.split()) for line in lines)


def is_poem(title: str, subject: SubjectProfile | None = None) -> bool:
    if subject is not None and subject.poem_detection == "never":
        return False
    return bool(POEM_TITLE.search(unicodedata.normalize("NFC", title)))


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", " ".join(text.split()))


def _content_id(lesson_id: str, section_id: str, text: str) -> str:
    digest = hashlib.sha256(_norm(text).encode("utf-8")).hexdigest()[:12]
    return f"{lesson_id}:{section_id}:{digest}"


def load_verified_questions(exam: ExamProfile, sources_root: Any) -> tuple[list[VerifiedQuestion], list[str]]:
    """Past questions listed in the exam profile, each checked against its official answer key. Unverified ones are dropped."""
    out: list[VerifiedQuestion] = []
    warnings: list[str] = []
    for group in exam.verified_questions():
        ref = str(group.get("key", ""))
        try:
            key = answer_keys.load_key(sources_root, ref)
        except (answer_keys.AnswerKeyError, ValueError, OSError):
            key = None
        for item in group.get("items") or []:
            q = item.get("q")
            options = [_norm(str(o)) for o in item.get("options") or []]
            normalized_options = [option.casefold() for option in options]
            if len(normalized_options) != len(set(normalized_options)):
                warnings.append(f"Past question {ref} Q{q} has duplicate options, so it is not used.")
                continue
            ok = answer_keys.accepted(key["answers"], q) if key else None
            if not ok or any(not 1 <= a <= len(options) for a in ok):
                warnings.append(f"Past question {ref} Q{q} has no verified official answer, so it is not used.")
                continue
            out.append(VerifiedQuestion(ref, int(q), _norm(str(item["prompt"])), options, sorted(ok),
                                        str(key.get("source", "")) if key else "", item.get("type"),
                                        str(group.get("questions_source", "")) or None))
    return out, warnings


def _source(
    chapter: Chapter,
    pdf_page: int | None,
    index: int | None,
    poem: bool,
    note: str | None = None,
    pdf_pages: list[int] | None = None,
) -> Source:
    printed = pdf_page - chapter.printed_offset if pdf_page is not None and chapter.printed_offset is not None else None
    raw = "\n".join(text for _, text in chapter.pages)
    checksum = hashlib.sha256(raw.encode("utf-8")).hexdigest() if raw else None
    document_id = chapter.source_document_id
    return Source(pdf_page, printed, None if poem else index, index if poem else None, note,
                  document_id=document_id, source_path=chapter.source_path, checksum=chapter.source_checksum,
                  content_checksum=checksum, content_type="poem" if poem else "text",
                  extraction_method=chapter.extraction_method, pdf_pages=pdf_pages or
                  ([pdf_page] if pdf_page is not None else []))


def _safe_clauses(text: str, max_words: int = MAX_WORDS) -> list[str]:
    """Split on sentence and clear clause boundaries; never cut a word or fixed character range."""
    parts = re.split(r"(?:[.!?।;]|(?:\sऔर\s)|(?:\sपण\s)|(?:\sम्हणून\s)|(?:\sत्यामुळे\s))", _norm(text))
    clauses = []
    for part in parts:
        clause = _norm(part)
        if clause and len(clause.split()) <= max_words:
            clauses.append(clause)
    if clauses:
        return clauses
    return []


def _key_point_candidates(
    text: ChapterText,
    units: list[str],
    poem: bool,
    markers: list[str],
    poem_leads: list[str] | None = None,
) -> tuple[list[tuple[int, str]], list[str], CoverageReport]:
    candidates: list[tuple[int, str]] = []
    extraction_warnings: list[str] = []
    if poem:
        for i, unit in enumerate(poem_leads if poem_leads is not None else units):
            candidate = _norm(unit)
            if len(candidate.split()) > MAX_WORDS:
                candidate = next(iter(_safe_clauses(candidate, MAX_WORDS)), "")
            if candidate:
                candidates.append((i, candidate))
            else:
                extraction_warnings.append(f"Stanza {i + 1} has no reliable short line to use as a key point.")
        important_candidates: list[tuple[int, str, str]] = []
    else:
        total = len(text.paragraphs)
        positions = sorted(set([0, total // 2, total - 1])) if total else []
        for i in positions:
            if i >= len(text.paragraphs):
                continue
            sentences = [s.strip() for block in text.paragraphs[i:i + 1] for s in block if s.strip()]
            for sentence in sentences:
                if len(sentence.split()) <= MAX_KEY_POINT_WORDS:
                    candidate = sentence
                else:
                    clauses = _safe_clauses(sentence, MAX_KEY_POINT_WORDS)
                    candidate = clauses[0] if clauses else ""
                if candidate and candidate not in [c for _, c in candidates]:
                    candidates.append((i, candidate))
                    break
            if not any(candidate_paragraph == i for candidate_paragraph, _ in candidates):
                extraction_warnings.append(f"Paragraph {i + 1} has no reliable shortening at a safe boundary.")

        marker_keys = [(marker, squash(marker)) for marker in markers if squash(marker)]
        important_candidates = []
        for i, paragraph in enumerate(text.paragraphs):
            for sentence in paragraph:
                sentence = _norm(sentence)
                clauses = [sentence] if len(sentence.split()) <= MAX_KEY_POINT_WORDS else _safe_clauses(
                    sentence, MAX_KEY_POINT_WORDS
                )
                for clause in clauses:
                    hits = [marker for marker, key in marker_keys if key in squash(clause)]
                    if hits:
                        anchor = f"paragraph-{i + 1}: {', '.join(hits)}"
                        important_candidates.append((i, clause, anchor))
        if markers and not important_candidates:
            extraction_warnings.append("No configured important-event marker matched the available prose.")

        already_selected = {candidate for _, candidate in candidates}
        marked = [
            item for item in important_candidates
            if item[1] not in already_selected
        ]
        available = max(0, MAX_KEY_POINTS - len(candidates))
        if len(marked) > available:
            if available <= 1:
                marked = marked[:available]
            else:
                last = len(marked) - 1
                picks = sorted({round(k * last / (available - 1)) for k in range(available)})
                marked = [marked[index] for index in picks]
        candidates.extend((paragraph, candidate) for paragraph, candidate, _ in marked)

    candidates = candidates[:MAX_KEY_POINTS]
    represented_paragraphs = {paragraph for paragraph, _ in candidates}
    represented = len(represented_paragraphs)
    if poem:
        beginning = 0 in represented_paragraphs
        middle = len(units) // 2 in represented_paragraphs if units else False
        ending = (len(units) - 1) in represented_paragraphs if units else False
    else:
        beginning = 0 in represented_paragraphs
        middle = bool(len(text.paragraphs) and len(text.paragraphs) // 2 in represented_paragraphs)
        ending = bool(text.paragraphs and len(text.paragraphs) - 1 in represented_paragraphs)
    selected_text = {candidate for _, candidate in candidates}
    important_represented = sum(candidate in selected_text for _, candidate, _ in important_candidates)
    missing_anchors = [
        anchor for _, candidate, anchor in important_candidates if candidate not in selected_text
    ]
    coverage = CoverageReport(
        total_paragraphs=len(units) if poem else len(text.paragraphs),
        paragraphs_represented=represented,
        important_anchors_represented=important_represented,
        important_anchors_not_represented=missing_anchors,
        beginning_covered=beginning,
        middle_covered=middle,
        ending_covered=ending,
        exercise_references=text.questions,
        extraction_warnings=extraction_warnings,
        structural_only=True,
    )
    return candidates, extraction_warnings, coverage


def _split_stanzas_with_pages(
    lines: list[tuple[str, list[int]]],
) -> list[tuple[list[str], list[int]]]:
    stanzas: list[tuple[list[str], list[int]]] = []
    current: list[str] = []
    current_pages: set[int] = set()
    for line, pages in lines:
        current.append(line)
        current_pages.update(pages)
        if _REFRAIN.search(line) or _STANZA_END.search(line):
            stanzas.append((current, sorted(current_pages)))
            current, current_pages = [], set()
    if current:
        if stanzas and not _STANZA_END.search(current[-1]) and not _REFRAIN.search(current[-1]):
            stanzas[-1][0].extend(current)
            stanzas[-1][1].extend(page for page in sorted(current_pages) if page not in stanzas[-1][1])
        else:
            stanzas.append((current, sorted(current_pages)))
    return stanzas


def _title_text(title: str) -> str:
    return " ".join(re.sub(r"^[\s0-9०-९.]+", "", POEM_TITLE.sub("", title)).split())


def _vocab_page(chapter: Chapter) -> int | None:
    for n, t in chapter.pages:
        if any(k in squash(t) for k in (squash("शब्द शिकू"), squash("शब्दार्थ"))):
            return n
    return None


def _matches(v: VerifiedQuestion, chapter_words: set[str], words: list[tuple[str, str]]) -> bool:
    """A past question belongs to this chapter when it quotes the chapter or one of its listed words."""
    vocab = {squash(w) for w, _ in words}
    tokens = _TOKEN.findall(v.prompt + " " + " ".join(v.options))
    hits = sum(1 for t in tokens if t in chapter_words and len(t) >= 4)
    return hits >= 3 or any(squash(t) in vocab for t in tokens)


def _arithmetic_mcqs(chapter: Chapter, lang: str) -> tuple[list[Item], list[str]]:
    digits = str.maketrans("०१२३४५६७८९", "0123456789")
    operations: dict[str, tuple[Any, str, str]] = {
        "+": (lambda a, b: a + b, "अधिक", "plus"),
        "＋": (lambda a, b: a + b, "अधिक", "plus"),
        "-": (lambda a, b: a - b, "वजा", "minus"),
        "−": (lambda a, b: a - b, "वजा", "minus"),
        "×": (lambda a, b: a * b, "गुणिले", "times"),
        "÷": (lambda a, b: (a // b if b and a % b == 0 else None), "भागिले", "divided by"),
    }
    found: list[Item] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for pdf_page, page_text in chapter.pages:
        for match in _ARITHMETIC_EXPRESSION.finditer(page_text):
            anchor = match.group(0)
            if anchor in seen:
                continue
            seen.add(anchor)
            left = int(match.group("left").translate(digits))
            right = int(match.group("right").translate(digits))
            operation = operations[match.group("op")]
            answer = operation[0](left, right)
            if answer is None or answer < 0:
                warnings.append(f"Arithmetic expression '{anchor}' is not supported as a non-negative integer question.")
                continue
            given = match.group("answer")
            if given != "?" and int(given.translate(digits)) != answer:
                warnings.append(f"Arithmetic expression '{anchor}' has a result that conflicts with calculation.")
                continue
            candidates = [answer - 1, answer + 1, answer - 2, answer + 2, answer + 3, answer + 4]
            distractors: list[int] = []
            for candidate in candidates:
                if candidate >= 0 and candidate != answer and candidate not in distractors:
                    distractors.append(candidate)
                if len(distractors) == 3:
                    break
            if len(distractors) < 3:
                warnings.append(f"Arithmetic expression '{anchor}' has too few distinct distractors.")
                continue
            options = [str(value) for value in distractors]
            answer_position = len(found) % 4
            options.insert(answer_position, str(answer))
            expression = f"{match.group('left')} {match.group('op')} {match.group('right')}"
            prompt = LABELS[lang]["arithmetic_q"].format(expression=expression)
            lines = [prompt, *[f"({index}) {option}" for index, option in enumerate(options, 1)]]
            if visible_words(lines) > MAX_WORDS:
                warnings.append(f"Arithmetic expression '{anchor}' exceeds the visible-word limit.")
                continue
            page_source = Source(
                pdf_page=pdf_page,
                printed_page=pdf_page - chapter.printed_offset if chapter.printed_offset is not None else None,
                note="textbook arithmetic expression",
                document_id=chapter.source_document_id,
                source_path=chapter.source_path,
                checksum=chapter.source_checksum,
                content_type="arithmetic",
                extraction_method=chapter.extraction_method,
                verification_status="programmatically_verified",
                exact_anchor=anchor,
                content_checksum=hashlib.sha256(page_text.encode("utf-8")).hexdigest(),
                pdf_pages=[pdf_page],
            )
            spoken_question = prompt
            if lang == "mr":
                spoken_question = (
                    f"गणना करा: {number_words(left)} {operation[1]} {number_words(right)}."
                )
            found.append(Item(
                "", lines, page_source, None,
                {"answer": [answer_position + 1], "answer_text": [str(answer)],
                 "answer_say": [number_words(answer) if lang == "mr" else str(answer)],
                 "origin": "deterministic arithmetic", "derived_from": [
                     _content_id(chapter.lesson_id, "textbook-arithmetic", anchor)
                 ]},
                narration=[spoken_question],
            ))
    return found, warnings


def build_outline(chapter: Chapter, exam: ExamProfile, subject: SubjectProfile, subject_name: str,
                  verified: list[VerifiedQuestion] | None = None, extra_warnings: list[str] | None = None) -> Outline:
    lang = LANGUAGE_ALIASES.get(chapter.language.casefold(), "en")
    lab = LABELS[lang]
    warnings: list[str] = list(extra_warnings or [])
    if chapter.language.casefold() not in LANGUAGE_ALIASES:
        warnings.append(f"No verified student-facing translations are available for language '{chapter.language}'.")
    if chapter.source_path and not chapter.source_checksum:
        source_file = Path(chapter.source_path)
        if source_file.is_file():
            try:
                chapter.source_checksum = hashlib.sha256(source_file.read_bytes()).hexdigest()
            except OSError as exc:
                warnings.append(f"Could not checksum source document '{chapter.source_path}': {exc}.")
        else:
            warnings.append(f"Source document path '{chapter.source_path}' is unavailable for checksum verification.")
    text: ChapterText = clean_chapter([t for _, t in chapter.pages], chapter.title)
    poem = is_poem(chapter.title, subject)
    author_label = lab["poet"] if poem else lab["writer"]
    allowed = sections_for(exam, subject, subject_name)
    if not allowed:
        warnings.append(f"The exam profile lists no lesson sections for {subject_name}.")
    title = _title_text(chapter.title)
    first_page = chapter.pages[0][0] if chapter.pages else None

    if poem:
        flat: list[tuple[str, list[int]]] = []
        for paragraph_index, block in enumerate(text.paragraphs):
            page_indexes = (text.paragraph_pages[paragraph_index]
                            if paragraph_index < len(text.paragraph_pages) else [])
            flat.extend(
                (cleaned, page_indexes)
                for line in block
                if (cleaned := _INSTRUCTION_PREFIX.sub("", line).strip())
            )
        stanza_records = _split_stanzas_with_pages(flat)
        if (len(stanza_records) == 1 and len(stanza_records[0][0]) >= 4
                and len(stanza_records[0][0]) % 2 == 0):
            lines, page_indexes = stanza_records[0]
            stanza_records = [
                (lines[i:i + 2], list(page_indexes))
                for i in range(0, len(lines), 2)
            ]
        stanzas = [lines for lines, _ in stanza_records]
        units = [" ".join(stanza) for stanza in stanzas]
        unit_source_pages = [
            [chapter.pages[page_index][0] for page_index in page_indexes if page_index < len(chapter.pages)]
            for _, page_indexes in stanza_records
        ]
    else:
        stanzas = []
        units = [" ".join(p) for p in text.paragraphs]
        unit_source_pages = []
        for i in range(len(units)):
            page_indexes = text.paragraph_pages[i] if i < len(text.paragraph_pages) else []
            unit_source_pages.append([
                chapter.pages[page_index][0] for page_index in page_indexes if page_index < len(chapter.pages)
            ])
    unit_pages = [pages[0] if pages else None for pages in unit_source_pages]
    if not units:
        warnings.append("No chapter text could be read from the textbook pages.")

    sections: list[Section] = []

    def fits(lines: list[str], heading: str | None = None) -> bool:
        return visible_words([heading or "", *lines]) <= MAX_WORDS

    def add(section_id: str, items: list[Item]) -> None:
        items = [i for i in items if fits(i.lines, i.heading)]
        if section_id in allowed and items:
            for n, item in enumerate(items, 1):
                item.id = f"{chapter.lesson_id}-{section_id.replace('_', '-')}-{n:02d}"
                content_id = _content_id(
                    chapter.lesson_id, section_id, "\n".join([item.heading or "", *item.lines])
                )
                item.extra.setdefault("content_id", content_id)
                item.slide_id = content_id
                if not item.narration:
                    item.narration = list(item.lines)
            sections.append(Section(section_id, section_title(section_id), items))

    def section_title(section_id: str) -> str:
        return SECTION_TITLES_MR[section_id] if lang == "mr" else SECTION_TITLES[section_id]

    # Hook
    if title:
        lines = [title] + ([f"{author_label}: {text.author}"] if text.author else [])
        source = _source(chapter, first_page, None, poem, "chapter title")
        source.exact_anchor = title
        add("hook", [Item("", lines, source,
                          lab["hook_poem"] if poem else lab["hook_story"])])

    # Key points: beginning/middle/ending anchors, with safe clause boundaries for long source text.
    points: list[Item] = []
    candidates, skipped_warnings, coverage = _key_point_candidates(
        text, units, poem, subject.key_point_markers,
        [stanza[0] for stanza in stanzas if stanza] if poem else None,
    )
    for warning in skipped_warnings:
        warnings.append(warning)
    for i, candidate in candidates:
        source = _source(chapter, unit_pages[i], i + 1, poem, pdf_pages=unit_source_pages[i])
        source.exact_anchor = candidate
        points.append(Item("", [candidate], source))
    if "key_points" in allowed and not points and units:
        warnings.append("No short complete sentence or line could be picked as a key point without cutting text.")
    add("key_points", points)

    # Words and meanings: only the book's own word list.
    words = [(_norm(w), _norm(m)) for w, m in text.words] if subject.vocabulary == "book_word_list" else []
    vocab_page = _vocab_page(chapter) if words else None
    word_items: list[Item] = []
    heading = "शब्द आणि अर्थ" if lang == "mr" else "Words and meanings"
    vocab_budget = min(subject.vocabulary_max_words, MAX_WORDS) - visible_words([heading])
    grouped_entries: list[tuple[str, Source, str]] = []
    vocab_entry_ids_by_index: list[str] = []

    def flush_vocab_group() -> None:
        if not grouped_entries:
            return
        group_sources = [source for _, source, _ in grouped_entries]
        word_items.append(Item(
            "", [entry for entry, _, _ in grouped_entries], group_sources[0], heading,
            {"sources": [asdict(source) for source in group_sources],
             "entry_ids": [entry_id for _, _, entry_id in grouped_entries]},
        ))
        grouped_entries.clear()

    for word_index, (word, meaning) in enumerate(words):
        entry = f"{word} – {meaning}"
        page_index = text.word_pages[word_index] if word_index < len(text.word_pages) else None
        word_page = chapter.pages[page_index][0] if page_index is not None and page_index < len(chapter.pages) else vocab_page
        source = _source(chapter, word_page, None, poem, "book's word list")
        source.exact_anchor = entry
        entry_id = _content_id(chapter.lesson_id, "textbook-vocabulary", entry)
        vocab_entry_ids_by_index.append(entry_id)
        entry_words = len(entry.split())
        is_long_definition = len(meaning.split()) > subject.long_definition_words
        if entry_words > vocab_budget:
            flush_vocab_group()
            prefix = f"{word} –".split()
            meaning_words = meaning.split()
            definition_budget = vocab_budget - len(prefix)
            if definition_budget < 1:
                warnings.append(f"Vocabulary entry '{word}' cannot fit the configured visible-word limit.")
                continue
            chunks = [" ".join([*prefix, *meaning_words[:definition_budget]])]
            remaining = meaning_words[definition_budget:]
            chunks.extend(" ".join(remaining[i:i + vocab_budget]) for i in range(0, len(remaining), vocab_budget))
            for part, chunk in enumerate(chunks, 1):
                part_source = _source(chapter, word_page, None, poem, "book's word list")
                part_source.exact_anchor = entry
                word_items.append(Item(
                    "", [chunk], part_source, heading,
                    {"sources": [asdict(part_source)], "entry_ids": [entry_id],
                     "part": part, "parts": len(chunks)},
                ))
            warnings.append(f"Vocabulary definition for '{word}' was split across slides to preserve all source text.")
            continue
        group_word_count = sum(len(item.split()) for item, _, _ in grouped_entries)
        if (len(grouped_entries) >= subject.vocabulary_max_entries
                or group_word_count + entry_words > vocab_budget
                or (is_long_definition and grouped_entries)):
            flush_vocab_group()
        grouped_entries.append((entry, source, entry_id))
        if is_long_definition:
            flush_vocab_group()
    flush_vocab_group()
    if "words_and_meanings" in allowed and units and not word_items:
        warnings.append("The book gives no word list for this chapter, so 'Words and meanings' is left out.")
    add("words_and_meanings", word_items)

    # Poem notes
    if poem:
        notes: list[Item] = []
        src = _source(chapter, first_page, None, poem, "whole poem")
        if text.author:
            notes.append(Item("", [f"{author_label}: {text.author}"], src))
        if stanzas:
            numbered = sum(1 for s in stanzas if _STANZA_END.search(s[-1]))
            refrain = next((" ".join(s) for s in stanzas if _REFRAIN.search(s[-1])), None)
            if numbered:
                line = f"कडवी: {numbered}" if lang == "mr" else f"Stanzas: {numbered}"
                if refrain:
                    line += " + ध्रुपद" if lang == "mr" else " + refrain"
                notes.append(Item("", [line], src))
            if refrain:
                notes.append(Item("", [("ध्रुपद: " if lang == "mr" else "Refrain: ") + _norm(refrain)], src))
        if not text.author and not stanzas:
            warnings.append("No source-backed poem explanation could be derived; missing poem information is not invented.")
        if not notes:
            warnings.append("No verified poem explanation is available from the source.")
        add("poem_notes", notes)

    # How it's asked
    how: list[Item] = []
    qtypes = exam.question_types(subject_name)
    chapter_words = set(_TOKEN.findall(" ".join(units)))
    matched = [v for v in (verified or []) if _matches(v, chapter_words, words)]
    if qtypes and qtypes.get("types"):
        labels = []
        for t in qtypes["types"]:
            if lang == "mr":
                label = QUESTION_TYPE_TITLES_MR.get(str(t.get("id", "")))
                if label:
                    labels.append(label)
                else:
                    warnings.append(
                        "No verified Marathi translation is available for examination type "
                        f"'{t.get('id', 'unknown')}'."
                    )
            else:
                label = str(t.get("label", ""))
                if label:
                    labels.append(label)
        src = Source(note=f"exam profile {exam.id}", source_path=str(exam.path),
                     source_url=str(qtypes.get("source", "")) or None,
                     verification_status="profile_source")
        group: list[str] = []
        heading = "परीक्षेत प्रश्न कसे विचारतात?" if lang == "mr" else "Question types in this exam"
        for label in labels:
            if group and not fits([*group, label], heading):
                how.append(Item("", group, src, heading))
                group = []
            group.append(label)
        if group:
            how.append(Item("", group, src, heading))
    elif "how_its_asked" in allowed:
        warnings.append(f"The exam profile has no verified question types for {subject_name}, so 'How it's asked' shows none.")
    for v in matched:
        how.append(Item(
            "", [f"{lab['exam_q']} {v.q}: {v.prompt}"],
            Source(note="verified official answer key", source_url=v.source,
                   verification_status="answer_key"),
            None, {"question": v.q, "question_ref": {"key": v.key, "q": v.q}},
        ))
    add("how_its_asked", how)

    # Practice MCQs
    mcqs: list[Item] = []
    for v in matched[:MAX_EXAM_MCQS]:
        q_lines = [v.prompt, *[f"({i}) {o}" for i, o in enumerate(v.options, 1)]]
        if not fits(q_lines):
            warnings.append(f"Past question Q{v.q} is longer than {MAX_WORDS} words on one slide, so it is not used.")
            continue
        question_ref = {"key": v.key, "q": v.q}
        mcqs.append(Item(
            "", q_lines,
            Source(note="official past paper with verified answer key", source_url=v.question_source,
                   related_urls=[v.source] if v.source else [],
                   verification_status="answer_key"),
            None,
            {"answer": v.answer, "answer_text": [v.options[a - 1] for a in v.answer],
             "origin": "answer key", "question_ref": question_ref},
        ))
    if "arithmetic" in subject.mcq_templates:
        arithmetic_mcqs, arithmetic_warnings = _arithmetic_mcqs(chapter, lang)
        warnings.extend(arithmetic_warnings)
        for item in arithmetic_mcqs:
            if len(mcqs) >= MAX_MCQS:
                warnings.append("Additional verified arithmetic questions were omitted at the configured slide limit.")
                break
            mcqs.append(item)
    if "word_meaning" in subject.mcq_templates and len(words) >= 4:
        meanings = [m for _, m in words]
        if len(set(squash(m) for m in meanings)) != len(meanings):
            warnings.append("Some word meanings conflict or are equivalent, so ambiguous vocabulary MCQs are rejected.")
        for i, (w, m) in enumerate(words):
            if sum(squash(m) == squash(other) for other in meanings) > 1:
                continue
            if len(mcqs) >= MAX_MCQS:
                break
            distractors: list[str] = []
            for step in range(1, len(words)):
                cand = meanings[(i + step) % len(words)]
                if cand != m and cand not in distractors:
                    distractors.append(cand)
                if len(distractors) == 3:
                    break
            if len(distractors) < 3:
                continue
            pos = i % 4
            options = distractors[:]
            options.insert(pos, m)
            q_lines = [lab["word_q"].format(word=w), *[f"({k}) {o}" for k, o in enumerate(options, 1)]]
            entry_id = _content_id(chapter.lesson_id, "textbook-vocabulary", f"{w} – {m}")
            page_index = text.word_pages[i] if i < len(text.word_pages) else None
            word_page = chapter.pages[page_index][0] if page_index is not None and page_index < len(chapter.pages) else vocab_page
            source = _source(chapter, word_page, None, poem, "book's word list")
            source.exact_anchor = f"{w} – {m}"
            source.derived_from = [entry_id]
            mcqs.append(Item(
                "", q_lines, source, None,
                {"answer": [pos + 1], "answer_text": [m], "origin": "book's word list",
                 "derived_from": [entry_id]},
            ))
    if "practice_mcqs" in allowed and not mcqs:
        if "word_meaning" in subject.mcq_templates:
            warnings.append(
                "No practice MCQ could be made: no verified past question matches this chapter and the book "
                "gives fewer than four usable word meanings."
            )
        elif subject.mcq_templates:
            warnings.append(
                "No source-backed practice MCQs could be made: no matching verified questions or usable "
                "source exercises were found."
            )
        else:
            warnings.append(
                f"No verified practice questions match this chapter, and no supported deterministic "
                f"question generator is configured for {subject.id}."
            )
    add("practice_mcqs", mcqs)

    # Quick revision
    revision: list[Item] = []
    revision_pool: list[tuple[str, str]] = [
        (point.lines[0], str(point.extra["content_id"])) for point in points
        if point.lines and point.extra.get("content_id")
    ]
    revision_pool.extend(
        (note.lines[0], str(note.extra["content_id"]))
        for section in sections if section.id == "poem_notes"
        for note in section.items if note.lines and note.extra.get("content_id")
    )
    revision_pool.extend(
        (f"{word} – {meaning}", vocab_entry_ids_by_index[index])
        for index, (word, meaning) in enumerate(words[:4]) if index < len(vocab_entry_ids_by_index)
    )
    revision_group: list[str] = []
    revision_sources: list[str] = []
    seen_revision: set[str] = set()
    for line, source_id in revision_pool:
        if line in seen_revision:
            continue
        seen_revision.add(line)
        if revision_group and not fits([*revision_group, line]):
            revision.append(Item("", revision_group, Source(note="from the sections above",
                                                           derived_from=revision_sources)))
            revision_group, revision_sources = [], []
        revision_group.append(line)
        revision_sources.append(source_id)
    if revision_group:
        revision.append(Item("", revision_group, Source(note="from the sections above",
                                                       derived_from=revision_sources)))
    add("quick_revision", revision)

    objective_catalog = {
        "key_points": {
            "mr": "स्रोताधारित मुख्य मुद्दे किंवा प्रसंग ओळखणे.",
            "en": "Identify the main source-backed ideas or events.",
        },
        "words_and_meanings": {
            "mr": "पाठ्यपुस्तकात दिलेल्या शब्दांचे अर्थ समजून घेणे.",
            "en": "Understand meanings provided by the textbook.",
        },
        "poem_notes": {
            "mr": "कवितेविषयी स्रोतामध्ये दिलेली माहिती ओळखणे.",
            "en": "Recognize information about the poem stated in the source.",
        },
        "practice_mcqs": {
            "mr": "पडताळलेल्या सराव प्रश्नांची उत्तरे देणे.",
            "en": "Answer practice questions with verified answers.",
        },
    }
    objectives = [objective_catalog[section.id][lang] for section in sections
                  if section.id in objective_catalog]
    return Outline(
        lesson_id=chapter.lesson_id,
        exam_profile=exam.id,
        subject_profile=subject.id,
        poem=poem,
        sections=sections,
        warnings=warnings,
        coverage=coverage,
        title=title,
        language=LANGUAGE_ALIASES.get(chapter.language.casefold(), chapter.language),
        learning_objectives=objectives,
    )


def outline_markdown(outline: Outline) -> str:
    kind = "poem" if outline.poem else "prose"
    out = [f"Exam profile: {outline.exam_profile} · subject profile: {outline.subject_profile} · {kind} · "
           f"{outline.slide_count} slides", ""]
    for s in outline.sections:
        out.append(f"**{s.title}** ({len(s.items)} slide{'s' if len(s.items) != 1 else ''})")
        for item in s.items:
            src = item.source
            where = []
            if src.pdf_page is not None:
                where.append(f"PDF p.{src.pdf_page}")
            if src.printed_page is not None:
                where.append(f"printed p.{src.printed_page}")
            if src.paragraph is not None:
                where.append(f"paragraph {src.paragraph}")
            if src.stanza is not None:
                where.append(f"stanza {src.stanza}")
            if src.note:
                where.append(src.note)
            head = f"{item.heading}: " if item.heading else ""
            out.append(f"- {item.id} — {head}" + " / ".join(item.lines) + f" _({'; '.join(where)})_")
            if "answer" in item.extra:
                ans = ", ".join(str(a) for a in item.extra["answer"])
                out.append(f"  - Answer: ({ans}) " + "; ".join(item.extra["answer_text"]) + f" — from {item.extra['origin']}")
        out.append("")
    out.append("Warnings: " + ("; ".join(outline.warnings) if outline.warnings else "none"))
    return "\n".join(out)


def validate_outline(outline: Outline) -> dict[str, Any]:
    """Reusable quality status: errors block use, warnings do not."""
    errors: list[str] = []
    warnings: list[str] = list(outline.warnings)
    seen: set[str] = set()
    vocab_item_count = 0
    vocab_entry_ids: set[str] = set()
    has_language_content = False
    missing_document_identity = False
    missing_document_checksum = False
    if not outline.title.strip():
        errors.append("Outline title is missing.")
    if not outline.language.strip():
        errors.append("Outline language is missing.")
    elif outline.language.casefold() not in ("mr", "marathi", "en", "english"):
        warnings.append(f"Outline language '{outline.language}' has no verified localization.")
    if not outline.learning_objectives:
        warnings.append("No source-backed learning objective could be assembled from the available sections.")
    for section in outline.sections:
        if not section.items:
            errors.append(f"Section '{section.id}' is empty.")
        for item in section.items:
            text = " ".join([item.heading or "", *item.lines]).strip()
            if not text:
                errors.append(f"{section.id} contains an empty item.")
            elif item.words() > MAX_WORDS:
                errors.append(f"{item.id} exceeds {MAX_WORDS} visible words.")
            if text in seen:
                warnings.append(f"Duplicate content appears in {item.id}.")
            seen.add(text)
            if not any((item.source.document_id, item.source.source_path, item.source.pdf_page,
                        item.source.exact_anchor, item.source.source_url, item.source.note)):
                errors.append(f"{item.id} has no source provenance.")
            if not item.source.document_id and not item.source.source_path and not item.source.source_url:
                missing_document_identity = True
            if not item.source.checksum:
                missing_document_checksum = True
            if not item.narration:
                warnings.append(f"{item.id} has no narration-ready source text.")
            if item.slide_id is None:
                errors.append(f"{item.id} has no stable slide identifier.")
            has_language_content = has_language_content or bool(text)
            if section.id == "words_and_meanings":
                vocab_item_count += 1
                vocab_entry_ids.update(item.extra.get("entry_ids", []))
            answer = item.extra.get("answer")
            if answer is not None:
                if not isinstance(answer, list) or not answer:
                    errors.append(f"{item.id} has an invalid answer index.")
                else:
                    option_count = len(item.lines) - 1
                    if any(not isinstance(a, int) or isinstance(a, bool) or a < 1 or a > option_count
                           for a in answer):
                        errors.append(f"{item.id} has an answer outside the option range.")
                    options = [line.split(") ", 1)[1] if ") " in line else line for line in item.lines[1:]]
                    normalized_options = [_norm(option).casefold() for option in options]
                    if len(normalized_options) != len(set(normalized_options)):
                        errors.append(f"{item.id} has duplicate MCQ options.")
                question_ref = item.extra.get("question_ref")
                if item.extra.get("origin") == "answer key" and (
                    not isinstance(question_ref, dict)
                    or not isinstance(question_ref.get("key"), str)
                    or not isinstance(question_ref.get("q"), int)
                    or isinstance(question_ref.get("q"), bool)
                ):
                    errors.append(f"{item.id} is missing a valid official question reference.")

    if not outline.sections:
        errors.append("Outline has no sections.")
    if outline.sections and not has_language_content:
        errors.append("Outline contains no student-facing content.")
    if vocab_entry_ids and vocab_item_count == len(vocab_entry_ids):
        warnings.append("Vocabulary entries are fragmented into one slide per entry; consider grouping short entries.")
    if missing_document_identity:
        warnings.append("Some items lack a source document identifier or path.")
    if missing_document_checksum:
        warnings.append("Source-document checksums are unavailable; source-change detection may be incomplete.")
    if outline.coverage:
        if not outline.coverage.beginning_covered:
            warnings.append("Beginning of the source is not represented.")
        if not outline.coverage.middle_covered:
            warnings.append("Middle of the source is not represented.")
        if not outline.coverage.ending_covered:
            warnings.append("Ending of the source is not represented.")
        if outline.coverage.important_anchors_not_represented:
            warnings.append("Important source anchors are not represented: "
                            + ", ".join(outline.coverage.important_anchors_not_represented))

    if errors:
        status = (
            "Insufficient source content"
            if any("source" in e.lower() or "empty" in e.lower() for e in errors)
            else "Needs review"
        )
    elif warnings:
        status = "Ready with warnings"
    else:
        status = "Ready"
    return {"status": status, "errors": list(dict.fromkeys(errors)), "warnings": list(dict.fromkeys(warnings))}
