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

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any

from vlp import answer_keys
from vlp.exam_profiles import SECTION_TITLES, ExamProfile, SubjectProfile, sections_for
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
           "word_q": "'{word}' या शब्दाचा अर्थ काय?", "exam_q": "परीक्षेत आलेला प्रश्न"},
    "en": {"hook_poem": "Today's poem", "hook_story": "Today's lesson", "poet": "Poet", "writer": "Author",
           "word_q": "What does '{word}' mean?", "exam_q": "Question from the exam"},
}


@dataclass
class Source:
    pdf_page: int | None = None
    printed_page: int | None = None
    paragraph: int | None = None
    stanza: int | None = None
    note: str | None = None


@dataclass
class Item:
    id: str
    lines: list[str]
    source: Source
    heading: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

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


@dataclass
class VerifiedQuestion:
    key: str
    q: int
    prompt: str
    options: list[str]
    answer: list[int]  # accepted options, 1-based
    source: str
    type: str | None = None


@dataclass
class Outline:
    lesson_id: str
    exam_profile: str
    subject_profile: str
    poem: bool
    sections: list[Section]
    warnings: list[str]

    @property
    def slide_count(self) -> int:
        return sum(len(s.items) for s in self.sections)

    def to_json(self) -> dict[str, Any]:
        return {"lesson_id": self.lesson_id, "exam_profile": self.exam_profile, "subject_profile": self.subject_profile,
                "poem": self.poem, "sections": [asdict(s) for s in self.sections], "warnings": list(self.warnings)}


def visible_words(lines: list[str]) -> int:
    return sum(len(line.split()) for line in lines)


def is_poem(title: str, subject: SubjectProfile | None = None) -> bool:
    if subject is not None and subject.poem_detection == "never":
        return False
    return bool(POEM_TITLE.search(unicodedata.normalize("NFC", title)))


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", " ".join(text.split()))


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
            ok = answer_keys.accepted(key["answers"], q) if key else None
            if not ok or any(not 1 <= a <= len(options) for a in ok):
                warnings.append(f"Past question {ref} Q{q} has no verified official answer, so it is not used.")
                continue
            out.append(VerifiedQuestion(ref, int(q), _norm(str(item["prompt"])), options, sorted(ok),
                                        str(key.get("source", "")) if key else "", item.get("type")))
    return out, warnings


def _locate(pieces: list[str], pages: list[tuple[int, str]]) -> list[int | None]:
    """PDF page of each piece, found by matching its letters against each page's letters, in reading order."""
    squashed = [(n, squash(t)) for n, t in pages]
    found: list[int | None] = []
    cursor = 0
    for piece in pieces:
        key = squash(piece)[:40]
        hit = next((i for i in range(cursor, len(squashed)) if key and key in squashed[i][1]), None)
        if hit is None:
            hit = next((i for i in range(len(squashed)) if key and key in squashed[i][1]), None)
        if hit is not None:
            cursor = hit
        found.append(squashed[hit][0] if hit is not None else None)
    return found


def _source(chapter: Chapter, pdf_page: int | None, index: int | None, poem: bool, note: str | None = None) -> Source:
    printed = pdf_page - chapter.printed_offset if pdf_page is not None and chapter.printed_offset is not None else None
    return Source(pdf_page, printed, None if poem else index, index if poem else None, note)


def _split_stanzas(lines: list[str]) -> list[list[str]]:
    stanzas: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        current.append(line)
        if _REFRAIN.search(line) or _STANZA_END.search(line):
            stanzas.append(current)
            current = []
    if current:
        if stanzas and not _STANZA_END.search(current[-1]) and not _REFRAIN.search(current[-1]):
            stanzas[-1].extend(current)
        else:
            stanzas.append(current)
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


