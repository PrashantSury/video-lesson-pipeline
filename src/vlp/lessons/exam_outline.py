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

from vlp.audio.marathi_numbers import number_words
from vlp.lessons.exam_profiles import (
    QUESTION_TYPE_TITLES_MR,
    SECTION_TITLES,
    SECTION_TITLES_MR,
    ExamProfile,
    SubjectProfile,
    sections_for,
)
from vlp.lessons.textbook_lesson import ChapterText, clean_chapter
from vlp.sources import answer_keys
from vlp.sources.textbook import squash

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
_CLAUSE_RELATION_PREFIXES = (
    "पण ", "परंतु ", "तरी ", "तरीही ", "म्हणून ", "त्यामुळे ", "कारण ", "जर ", "तर ",
    "जोपर्यंत ", "तोपर्यंत ", "असते ", "असता ",
    "but ", "however ", "although ", "though ", "unless ", "until ", "if ", "because ",
    "therefore ", "so ", "yet ", "while ", "whereas ",
)
_NEGATION_OR_CONDITION_TOKENS = {
    "नाही", "नाहीत", "नव्हता", "नव्हती", "नव्हते", "नको", "नसते", "नसतो", "नसता",
    "नसतात", "नसती", "नये", "शिवाय", "विना", "जर", "तर", "परंतु", "पण", "तरी",
    "तरीही", "म्हणून", "त्यामुळे", "कारण", "जोपर्यंत", "तोपर्यंत", "असते", "असता",
    "not", "never", "no", "neither", "nor", "cannot", "can't", "won't", "didn't",
    "don't", "without", "if", "unless", "until", "because", "therefore", "although",
    "though", "but", "however", "yet",
}
_STOPWORDS = {
    "आणि", "आहे", "आहेत", "होते", "होता", "होती", "नाही", "नाहीत", "असते", "असतो",
    "असतात", "खालील", "पुढील", "दिलेल्या", "वाक्यातील", "शब्दाचा", "शब्दाची", "शब्दांचे",
    "शब्द", "योग्य", "पर्याय", "निवडा", "ओळखा", "अर्थ", "कोणते", "कोणत्या", "कोणाला",
    "कोणास", "कोणत्याही", "कसे", "काय", "केले", "केली", "गेले", "गेली", "झाले", "झाली",
    "यांचा", "यांची", "यांचे", "याबद्दल", "म्हणजे", "म्हणतात", "म्हटले", "एका", "एक",
    "असे", "अशी", "असा", "तर", "पण", "किंवा", "मग", "वर", "खाली", "मध्ये", "पासून",
    "साठी", "कडे", "पेक्षा", "कवितेत", "पाठात", "उताऱ्यात", "वाक्यात", "अधोरेखित",
    "विरुद्ध", "समानार्थी", "जोडी", "प्रकार", "प्रश्न", "उत्तर",
    "the", "and", "for", "that", "this", "with", "from", "what", "which", "when",
    "where", "who", "whom", "whose", "into", "onto", "about", "choose", "correct",
    "option", "meaning", "word", "words", "sentence", "following", "below", "above",
    "poem", "passage", "lesson",
}
LANGUAGE_ALIASES = {"mr": "mr", "marathi": "mr", "en": "en", "english": "en"}
SUPPORTED_EXTRACTION_LANGUAGES = {"mr"}
STATUS_READY = "Ready"
STATUS_READY_WITH_WARNINGS = "Ready with warnings"
STATUS_NEEDS_REVIEW = "Needs review"
STATUS_INSUFFICIENT_SOURCE = "Insufficient source content"
STATUS_CODES = {
    STATUS_READY: "ready",
    STATUS_READY_WITH_WARNINGS: "ready_with_warnings",
    STATUS_NEEDS_REVIEW: "needs_review",
    STATUS_INSUFFICIENT_SOURCE: "insufficient_source_content",
}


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
    location_precision: str = "exact"


@dataclass
class CoverageReport:
    """Coverage tracks structural units separately from content/marker representation."""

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
    total_sentences: int = 0
    sentences_represented: int = 0
    selected_paragraphs: list[int] = field(default_factory=list)
    omitted_paragraphs: list[int] = field(default_factory=list)
    marker_status: dict[str, str] = field(default_factory=dict)
    markers_found_and_represented: list[str] = field(default_factory=list)
    markers_found_but_omitted: list[str] = field(default_factory=list)
    markers_not_found: list[str] = field(default_factory=list)
    markers_unresolved: list[str] = field(default_factory=list)
    educational_completeness: str = "not_established"
    coverage_limitations: list[str] = field(default_factory=list)


@dataclass
class Item:
    id: str
    lines: list[str]
    source: Source
    heading: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    slide_id: str | None = None
    narration: list[str] = field(default_factory=list)
    narration_kind: str = "copied_slide_text"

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
    diagnostics: list[dict[str, Any]] = field(default_factory=list)

    @property
    def slide_count(self) -> int:
        return sum(len(s.items) for s in self.sections)

    def to_json(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "lesson_id": self.lesson_id, "title": self.title,
                "language": self.language, "learning_objectives": list(self.learning_objectives),
                "exam_profile": self.exam_profile, "subject_profile": self.subject_profile,
                "poem": self.poem, "sections": [asdict(s) for s in self.sections], "warnings": list(self.warnings),
                "coverage": asdict(self.coverage) if self.coverage else None,
                "diagnostics": list(self.diagnostics)}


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


def order_generated_options(prompt: str, options: list[str], correct: str) -> tuple[list[str], int]:
    """Deterministically order synthesized MCQ options without sequential 1,2,3,4 rotation.

    Printed past-paper options must NEVER pass through this helper; they keep their exact
    printed order. For synthesized options (no printed paper order), sort by a stable
    content digest of (prompt, option) so answer positions are reproducible and do not
    cycle 1 -> 2 -> 3 -> 4 across questions.
    """
    ordered = sorted(
        options,
        key=lambda opt: hashlib.sha256(f"{prompt}|{opt}".encode()).hexdigest(),
    )
    return ordered, ordered.index(correct)


def _norm_vocab_key(text: str) -> str:
    return unicodedata.normalize("NFC", " ".join(text.split())).strip(" \t\r\n.,।;:-–\"'‘’“”").casefold()


def _has_negation_or_condition(text: str) -> bool:
    lowered = _norm(text).casefold()
    if lowered.startswith(_CLAUSE_RELATION_PREFIXES):
        return True
    tokens = {t.casefold() for t in _TOKEN.findall(lowered)}
    return bool(tokens & _NEGATION_OR_CONDITION_TOKENS)


def _content_tokens(text: str) -> set[str]:
    return {
        squash(t)
        for t in _TOKEN.findall(_norm(text))
        if len(t) >= 3 and squash(t) not in _STOPWORDS and t.casefold() not in _STOPWORDS
    }


def _clone_source(source: Source, **updates: Any) -> Source:
    data = asdict(source)
    data["related_urls"] = list(source.related_urls)
    data["derived_from"] = list(source.derived_from)
    data["pdf_pages"] = list(source.pdf_pages)
    data.update(updates)
    return Source(**data)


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
            normalized_options = [_norm_vocab_key(option) for option in options]
            if len(options) < 2 or len(normalized_options) != len(set(normalized_options)):
                warnings.append(f"Past question {ref} Q{q} has duplicate or insufficient options, so it is not used.")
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
    *,
    verification_status: str = "source_text",
    location_precision: str | None = None,
    exact_anchor: str | None = None,
    derived_from: list[str] | None = None,
) -> Source:
    pages = list(pdf_pages) if pdf_pages is not None else ([pdf_page] if pdf_page is not None else [])
    printed = pdf_page - chapter.printed_offset if pdf_page is not None and chapter.printed_offset is not None else None
    raw = "\n".join(text for _, text in chapter.pages)
    checksum = hashlib.sha256(raw.encode("utf-8")).hexdigest() if raw else None
    document_id = chapter.source_document_id
    precision = location_precision or ("exact" if pages else "unresolved")
    return Source(
        pdf_page, printed, None if poem else index, index if poem else None, note,
        document_id=document_id, source_path=chapter.source_path, checksum=chapter.source_checksum,
        content_checksum=checksum, exact_anchor=exact_anchor, content_type="poem" if poem else "text",
        extraction_method=chapter.extraction_method, verification_status=verification_status,
        derived_from=list(derived_from or []), pdf_pages=pages, location_precision=precision,
    )


def _safe_clauses(text: str, max_words: int = MAX_WORDS) -> list[str]:
    """Split only on strong boundaries when clauses stay meaningful and do not drop negations or conditions."""
    normalized = _norm(text)
    if not normalized:
        return []
    if len(normalized.split()) <= max_words:
        return [normalized]
    parts = [part.strip() for part in re.split(r"[.!?।;]+", normalized) if part.strip()]
    if len(parts) <= 1:
        return []
    clauses: list[str] = []
    for idx, part in enumerate(parts):
        lowered = part.casefold()
        if lowered.startswith(("जर ", "if ", "unless ")) or lowered.endswith((", तर", " तर", " कारण", " because")):
            continue
        if idx + 1 < len(parts):
            nxt = parts[idx + 1].casefold()
            if nxt.startswith(_CLAUSE_RELATION_PREFIXES) or _has_negation_or_condition(parts[idx + 1]):
                continue
        candidate = part
        for lead in ("पण ", "परंतु ", "but ", "however "):
            if candidate.casefold().startswith(lead):
                candidate = candidate[len(lead):].strip()
                break
        cand_lower = candidate.casefold()
        if cand_lower.startswith(("जर ", "तर ", "कारण ", "म्हणून ", "त्यामुळे ", "if ", "unless ", "because ", "therefore ")):
            continue
        words = candidate.split()
        if 4 <= len(words) <= max_words and not _has_negation_or_condition(candidate):
            clauses.append(candidate)
    return clauses