def build_outline(chapter: Chapter, exam: ExamProfile, subject: SubjectProfile, subject_name: str,
                  verified: list[VerifiedQuestion] | None = None, extra_warnings: list[str] | None = None) -> Outline:
    lang = chapter.language if chapter.language in LABELS else "en"
    lab = LABELS[lang]
    warnings: list[str] = list(extra_warnings or [])
    text: ChapterText = clean_chapter([t for _, t in chapter.pages], chapter.title)
    poem = is_poem(chapter.title, subject)
    author_label = lab["poet"] if poem else lab["writer"]
    allowed = sections_for(exam, subject, subject_name)
    if not allowed:
        warnings.append(f"The exam profile lists no lesson sections for {subject_name}.")
    title = _title_text(chapter.title)
    first_page = chapter.pages[0][0] if chapter.pages else None

    if poem:
        flat = [_INSTRUCTION_PREFIX.sub("", line).strip() for block in text.paragraphs for line in block]
        stanzas = _split_stanzas([line for line in flat if line])
        if len(stanzas) == 1 and len(stanzas[0]) >= 4 and len(stanzas[0]) % 2 == 0:
            stanzas = [stanzas[0][i:i + 2] for i in range(0, len(stanzas[0]), 2)]  # couplets
        units = [" ".join(s) for s in stanzas]
    else:
        stanzas = []
        units = [" ".join(p) for p in text.paragraphs]
    unit_pages = _locate(units, chapter.pages)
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
            sections.append(Section(section_id, SECTION_TITLES[section_id], items))

    # Hook
    if title:
        lines = [title] + ([f"{author_label}: {text.author}"] if text.author else [])
        add("hook", [Item("", lines, _source(chapter, first_page, None, poem, "chapter title"),
                          lab["hook_poem"] if poem else lab["hook_story"])])

    # Key points: first complete short sentence of each paragraph, or the opening line of each stanza.
    points: list[Item] = []
    skipped_long = 0
    candidates: list[tuple[int, str]] = []
    for i, _unit in enumerate(units):
        if poem:
            candidate = stanzas[i][0]
        else:
            usable = [s.strip() for s in text.paragraphs[i]
                      if _SENT_END.search(s.strip()) and len(s.split()) <= MAX_KEY_POINT_WORDS]
            if not usable:
                skipped_long += 1
                continue
            candidate = usable[0]
        candidate = _norm(candidate)
        if not candidate or len(candidate.split()) > MAX_KEY_POINT_WORDS:
            skipped_long += 1
            continue
        if candidate in [c for _, c in candidates]:
            continue  # a refrain repeated in every stanza
        candidates.append((i, candidate))
    if len(candidates) > MAX_KEY_POINTS:  # spread evenly over the chapter, keeping the first and last
        last = len(candidates) - 1
        picks = sorted({round(k * last / (MAX_KEY_POINTS - 1)) for k in range(MAX_KEY_POINTS)})
        candidates = [candidates[k] for k in picks]
    for i, candidate in candidates:
        points.append(Item("", [candidate], _source(chapter, unit_pages[i], i + 1, poem)))
    if "key_points" in allowed and not points and units:
        warnings.append("No short complete sentence or line could be picked as a key point without cutting text.")
    add("key_points", points)

    # Words and meanings: only the book's own word list.
    words = [(_norm(w), _norm(m)) for w, m in text.words] if subject.vocabulary == "book_word_list" else []
    vocab_page = _vocab_page(chapter) if words else None
    word_items = [Item("", [f"{w} – {m}"], _source(chapter, vocab_page, None, poem, "book's word list")) for w, m in words]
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
        add("poem_notes", notes)

    # How it's asked
    how: list[Item] = []
    qtypes = exam.question_types(subject_name)
    chapter_words = set(_TOKEN.findall(" ".join(units)))
    matched = [v for v in (verified or []) if _matches(v, chapter_words, words)]
    if qtypes and qtypes.get("types"):
        labels = [str(t.get("label", "")) for t in qtypes["types"] if t.get("label")]
        src = Source(note=f"exam profile {exam.id}: {qtypes.get('source', '')}")
        group: list[str] = []
        for label in labels:
            if group and not fits([*group, label], "Question types in this exam"):
                how.append(Item("", group, src, "Question types in this exam"))
                group = []
            group.append(label)
        if group:
            how.append(Item("", group, src, "Question types in this exam"))
    elif "how_its_asked" in allowed:
        warnings.append(f"The exam profile has no verified question types for {subject_name}, so 'How it's asked' shows none.")
    for v in matched:
        how.append(Item("", [f"{lab['exam_q']} {v.q}: {v.prompt}"], Source(note=v.source), None, {"question": v.q}))
    add("how_its_asked", how)

    # Practice MCQs
    mcqs: list[Item] = []
    for v in matched[:MAX_EXAM_MCQS]:
        q_lines = [v.prompt, *[f"({i}) {o}" for i, o in enumerate(v.options, 1)]]
        if not fits(q_lines):
            warnings.append(f"Past question Q{v.q} is longer than {MAX_WORDS} words on one slide, so it is not used.")
            continue
        mcqs.append(Item("", q_lines, Source(note=f"official past paper, {v.key}"), None,
                         {"answer": v.answer, "answer_text": [v.options[a - 1] for a in v.answer], "origin": "answer key"}))
    if "word_meaning" in subject.mcq_templates and len(words) >= 4:
        meanings = [m for _, m in words]
        for i, (w, m) in enumerate(words):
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
            mcqs.append(Item("", q_lines, _source(chapter, vocab_page, None, poem, "book's word list"), None,
                             {"answer": [pos + 1], "answer_text": [m], "origin": "book's word list"}))
    if "practice_mcqs" in allowed and not mcqs:
        warnings.append("No practice MCQ could be made: no verified past question matches this chapter and the book "
                        "gives fewer than four word meanings.")
    add("practice_mcqs", mcqs)

    # Quick revision
    revision: list[Item] = []
    pool = [p.lines[0] for p in points] + [f"{w} – {m}" for w, m in words[:4]]
    group = []
    for line in pool:
        if group and not fits([*group, line]):
            revision.append(Item("", group, Source(note="from the sections above")))
            group = []
        group.append(line)
    if group:
        revision.append(Item("", group, Source(note="from the sections above")))
    add("quick_revision", revision)

    if skipped_long and not poem:
        warnings.append(f"{skipped_long} paragraph(s) had no complete sentence of {MAX_KEY_POINT_WORDS} words or fewer; "
                        "nothing was cut to fit.")
    return Outline(chapter.lesson_id, exam.id, subject.id, poem, sections, warnings)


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