def _key_point_candidates(
    text: ChapterText,
    units: list[str],
    poem: bool,
    markers: list[str],
    poem_leads: list[str] | None = None,
) -> tuple[
    list[tuple[int, int | None, str]],
    list[str],
    dict[str, str],
    dict[str, list[str]],
    list[tuple[int, int | None, str, str]],
]:
    candidates: list[tuple[int, int | None, str]] = []
    extraction_warnings: list[str] = []
    marker_keys = [(marker, squash(marker)) for marker in markers if squash(marker)]
    marker_raw_found: set[str] = set()
    important_candidates: list[tuple[int, int | None, str, str]] = []

    if poem:
        for i, unit in enumerate(poem_leads if poem_leads is not None else units):
            candidate = _norm(unit)
            if len(candidate.split()) > MAX_WORDS:
                candidate = next(iter(_safe_clauses(candidate, MAX_WORDS)), "")
            if candidate:
                candidates.append((i, 0, candidate))
            else:
                extraction_warnings.append(f"Stanza {i + 1} has no reliable short line to use as a key point.")
        for unit in units:
            unit_squash = squash(unit)
            for marker, key in marker_keys:
                if key in unit_squash:
                    marker_raw_found.add(marker)
    else:
        total = len(text.paragraphs)
        if total == 1 and len(text.paragraphs[0]) > 1:
            sents = [s.strip() for s in text.paragraphs[0] if s.strip()]
            n_sents = len(sents)
            sent_positions = sorted(set([0, n_sents // 2, n_sents - 1]))
            for s_idx in sent_positions:
                sentence = _norm(sents[s_idx])
                if len(sentence.split()) <= MAX_KEY_POINT_WORDS:
                    candidate = sentence
                else:
                    clauses = _safe_clauses(sentence, MAX_KEY_POINT_WORDS)
                    candidate = clauses[0] if clauses else ""
                if candidate and candidate not in [c for _, _, c in candidates]:
                    candidates.append((0, s_idx, candidate))
                elif not candidate:
                    extraction_warnings.append(
                        f"Paragraph 1 sentence {s_idx + 1} has no reliable shortening at a safe boundary."
                    )
        else:
            positions = sorted(set([0, total // 2, total - 1])) if total else []
            for i in positions:
                if i >= len(text.paragraphs):
                    continue
                sentences = [(s_idx, _norm(s)) for s_idx, s in enumerate(text.paragraphs[i]) if s.strip()]
                # Prefer a sentence in this paragraph that both fits and matches a marker, otherwise first safe sentence.
                prioritized = sorted(
                    sentences,
                    key=lambda pair: (0 if any(k in squash(pair[1]) for _, k in marker_keys) else 1, pair[0]),
                )
                picked_for_p = False
                for s_idx, sentence in prioritized:
                    if len(sentence.split()) <= MAX_KEY_POINT_WORDS:
                        candidate = sentence
                    else:
                        clauses = _safe_clauses(sentence, MAX_KEY_POINT_WORDS)
                        candidate = clauses[0] if clauses else ""
                    if candidate and candidate not in [c for _, _, c in candidates]:
                        candidates.append((i, s_idx, candidate))
                        picked_for_p = True
                        break
                if not picked_for_p:
                    extraction_warnings.append(f"Paragraph {i + 1} has no reliable shortening at a safe boundary.")

        for i, paragraph in enumerate(text.paragraphs):
            for s_idx, raw_sentence in enumerate(paragraph):
                sentence = _norm(raw_sentence)
                sent_squash = squash(sentence)
                raw_hits = [marker for marker, key in marker_keys if key in sent_squash]
                if raw_hits:
                    marker_raw_found.update(raw_hits)
                clauses = (
                    [sentence]
                    if len(sentence.split()) <= MAX_KEY_POINT_WORDS
                    else _safe_clauses(sentence, MAX_KEY_POINT_WORDS)
                )
                for clause in clauses:
                    hits = [marker for marker, key in marker_keys if key in squash(clause)]
                    if hits:
                        anchor = f"paragraph-{i + 1}: {', '.join(hits)}"
                        important_candidates.append((i, s_idx, clause, anchor))
        if markers and not important_candidates and not marker_raw_found:
            extraction_warnings.append("No configured important-event marker matched the available prose.")

        already_selected = {candidate for _, _, candidate in candidates}
        marked = [item for item in important_candidates if item[2] not in already_selected]
        available = max(0, MAX_KEY_POINTS - len(candidates))
        if len(marked) > available:
            if available <= 1:
                marked = marked[:available]
            else:
                last = len(marked) - 1
                picks = sorted({round(k * last / (available - 1)) for k in range(available)})
                marked = [marked[index] for index in picks]
        candidates.extend((paragraph, s_idx, candidate) for paragraph, s_idx, candidate, _ in marked)

    candidates = sorted(
        candidates[:MAX_KEY_POINTS],
        key=lambda item: (item[0], item[1] if item[1] is not None else -1),
    )
    marker_meta = {
        "raw_found": sorted(marker_raw_found),
        "extractable": sorted({
            marker
            for _, _, clause, _ in important_candidates
            for marker, key in marker_keys
            if key in squash(clause)
        }),
    }
    return candidates, extraction_warnings, {}, marker_meta, important_candidates


def _build_coverage(
    text: ChapterText,
    units: list[str],
    poem: bool,
    markers: list[str],
    retained_points: list[Item],
    extraction_warnings: list[str],
    marker_meta: dict[str, list[str]],
    important_candidates: list[tuple[int, int | None, str, str]],
) -> CoverageReport:
    total_units = len(units) if poem else len(text.paragraphs)
    total_sentences = len(units) if poem else sum(len(p) for p in text.paragraphs)
    represented_zero_based: set[int] = set()
    retained_texts: list[str] = []
    retained_sent_indexes_p0: set[int] = set()
    retained_global_sent_indexes: set[int] = set()
    for item in retained_points:
        unit_num = item.source.stanza if poem else item.source.paragraph
        if unit_num is not None and 1 <= unit_num <= total_units:
            represented_zero_based.add(unit_num - 1)
        if item.lines:
            retained_texts.append(item.lines[0])
        s_idx = item.extra.get("sentence_index")
        if isinstance(s_idx, int):
            if unit_num == 1:
                retained_sent_indexes_p0.add(s_idx)
            g_idx = item.extra.get("global_sentence_index")
            if isinstance(g_idx, int):
                retained_global_sent_indexes.add(g_idx)

    selected_paragraphs = sorted(i + 1 for i in represented_zero_based)
    omitted_paragraphs = [i + 1 for i in range(total_units) if i not in represented_zero_based]
    represented = len(selected_paragraphs)
    sentences_represented = len(retained_points)

    if poem:
        beginning = 0 in represented_zero_based if total_units >= 1 else False
        middle = total_units >= 3 and (total_units // 2) in represented_zero_based
        ending = total_units >= 2 and (total_units - 1) in represented_zero_based
    elif total_units >= 3:
        beginning = 0 in represented_zero_based
        middle = (total_units // 2) in represented_zero_based
        ending = (total_units - 1) in represented_zero_based
    elif total_units == 2:
        beginning = 0 in represented_zero_based
        ending = 1 in represented_zero_based
        middle = total_sentences >= 3 and (total_sentences // 2) in retained_global_sent_indexes
    elif total_units == 1:
        n_sents = len(text.paragraphs[0])
        beginning = 0 in retained_sent_indexes_p0 if n_sents >= 1 else False
        middle = n_sents >= 3 and (n_sents // 2) in retained_sent_indexes_p0
        ending = n_sents >= 2 and (n_sents - 1) in retained_sent_indexes_p0
    else:
        beginning = middle = ending = False

    retained_squash = [squash(t) for t in retained_texts]
    raw_found = set(marker_meta.get("raw_found", []))
    extractable = set(marker_meta.get("extractable", []))
    marker_status: dict[str, str] = {}
    found_and_represented: list[str] = []
    found_but_omitted: list[str] = []
    not_found: list[str] = []
    unresolved: list[str] = []
    missing_anchors: list[str] = []

    for marker in markers:
        key = squash(marker)
        if any(key in text_item for text_item in retained_squash):
            marker_status[marker] = "found_and_represented"
            found_and_represented.append(marker)
        elif marker in extractable:
            marker_status[marker] = "found_but_omitted"
            found_but_omitted.append(marker)
            missing_anchors.append(f"omitted: {marker}")
        elif marker in raw_found:
            marker_status[marker] = "unresolved"
            unresolved.append(marker)
            missing_anchors.append(f"unresolved: {marker}")
        else:
            marker_status[marker] = "not_found"
            not_found.append(marker)
            missing_anchors.append(f"not_found: {marker}")

    limitations: list[str] = []
    if total_units == 0 or sentences_represented == 0:
        completeness = "insufficient"
        limitations.append("No source-backed key points were retained from the chapter.")
    else:
        completeness = "not_established"
        if omitted_paragraphs:
            limitations.append(
                f"Structural sampling omitted {len(omitted_paragraphs)} of {total_units} "
                f"{'stanzas' if poem else 'paragraphs'}."
            )
        if total_sentences > sentences_represented:
            limitations.append(
                f"Rule-based selection retained {sentences_represented} of {total_sentences} "
                "source sentences/stanzas; semantic completeness cannot be established automatically."
            )
        if found_but_omitted:
            limitations.append(
                "Configured markers found in source were omitted at budget/limits: "
                + ", ".join(found_but_omitted)
            )
        if unresolved:
            limitations.append(
                "Configured markers appeared in sentences that could not be safely shortened: "
                + ", ".join(unresolved)
            )

    return CoverageReport(
        total_paragraphs=total_units,
        paragraphs_represented=represented,
        important_anchors_represented=len(found_and_represented),
        important_anchors_not_represented=missing_anchors,
        beginning_covered=beginning,
        middle_covered=middle,
        ending_covered=ending,
        exercise_references=list(text.questions),
        extraction_warnings=list(extraction_warnings),
        structural_only=True,
        total_sentences=total_sentences,
        sentences_represented=sentences_represented,
        selected_paragraphs=selected_paragraphs,
        omitted_paragraphs=omitted_paragraphs,
        marker_status=marker_status,
        markers_found_and_represented=found_and_represented,
        markers_found_but_omitted=found_but_omitted,
        markers_not_found=not_found,
        markers_unresolved=unresolved,
        educational_completeness=completeness,
        coverage_limitations=limitations,
    )


def recalculate_coverage(outline: Outline) -> CoverageReport | None:
    """Recompute structural and marker coverage directly from final retained slides after exclusion."""
    cov = outline.coverage
    if cov is None:
        return None
    retained = [item for section in outline.sections if section.id == "key_points" for item in section.items]
    total_units = cov.total_paragraphs
    total_sentences = cov.total_sentences
    represented_zero_based: set[int] = set()
    retained_texts: list[str] = []
    retained_sent_indexes_p0: set[int] = set()
    retained_global_sent_indexes: set[int] = set()
    for item in retained:
        unit_num = item.source.stanza if outline.poem else item.source.paragraph
        if unit_num is not None and 1 <= unit_num <= total_units:
            represented_zero_based.add(unit_num - 1)
        if item.lines:
            retained_texts.append(item.lines[0])
        s_idx = item.extra.get("sentence_index")
        if isinstance(s_idx, int) and unit_num == 1:
            retained_sent_indexes_p0.add(s_idx)
        g_idx = item.extra.get("global_sentence_index")
        if isinstance(g_idx, int):
            retained_global_sent_indexes.add(g_idx)

    selected_paragraphs = sorted(i + 1 for i in represented_zero_based)
    omitted_paragraphs = [i + 1 for i in range(total_units) if i not in represented_zero_based]
    sentences_represented = len(retained)
    if outline.poem:
        beginning = 0 in represented_zero_based if total_units >= 1 else False
        middle = total_units >= 3 and (total_units // 2) in represented_zero_based
        ending = total_units >= 2 and (total_units - 1) in represented_zero_based
    elif total_units >= 3:
        beginning = 0 in represented_zero_based
        middle = (total_units // 2) in represented_zero_based
        ending = (total_units - 1) in represented_zero_based
    elif total_units == 2:
        beginning = 0 in represented_zero_based
        ending = 1 in represented_zero_based
        middle = total_sentences >= 3 and (total_sentences // 2) in retained_global_sent_indexes
    elif total_units == 1:
        beginning = 0 in retained_sent_indexes_p0 if total_sentences >= 1 else False
        middle = total_sentences >= 3 and (total_sentences // 2) in retained_sent_indexes_p0
        ending = total_sentences >= 2 and (total_sentences - 1) in retained_sent_indexes_p0
    else:
        beginning = middle = ending = False

    retained_squash = [squash(t) for t in retained_texts]
    new_marker_status: dict[str, str] = {}
    found_and_rep: list[str] = []
    found_but_omitted: list[str] = []
    not_found: list[str] = []
    unresolved: list[str] = []
    missing_anchors: list[str] = []
    for marker, prev_status in cov.marker_status.items():
        if any(squash(marker) in t for t in retained_squash):
            new_marker_status[marker] = "found_and_represented"
            found_and_rep.append(marker)
        elif prev_status in ("found_and_represented", "found_but_omitted"):
            new_marker_status[marker] = "found_but_omitted"
            found_but_omitted.append(marker)
            missing_anchors.append(f"omitted: {marker}")
        elif prev_status == "unresolved":
            new_marker_status[marker] = "unresolved"
            unresolved.append(marker)
            missing_anchors.append(f"unresolved: {marker}")
        else:
            new_marker_status[marker] = "not_found"
            not_found.append(marker)
            missing_anchors.append(f"not_found: {marker}")

    updated = CoverageReport(
        total_paragraphs=total_units,
        paragraphs_represented=len(selected_paragraphs),
        important_anchors_represented=len(found_and_rep),
        important_anchors_not_represented=missing_anchors,
        beginning_covered=beginning,
        middle_covered=middle,
        ending_covered=ending,
        exercise_references=list(cov.exercise_references),
        extraction_warnings=list(cov.extraction_warnings),
        structural_only=True,
        total_sentences=total_sentences,
        sentences_represented=sentences_represented,
        selected_paragraphs=selected_paragraphs,
        omitted_paragraphs=omitted_paragraphs,
        marker_status=new_marker_status,
        markers_found_and_represented=found_and_rep,
        markers_found_but_omitted=found_but_omitted,
        markers_not_found=not_found,
        markers_unresolved=unresolved,
        educational_completeness="insufficient" if sentences_represented == 0 else "not_established",
        coverage_limitations=list(cov.coverage_limitations),
    )
    outline.coverage = updated
    return updated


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


def _matches(
    v: VerifiedQuestion,
    chapter_words: set[str],
    words: list[tuple[str, str]],
    title: str = "",
) -> bool:
    """A past question belongs to this chapter only when its prompt reliably matches chapter content or vocabulary."""
    prompt_tokens = _content_tokens(v.prompt)
    if not prompt_tokens:
        return False
    vocab = {squash(w) for w, _ in words if len(w) >= 3 and squash(w) not in _STOPWORDS}
    vocab_hits = prompt_tokens & vocab
    content_hits = prompt_tokens & chapter_words
    title_core_squash = squash(title)
    title_match = bool(len(title_core_squash) >= 4 and title_core_squash in squash(v.prompt))
    return len(vocab_hits) >= 2 or len(content_hits) >= 3 or (title_match and len(content_hits) >= 1)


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
            ordered_values = sorted([*distractors, answer])
            options = [str(value) for value in ordered_values]
            answer_position = ordered_values.index(answer)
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
                narration_kind="arithmetic_prompt",
            ))
    return found, warnings


def build_outline(chapter: Chapter, exam: ExamProfile, subject: SubjectProfile, subject_name: str,
                  verified: list[VerifiedQuestion] | None = None, extra_warnings: list[str] | None = None) -> Outline:
    raw_lang = chapter.language.casefold()
    resolved_lang = LANGUAGE_ALIASES.get(raw_lang)
    lang = resolved_lang or "en"
    lab = LABELS[lang]
    warnings: list[str] = list(extra_warnings or [])
    diagnostics: list[dict[str, Any]] = []
    if raw_lang not in LANGUAGE_ALIASES:
        msg = f"No verified student-facing translations are available for language '{chapter.language}'."
        warnings.append(msg)
        diagnostics.append({"category": "language_localization", "language": chapter.language, "message": msg})
    if resolved_lang not in SUPPORTED_EXTRACTION_LANGUAGES:
        msg = (
            f"Textbook extraction supports Marathi ('mr') only; '{chapter.language}' chapter content "
            "cannot be extracted reliably yet."
        )
        warnings.append(msg)
        diagnostics.append({"category": "unsupported_language_extraction", "language": chapter.language, "message": msg})
    if chapter.source_path and not chapter.source_checksum:
        source_file = Path(chapter.source_path)
        if source_file.is_file():
            try:
                chapter.source_checksum = hashlib.sha256(source_file.read_bytes()).hexdigest()
            except OSError as exc:
                warnings.append(f"Could not checksum source document '{chapter.source_path}': {exc}.")
        else:
            warnings.append(f"Source document path '{chapter.source_path}' is unavailable for checksum verification.")
    if resolved_lang in SUPPORTED_EXTRACTION_LANGUAGES:
        text: ChapterText = clean_chapter([t for _, t in chapter.pages], chapter.title)
    else:
        text = ChapterText(poem=is_poem(chapter.title, subject))
    poem = is_poem(chapter.title, subject)
    author_label = lab["poet"] if poem else lab["writer"]
    allowed = sections_for(exam, subject, subject_name)
    if not allowed:
        warnings.append(f"The exam profile lists no lesson sections for {subject_name}.")
    title = _title_text(chapter.title)
    first_page = chapter.pages[0][0] if chapter.pages else None

    stanza_records: list[tuple[list[str], list[int]]] = []
    if poem:
        flat: list[tuple[str, list[int]]] = []
        for paragraph_index, block in enumerate(text.paragraphs):
            has_line_pages = (
                paragraph_index < len(text.paragraph_line_pages)
                and len(text.paragraph_line_pages[paragraph_index]) == len(block)
            )
            fallback_pages = (
                text.paragraph_pages[paragraph_index]
                if paragraph_index < len(text.paragraph_pages)
                else []
            )
            for line_index, line in enumerate(block):
                cleaned = _INSTRUCTION_PREFIX.sub("", line).strip()
                if not cleaned:
                    continue
                line_pages = (
                    [text.paragraph_line_pages[paragraph_index][line_index]]
                    if has_line_pages
                    else list(fallback_pages)
                )
                flat.append((cleaned, line_pages))
        stanza_records = _split_stanzas_with_pages(flat)
        if (len(stanza_records) == 1 and len(stanza_records[0][0]) >= 4
                and len(stanza_records[0][0]) % 2 == 0):
            # Split an unnumbered single block into 2-line couplets while keeping per-line page tracking.
            couplet_source_lines = flat
            if len(couplet_source_lines) == len(stanza_records[0][0]):
                stanza_records = [
                    (
                        [line for line, _ in couplet_source_lines[i:i + 2]],
                        sorted({p for _, pages in couplet_source_lines[i:i + 2] for p in pages}),
                    )
                    for i in range(0, len(couplet_source_lines), 2)
                ]
            else:
                lines, page_indexes = stanza_records[0]
                stanza_records = [
                    (lines[i:i + 2], list(page_indexes))
                    for i in range(0, len(lines), 2)
                ]
        stanzas = [lines for lines, _ in stanza_records]
        units = [" ".join(stanza) for stanza in stanzas]
        unit_source_pages = [
            sorted({
                chapter.pages[page_index][0]
                for page_index in page_indexes
                if 0 <= page_index < len(chapter.pages)
            })
            for _, page_indexes in stanza_records
        ]
    else:
        stanzas = []
        units = [" ".join(p) for p in text.paragraphs]
        unit_source_pages = []
        for i in range(len(units)):
            page_indexes = text.paragraph_pages[i] if i < len(text.paragraph_pages) else []
            unit_source_pages.append(sorted({
                chapter.pages[page_index][0]
                for page_index in page_indexes
                if 0 <= page_index < len(chapter.pages)
            }))
    unit_pages = [pages[0] if pages else None for pages in unit_source_pages]
    if not units and resolved_lang in SUPPORTED_EXTRACTION_LANGUAGES:
        if any(re.search(r"[A-Za-z]", page_text) for _, page_text in chapter.pages):
            msg = "Source pages contain non-Marathi text that the Marathi textbook cleaner cannot extract."
            warnings.append(msg)
            diagnostics.append({"category": "unsupported_language_extraction", "language": chapter.language, "message": msg})
        else:
            msg = "No chapter text could be read from the textbook pages."
            warnings.append(msg)
            diagnostics.append({"category": "insufficient_source_content", "message": msg})

    sections: list[Section] = []

    def fits(lines: list[str], heading: str | None = None) -> bool:
        return visible_words([heading or "", *lines]) <= MAX_WORDS

    def add(section_id: str, items: list[Item]) -> None:
        kept: list[Item] = []
        for item in items:
            if not fits(item.lines, item.heading):
                preview = " ".join([item.heading or "", *item.lines]).strip()
                msg = f"Item in '{section_id}' exceeded {MAX_WORDS} visible words and was excluded: {preview}"
                warnings.append(msg)
                diagnostics.append({"category": "word_limit_excluded", "section_id": section_id, "message": msg})
                continue
            kept.append(item)
        if section_id in allowed and kept:
            seen_ids: set[str] = set()
            for n, item in enumerate(kept, 1):
                item.id = f"{chapter.lesson_id}-{section_id.replace('_', '-')}-{n:02d}"
                content_id = _content_id(
                    chapter.lesson_id, section_id, "\n".join([item.heading or "", *item.lines])
                )
                if content_id in seen_ids:
                    anchor_hint = (
                        f"{item.source.paragraph or item.source.stanza or item.source.pdf_page or n}:{n}"
                    )
                    content_id = _content_id(
                        chapter.lesson_id, section_id,
                        "\n".join([item.heading or "", *item.lines, anchor_hint]),
                    )
                seen_ids.add(content_id)
                item.extra.setdefault("content_id", content_id)
                item.slide_id = content_id
                if not item.narration:
                    item.narration = list(item.lines)
                    item.narration_kind = "copied_slide_text"
            sections.append(Section(section_id, section_title(section_id), kept))

    def section_title(section_id: str) -> str:
        return SECTION_TITLES_MR[section_id] if lang == "mr" else SECTION_TITLES[section_id]

    # Hook
    if title:
        lines = [title] + ([f"{author_label}: {text.author}"] if text.author else [])
        if text.title_page is not None and 0 <= text.title_page < len(chapter.pages):
            hook_page: int | None = chapter.pages[text.title_page][0]
            hook_precision = "exact"
        elif first_page is not None:
            hook_page = first_page
            hook_precision = "approximate"
        else:
            hook_page = None
            hook_precision = "unresolved"
        source = _source(
            chapter, hook_page, None, poem, "chapter title",
            location_precision=hook_precision, exact_anchor=title,
        )
        add("hook", [Item("", lines, source, lab["hook_poem"] if poem else lab["hook_story"])])

    # Key points: beginning/middle/ending anchors, with safe clause boundaries for long source text.
    points: list[Item] = []
    candidates, skipped_warnings, _, marker_meta, important_candidates = _key_point_candidates(
        text, units, poem, subject.key_point_markers,
        [stanza[0] for stanza in stanzas if stanza] if poem else None,
    )
    for warning in skipped_warnings:
        warnings.append(warning)
    global_sentence_offsets: list[int] = []
    running_offset = 0
    for paragraph in text.paragraphs:
        global_sentence_offsets.append(running_offset)
        running_offset += len(paragraph)
    for i, s_idx, candidate in candidates:
        source = _source(
            chapter, unit_pages[i], i + 1, poem, pdf_pages=unit_source_pages[i],
            exact_anchor=candidate,
            location_precision="exact" if unit_source_pages[i] else "unresolved",
        )
        extra: dict[str, Any] = {}
        if s_idx is not None:
            extra["sentence_index"] = s_idx
            if not poem and i < len(global_sentence_offsets):
                extra["global_sentence_index"] = global_sentence_offsets[i] + s_idx
        points.append(Item("", [candidate], source, extra=extra))
    if "key_points" in allowed and not points and units:
        warnings.append("No short complete sentence or line could be picked as a key point without cutting text.")
    add("key_points", points)
    retained_key_points = next((s.items for s in sections if s.id == "key_points"), [])
    coverage = _build_coverage(
        text, units, poem, subject.key_point_markers, retained_key_points,
        skipped_warnings, marker_meta, important_candidates,
    )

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
        entry_ids = [entry_id for _, _, entry_id in grouped_entries]
        pages_union = sorted({p for src in group_sources for p in src.pdf_pages})
        if len(group_sources) == 1:
            slide_source = _clone_source(group_sources[0])
        else:
            slide_source = _clone_source(
                group_sources[0],
                pdf_pages=pages_union,
                derived_from=list(entry_ids),
                exact_anchor=None,
                verification_status="derived",
                location_precision="derived" if pages_union else "unresolved",
            )
        word_items.append(Item(
            "", [entry for entry, _, _ in grouped_entries], slide_source, heading,
            {"sources": [asdict(source) for source in group_sources],
             "entry_ids": entry_ids},
        ))
        grouped_entries.clear()

    for word_index, (word, meaning) in enumerate(words):
        entry = f"{word} – {meaning}"
        page_index = text.word_pages[word_index] if word_index < len(text.word_pages) else None
        if page_index is not None and 0 <= page_index < len(chapter.pages):
            word_page: int | None = chapter.pages[page_index][0]
            word_precision = "exact"
        elif vocab_page is not None:
            word_page = vocab_page
            word_precision = "approximate"
        else:
            word_page = None
            word_precision = "unresolved"
        source = _source(
            chapter, word_page, None, poem, "book's word list",
            exact_anchor=entry, location_precision=word_precision,
        )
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
                part_source = _source(
                    chapter, word_page, None, poem, "book's word list",
                    exact_anchor=entry, location_precision=word_precision,
                )
                slide_source = _clone_source(part_source)
                word_items.append(Item(
                    "", [chunk], slide_source, heading,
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

    # Poem notes: every item must own an independent Source object with accurate provenance.
    if poem:
        notes: list[Item] = []
        if text.author:
            if text.author_page is not None and 0 <= text.author_page < len(chapter.pages):
                resolved_author_page = chapter.pages[text.author_page][0]
                author_page: int | None = resolved_author_page
                author_pages: list[int] = [resolved_author_page]
                author_precision = "exact"
            else:
                author_page = None
                author_pages = []
                author_precision = "unresolved"
            author_src = _source(
                chapter, author_page, None, poem, "poet name",
                pdf_pages=author_pages, verification_status="source_text",
                location_precision=author_precision, exact_anchor=text.author,
            )
            notes.append(Item("", [f"{author_label}: {text.author}"], author_src))
        if stanzas:
            numbered = sum(1 for s in stanzas if _STANZA_END.search(s[-1]))
            refrain_match = next(
                ((idx, s, unit_source_pages[idx - 1] if idx - 1 < len(unit_source_pages) else [])
                 for idx, s in enumerate(stanzas, 1) if _REFRAIN.search(s[-1])),
                None,
            )
            if numbered:
                line = f"कडवी: {numbered}" if lang == "mr" else f"Stanzas: {numbered}"
                if refrain_match:
                    line += " + ध्रुपद" if lang == "mr" else " + refrain"
                stanza_ids = [
                    point.extra["content_id"]
                    for point in retained_key_points
                    if point.extra.get("content_id")
                ] or [_content_id(chapter.lesson_id, "poem-stanza", " ".join(s)) for s in stanzas]
                all_stanza_pages = sorted({p for pages in unit_source_pages for p in pages})
                stanza_count_src = _source(
                    chapter,
                    all_stanza_pages[0] if all_stanza_pages else None,
                    None,
                    poem,
                    "derived from stanza records",
                    pdf_pages=all_stanza_pages,
                    verification_status="derived",
                    location_precision="derived" if all_stanza_pages else "unresolved",
                    exact_anchor=None,
                    derived_from=stanza_ids,
                )
                notes.append(Item("", [line], stanza_count_src, extra={"derived_from": list(stanza_ids)}))
            if refrain_match:
                ref_stanza_idx, ref_lines, ref_pages = refrain_match
                ref_text = _norm(" ".join(ref_lines))
                refrain_src = _source(
                    chapter,
                    ref_pages[0] if ref_pages else None,
                    ref_stanza_idx,
                    poem,
                    f"stanza {ref_stanza_idx} refrain",
                    pdf_pages=list(ref_pages),
                    verification_status="source_text",
                    location_precision="exact" if ref_pages else "unresolved",
                    exact_anchor=ref_text,
                )
                notes.append(Item("", [("ध्रुपद: " if lang == "mr" else "Refrain: ") + ref_text], refrain_src))
        if not text.author and not stanzas:
            warnings.append("No source-backed poem explanation could be derived; missing poem information is not invented.")
        if not notes:
            warnings.append("No verified poem explanation is available from the source.")
        add("poem_notes", notes)

    # How it's asked
    how: list[Item] = []
    qtypes = exam.question_types(subject_name)
    chapter_words = _content_tokens(" ".join(units))
    matched: list[VerifiedQuestion] = []
    for v in (verified or []):
        opts = [_norm(str(o)) for o in v.options]
        opt_keys = [_norm_vocab_key(o) for o in opts]
        if (
            len(opts) < 2
            or len(opt_keys) != len(set(opt_keys))
            or not v.answer
            or any(not isinstance(a, int) or isinstance(a, bool) or not 1 <= a <= len(opts) for a in v.answer)
        ):
            warnings.append(f"Past question {v.key} Q{v.q} failed answer/option validation, so it was rejected.")
            continue
        if _matches(v, chapter_words, words, title=title):
            matched.append(v)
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
        qtype_source_url = str(qtypes.get("source", "")) or None
        group: list[str] = []
        heading = "परीक्षेत प्रश्न कसे विचारतात?" if lang == "mr" else "Question types in this exam"
        for label in labels:
            if group and not fits([*group, label], heading):
                how.append(Item(
                    "", group,
                    Source(
                        note=f"exam profile {exam.id}", source_path=str(exam.path),
                        source_url=qtype_source_url, verification_status="profile_source",
                        location_precision="exact" if qtype_source_url else "approximate",
                    ),
                    heading,
                ))
                group = []
            group.append(label)
        if group:
            how.append(Item(
                "", group,
                Source(
                    note=f"exam profile {exam.id}", source_path=str(exam.path),
                    source_url=qtype_source_url, verification_status="profile_source",
                    location_precision="exact" if qtype_source_url else "approximate",
                ),
                heading,
            ))
    elif "how_its_asked" in allowed:
        warnings.append(f"The exam profile has no verified question types for {subject_name}, so 'How it's asked' shows none.")
    for v in matched:
        how.append(Item(
            "", [f"{lab['exam_q']} {v.q}: {v.prompt}"],
            Source(note="verified official answer key", source_url=v.source,
                   verification_status="answer_key",
                   location_precision="exact" if v.source else "approximate"),
            None, {"question": v.q, "question_ref": {"key": v.key, "q": v.q}},
        ))
    add("how_its_asked", how)

    # Practice MCQs
    mcqs: list[Item] = []
    seen_prompts: set[str] = set()
    for v in matched[:MAX_EXAM_MCQS]:
        q_lines = [v.prompt, *[f"({i}) {o}" for i, o in enumerate(v.options, 1)]]
        if not fits(q_lines):
            warnings.append(f"Past question Q{v.q} is longer than {MAX_WORDS} words on one slide, so it is not used.")
            continue
        prompt_key = _norm_vocab_key(v.prompt)
        if prompt_key in seen_prompts:
            warnings.append(f"Duplicate past question '{v.prompt}' was rejected.")
            continue
        seen_prompts.add(prompt_key)
        question_ref = {"key": v.key, "q": v.q}
        mcqs.append(Item(
            "", q_lines,
            Source(note="official past paper with verified answer key", source_url=v.question_source,
                   related_urls=[v.source] if v.source else [],
                   verification_status="answer_key",
                   location_precision="exact" if v.question_source else "approximate"),
            None,
            {"answer": list(v.answer), "answer_text": [v.options[a - 1] for a in v.answer],
             "origin": "answer key", "question_ref": question_ref},
        ))
    if "arithmetic" in subject.mcq_templates:
        arithmetic_mcqs, arithmetic_warnings = _arithmetic_mcqs(chapter, lang)
        warnings.extend(arithmetic_warnings)
        for item in arithmetic_mcqs:
            if len(mcqs) >= MAX_MCQS:
                warnings.append("Additional verified arithmetic questions were omitted at the configured slide limit.")
                break
            prompt_key = _norm_vocab_key(item.lines[0])
            if prompt_key in seen_prompts:
                warnings.append(f"Duplicate arithmetic question '{item.lines[0]}' was rejected.")
                continue
            seen_prompts.add(prompt_key)
            mcqs.append(item)
    if "word_meaning" in subject.mcq_templates and words:
        entries_by_word: dict[str, list[tuple[int, str, str]]] = {}
        words_by_meaning: dict[str, set[str]] = {}
        for idx, (raw_word, raw_meaning) in enumerate(words):
            w_key = _norm_vocab_key(raw_word)
            m_key = _norm_vocab_key(raw_meaning)
            entries_by_word.setdefault(w_key, []).append((idx, raw_word, raw_meaning))
            words_by_meaning.setdefault(m_key, set()).add(w_key)

        conflicting_words = {
            w_key for w_key, entries in entries_by_word.items()
            if len({_norm_vocab_key(m) for _, _, m in entries}) > 1
        }
        for w_key in sorted(conflicting_words):
            sample_word = entries_by_word[w_key][0][1]
            msg = (
                f"Vocabulary MCQ for '{sample_word}' was rejected because the source lists "
                "conflicting definitions without context."
            )
            warnings.append(msg)
            diagnostics.append({"category": "rejected_mcq", "word": sample_word, "message": msg})

        duplicate_same_meaning_words = {
            w_key for w_key, entries in entries_by_word.items()
            if w_key not in conflicting_words and len(entries) > 1
        }
        for w_key in sorted(duplicate_same_meaning_words):
            sample_word = entries_by_word[w_key][0][1]
            warnings.append(
                f"Duplicate vocabulary entry for '{sample_word}' with the same definition was deduplicated for MCQs."
            )

        usable_entries: list[tuple[int, str, str]] = []
        seen_mcq_words: set[str] = set()
        for idx, (raw_word, raw_meaning) in enumerate(words):
            w_key = _norm_vocab_key(raw_word)
            m_key = _norm_vocab_key(raw_meaning)
            if w_key in conflicting_words:
                continue
            if w_key in seen_mcq_words:
                continue
            if len(words_by_meaning.get(m_key, set())) > 1:
                warnings.append(
                    f"Vocabulary MCQ for '{raw_word}' was rejected because its meaning matches another word in the list."
                )
                continue
            seen_mcq_words.add(w_key)
            usable_entries.append((idx, raw_word, raw_meaning))

        all_distinct_meanings: list[tuple[str, str]] = []
        seen_distractor_keys: set[str] = set()
        for _, m_text in words:
            m_key = _norm_vocab_key(m_text)
            if m_key and m_key not in seen_distractor_keys:
                seen_distractor_keys.add(m_key)
                all_distinct_meanings.append((m_key, m_text))

        if len(usable_entries) >= 4 and len(all_distinct_meanings) >= 4:
            for pos_idx, (word_index, w, m) in enumerate(usable_entries):
                if len(mcqs) >= MAX_MCQS:
                    break
                m_key = _norm_vocab_key(m)
                distractors: list[str] = []
                used_keys = {m_key}
                start = next(
                    (k for k, (key_val, _) in enumerate(all_distinct_meanings) if key_val == m_key),
                    pos_idx,
                )
                for step in range(1, len(all_distinct_meanings)):
                    cand_key, cand_text = all_distinct_meanings[(start + step) % len(all_distinct_meanings)]
                    if cand_key not in used_keys:
                        used_keys.add(cand_key)
                        distractors.append(cand_text)
                    if len(distractors) == 3:
                        break
                if len(distractors) < 3:
                    continue
                options, pos = order_generated_options(lab["word_q"].format(word=w), [*distractors, m], m)
                prompt = lab["word_q"].format(word=w)
                prompt_key = _norm_vocab_key(prompt)
                if prompt_key in seen_prompts:
                    warnings.append(f"Duplicate vocabulary MCQ '{prompt}' was rejected.")
                    continue
                q_lines = [prompt, *[f"({k}) {o}" for k, o in enumerate(options, 1)]]
                if not fits(q_lines):
                    warnings.append(
                        f"Vocabulary MCQ for '{w}' exceeds {MAX_WORDS} visible words, so it was rejected."
                    )
                    continue
                seen_prompts.add(prompt_key)
                entry_id = _content_id(chapter.lesson_id, "textbook-vocabulary", f"{w} – {m}")
                page_index = text.word_pages[word_index] if word_index < len(text.word_pages) else None
                if page_index is not None and 0 <= page_index < len(chapter.pages):
                    mcq_word_page: int | None = chapter.pages[page_index][0]
                    word_precision = "exact"
                elif vocab_page is not None:
                    mcq_word_page = vocab_page
                    word_precision = "approximate"
                else:
                    mcq_word_page = None
                    word_precision = "unresolved"
                source = _source(
                    chapter, mcq_word_page, None, poem, "book's word list",
                    exact_anchor=f"{w} – {m}", derived_from=[entry_id],
                    location_precision=word_precision,
                )
                mcqs.append(Item(
                    "", q_lines, source, None,
                    {"answer": [pos + 1], "answer_text": [m], "origin": "book's word list",
                     "derived_from": [entry_id]},
                ))
        elif len(words) >= 4:
            warnings.append(
                "Too few unambiguous vocabulary entries remained after rejecting conflicting or duplicate "
                "definitions to build four-option MCQs."
            )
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

    # Quick revision: preserve independent underlying provenance on every revision slide.
    revision: list[Item] = []
    revision_pool: list[tuple[str, str, Source]] = [
        (point.lines[0], str(point.extra["content_id"]), point.source) for point in retained_key_points
        if point.lines and point.extra.get("content_id")
    ]
    revision_pool.extend(
        (note.lines[0], str(note.extra["content_id"]), note.source)
        for section in sections if section.id == "poem_notes"
        for note in section.items if note.lines and note.extra.get("content_id")
    )
    vocab_source_by_entry: dict[str, Source] = {}
    for section in sections:
        if section.id == "words_and_meanings":
            for v_item in section.items:
                e_ids = v_item.extra.get("entry_ids") or []
                e_srcs = v_item.extra.get("sources") or []
                for e_id, s_dict in zip(e_ids, e_srcs, strict=False):
                    if isinstance(s_dict, dict):
                        vocab_source_by_entry[str(e_id)] = Source(**s_dict)
    revision_pool.extend(
        (
            f"{word} – {meaning}",
            vocab_entry_ids_by_index[index],
            vocab_source_by_entry.get(
                vocab_entry_ids_by_index[index],
                _source(
                    chapter, vocab_page, None, poem, "book's word list",
                    location_precision="approximate" if vocab_page else "unresolved",
                ),
            ),
        )
        for index, (word, meaning) in enumerate(words[:4]) if index < len(vocab_entry_ids_by_index)
    )
    revision_group: list[str] = []
    revision_sources: list[str] = []
    revision_underlying: list[Source] = []
    seen_revision: set[str] = set()

    def flush_revision() -> None:
        if not revision_group:
            return
        pages_union = sorted({p for src in revision_underlying for p in src.pdf_pages})
        rev_source = _source(
            chapter,
            pages_union[0] if len(pages_union) == 1 else None,
            None,
            poem,
            "from the sections above",
            pdf_pages=pages_union,
            verification_status="derived",
            location_precision="derived" if pages_union else "unresolved",
            exact_anchor=None,
            derived_from=list(revision_sources),
        )
        revision.append(Item(
            "", list(revision_group), rev_source,
            extra={
                "derived_from": list(revision_sources),
                "sources": [asdict(src) for src in revision_underlying],
            },
        ))
        revision_group.clear()
        revision_sources.clear()
        revision_underlying.clear()

    for line, source_id, src_obj in revision_pool:
        if line in seen_revision:
            continue
        seen_revision.add(line)
        if revision_group and not fits([*revision_group, line]):
            flush_revision()
        revision_group.append(line)
        revision_sources.append(source_id)
        revision_underlying.append(src_obj)
    flush_revision()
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
        diagnostics=diagnostics,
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
            if len(src.pdf_pages) > 1:
                where.append("PDF pp." + ",".join(str(p) for p in src.pdf_pages))
            elif src.pdf_page is not None:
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


def _is_meaningful_educational_item(section_id: str, item: Item, outline: Outline) -> bool:
    text = " ".join(str(line) for line in item.lines if isinstance(line, str)).strip()
    if not text:
        return False
    if section_id == "hook":
        return False
    if section_id == "quick_revision":
        return False
    if section_id == "how_its_asked":
        qref = item.extra.get("question_ref") if isinstance(item.extra, dict) else None
        return isinstance(qref, dict) and isinstance(qref.get("key"), str) and isinstance(qref.get("q"), int)
    if section_id == "poem_notes":
        # Poet/author line alone is not sufficient readable poem content.
        return item.source.verification_status == "derived" or item.source.stanza is not None
    if section_id in ("key_points", "words_and_meanings", "practice_mcqs"):
        # Reject page-number-only or punctuation-only fragments.
        return bool(re.search(r"[\u0900-\u097fA-Za-z]", text))
    return False


def validate_outline(outline: Outline) -> dict[str, Any]:
    """Reusable structured quality validator using explicit categories (never text-scraping errors)."""
    issues: list[dict[str, Any]] = []

    def add_issue(
        severity: str,
        category: str,
        message: str,
        *,
        item_id: str | None = None,
        section_id: str | None = None,
    ) -> None:
        issues.append({
            "severity": severity,
            "category": category,
            "message": message,
            "item_id": item_id,
            "section_id": section_id,
        })

    for warning in outline.warnings:
        add_issue("warning", "outline_warning", warning)

    seen_primary_content: set[str] = set()
    seen_revision_content: set[str] = set()
    seen_slide_ids: set[str] = set()
    seen_mcq_prompts: dict[str, tuple[int, ...]] = {}
    vocab_item_count = 0
    vocab_entry_ids: set[str] = set()
    has_language_content = False
    missing_document_identity = False
    missing_document_checksum = False
    key_points_count = 0
    vocabulary_count = 0
    mcq_count = 0
    poem_structure_count = 0
    meaningful_items_count = 0

    if not outline.title.strip():
        add_issue("error", "invalid_metadata", "Outline title is missing.")
    if not outline.language.strip():
        add_issue("error", "invalid_metadata", "Outline language is missing.")
    elif outline.language.casefold() not in ("mr", "marathi", "en", "english"):
        add_issue(
            "warning",
            "language_localization",
            f"Outline language '{outline.language}' has no verified localization.",
        )
    if not outline.learning_objectives:
        add_issue(
            "warning",
            "missing_optional_content",
            "No source-backed learning objective could be assembled from the available sections.",
        )

    for diag in outline.diagnostics:
        if not isinstance(diag, dict):
            continue
        if diag.get("category") == "unsupported_language_extraction":
            add_issue(
                "error",
                "unsupported_language_extraction",
                str(diag.get("message") or "Textbook extraction is not supported for this language."),
            )

    for section in outline.sections:
        if not section.items:
            add_issue("error", "empty_section", f"Section '{section.id}' is empty.", section_id=section.id)
            continue
        for item in section.items:
            extra = item.extra if isinstance(item.extra, dict) else {}
            lines = item.lines if isinstance(item.lines, list) else []
            safe_lines = [str(line) for line in lines if isinstance(line, str)]
            heading = item.heading if isinstance(item.heading, str) else ""
            text = " ".join([heading, *safe_lines]).strip()
            if not text or len(safe_lines) != len(lines):
                add_issue("error", "empty_item", f"{section.id} contains an empty or malformed item.",
                          item_id=item.id, section_id=section.id)
            elif item.words() > MAX_WORDS:
                add_issue("error", "word_limit", f"{item.id} exceeds {MAX_WORDS} visible words.",
                          item_id=item.id, section_id=section.id)

            if section.id == "quick_revision":
                if text and text in seen_revision_content:
                    add_issue("warning", "duplicate_content", f"Duplicate revision content appears in {item.id}.",
                              item_id=item.id, section_id=section.id)
                if text:
                    seen_revision_content.add(text)
            else:
                if text and text in seen_primary_content:
                    add_issue("warning", "duplicate_content", f"Duplicate content appears in {item.id}.",
                              item_id=item.id, section_id=section.id)
                if text:
                    seen_primary_content.add(text)

            if not any((item.source.document_id, item.source.source_path, item.source.pdf_page,
                        item.source.exact_anchor, item.source.source_url, item.source.note)):
                add_issue("error", "missing_provenance", f"{item.id} has no source provenance.",
                          item_id=item.id, section_id=section.id)
            is_chapter_item = item.source.verification_status not in ("profile_source", "answer_key")
            if is_chapter_item and not item.source.document_id and not item.source.source_path and not item.source.source_url:
                missing_document_identity = True
            if is_chapter_item and not item.source.checksum:
                missing_document_checksum = True
            if not item.narration:
                add_issue("warning", "missing_narration", f"{item.id} has no narration-ready source text.",
                          item_id=item.id, section_id=section.id)
            if item.slide_id is None or not str(item.slide_id).strip():
                add_issue("error", "missing_identifier", f"{item.id} has no stable slide identifier.",
                          item_id=item.id, section_id=section.id)
            else:
                sid = str(item.slide_id)
                if sid in seen_slide_ids:
                    add_issue("error", "duplicate_identifier", f"{item.id} has a duplicate stable slide identifier.",
                              item_id=item.id, section_id=section.id)
                seen_slide_ids.add(sid)

            has_language_content = has_language_content or bool(text)
            if _is_meaningful_educational_item(section.id, item, outline):
                meaningful_items_count += 1
                if section.id == "key_points":
                    key_points_count += 1
                elif section.id == "words_and_meanings":
                    vocabulary_count += 1
                elif section.id == "practice_mcqs":
                    mcq_count += 1
                elif section.id == "poem_notes":
                    poem_structure_count += 1

            if section.id == "words_and_meanings":
                vocab_item_count += 1
                entry_ids = extra.get("entry_ids")
                if isinstance(entry_ids, list):
                    vocab_entry_ids.update(str(e) for e in entry_ids if e is not None)

            answer = extra.get("answer")
            if section.id == "practice_mcqs" and answer is None:
                add_issue("error", "invalid_mcq", f"{item.id} is missing an answer.",
                          item_id=item.id, section_id=section.id)
            if answer is not None:
                if not isinstance(answer, list) or not answer:
                    add_issue("error", "invalid_mcq", f"{item.id} has an invalid answer index.",
                              item_id=item.id, section_id=section.id)
                elif len(safe_lines) < 3:
                    add_issue("error", "invalid_mcq", f"{item.id} has fewer than two MCQ options.",
                              item_id=item.id, section_id=section.id)
                else:
                    options = [line.split(") ", 1)[1] if ") " in line else line for line in safe_lines[1:]]
                    option_count = len(options)
                    if any(not isinstance(a, int) or isinstance(a, bool) or a < 1 or a > option_count
                           for a in answer):
                        add_issue("error", "invalid_mcq", f"{item.id} has an answer outside the option range.",
                                  item_id=item.id, section_id=section.id)
                    else:
                        normalized_options = [_norm_vocab_key(option) for option in options]
                        if len(normalized_options) != len(set(normalized_options)):
                            add_issue("error", "invalid_mcq", f"{item.id} has duplicate MCQ options.",
                                      item_id=item.id, section_id=section.id)
                        origin = extra.get("origin")
                        if origin != "answer key" and len(answer) > 1:
                            add_issue(
                                "error",
                                "invalid_mcq",
                                f"{item.id} has multiple answers without an official answer key.",
                                item_id=item.id,
                                section_id=section.id,
                            )
                        answer_text = extra.get("answer_text")
                        expected_texts = [_norm_vocab_key(options[a - 1]) for a in answer]
                        if (
                            not isinstance(answer_text, list)
                            or len(answer_text) != len(answer)
                            or any(not isinstance(t, str) for t in answer_text)
                            or [_norm_vocab_key(t) for t in answer_text] != expected_texts
                        ):
                            add_issue(
                                "error",
                                "invalid_mcq",
                                f"{item.id} answer_text does not match the selected option.",
                                item_id=item.id,
                                section_id=section.id,
                            )
                        prompt_key = _norm_vocab_key(safe_lines[0])
                        ans_tuple = tuple(sorted(answer))
                        if prompt_key in seen_mcq_prompts:
                            if seen_mcq_prompts[prompt_key] != ans_tuple:
                                add_issue(
                                    "error",
                                    "invalid_mcq",
                                    f"{item.id} repeats a question prompt with a conflicting answer.",
                                    item_id=item.id,
                                    section_id=section.id,
                                )
                            else:
                                add_issue(
                                    "error",
                                    "invalid_mcq",
                                    f"{item.id} repeats an identical MCQ prompt.",
                                    item_id=item.id,
                                    section_id=section.id,
                                )
                        else:
                            seen_mcq_prompts[prompt_key] = ans_tuple
                question_ref = extra.get("question_ref")
                if extra.get("origin") == "answer key" and (
                    not isinstance(question_ref, dict)
                    or not isinstance(question_ref.get("key"), str)
                    or not question_ref.get("key", "").strip()
                    or not isinstance(question_ref.get("q"), int)
                    or isinstance(question_ref.get("q"), bool)
                    or question_ref.get("q", 0) < 1
                ):
                    add_issue("error", "invalid_mcq", f"{item.id} is missing a valid official question reference.",
                              item_id=item.id, section_id=section.id)

    if not outline.sections:
        add_issue("error", "insufficient_source_content", "Outline has no sections.")
    elif not has_language_content:
        add_issue("error", "insufficient_source_content", "Outline contains no student-facing content.")
    elif meaningful_items_count == 0:
        add_issue(
            "error",
            "insufficient_source_content",
            "Outline has no meaningful source-backed educational content beyond headings, author, or exam metadata.",
        )

    if vocab_entry_ids and len(vocab_entry_ids) > 1 and vocab_item_count == len(vocab_entry_ids):
        add_issue(
            "warning",
            "vocabulary_fragmentation",
            "Vocabulary entries are fragmented into one slide per entry; consider grouping short entries.",
        )
    if missing_document_identity:
        add_issue("warning", "missing_document_metadata", "Some items lack a source document identifier or path.")
    if missing_document_checksum:
        add_issue(
            "warning",
            "missing_document_metadata",
            "Source-document checksums are unavailable; source-change detection may be incomplete.",
        )

    effective_coverage = recalculate_coverage(outline) if outline.coverage is not None else None
    if effective_coverage:
        if not effective_coverage.beginning_covered:
            add_issue("warning", "coverage_gap", "Beginning of the source is not represented.")
        if not effective_coverage.middle_covered:
            add_issue("warning", "coverage_gap", "Middle of the source is not represented.")
        if not effective_coverage.ending_covered:
            add_issue("warning", "coverage_gap", "Ending of the source is not represented.")
        if effective_coverage.important_anchors_not_represented:
            add_issue(
                "warning",
                "coverage_gap",
                "Important source anchors are not represented: "
                + ", ".join(effective_coverage.important_anchors_not_represented),
            )

    error_categories = {issue["category"] for issue in issues if issue["severity"] == "error"}
    warning_present = any(issue["severity"] == "warning" for issue in issues)
    if "insufficient_source_content" in error_categories or (
        "unsupported_language_extraction" in error_categories and meaningful_items_count == 0
    ):
        status = STATUS_INSUFFICIENT_SOURCE
    elif error_categories:
        status = STATUS_NEEDS_REVIEW
    elif warning_present:
        status = STATUS_READY_WITH_WARNINGS
    else:
        status = STATUS_READY

    errors = list(dict.fromkeys(issue["message"] for issue in issues if issue["severity"] == "error"))
    warnings = list(dict.fromkeys(issue["message"] for issue in issues if issue["severity"] == "warning"))
    return {
        "status": status,
        "status_code": STATUS_CODES[status],
        "usable": status in (STATUS_READY, STATUS_READY_WITH_WARNINGS),
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
        "error_categories": sorted(error_categories),
        "warning_categories": sorted({issue["category"] for issue in issues if issue["severity"] == "warning"}),
        "meaningful_content": {
            "has_meaningful_content": meaningful_items_count > 0,
            "retained_educational_items": meaningful_items_count,
            "key_points_count": key_points_count,
            "vocabulary_count": vocabulary_count,
            "mcq_count": mcq_count,
            "poem_structure_count": poem_structure_count,
            "non_qualifying_only": meaningful_items_count == 0,
        },
    }
