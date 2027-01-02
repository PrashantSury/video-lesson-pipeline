"""Build source-backed exam-prep lesson JSON from Sprint 8.3 outlines. Deterministic, no AI."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import logging
import os
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from vlp.audio.marathi_numbers import number_words, spell_digits
from vlp.config import ConfigError, Series
from vlp.figures import image_mapping
from vlp.lessons import exam_outline, textbook_lesson, v2_adapter
from vlp.lessons.exam_outline import (
    STATUS_CODES,
    STATUS_INSUFFICIENT_SOURCE,
    Outline,
    build_outline,
    load_verified_questions,
    validate_outline,
)
from vlp.lessons.exam_profiles import (
    SECTION_TITLES,
    SECTION_TITLES_MR,
    ExamProfile,
    ProfileError,
    SubjectProfile,
    load_exam_profile,
    load_subject_profile,
    sections_for,
)
from vlp.lessons.lesson import Lesson, LessonError
from vlp.lessons.lesson import validate as validate_lesson
from vlp.lessons.textbook_lesson import TextbookLessonError
from vlp.sources import answer_keys, textbook
from vlp.util import sha256_file

LESSON_SCHEMA_VERSION = 2
OUTLINE_RULES_VERSION = "sprint-9.1"
DEFAULT_THINKING_SECONDS = 6
DEFAULT_DURATION_MIN = 180.0
DEFAULT_DURATION_MAX = 420.0
PIPELINE_VERSION_V2 = v2_adapter.PIPELINE_VERSION_V2
_log = logging.getLogger(__name__)


def _v2_enabled(style: dict[str, Any], use_v2: bool | None = None) -> bool:
    if use_v2 is not None:
        return bool(use_v2)
    raw = str((style.get("exam_prep") or {}).get("pipeline_version") or PIPELINE_VERSION_V2).strip().casefold()
    return raw != "v1"

_LANG_TO_NAME = {
    "mr": "marathi",
    "marathi": "marathi",
    "en": "english",
    "english": "english",
    "hi": "hindi",
    "hindi": "hindi",
}
_LANG_TO_CODE = {v: k for k, v in (("mr", "marathi"), ("en", "english"), ("hi", "hindi"))}
_OCR_LANG = {"mr": "mar", "en": "eng", "hi": "hin"}
_OPTION_PREFIX = re.compile(r"^\(\d+\)\s*")

PROGRESS_MESSAGES = {
    "reading": "Reading textbook",
    "preparing": "Preparing exam-focused lesson",
    "checking": "Checking lesson content",
    "slides": "Building slides",
    "narration": "Preparing narration",
    "rendering": "Making video",
    "ready": "Ready for review",
    "kept": "Ready for review",
    "needs_review": "Needs review",
    "insufficient_source_content": "Not enough source content",
    "blocked": "Needs review",
}


@dataclass(frozen=True)
class ProfileSelection:
    exam: str
    class_: str
    subject: str
    language: str
    exam_profile: ExamProfile
    subject_profile: SubjectProfile
    allowed_sections: list[str]

    @property
    def label(self) -> str:
        return self.exam_profile.name

    @property
    def version(self) -> Any:
        return self.exam_profile.data.get("version", 1)


def _norm_lang_code(language: str) -> str:
    raw = language.strip().casefold()
    if raw in _LANG_TO_CODE:
        return _LANG_TO_CODE[raw]
    if raw in _LANG_TO_NAME:
        return _LANG_TO_CODE.get(_LANG_TO_NAME[raw], raw)
    return raw


def _language_matches(target: str, configured: Any) -> bool:
    code = _norm_lang_code(target)
    name = _LANG_TO_NAME.get(code, code)
    values = configured if isinstance(configured, list) else [configured]
    for item in values:
        text = str(item or "").strip().casefold()
        if not text:
            continue
        if text in {code, name} or _norm_lang_code(text) == code:
            return True
        tokens = set(re.findall(r"[a-z]+", text))
        if name in tokens:
            return True
    return False


def resolve_profiles(series: Series, episode: str | None = None) -> ProfileSelection:
    """Resolve and validate exam profile, subject profile, and lesson language without guessing."""
    ep = series.episode(episode) if episode else {}
    src = dict(series.data.get("sources") or {})
    exam = str(ep.get("exam") or series.data.get("exam") or src.get("exam") or "").strip()
    class_ = str(ep.get("class") or series.data.get("class") or src.get("class") or "").strip()
    subject = str(ep.get("subject") or series.data.get("subject") or src.get("subject") or "").strip()
    raw_lang = ep.get("language") or series.data.get("language")
    language = _norm_lang_code(str(raw_lang)) if raw_lang else ""

    missing = [
        name for name, val in (("exam", exam), ("class", class_), ("subject", subject), ("language", language))
        if not val
    ]
    if missing:
        raise TextbookLessonError(
            "PROFILE_MISSING",
            f"Series metadata is incomplete: missing {', '.join(missing)}. Set the exam, class, subject, and language.",
        )

    try:
        exam_profile = load_exam_profile(series.sources_root, exam, class_)
    except ProfileError as exc:
        code = "PROFILE_MISSING" if "Profile not found" in str(exc) else "PROFILE_UNSUPPORTED"
        raise TextbookLessonError(
            code,
            f"Exam profile for {exam} ({class_}) is unavailable: {exc}",
        ) from exc

    supported = exam_profile.data.get("supported_languages")
    if supported and not _language_matches(language, supported):
        raise TextbookLessonError(
            "PROFILE_UNSUPPORTED",
            f"Language '{raw_lang}' is not supported by {exam_profile.name}.",
        )
    medium = exam_profile.data.get("medium")
    is_subject_lang_match = (
        subject.casefold() in {"marathi", "english", "hindi"}
        and language == _norm_lang_code(subject)
        and bool(exam_profile.sections_for(subject))
    )
    if (
        (not supported)
        and medium
        and str(medium).casefold() != "unknown"
        and not _language_matches(language, medium)
        and not is_subject_lang_match
    ):
        raise TextbookLessonError(
            "PROFILE_UNSUPPORTED",
            f"Language '{raw_lang}' does not match {exam_profile.name} medium ({medium}).",
        )

    # Reject language mismatches on single-language subject profiles (never default to Marathi).
    if subject.casefold() in {"marathi", "english", "hindi"}:
        expected = _norm_lang_code(subject)
        if language != expected:
            raise TextbookLessonError(
                "PROFILE_UNSUPPORTED",
                f"Subject '{subject}' does not match lesson language '{raw_lang}'.",
            )

    try:
        subject_profile = load_subject_profile(series.sources_root, subject, language=language)
    except ProfileError as exc:
        code = "PROFILE_MISSING" if "Profile not found" in str(exc) else "PROFILE_UNSUPPORTED"
        raise TextbookLessonError(
            code,
            f"Subject profile for '{subject}' ({language}) is unavailable: {exc}",
        ) from exc

    if not exam_profile.sections_for(subject):
        raise TextbookLessonError(
            "PROFILE_UNSUPPORTED",
            f"Subject '{subject}' is not configured in {exam_profile.name}.",
        )

    allowed = sections_for(exam_profile, subject_profile, subject)
    if not allowed:
        raise TextbookLessonError(
            "PROFILE_UNSUPPORTED",
            f"No shared lesson sections are configured for {subject} in {exam_profile.name}.",
        )

    return ProfileSelection(
        exam=exam,
        class_=class_,
        subject=subject,
        language=language,
        exam_profile=exam_profile,
        subject_profile=subject_profile,
        allowed_sections=allowed,
    )


def canonical_chapter_title(series: Series, pdf_path: Path, chapter: textbook.Chapter, lang: str = "mar") -> str:
    """Resolve the canonical contents-page chapter title so poem markers like (कविता)/(प्रार्थना) stay intact."""
    cache = series.out_dir / "textbook-contents.json"
    try:
        contents = textbook.cached_contents(pdf_path, cache, lang=lang, allow_ocr=False)
    except (OSError, ValueError, textbook.TextbookError):
        return chapter.title

    for entry in contents.chapters:
        if chapter.pdf_start is not None and entry.pdf_start == chapter.pdf_start:
            return entry.title
    target_core = textbook.squash(textbook.title_core(chapter.title))
    for entry in contents.chapters:
        if entry.number == chapter.number and (
            not target_core or textbook.squash(textbook.title_core(entry.title)) == target_core
        ):
            return entry.title
    for entry in contents.chapters:
        if target_core and textbook.squash(textbook.title_core(entry.title)) == target_core:
            return entry.title
    return chapter.title


def _spoken(text: str, language: str, subject: str = "") -> str:
    cleaned = unicodedata.normalize("NFC", " ".join(str(text or "").split()))
    if not cleaned:
        return ""
    if language == "mr":
        from vlp.audio.speech import normalize_marathi_spoken_context

        cleaned = normalize_marathi_spoken_context(cleaned, subject=subject)
        cleaned = spell_digits(cleaned)
        if "%" in cleaned:
            cleaned = " ".join(cleaned.replace("%", " ").split())
    return cleaned


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[।.!?])\s+")


def _is_pair_items(items: list[str]) -> bool:
    if not items:
        return False
    seps = (" × ", "×", " ⇄ ", "⇄", " ↔ ", "↔", " – ", " — ", " - ", " : ")
    hits = sum(1 for item in items if any(sep in item for sep in seps))
    return hits >= max(1, (len(items) + 1) // 2)


def _cued_explanation_say(
    explanation: str,
    points: list[str],
    language: str,
    subject: str = "",
) -> tuple[list[str], int]:
    """Split explanation into sentence-level @b1..@bK cued narration lines for progressive reveals."""
    spoken_full = _spoken(explanation, language, subject=subject)
    if not spoken_full:
        return ["MISSING"], 0
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(spoken_full) if s.strip()]
    if not sentences:
        sentences = [spoken_full]
    cue_cap = max(1, len(points))
    say_lines: list[str] = []
    cue_count = 0
    for idx, sent in enumerate(sentences, 1):
        pause = "0.5" if idx == len(sentences) else "0.3"
        if idx <= cue_cap:
            cue_count = idx
            say_lines.append(f"@b{idx} ex:{sent}|{pause}")
        else:
            say_lines.append(f"ex:{sent}|{pause}")
    return say_lines, cue_count


def _spoken_number(n: int, language: str) -> str:
    return number_words(n) if language == "mr" else str(n)


def _strip_end_punct(text: str) -> str:
    return text.strip().rstrip("।.!?")


def _safe_slide_id(section_id: str, index: int, used: set[str]) -> str:
    short_map = {
        "hook": "hook",
        "key_points": "kp",
        "words_and_meanings": "vocab",
        "poem_notes": "poem",
        "how_its_asked": "asked",
        "practice_mcqs": "mcq",
        "quick_revision": "recap",
    }
    stem = short_map.get(section_id, re.sub(r"[^a-z0-9]+", "-", section_id.casefold()).strip("-") or "slide")
    candidate = f"s{index:02d}-{stem}"[:32].rstrip("-")
    if candidate not in used:
        used.add(candidate)
        return candidate
    suffix = 2
    while f"{candidate[:28]}-{suffix}" in used:
        suffix += 1
    unique = f"{candidate[:28]}-{suffix}"
    used.add(unique)
    return unique


def _localized_section_title(section_id: str, language: str) -> str:
    if language == "mr":
        return SECTION_TITLES_MR.get(section_id, SECTION_TITLES.get(section_id, section_id))
    return SECTION_TITLES.get(section_id, section_id)


def _series_labels(series: Series, language: str) -> dict[str, Any]:
    defaults: dict[str, Any]
    if language == "mr":
        defaults = {
            "answer": "उत्तर",
            "option": "पर्याय",
            "kinds": {
                "hook": SECTION_TITLES_MR["hook"],
                "steps": SECTION_TITLES_MR["words_and_meanings"],
                "flow": "पायऱ्या",
                "mcq": SECTION_TITLES_MR["practice_mcqs"],
                "practice": "सराव",
                "recap": SECTION_TITLES_MR["quick_revision"],
                "text": "माहिती",
            },
        }
    else:
        defaults = {
            "answer": "Answer",
            "option": "Option",
            "kinds": {
                "hook": "Hook",
                "steps": "Words and meanings",
                "flow": "Steps",
                "mcq": "Practice MCQ",
                "practice": "Practice",
                "recap": "Quick revision",
                "text": "Notes",
            },
        }
    custom = series.data.get("labels") or {}
    merged = dict(defaults)
    for k, v in custom.items():
        if k == "kinds" and isinstance(v, dict):
            merged["kinds"] = {**defaults["kinds"], **v}
        else:
            merged[k] = v
    return merged


def _format_duration_human(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    if mins == 0:
        return f"{secs} sec"
    if secs == 0:
        return f"{mins} min"
    return f"{mins} min {secs} sec"


def _estimate_slide_seconds(slide: dict[str, Any], style: dict[str, Any]) -> float:
    tail_pad = float((style.get("render") or {}).get("tail_pad", 1.2))
    total = 0.4
    visible_words = 0
    for key in ("title", "subtitle", "badge", "heading", "tag", "q", "q2", "tip", "next"):
        if slide.get(key):
            visible_words += len(str(slide[key]).split())
    for key in ("body", "points", "options"):
        for item in slide.get(key) or []:
            visible_words += len(str(item).split())
    for row in slide.get("rows") or []:
        if isinstance(row, dict):
            if row.get("pair"):
                visible_words += sum(len(str(p).split()) for p in row["pair"])
            elif row.get("t"):
                visible_words += len(str(row["t"]).split())

    for item in slide.get("say") or []:
        if isinstance(item, dict):
            if "timer" in item:
                total += float(item["timer"]) + 0.5
                continue
            if "pause" in item:
                total += float(item["pause"])
                continue
            text = str(item.get("text") or "")
            pause = float(item.get("pause_after", 0.35))
        else:
            raw = str(item).strip()
            if raw.startswith("~") and raw.endswith("t"):
                total += float(raw[1:-1]) + 0.5
                continue
            if raw.startswith("~"):
                total += float(raw[1:])
                continue
            pause = 0.35
            if "|" in raw:
                head, tail = raw.rsplit("|", 1)
                try:
                    pause = float(tail)
                    raw = head
                except ValueError:
                    pass
            # Drop cue tokens (@q, @o1, etc.) and style prefixes when estimating word count.
            tokens = [t for t in raw.split() if not t.startswith("@")]
            text = " ".join(tokens)
            text = re.sub(r"^(?:[a-z]{2,3}:|hook:|q:|ans:|ex:|n:)", "", text, flags=re.IGNORECASE).strip()
        words = len(text.split())
        # Spoken TTS averages ~2.15 words/sec for Marathi/English pedagogical pacing.
        total += (words / 2.15 if words else 0.0) + pause

    read_floor = max(4.0, visible_words * 0.42)
    return round(max(read_floor, total) + tail_pad, 2)


def measured_duration_note(
    measured: float,
    *,
    style: dict[str, Any],
    usable: bool,
    render_complete: bool = True,
    mcq_count: int,
    has_vocab: bool = True,
    poem: bool = False,
    slide_count: int = 0,
) -> tuple[str, str | None]:
    """Return (plain-English duration_note, over_limit_warning) using measured seconds."""
    qa_cfg = dict(style.get("qa") or {})
    min_sec = float(qa_cfg.get("duration_min", DEFAULT_DURATION_MIN))
    max_sec = float(qa_cfg.get("duration_max", DEFAULT_DURATION_MAX))
    label = _format_duration_human(measured)

    if not render_complete:
        return f"{label} — The rendered video is incomplete and needs review.", None

    if measured < min_sec:
        if not usable:
            return (
                f"{label} — Required source content is incomplete, so this lesson needs review.",
                None,
            )
        if poem and mcq_count == 0 and not has_vocab:
            reason = "This poem/prayer has no verified practice questions or word list in the textbook."
        elif mcq_count == 0:
            reason = "This chapter has no verified practice questions in the available source."
        else:
            reason = "Available source content is concise."
        return f"{label} — {reason} Nothing was added just to increase the length.", None

    if measured > max_sec:
        warn = (
            f"{label} — Lesson exceeds the {_format_duration_human(max_sec)} target because it retains "
            f"{slide_count} source-backed slides and {mcq_count} practice MCQs."
        )
        return warn, warn

    return f"{label} — Natural lesson duration within the 3–7 minute range.", None


def duration_summary(
    estimated_seconds: float,
    *,
    actual_seconds: float | None,
    style: dict[str, Any],
    outline: Outline,
    validation: dict[str, Any],
    mcq_count: int,
) -> tuple[str, bool, str | None]:
    """Return (note, short_justified, long_warning) using actual duration when available."""
    qa_cfg = dict(style.get("qa") or {})
    min_sec = float(qa_cfg.get("duration_min", DEFAULT_DURATION_MIN))
    measured = actual_seconds if actual_seconds is not None else estimated_seconds
    usable = bool(validation.get("usable"))
    has_vocab = any(s.id == "words_and_meanings" and s.items for s in outline.sections)
    slide_count = sum(len(s.items) for s in outline.sections)
    note, long_warn = measured_duration_note(
        measured,
        style=style,
        usable=usable,
        mcq_count=mcq_count,
        has_vocab=has_vocab,
        poem=bool(outline.poem),
        slide_count=slide_count,
    )
    short_justified = bool(usable and measured < min_sec)
    return note, short_justified, long_warn


def _convert_vocab_slide(item: exam_outline.Item, language: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    say: list[Any] = []
    for idx, line in enumerate(item.lines, 1):
        clean_line = str(line).strip()
        if " – " in clean_line:
            word, meaning = clean_line.split(" – ", 1)
        elif " - " in clean_line:
            word, meaning = clean_line.split(" - ", 1)
        else:
            rows.append({"t": clean_line, "color": "blue"})
            say.append(f"@r{idx} ex:{_spoken(clean_line, language)}|0.4")
            continue
        word_c, meaning_c = word.strip(), meaning.strip()
        rows.append({"pair": [word_c, meaning_c], "color": "blue"})
        connector = "म्हणजे" if language == "mr" else "means"
        w_sp = _spoken(_strip_end_punct(word_c), language)
        m_sp = _spoken(_strip_end_punct(meaning_c), language)
        spoken_pair = f"{w_sp} {connector} {m_sp}."
        say.append(f"@r{idx} ex:{spoken_pair}|0.45")
    return {
        "kind": "steps",
        "heading": item.heading or _localized_section_title("words_and_meanings", language),
        "rows": rows,
        "say": say,
    }


def _convert_mcq_slide(
    item: exam_outline.Item,
    language: str,
    thinking_seconds: int,
) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    extra = dict(item.extra or {})
    prompt = str(item.lines[0]).strip() if item.lines else ""
    options = [_OPTION_PREFIX.sub("", str(line)).strip() for line in item.lines[1:]]
    raw_answers = extra.get("answer")
    if isinstance(raw_answers, int) and not isinstance(raw_answers, bool):
        answers = [raw_answers]
    elif isinstance(raw_answers, list):
        answers = [a for a in raw_answers if type(a) is int]
    else:
        answers = []

    if not prompt or len(options) < 2:
        errors.append("Practice MCQ is missing prompt or options.")
        return {}, errors
    if not answers or len(answers) != (len(raw_answers) if isinstance(raw_answers, list) else 1):
        errors.append("Practice MCQ has invalid answer index metadata.")
        return {}, errors
    if any(not 1 <= a <= len(options) for a in answers):
        errors.append("Practice MCQ answer index is out of range.")
        return {}, errors

    origin = str(extra.get("origin") or item.source.note or "source_text")
    qref = extra.get("question_ref")
    if len(answers) > 1 and not (isinstance(qref, dict) and qref.get("key") and qref.get("q")):
        errors.append("Multiple-answer MCQ must cite a verified official question reference.")
        return {}, errors

    # Verify stored answer_text matches the selected options if present.
    expected_texts = [options[a - 1] for a in answers]
    if extra.get("answer_text") is not None:
        raw_texts = extra["answer_text"]
        text_list = raw_texts if isinstance(raw_texts, list) else [raw_texts]
        recorded_texts = [str(x).strip() for x in text_list]
        if len(recorded_texts) != len(expected_texts) or any(
            unicodedata.normalize("NFC", " ".join(r.split())) != unicodedata.normalize("NFC", " ".join(e.split()))
            for r, e in zip(recorded_texts, expected_texts, strict=True)
        ):
            errors.append("Practice MCQ answer text does not match the selected options.")
            return {}, errors

    say: list[Any] = [f"@q q:{_spoken(prompt, language)}|0.55"]
    for i, opt in enumerate(options, 1):
        opt_label = f"पर्याय {_spoken_number(i, language)}" if language == "mr" else f"Option {i}"
        say.append(f"@o{i} n:{opt_label}: {_spoken(opt, language)}|0.3")
    say.append({"timer": int(thinking_seconds)})

    if len(answers) == 1:
        ans_idx = answers[0]
        opt_spoken = _spoken(options[ans_idx - 1], language)
        if language == "mr":
            ans_line = f"@ans ans:बरोबर उत्तर पर्याय {_spoken_number(ans_idx, language)}, {opt_spoken}."
        else:
            ans_line = f"@ans ans:The correct answer is option {ans_idx}, {opt_spoken}."
        say.append(f"{ans_line}|0.5")
    else:
        if language == "mr":
            chosen = " आणि ".join(
                f"पर्याय {_spoken_number(a, language)} ({_spoken(options[a - 1], language)})"
                for a in answers
            )
            ans_line = f"@ans ans:बरोबर उत्तरे {chosen} आहेत."
        else:
            chosen = " and ".join(f"option {a} ({_spoken(options[a - 1], language)})" for a in answers)
            ans_line = f"@ans ans:The accepted answers are {chosen}."
        say.append(f"{ans_line}|0.5")

    why_text = str(extra.get("why") or extra.get("explanation") or "").strip()
    if why_text:
        say.append(f"@why ex:{_spoken(why_text, language)}|0.5")

    slide: dict[str, Any] = {
        "kind": "mcq",
        "q": prompt,
        "options": options,
        "answer": answers[0] if len(answers) == 1 else list(answers),
        "answer_text": expected_texts,
        "origin": origin,
        "thinking_seconds": int(thinking_seconds),
        "say": say,
    }
    if item.heading:
        slide["tag"] = item.heading
    elif len(answers) > 1:
        slide["tag"] = "एकापेक्षा जास्त योग्य उत्तरे" if language == "mr" else "Multiple correct answers"
    if isinstance(qref, dict) and qref.get("key") and qref.get("q"):
        slide["question_ref"] = {"key": str(qref["key"]), "q": int(qref["q"])}
    if why_text:
        slide["why"] = why_text
    return slide, errors


def _convert_revision_slides(item: exam_outline.Item, language: str) -> list[dict[str, Any]]:
    heading = item.heading or _localized_section_title("quick_revision", language)
    points = [str(line).strip() for line in item.lines if str(line).strip()]
    heading_words = len(heading.split())
    groups: list[list[str]] = []
    current: list[str] = []
    current_words = heading_words
    for pt in points:
        pt_words = len(pt.split())
        if current and current_words + pt_words > exam_outline.MAX_WORDS:
            groups.append(current)
            current = [pt]
            current_words = heading_words + pt_words
        else:
            current.append(pt)
            current_words += pt_words
    if current:
        groups.append(current)

    built: list[dict[str, Any]] = []
    for group in groups or [[]]:
        say: list[Any] = []
        for idx, pt in enumerate(group, 1):
            if " – " in pt:
                w, m = pt.split(" – ", 1)
                conn = "म्हणजे" if language == "mr" else "means"
                spoken_pt = f"{_spoken(_strip_end_punct(w), language)} {conn} {_spoken(_strip_end_punct(m), language)}."
            else:
                spoken_pt = _spoken(pt, language)
            say.append(f"@p{idx} ex:{spoken_pt}|0.35")
        built.append({
            "kind": "recap",
            "heading": heading,
            "points": group,
            "say": say,
        })
    return built


def _convert_item(
    section_id: str,
    item: exam_outline.Item,
    start_idx: int,
    used_ids: set[str],
    *,
    language: str,
    first_in_section: bool,
    thinking_seconds: int,
    style: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    section_title = _localized_section_title(section_id, language)

    if section_id == "hook":
        title = str(item.lines[0]).strip() if item.lines else ""
        subtitle = str(item.lines[1]).strip() if len(item.lines) > 1 else ""
        badge = str(item.heading or section_title).strip()
        say: list[Any] = [f"@title hook:{_spoken(title, language)}|0.4"]
        if subtitle:
            say.append(f"hook:{_spoken(subtitle, language)}|0.35")
        say.append(f"@badge hook:{_spoken(badge, language)}|0.4")
        slide: dict[str, Any] = {
            "kind": "hook",
            "title": title,
            "badge": badge,
            "say": say,
        }
        if subtitle:
            slide["subtitle"] = subtitle
        raw_slides = [slide]
    elif section_id == "words_and_meanings":
        raw_slides = [_convert_vocab_slide(item, language)]
    elif section_id == "practice_mcqs":
        mcq_slide, errors = _convert_mcq_slide(item, language, thinking_seconds)
        if errors:
            return [], errors
        raw_slides = [mcq_slide]
    elif section_id == "quick_revision":
        raw_slides = _convert_revision_slides(item, language)
    else:
        body = [str(line).strip() for line in item.lines if str(line).strip()]
        heading = item.heading or section_title
        raw_slides = [{
            "kind": "text",
            "heading": heading,
            "body": body,
            "say": [f"@b{idx} n:{_spoken(line, language)}|0.4" for idx, line in enumerate(body, 1)],
        }]

    extra = item.extra if isinstance(item.extra, dict) else {}
    parent_cid = str(item.slide_id or extra.get("content_id") or "").strip()
    if not parent_cid:
        fallback_payload = "\n".join([str(item.heading or ""), *(str(x) for x in item.lines)])
        parent_cid = f"{section_id}:{hashlib.sha256(fallback_payload.encode('utf-8')).hexdigest()[:12]}"
    outline_item_id = str(item.id or parent_cid).strip()

    out_slides: list[dict[str, Any]] = []
    is_split = len(raw_slides) > 1
    for offset, sl in enumerate(raw_slides):
        sl["id"] = _safe_slide_id(section_id, start_idx + offset, used_ids)
        if is_split:
            child_payload = json.dumps({
                "kind": sl.get("kind"),
                "heading": sl.get("heading"),
                "points": sl.get("points"),
                "body": sl.get("body"),
                "rows": sl.get("rows"),
                "part": offset + 1,
            }, sort_keys=True, ensure_ascii=False)
            child_digest = hashlib.sha256(child_payload.encode("utf-8")).hexdigest()[:8]
            sl["parent_content_id"] = parent_cid
            sl["content_id"] = f"{parent_cid}:part-{offset + 1:02d}-{child_digest}"
        else:
            sl["content_id"] = parent_cid
        sl["outline_slide_id"] = outline_item_id
        sl["section_id"] = section_id
        sl["section_title"] = section_title
        from vlp.lessons.teaching import classify

        classify(sl)
        sl["narration_kind"] = item.narration_kind or "copied_slide_text"
        sl["narration_is_explanation"] = False
        sl["provenance"] = asdict(item.source)

        if extra.get("sources"):
            sl["sources"] = list(extra["sources"])
        if extra.get("entry_ids"):
            sl["entry_ids"] = list(extra["entry_ids"])
        if extra.get("derived_from"):
            sl["derived_from"] = list(extra["derived_from"])
        if item.source.derived_from and "derived_from" not in sl:
            sl["derived_from"] = list(item.source.derived_from)
        if item.source.source_url:
            sl["source_url"] = item.source.source_url
        if item.source.related_urls:
            sl["related_urls"] = list(item.source.related_urls)
        if first_in_section and offset == 0:
            sl["chapter"] = section_title
        sl["estimated_seconds"] = _estimate_slide_seconds(sl, style)
        out_slides.append(sl)
    return out_slides, errors


def outline_to_lesson(
    outline: Outline,
    validation: dict[str, Any],
    profile: ProfileSelection,
    *,
    chapter_title: str,
    source_meta: dict[str, Any],
    series: Series,
    input_digest: str,
    episode: str,
) -> dict[str, Any]:
    """Convert a validated Sprint 8.3 Outline into an automatic exam-prep Lesson JSON (schema_version=2)."""
    if not validation.get("usable"):
        code = (
            "INSUFFICIENT_SOURCE_CONTENT"
            if validation.get("status_code") == STATUS_CODES[STATUS_INSUFFICIENT_SOURCE]
            else "OUTLINE_NEEDS_REVIEW"
        )
        issues = validation.get("errors") or validation.get("warnings") or ["Lesson outline failed quality validation."]
        raise TextbookLessonError(code, " ".join(str(x) for x in issues[:3]))

    style = series.style()
    exam_cfg = dict(style.get("exam_prep") or {})
    thinking_seconds = int(exam_cfg.get("thinking_seconds", DEFAULT_THINKING_SECONDS))

    slides: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    seen_content_ids: set[str] = set()
    section_summaries: list[dict[str, Any]] = []
    slide_idx = 0
    mcq_count = 0

    for section in outline.sections:
        if section.id not in profile.allowed_sections or not section.items:
            continue
        created_in_section = 0
        for item in section.items:
            built_slides, errs = _convert_item(
                section.id,
                item,
                slide_idx + 1,
                used_ids,
                language=profile.language,
                first_in_section=(created_in_section == 0),
                thinking_seconds=thinking_seconds,
                style=style,
            )
            if errs:
                raise TextbookLessonError("OUTLINE_NEEDS_REVIEW", " ".join(errs))
            for slide in built_slides:
                cid = str(slide.get("content_id") or "").strip()
                if not cid:
                    raise TextbookLessonError("OUTLINE_NEEDS_REVIEW", "Slide is missing a stable content identifier.")
                if cid in seen_content_ids:
                    raise TextbookLessonError(
                        "OUTLINE_NEEDS_REVIEW",
                        f"Duplicate stable content identifier detected: {cid}.",
                    )
                seen_content_ids.add(cid)
                slide_idx += 1
                if slide.get("kind") in ("mcq", "practice"):
                    mcq_count += 1
                slides.append(slide)
                created_in_section += 1
        if created_in_section:
            section_summaries.append({
                "id": section.id,
                "title": _localized_section_title(section.id, profile.language),
                "slide_count": created_in_section,
            })

    if not slides:
        raise TextbookLessonError("INSUFFICIENT_SOURCE_CONTENT", "No educational slides could be retained from this outline.")

    estimated_seconds = round(sum(float(s.get("estimated_seconds") or 0.0) for s in slides), 2)
    duration_note, short_justified, long_warn = duration_summary(
        estimated_seconds,
        actual_seconds=None,
        style=style,
        outline=outline,
        validation=validation,
        mcq_count=mcq_count,
    )
    warnings = list(validation.get("warnings") or [])
    if long_warn and long_warn not in warnings:
        warnings.append(long_warn)

    clean_title = outline.title or chapter_title
    yt_title = f"{clean_title} — {profile.exam_profile.name}"[:100]
    footer = f"{profile.exam_profile.name} • {profile.subject_profile.id.title()}"
    labels = _series_labels(series, profile.language)

    # YouTube chapters only apply when >=3 unique chapters exist, which section markers provide automatically.
    intro = f"{clean_title} ({profile.exam_profile.name})"
    sources_note = source_meta.get("path") or ""

    lesson_data: dict[str, Any] = {
        "schema_version": LESSON_SCHEMA_VERSION,
        "id": episode,
        "slug": episode,
        "title": clean_title,
        "language": profile.language,
        "header": {
            "primary": profile.exam_profile.name,
            "secondary": clean_title,
            "footer": footer,
        },
        "labels": labels,
        "slides": slides,
        "thumb": {
            "primary": clean_title,
            "secondary": profile.exam_profile.name,
            "badge": _localized_section_title("hook", profile.language) if profile.language == "mr" else "Exam Prep",
        },
        "youtube": {
            "title": yt_title,
            "intro": intro,
            "tags": [profile.exam_profile.exam, profile.class_, profile.subject, clean_title],
            "hashtags": [],
            "sources_note": sources_note,
        },
        "meta": {
            "schema_version": LESSON_SCHEMA_VERSION,
            "generated_by": "exam_prep",
            "lesson_origin": "auto_exam_prep",
            "exam": profile.exam,
            "class": profile.class_,
            "subject": profile.subject,
            "exam_profile_id": profile.exam_profile.id,
            "exam_profile_name": profile.exam_profile.name,
            "exam_profile_version": profile.version,
            "subject_profile_id": profile.subject_profile.id,
            "learning_objectives": list(outline.learning_objectives),
            "poem": bool(outline.poem),
            "sections": section_summaries,
            "quality_gate": {
                "status": validation["status"],
                "status_code": validation["status_code"],
                "usable": bool(validation["usable"]),
                "errors": list(validation.get("errors") or []),
                "warnings": warnings,
                "error_categories": list(validation.get("error_categories") or []),
                "warning_categories": list(validation.get("warning_categories") or []),
                "meaningful_content": dict(validation.get("meaningful_content") or {}),
            },
            "coverage": asdict(outline.coverage) if outline.coverage else None,
            "source": dict(source_meta),
            "stats": {
                "slide_count": len(slides),
                "mcq_count": mcq_count,
                "estimated_seconds": estimated_seconds,
                "duration_note": duration_note,
                "duration_short_justified": short_justified,
                "thinking_seconds": thinking_seconds,
            },
            "input_digest": input_digest,
            "fast_input_digest": compute_fast_digest(series, episode, profile=profile),
        },
    }

    lesson_obj = Lesson(series.lesson_path(episode), lesson_data)
    probs = validate_lesson(
        lesson_obj,
        dict(style.get("speech_rules") or {}),
        dict(style.get("voices") or {}),
        style=style,
    )
    if probs:
        raise TextbookLessonError(
            "OUTLINE_NEEDS_REVIEW",
            "Generated exam-prep lesson failed validation: " + "; ".join(probs[:3]),
        )
    cov_dict = asdict(outline.coverage) if outline.coverage else None
    lesson_data["meta"]["coverage"] = cov_dict
    return lesson_data


def _subject_profile_path(sources_root: Path, profile: ProfileSelection) -> Path:
    direct = sources_root / "subjects" / f"{profile.subject_profile.id}.yaml"
    if direct.is_file():
        return direct
    for parent in profile.exam_profile.path.parents:
        cand = parent / "subjects" / f"{profile.subject_profile.id}.yaml"
        if cand.is_file():
            return cand
    return direct


def _answer_keys_fingerprint(profile: ProfileSelection, sources_root: Path) -> list[dict[str, Any]]:
    """Deterministic digest of official answer-key files referenced by the selected exam profile."""
    refs = sorted({
        str(group.get("key") or "").strip()
        for group in profile.exam_profile.verified_questions()
        if isinstance(group, dict) and group.get("key")
    })
    entries: list[dict[str, Any]] = []
    for ref in refs:
        try:
            kpath = answer_keys.key_path(sources_root, ref)
        except (answer_keys.AnswerKeyError, ValueError):
            entries.append({"ref": ref, "invalid": True})
            continue
        exists = kpath.is_file()
        entries.append({
            "ref": ref,
            "exists": exists,
            "sha256": sha256_file(kpath) if exists else None,
        })
    return entries


def compute_fast_digest(
    series: Series,
    episode: str,
    *,
    profile: ProfileSelection | None = None,
    pipeline_version: str | None = None,
) -> str | None:
    """Quick fingerprint of PDF + profile + answer keys + topic + content settings without OCR."""
    try:
        sel = profile or resolve_profiles(series, episode)
        ep, pdf_path, _ = textbook_lesson.find_chapter(series, episode)
    except (TextbookLessonError, ConfigError, KeyError, ValueError):
        return None
    exam_bytes = sel.exam_profile.path.read_bytes() if sel.exam_profile.path.is_file() else b""
    subj_path = _subject_profile_path(series.sources_root, sel)
    subj_bytes = subj_path.read_bytes() if subj_path.is_file() else b""
    style = series.style()
    resolved_pipeline_version = pipeline_version or (PIPELINE_VERSION_V2 if _v2_enabled(style) else "v1")
    payload = {
        "rules_version": OUTLINE_RULES_VERSION,
        "schema_version": LESSON_SCHEMA_VERSION,
        "pipeline_version": resolved_pipeline_version,
        "exam_profile": hashlib.sha256(exam_bytes).hexdigest(),
        "subject_profile": hashlib.sha256(subj_bytes).hexdigest(),
        "answer_keys": _answer_keys_fingerprint(sel, series.sources_root),
        "subject": sel.subject,
        "language": sel.language,
        "pdf_checksum": sha256_file(pdf_path),
        "topic": str(ep.get("topic") or ""),
        "tb_ref": (ep.get("textbook") or {}).get("ref"),
        "labels": _series_labels(series, sel.language),
        "speech_rules": style.get("speech_rules") or {},
        "translit": style.get("translit") or {},
        "qa": style.get("qa") or {},
        "exam_prep": style.get("exam_prep") or {},
        "thinking_seconds": int((style.get("exam_prep") or {}).get("thinking_seconds", DEFAULT_THINKING_SECONDS)),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def needs_regeneration(series: Series, episode: str) -> bool:
    """True if an auto-generated lesson needs rebuilding because source/profile/keys/rules changed."""
    if _approved_or_protected(series, episode):
        return False
    path = series.lesson_path(episode)
    if not path.is_file():
        return is_exam_prep_target(series, episode)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    origin = classify_lesson_origin(data)
    if origin == "user_authored":
        return False
    if origin == "auto_legacy_template":
        return is_exam_prep_target(series, episode)
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    recorded = meta.get("fast_input_digest")
    current = compute_fast_digest(series, episode)
    if current is None:
        return True
    return recorded != current or image_mapping.refresh(series, episode, data, data)


def compute_input_digest(
    *,
    profile: ProfileSelection,
    pdf_checksum: str,
    extracted_text: str,
    canonical_title: str,
    style: dict[str, Any],
    sources_root: Path | None = None,
    labels: dict[str, Any] | None = None,
    pipeline_version: str | None = None,
) -> str:
    """Deterministic fingerprint of all inputs driving an exam-prep lesson build."""
    root = sources_root or profile.exam_profile.path.parents[2]
    exam_bytes = profile.exam_profile.path.read_bytes() if profile.exam_profile.path.is_file() else b""
    subj_path = _subject_profile_path(root, profile)
    subj_bytes = subj_path.read_bytes() if subj_path.is_file() else b""
    resolved_pipeline_version = pipeline_version or (PIPELINE_VERSION_V2 if _v2_enabled(style) else "v1")
    payload = {
        "rules_version": OUTLINE_RULES_VERSION,
        "schema_version": LESSON_SCHEMA_VERSION,
        "pipeline_version": resolved_pipeline_version,
        "exam_profile": hashlib.sha256(exam_bytes).hexdigest(),
        "subject_profile": hashlib.sha256(subj_bytes).hexdigest(),
        "answer_keys": _answer_keys_fingerprint(profile, root),
        "subject": profile.subject,
        "language": profile.language,
        "pdf_checksum": pdf_checksum,
        "canonical_title": canonical_title,
        "extracted_text": hashlib.sha256(extracted_text.encode("utf-8")).hexdigest(),
        "labels": labels or {},
        "speech_rules": style.get("speech_rules") or {},
        "translit": style.get("translit") or {},
        "qa": style.get("qa") or {},
        "exam_prep": style.get("exam_prep") or {},
        "thinking_seconds": int((style.get("exam_prep") or {}).get("thinking_seconds", DEFAULT_THINKING_SECONDS)),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def classify_lesson_origin(data: dict[str, Any]) -> str:
    """Track user_authored, auto_legacy_template, vs auto_exam_prep lessons safely."""
    raw_meta = data.get("meta")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    if meta.get("lesson_origin") == "auto_exam_prep" or meta.get("generated_by") == "exam_prep":
        return "auto_exam_prep"
    if meta.get("generated_by") == "template":
        return "auto_legacy_template"
    return "user_authored"


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    encoded = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        tmp.write_text(encoded, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _approved_or_protected(series: Series, episode: str) -> str | None:
    """Return protective state name if episode is already approved/uploaded/imported, else None."""
    state_file = series.out_dir / "state.json"
    if not state_file.is_file():
        return None
    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ep_state = (raw.get("episodes") or {}).get(episode) or {}
    state = str(ep_state.get("state") or "")
    if ep_state.get("imported"):
        return "imported"
    if state in {"approved", "uploaded"}:
        return state
    return None


def _write_outline_artifacts(
    series: Series,
    episode: str,
    outline: Outline,
    validation: dict[str, Any],
    chapter_text_dump: str,
) -> None:
    out_dir = series.episode_dir(episode)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(out_dir / "exam-outline.json", {**outline.to_json(), "validation": validation})
    txt = textbook_lesson.source_text_path(series, episode)
    txt.parent.mkdir(parents=True, exist_ok=True)
    tmp_txt = txt.with_suffix(".txt.tmp")
    try:
        tmp_txt.write_text(chapter_text_dump, encoding="utf-8")
        os.replace(tmp_txt, txt)
    finally:
        if tmp_txt.exists():
            tmp_txt.unlink(missing_ok=True)


def build_exam_lesson(
    series: Series,
    episode: str,
    *,
    force: bool = False,
    use_v2: bool | None = None,
) -> dict[str, Any]:
    """Generate and validate an exam-prep Lesson JSON from the series textbook chapter."""
    existing_data: dict[str, Any] = {}
    protected = _approved_or_protected(series, episode)
    lesson_path = series.lesson_path(episode)
    if protected and lesson_path.is_file():
        textbook_lesson.write_status(
            series,
            episode,
            "kept",
            label=f"Kept existing {protected} lesson",
            message=f"Existing {protected} lesson for {episode} was preserved and not overwritten.",
        )
        return {
            "step": "kept",
            "label": PROGRESS_MESSAGES["kept"],
            "kept_reason": f"Existing {protected} lesson preserved.",
            "episode": episode,
        }

    syllabus_ep = syllabus_subtopic_episode(series, episode)
    if syllabus_ep is not None:
        return build_syllabus_episode_lesson(series, episode, syllabus_ep, force=force)

    if lesson_path.is_file():
        try:
            existing_data = json.loads(lesson_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing_data = {}
        origin = classify_lesson_origin(existing_data)
        if origin == "user_authored":
            raise TextbookLessonError(
                "DRAFT" if (existing_data.get("meta") or {}).get("status") == "draft" else "APPROVED_PROTECTED",
                f"Existing user-authored lesson for {episode} was preserved. Move or remove it before generating automatically.",
            )

    textbook_lesson.write_status(series, episode, "finding", message=PROGRESS_MESSAGES["reading"])
    try:
        profile = resolve_profiles(series, episode)
    except TextbookLessonError as exc:
        textbook_lesson.write_status(series, episode, "failed", code=exc.code, message=exc.message)
        raise

    textbook_lesson.write_status(
        series,
        episode,
        "reading",
        label=PROGRESS_MESSAGES["reading"],
        exam_profile=profile.exam_profile.name,
        message=PROGRESS_MESSAGES["reading"],
    )
    try:
        ep, pdf_path, chapter = textbook_lesson.find_chapter(series, episode)
        ocr_lang = _OCR_LANG.get(profile.language, "mar")
        pages, method = textbook_lesson.read_pages(pdf_path, chapter, ocr_lang)
    except TextbookLessonError as exc:
        textbook_lesson.write_status(series, episode, "failed", code=exc.code, message=exc.message)
        raise

    canonical_title = canonical_chapter_title(series, pdf_path, chapter, ocr_lang)
    start_pdf = chapter.pdf_start or 1
    indexed_pages = [(start_pdf + idx, page_txt) for idx, page_txt in enumerate(pages)]
    printed_offset = (start_pdf - chapter.page) if (chapter.pdf_start and chapter.page) else None

    pdf_checksum = sha256_file(pdf_path)
    extracted_dump = "\n".join(f"--- PDF page {p} ---\n{txt}" for p, txt in indexed_pages)
    v2_active = _v2_enabled(series.style(), use_v2)
    input_digest = compute_input_digest(
        profile=profile,
        pdf_checksum=pdf_checksum,
        extracted_text=extracted_dump,
        canonical_title=canonical_title,
        style=series.style(),
        sources_root=series.sources_root,
        labels=_series_labels(series, profile.language),
        pipeline_version=PIPELINE_VERSION_V2 if v2_active else "v1",
    )

    if not force and lesson_path.is_file():
        try:
            existing_data = json.loads(lesson_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing_data = {}
        existing_meta = existing_data["meta"] if isinstance(existing_data.get("meta"), dict) else {}
        if (
            classify_lesson_origin(existing_data) == "auto_exam_prep"
            and existing_meta.get("input_digest") == input_digest
            and (existing_meta.get("quality_gate") or {}).get("usable")
        ):
            Lesson.load(lesson_path)
            if image_mapping.refresh(series, episode, existing_data, existing_data):
                _write_json_atomic(lesson_path, existing_data)
            stats = existing_meta.get("stats") or {}
            textbook_lesson.write_status(
                series,
                episode,
                "ready",
                chapter=canonical_title,
                pages=chapter.pages,
                method=method,
                exam_profile=profile.exam_profile.name,
                quality_status=(existing_meta.get("quality_gate") or {}).get("status"),
                warnings=(existing_meta.get("quality_gate") or {}).get("warnings") or [],
                slide_count=stats.get("slide_count", 0),
                mcq_count=stats.get("mcq_count", 0),
                estimated_seconds=stats.get("estimated_seconds", 0.0),
                duration_note=stats.get("duration_note", ""),
                message="Reused unchanged exam-prep lesson.",
            )
            return {"step": "kept", "label": PROGRESS_MESSAGES["kept"], "lesson": str(lesson_path)}

    textbook_lesson.write_status(
        series,
        episode,
        "preparing",
        chapter=canonical_title,
        pages=chapter.pages,
        method=method,
        exam_profile=profile.exam_profile.name,
        message=PROGRESS_MESSAGES["preparing"],
    )

    try:
        rel_pdf = pdf_path.relative_to(series.project.root).as_posix()
    except ValueError:
        rel_pdf = pdf_path.name
    doc_id = (ep.get("textbook") or {}).get("book") or pdf_path.stem

    outline_chapter = exam_outline.Chapter(
        lesson_id=episode,
        title=canonical_title,
        pages=indexed_pages,
        printed_offset=printed_offset,
        language=profile.language,
        source_document_id=str(doc_id),
        source_path=rel_pdf,
        extraction_method=method,
        source_checksum=pdf_checksum,
    )
    verified, q_warnings = load_verified_questions(profile.exam_profile, series.sources_root)
    outline = build_outline(
        outline_chapter,
        profile.exam_profile,
        profile.subject_profile,
        profile.subject,
        verified=verified,
        extra_warnings=q_warnings,
    )
    validation = validate_outline(outline)

    textbook_lesson.write_status(
        series,
        episode,
        "checking",
        chapter=canonical_title,
        pages=chapter.pages,
        method=method,
        exam_profile=profile.exam_profile.name,
        quality_status=validation["status"],
        warnings=list(validation.get("warnings") or []),
        message=PROGRESS_MESSAGES["checking"],
    )

    header_txt = "\n".join([
        f"Chapter: {canonical_title}",
        f"Exam profile: {profile.exam_profile.name}",
        f"Pages: {chapter.pages} ({method})",
        f"Quality: {validation['status']}",
        "",
        "== Text as read from the pages ==",
        extracted_dump,
        "",
    ])
    _write_outline_artifacts(series, episode, outline, validation, header_txt)

    if not validation["usable"]:
        code = (
            "INSUFFICIENT_SOURCE_CONTENT"
            if validation["status_code"] == STATUS_CODES[STATUS_INSUFFICIENT_SOURCE]
            else "OUTLINE_NEEDS_REVIEW"
        )
        reasons = validation.get("errors") or validation.get("warnings") or ["Lesson quality check blocked generation."]
        msg = " ".join(str(r) for r in reasons[:3])
        textbook_lesson.write_status(
            series,
            episode,
            "failed",
            code=code,
            chapter=canonical_title,
            pages=chapter.pages,
            method=method,
            exam_profile=profile.exam_profile.name,
            quality_status=validation["status"],
            warnings=list(validation.get("warnings") or []),
            errors=list(validation.get("errors") or []),
            message=msg,
        )
        raise TextbookLessonError(code, msg)

    source_meta = {
        "document_id": str(doc_id),
        "path": rel_pdf,
        "checksum": pdf_checksum,
        "content_checksum": hashlib.sha256(extracted_dump.encode("utf-8")).hexdigest(),
        "chapter_title": canonical_title,
        "pdf_pages": [p for p, _ in indexed_pages],
        "printed_pages": chapter.pages,
        "extraction_method": method,
    }
    try:
        lesson_data = outline_to_lesson(
            outline,
            validation,
            profile,
            chapter_title=canonical_title,
            source_meta=source_meta,
            series=series,
            input_digest=input_digest,
            episode=episode,
        )
    except TextbookLessonError as exc:
        textbook_lesson.write_status(
            series,
            episode,
            "failed",
            code=exc.code,
            chapter=canonical_title,
            pages=chapter.pages,
            method=method,
            exam_profile=profile.exam_profile.name,
            quality_status=validation["status"],
            message=exc.message,
        )
        raise

    if v2_active:
        try:
            depth_cfg = str((series.style().get("exam_prep") or {}).get("depth_profile") or "standard")
            v2_adapter.enrich_exam_lesson_v2(
                lesson_data,
                exam=profile.exam,
                class_=profile.class_,
                subject=profile.subject,
                language=profile.language,
                outline=outline,
                canonical_title=canonical_title,
                pdf_checksum=pdf_checksum,
                depth_profile=depth_cfg,
            )
            style_now = series.style()
            v2_slides = list(lesson_data.get("slides") or [])
            for sl in v2_slides:
                sl["estimated_seconds"] = _estimate_slide_seconds(sl, style_now)
            v2_est = round(sum(float(sl.get("estimated_seconds") or 0.0) for sl in v2_slides), 1)
            v2_mcqs = sum(1 for sl in v2_slides if sl.get("kind") in ("mcq", "practice"))
            v2_note, v2_short_justified, v2_long_warn = duration_summary(
                v2_est,
                actual_seconds=None,
                style=style_now,
                outline=outline,
                validation=validation,
                mcq_count=v2_mcqs,
            )
            stats_dict = lesson_data.setdefault("meta", {}).setdefault("stats", {})
            stats_dict["slide_count"] = len(v2_slides)
            stats_dict["mcq_count"] = v2_mcqs
            stats_dict["estimated_seconds"] = v2_est
            stats_dict["duration_note"] = v2_note
            stats_dict["duration_short_justified"] = v2_short_justified
            if v2_long_warn:
                qg_warns = lesson_data.setdefault("meta", {}).setdefault("quality_gate", {}).setdefault("warnings", [])
                if v2_long_warn not in qg_warns:
                    qg_warns.append(v2_long_warn)
            v2_errors = validate_lesson(
                Lesson(lesson_path, lesson_data),
                style_now.get("speech_rules") or {},
                style_now.get("voices") or {},
                style_now,
            )
            if v2_errors:
                _log.warning("VLP 2.0 enrichment validation warnings (%s): %s", episode, "; ".join(v2_errors[:3]))
        except Exception as exc:  # pragma: no cover - defensive fallback
            _log.warning("VLP 2.0 enrichment skipped for %s (%s): %s", episode, type(exc).__name__, exc)

    if lesson_path.is_file():
        backup = series.episode_dir(episode) / "previous-lesson.json"
        backup.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError, ValueError):
            _write_json_atomic(backup, json.loads(lesson_path.read_text(encoding="utf-8")))

    image_mapping.refresh(series, episode, lesson_data, existing_data)
    _write_json_atomic(lesson_path, lesson_data)

    stats = lesson_data["meta"]["stats"]
    textbook_lesson.write_status(
        series,
        episode,
        "ready",
        chapter=canonical_title,
        pages=chapter.pages,
        method=method,
        book=str(pdf_path.name),
        exam_profile=profile.exam_profile.name,
        quality_status=validation["status"],
        warnings=list(lesson_data["meta"]["quality_gate"]["warnings"]),
        slide_count=stats["slide_count"],
        mcq_count=stats["mcq_count"],
        estimated_seconds=stats["estimated_seconds"],
        duration_note=stats["duration_note"],
        message=PROGRESS_MESSAGES["slides"],
    )
    return {
        "step": "ready",
        "label": PROGRESS_MESSAGES["slides"],
        "chapter": canonical_title,
        "pages": chapter.pages,
        "method": method,
        "exam_profile": profile.exam_profile.name,
        "quality_status": validation["status"],
        "slide_count": stats["slide_count"],
        "mcq_count": stats["mcq_count"],
        "estimated_seconds": stats["estimated_seconds"],
        "duration_note": stats["duration_note"],
    }


def is_exam_prep_target(series: Series, episode: str) -> bool:
    """True when an episode expects exam-prep textbook generation (even if its PDF is currently missing)."""
    try:
        ep = series.episode(episode)
    except (ConfigError, KeyError, ValueError):
        return False
    path = series.lesson_path(episode)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if classify_lesson_origin(data) == "user_authored":
            return False
    if ep.get("textbook"):
        return True
    if ep.get("syllabus_objective_id"):
        return True
    try:
        resolve_profiles(series, episode)
        return textbook_lesson.has_textbook(series)
    except TextbookLessonError:
        return False


def can_build_exam_lesson(series: Series, episode: str) -> bool:
    """True when an episode without a manual lesson can be built (or safely regenerated) from a textbook."""
    if not is_exam_prep_target(series, episode):
        return False
    return textbook_lesson.has_textbook(series)


def inspect_lesson_row(series: Series, episode: str) -> dict[str, Any]:
    """Read exam-prep lesson metadata & quality info for Planner rows without throwing."""
    info: dict[str, Any] = {}
    try:
        sel = resolve_profiles(series, episode)
        info["exam_profile"] = sel.label
        info["exam_profile_id"] = sel.exam_profile.id
    except TextbookLessonError as exc:
        info["profile_error"] = exc.message

    path = series.lesson_path(episode)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        raw_meta = data.get("meta")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        if meta.get("exam_profile_name"):
            info["exam_profile"] = meta["exam_profile_name"]
        raw_qg = meta.get("quality_gate")
        qg: dict[str, Any] = raw_qg if isinstance(raw_qg, dict) else {}
        if qg.get("status"):
            info["quality_status"] = qg["status"]
            info["quality_status_code"] = qg.get("status_code")
            info["quality_warnings"] = list(qg.get("warnings") or [])
        slides = data.get("slides") or []
        if slides:
            info["slide_count"] = len(slides)
            info["mcq_count"] = sum(1 for s in slides if s.get("kind") in ("mcq", "practice"))
            info["has_vocab"] = any(s.get("section_id") == "words_and_meanings" for s in slides)
        info["poem"] = bool(meta.get("poem"))
        raw_stats = meta.get("stats")
        stats: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else {}
        if stats.get("estimated_seconds") is not None:
            info["estimated_seconds"] = stats["estimated_seconds"]
        if stats.get("duration_note"):
            info["duration_note"] = stats["duration_note"]

    qa_file = series.episode_dir(episode) / "qa.json"
    if qa_file.is_file():
        try:
            qa_data = json.loads(qa_file.read_text(encoding="utf-8"))
            checks_map = qa_data.get("checks") if isinstance(qa_data.get("checks"), dict) else qa_data
            dur_check = next(
                (
                    val for k, val in checks_map.items()
                    if isinstance(val, dict) and k.startswith("duration_") and "value" in val
                ),
                {},
            )
            if isinstance(dur_check.get("value"), (int, float)):
                actual = float(dur_check["value"])
                info["actual_seconds"] = actual
                # Match the exact plain-English duration note written/validated by QA.
                qa_note = next(
                    (
                        str(w["detail"])
                        for w in (qa_data.get("_warnings") or [])
                        if isinstance(w, dict) and w.get("check") == "duration_note" and w.get("detail")
                    ),
                    None,
                )
                if qa_note:
                    info["duration_note"] = qa_note
                else:
                    raw_info = qa_data.get("_info")
                    qa_info = raw_info if isinstance(raw_info, dict) else {}
                    comp_check = checks_map.get("exam_prep_completeness")
                    style = series.style()
                    min_sec = float((style.get("qa") or {}).get("duration_min", DEFAULT_DURATION_MIN))
                    render_complete = not (
                        (isinstance(comp_check, dict) and comp_check.get("pass") is False)
                        or qa_info.get("exam_prep_complete") is False
                        or (isinstance(dur_check.get("pass"), bool) and not dur_check["pass"] and actual <= min_sec)
                        or (qa_data.get("_pass") is False and actual < min_sec)
                    )
                    info["duration_note"], _ = measured_duration_note(
                        actual,
                        style=style,
                        usable=bool(info.get("quality_status_code") in {"ready", "ready_with_warnings", None}),
                        render_complete=render_complete,
                        mcq_count=int(info.get("mcq_count") or 0),
                        has_vocab=info.get("has_vocab", True),
                        poem=info.get("poem", False),
                        slide_count=int(info.get("slide_count") or 0),
                    )
        except (OSError, ValueError):
            pass
    return info


def _req_text(value: Any) -> tuple[str, bool]:
    """Return (text, is_missing). Empty or explicit MISSING is flagged."""
    text = str(value or "").strip()
    if not text or text.upper() == "MISSING":
        return "MISSING", True
    return text, False


def _is_valid_answer_value(ans: Any, option_count: int) -> bool:
    if isinstance(ans, bool):
        return False
    if isinstance(ans, int):
        return 1 <= ans <= option_count
    if isinstance(ans, list) and ans:
        return all(not isinstance(a, bool) and isinstance(a, int) and 1 <= a <= option_count for a in ans)
    return False


def _human_verified_evidence(mcq: dict[str, Any]) -> dict[str, Any] | None:
    """Return human-verification metadata when explicitly supplied and non-empty."""
    av = mcq.get("answer_verification")
    if isinstance(av, dict):
        status = str(av.get("status") or "").strip().lower()
        verifier = str(av.get("verified_by") or av.get("reviewer") or "").strip()
        if status == "human_verified" and verifier and verifier.upper() != "MISSING":
            return {
                "status": "human_verified",
                "verified_by": verifier,
                "detail": str(av.get("detail") or f"Human-verified by {verifier}"),
            }
    if mcq.get("answer_verified") is True:
        verifier = str(mcq.get("verified_by") or "").strip()
        if verifier and verifier.upper() != "MISSING":
            return {
                "status": "human_verified",
                "verified_by": verifier,
                "detail": f"Human-verified by {verifier}",
            }
    return None


def _verify_syllabus_mcq_answer(
    mcq: dict[str, Any],
    options: list[str],
    idx: int,
    *,
    sources_root: Path | None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Verify an MCQ's paper reference and official, local or human evidence.

    An integer answer within the option range is NOT sufficient evidence of correctness.
    Returns (verification_record, missing_field_codes, error_messages).
    """
    from vlp.qa.truth_verifier import local_answer_evidence

    missing: list[str] = []
    errors: list[str] = []
    ans = mcq.get("answer")
    ans_valid = _is_valid_answer_value(ans, len(options))

    raw_paper_ref = str(mcq.get("paper_ref") or "").strip()
    has_paper_ref = bool(raw_paper_ref) and raw_paper_ref.upper() != "MISSING"
    raw_qref = mcq.get("question_ref")
    has_qref = (
        isinstance(raw_qref, dict)
        and bool(str(raw_qref.get("key") or "").strip())
        and str(raw_qref.get("q") or "").strip() != ""
    )

    if not has_paper_ref and not has_qref:
        missing.append(f"mcqs[{idx}].paper_ref")
        errors.append(f"MCQ {idx}: missing paper_ref or question_ref.")

    if not ans_valid:
        missing.append(f"mcqs[{idx}].answer")
        errors.append(f"MCQ {idx}: answer is missing or outside option range.")
        return (
            {"status": "missing_answer", "detail": "Answer is missing or outside option range."},
            missing,
            errors,
        )

    if has_qref:
        assert isinstance(raw_qref, dict)
        q_key = str(raw_qref.get("key") or "").strip()
        q_num = raw_qref.get("q")
        if sources_root is None:
            human = _human_verified_evidence(mcq)
            if human is not None:
                return ({**human, "key": q_key, "q": q_num}, missing, errors)
            missing.append(f"mcqs[{idx}].answer_verification")
            errors.append(f"MCQ {idx}: official answer key '{q_key}' cannot be checked without sources_root.")
            return (
                {
                    "status": "unverified_key",
                    "key": q_key,
                    "q": q_num,
                    "detail": f"Official answer key '{q_key}' was not checked against local sources.",
                },
                missing,
                errors,
            )
        try:
            check = answer_keys.check_slide(sources_root, {"question_ref": {"key": q_key, "q": q_num}, "answer": ans})
        except (answer_keys.AnswerKeyError, ValueError, OSError) as exc:
            missing.append(f"mcqs[{idx}].answer_key")
            errors.append(f"MCQ {idx}: invalid answer key reference '{q_key}': {exc}")
            return (
                {"status": "invalid_key_ref", "key": q_key, "q": q_num, "detail": str(exc)},
                missing,
                errors,
            )
        if check.status == "match":
            return (
                {
                    "status": "verified_official_key",
                    "key": q_key,
                    "q": q_num,
                    "accepted": check.accepted,
                    "detail": check.detail,
                },
                missing,
                errors,
            )
        if check.status == "mismatch":
            missing.append(f"mcqs[{idx}].answer_mismatch")
            errors.append(f"MCQ {idx}: {check.detail}")
            return (
                {
                    "status": "mismatch",
                    "key": q_key,
                    "q": q_num,
                    "accepted": check.accepted,
                    "detail": check.detail,
                },
                missing,
                errors,
            )
        if check.status == "no_key":
            evidence = local_answer_evidence(mcq)
            if evidence and not answer_keys.key_path(sources_root, q_key).exists():
                return ({"status": "needs_review", "key": q_key, "q": q_num,
                         "detail": check.detail, "local_check": evidence}, missing, errors)
            missing.append(f"mcqs[{idx}].answer_key")
            errors.append(f"MCQ {idx}: {check.detail}")
            return (
                {"status": "missing_key", "key": q_key, "q": q_num, "detail": check.detail},
                missing,
                errors,
            )
        # "no_question" (disputed or question number not in key)
        missing.append(f"mcqs[{idx}].question_ref")
        errors.append(f"MCQ {idx}: {check.detail}")
        return (
            {"status": "mismatched_question_ref", "key": q_key, "q": q_num, "detail": check.detail},
            missing,
            errors,
        )

    human = _human_verified_evidence(mcq)
    if human is not None:
        return (human, missing, errors)

    evidence = local_answer_evidence(mcq)
    if evidence and has_paper_ref:
        return ({"status": "machine_validated", "local_check": evidence}, missing, errors)

    missing.append(f"mcqs[{idx}].answer_verification")
    errors.append(
        f"MCQ {idx}: answer {ans!r} has no official answer key check (question_ref) or human verification."
    )
    return (
        {
            "status": "unverified",
            "detail": (
                "An integer answer within option range is not sufficient evidence; "
                "supply question_ref verified against official answer-keys or explicit human verification."
            ),
        },
        missing,
        errors,
    )


def _semantic_cue_bindings(items: list[str], *, role: str, prefix: str = "b") -> list[dict[str, Any]]:
    """Build explicit narration-to-visual cue bindings instead of positional guesswork."""
    bindings: list[dict[str, Any]] = []
    for idx, text in enumerate(items, 1):
        clean = str(text or "").strip()
        if not clean or clean == "MISSING":
            continue
        bindings.append({
            "cue_id": f"{prefix}{idx}",
            "role": role,
            "target_index": idx - 1,
            "target_text": clean[:120],
            "visual_action": "highlight_and_reveal",
        })
    return bindings


def _populate_semantic_teaching_fields(slides: list[dict[str, Any]], *, language: str = "") -> None:
    """Populate M1 structured semantic fields deterministically on built lesson slides.

    Populates (without overwriting teacher-supplied values):
    - ``slide["reasoning_steps"]``
    - ``slide["practice_states"]``
    - ``slide["visual_intent"]["semantic_roles"]``
    - ``slide["visual_intent"]["renderer_requirements"]``
    """
    lang_norm = (language or "").strip().lower()
    for slide in slides:
        kind = str(slide.get("kind") or "").strip().lower()
        stage = str(slide.get("stage") or slide.get("section_id") or "").strip().lower()
        raw_intent = slide.get("visual_intent")
        intent: dict[str, Any] = dict(raw_intent) if isinstance(raw_intent, dict) else {}
        raw_diag = intent.get("diagram_spec")
        diag: dict[str, Any] = dict(raw_diag) if isinstance(raw_diag, dict) else {}
        raw_vap = slide.get("visual_asset_plan")
        vap: dict[str, Any] = dict(raw_vap) if isinstance(raw_vap, dict) else {}

        # 1. reasoning_steps (structured list, no newline heuristics required)
        if not slide.get("reasoning_steps"):
            steps: list[str] = []
            raw_why_steps = slide.get("why_steps")
            if isinstance(raw_why_steps, list):
                for entry in raw_why_steps:
                    if not isinstance(entry, dict):
                        continue
                    items = entry.get("items") or entry.get("clues")
                    if isinstance(items, list):
                        for item in items:
                            txt = str(item).strip()
                            if txt:
                                steps.append(txt)
                    else:
                        txt = str(entry.get("text") or "").strip()
                        if txt:
                            steps.append(txt)
            if not steps:
                method = str(slide.get("method") or "").strip()
                if method:
                    steps.append(method)
            if steps:
                slide["reasoning_steps"] = steps

        # 2. practice_states (separate pre-reveal and post-reveal states)
        say_raw = slide.get("say")
        has_timer = isinstance(say_raw, list) and any(
            isinstance(it, dict) and "timer" in it for it in say_raw
        )
        if not slide.get("practice_states"):
            if kind == "mcq":
                slide["practice_states"] = {
                    "question": str(slide.get("q") or ""),
                    "options": list(slide.get("options") or []),
                    "thinking_pause": has_timer,
                    "answer": slide.get("answer"),
                    "explanation": str(slide.get("why_right") or ""),
                }
            elif stage == "practice":
                q_body = list(slide.get("body") or slide.get("points") or [])
                reveal_body = list(slide.get("reveal_body") or [])
                slide["practice_states"] = {
                    "question": q_body,
                    "thinking_pause": has_timer,
                    "answer_reveal": reveal_body,
                    "has_separate_reveal": bool(reveal_body) and reveal_body != q_body,
                }

        # 3. visual_intent.semantic_roles
        existing_roles = intent.get("semantic_roles")
        roles: dict[str, str] = dict(existing_roles) if isinstance(existing_roles, dict) else {}
        if stage == "source_material" or slide.get("source_excerpt") or slide.get("source_passage"):
            roles.setdefault("source", "evidence")
        if diag:
            diag_kind = str(diag.get("kind") or "").strip().lower()
            if diag_kind in {"place_value", "number_line", "fraction_bar", "iq_pattern_grid", "diff_table"}:
                roles.setdefault("diagram", "transform")
            elif diag_kind in {"advertisement_card", "comparison", "corner_grid"}:
                roles.setdefault("diagram", "compare")
            else:
                roles.setdefault("diagram", "diagram")
        if stage == "examples":
            roles.setdefault("content", "worked_example")
        elif stage == "common_mistake":
            roles.setdefault("content", "mistake")
        elif stage == "revision":
            roles.setdefault("content", "recap")
        if kind == "mcq":
            roles.setdefault("answer", "answer")
            if slide.get("why_wrong"):
                roles.setdefault("distractors", "mistake")
        elif stage == "practice" and slide.get("reveal_body"):
            roles.setdefault("answer_reveal", "answer")
        if roles:
            intent["semantic_roles"] = roles

        # 4. visual_intent.renderer_requirements
        existing_reqs = intent.get("renderer_requirements")
        reqs: set[str] = (
            {str(r) for r in existing_reqs if str(r).strip()} if isinstance(existing_reqs, list) else set()
        )
        if lang_norm in {"mr", "hi"}:
            reqs.add("devanagari_shaping")
        if diag:
            reqs.add("diagram_panels")
        if slide.get("cue_bindings"):
            reqs.add("cue_bindings")
        if kind == "mcq" or stage == "practice":
            reqs.add("practice_reveal")
        if slide.get("source_slide_ids") or slide.get("source_excerpt"):
            reqs.add("source_context")
        if vap.get("selected_source") == "textbook_crop":
            reqs.add("verified_crop")
        if reqs:
            intent["renderer_requirements"] = sorted(reqs)

        if intent:
            if not str(intent.get("purpose") or "").strip():
                intent["purpose"] = (
                    "mcq_walkthrough" if kind == "mcq"
                    else "independent_practice" if stage == "practice"
                    else "source_evidence" if stage == "source_material"
                    else "worked_example" if stage == "examples"
                    else "common_mistake" if stage == "common_mistake"
                    else "revision_recap" if stage == "revision"
                    else "concept_explanation"
                )
            slide["visual_intent"] = intent


def build_syllabus_concept_lesson(
    template: dict[str, Any],
    *,
    syllabus_row: dict[str, Any],
    series_data: dict[str, Any] | None = None,
    source_inventory: list[dict[str, Any]],
    language: str = "mr",
    sources_root: Path | None = None,
    subject: str = "",
    teaching_style: str | None = None,
    visual_engine: str | None = None,
) -> dict[str, Any]:
    """Build one syllabus-subtopic lesson from a teacher-written template (Tasks 4 & 5 + Batch B).

    Structure follows the resolved teaching style (concept, examples, common_mistake, mcqs with
    method / why_right / why_wrong, plus optional independent practice & revision derived strictly
    from verified lesson content). Never AI-generates explanations; missing explanations or
    unverified MCQ answers are marked MISSING and set render_blocked=True so rendering does not proceed.
    """
    from vlp.lessons.depth_profiles import duration_budget_for_syllabus_weight
    from vlp.lessons.teaching_styles import DEFERRED_CAPABILITIES, resolve_teaching_style

    missing_fields: list[str] = []
    answer_errors: list[str] = []
    template = copy.deepcopy(template)
    if language == "en":
        examples = template.get("examples")
        if isinstance(examples, dict) and isinstance(examples.get("items"), list):
            examples["items"] = [
                re.sub(r"^प्रश्न/उदाहरण\s*→\s*पायरी/पुरावा\s*→\s*उत्तर:\s*", "", item)
                if isinstance(item, str) else item for item in examples["items"]
            ]
    if subject.lower() in {"math", "maths", "mathematics"}:
        from vlp.qa.math_verifier import normalize_numerals

        for question in template.get("mcqs") or []:
            if isinstance(question, dict):
                normalize_numerals(question, language)
    subtopic_id = str(syllabus_row.get("id") or "")
    subtopic_title = str(syllabus_row.get("objective") or syllabus_row.get("subtopic") or "")
    unit_title = str(syllabus_row.get("topic") or "")
    unit_weight = float(syllabus_row.get("unit_weight") or syllabus_row.get("weight") or 0.0)
    raw_subtopic_weight = syllabus_row.get("weight")
    subtopic_weight = float(raw_subtopic_weight) if raw_subtopic_weight is not None else None
    complexity = str(template.get("concept_complexity") or syllabus_row.get("concept_complexity") or "medium")
    raw_depth = template.get("depth_profile") or syllabus_row.get("depth_profile")
    depth_profile = str(raw_depth) if raw_depth else None
    from vlp.sources.reading_evidence import (
        excerpts,
        material,
        negative,
        reading_lines,
        resolve_source_kind,
        source_kind_spec,
        strip_exam_boilerplate,
    )

    main_source = material(template)
    sources = {material(q) for group in ("mcqs", "practice") for q in template.get(group) or [] if isinstance(q, dict)}
    sources.add(main_source)
    _src_lines = sum(len(reading_lines(kind, text)) for kind, text in sources)
    _ex_sec = template.get("examples")
    _raw_ex_items = _ex_sec.get("items") if isinstance(_ex_sec, dict) else None
    _ex_items: list[Any] = _raw_ex_items if isinstance(_raw_ex_items, list) else []
    _raw_mcq_items = template.get("mcqs")
    _mcq_items: list[Any] = _raw_mcq_items if isinstance(_raw_mcq_items, list) else []
    _raw_prac_items = template.get("practice")
    _prac_items: list[Any] = _raw_prac_items if isinstance(_raw_prac_items, list) else []
    budget = duration_budget_for_syllabus_weight(
        unit_weight,
        subtopic_weight,
        concept_complexity=complexity,
        depth_profile=depth_profile,
        source_length_lines=_src_lines,
        worked_examples_count=len(_ex_items),
        assessment_items_count=len(_mcq_items) + len(_prac_items),
    )
    requested_style = teaching_style if teaching_style is not None else (
        str(template.get("teaching_style")) if template.get("teaching_style") else None
    )
    resolved_subject = subject.strip() or ("marathi" if language == "mr" else "")
    resolved_concept_family = str(syllabus_row.get("concept_family") or template.get("concept_family") or "").strip()
    if not resolved_concept_family and resolved_subject:
        from vlp.sources.source_intelligence import resolve_concept_family

        cf_info = resolve_concept_family(
            subtopic_id,
            subtopic_title,
            subject=resolved_subject,
            topic=unit_title,
            language=language,
        )
        cf_name = str(cf_info.get("concept_family") or "")
        if cf_info.get("supported") and cf_name and not cf_name.startswith("unsupported_"):
            resolved_concept_family = cf_name
    def style_context(*keys: str) -> str:
        series_meta = series_data or {}
        for record in (syllabus_row, template, series_meta, series_meta.get("sources")):
            if not isinstance(record, dict):
                continue
            for fields in (record, record.get("meta")):
                if isinstance(fields, dict):
                    for key in keys:
                        value = str(fields.get(key) or "").strip()
                        if value:
                            return value
        return ""

    style_obj, style_meta = resolve_teaching_style(
        requested_style,
        exam=style_context("exam"),
        class_level=style_context("class_level", "class"),
        subject=resolved_subject,
        concept_family=resolved_concept_family,
        objective_title=subtopic_title,
        language=language,
    )
    leads = style_obj.narration_lead_mr if language == "mr" else style_obj.narration_lead_en

    if any(text for _, text in sources):
        _primary_kind = resolve_source_kind(
            next((k for k, text in sources if text), ""),
            resolved_concept_family,
        )
        _src_spec = source_kind_spec(_primary_kind)
        _lang_suffix = "mr" if language == "mr" else "en"
        leads = {
            **leads,
            "concept": str(_src_spec[f"concept_hook_{_lang_suffix}"]),
            "examples": str(_src_spec[f"examples_lead_{_lang_suffix}"]),
        }
    elif resolved_concept_family in {"antonyms", "synonyms", "vocabulary_pairs"}:
        leads = {
            **leads,
            "examples": (
                "आता या जोड्या नीट पाहा — दोन्ही शब्दांचा अर्थ कसा बदलतो ते पाहूया."
                if language == "mr"
                else "Look closely at each pair and notice how the meanings relate."
            ),
        }
    slides_by_stage: dict[str, list[dict[str, Any]]] = {}

    # Stage 1: Concept
    raw_concept = template.get("concept")
    concept: dict[str, Any] = raw_concept if isinstance(raw_concept, dict) else {}
    c_title = str(concept.get("heading") or subtopic_title).strip()
    c_points = [str(p).strip() for p in (concept.get("points") or []) if str(p).strip()]
    c_expl, c_miss = _req_text(concept.get("explanation"))
    if c_miss:
        missing_fields.append("concept.explanation")
    c_body = c_points or [subtopic_title]
    c_say, c_cues = (
        (["MISSING"], 0)
        if c_miss
        else _cued_explanation_say(f"{leads.get('concept', '')} {c_expl}".strip(), c_body, language, subject=subject)
    )
    slides_by_stage["concept"] = [{
        "id": "s01-concept",
        "kind": "text",
        "language": language,
        "stage": "concept",
        "pedagogy_stage": "concept",
        "section_id": "concept",
        "teaching_style": style_obj.style_id,
        "heading": c_title,
        "points": c_body,
        "body": c_body,
        "explanation": c_expl,
        "narration_is_explanation": not c_miss,
        "cue_count": c_cues,
        "cue_bindings": _semantic_cue_bindings(c_body, role="concept_point"),
        "visual_intent": {
            "purpose": "concept_overview",
            "layout_family": style_obj.concept_layout,
            "stage_label": "संकल्पना" if language == "mr" else "Concept",
            "accent": "blue",
            "callout": {
                "title": "मुख्य नियम" if language == "mr" else "Key Idea",
                "body": c_body[0] if c_body else subtopic_title,
                "accent": "blue",
            },
        },
        "say": c_say,
    }]

    # Stage 2: Examples
    raw_examples = template.get("examples")
    examples: dict[str, Any] = raw_examples if isinstance(raw_examples, dict) else {}
    ex_heading = str(examples.get("heading") or ("उदाहरणे" if language == "mr" else "Examples")).strip()
    ex_items = [str(p).strip() for p in (examples.get("items") or []) if str(p).strip()]
    ex_expl, ex_miss = _req_text(examples.get("explanation"))
    if not ex_items:
        missing_fields.append("examples.items")
    if ex_miss:
        missing_fields.append("examples.explanation")
    # Allocate practice before creating any example narration, cues or visual plans.
    practice_items: list[str] = []
    custom_prac_heading = custom_prac_lead = ""
    if style_obj.include_practice and not ex_miss and ex_items and not _prac_items:
        raw_prac_block = template.get("practice")
        custom_prac_items: list[str] = []
        if isinstance(raw_prac_block, dict):
            custom_prac_heading = str(raw_prac_block.get("heading") or "").strip()
            custom_prac_lead = str(raw_prac_block.get("explanation") or "").strip()
            raw_p_list = raw_prac_block.get("items")
            if isinstance(raw_p_list, list):
                custom_prac_items = [
                    str(it).strip() for it in raw_p_list
                    if isinstance(it, str) and str(it).strip() and str(it).strip().upper() != "MISSING"
                ]

        def prompt_key(item: str) -> str:
            stem = re.sub(r"^(?:प्रश्न/उदाहरण|question/example)\s*→\s*", "", item, flags=re.I)
            stem = re.split(r"→|⇄|↔|\s(?:×|->|–|—|-|:)\s", stem, maxsplit=1)[0]
            # Keep vowel marks and number boundaries when comparing Marathi prompts.
            stem = re.sub(r"[\s,?।]+", " ", stem.casefold()).strip()
            return "".join(str(int(c)) if c.isdecimal() else c for c in stem)

        used = {prompt_key(item) for item in ex_items}
        for item in custom_prac_items:
            key = prompt_key(item)
            if key and key not in used:
                practice_items.append(item)
                used.add(key)
                if len(practice_items) == 3:
                    break
        if not practice_items:
            custom_prac_heading = custom_prac_lead = ""
            # Hold back distinct solvable prompts. Never recycle the only worked item.
            limit = min(2, len(ex_items) // 2)
            keys = [prompt_key(item) for item in ex_items]
            for index in reversed(range(1, len(ex_items))):
                if len(practice_items) >= limit:
                    break
                item = ex_items[index]
                if not keys[index] or keys.count(keys[index]) != 1 or item in ex_expl:
                    continue
                if re.search(r"→|⇄|↔|×|\s(?:->|–|—|-|:)\s", item):
                    practice_items.insert(0, ex_items.pop(index))
    ex_body = ex_items or ["MISSING"]
    ex_say, ex_cues = (
        (["MISSING"], 0)
        if ex_miss
        else _cued_explanation_say(f"{leads.get('examples', '')} {ex_expl}".strip(), ex_body, language, subject=subject)
    )
    ex_layout = style_obj.examples_layout if _is_pair_items(ex_items) else "split_callout"
    ex_intent: dict[str, Any] = {
        "purpose": "guided_examples",
        "layout_family": ex_layout,
        "stage_label": "उदाहरणे" if language == "mr" else "Examples",
        "accent": "green",
    }
    if ex_layout == "split_callout":
        ex_tip_body = (
            ex_expl if (not ex_miss and ex_expl and ex_expl.strip() != (ex_body[0] if ex_body else "").strip())
            else (ex_body[-1] if len(ex_body) > 1 else ex_heading)
        )
        ex_intent["callout"] = {
            "title": "लक्षात ठेवा" if language == "mr" else "Remember",
            "body": ex_tip_body,
            "accent": "green",
        }
    slides_by_stage["examples"] = [{
        "id": "s02-examples",
        "kind": "text",
        "language": language,
        "stage": "examples",
        "pedagogy_stage": "guided_application",
        "section_id": "examples",
        "teaching_style": style_obj.style_id,
        "heading": ex_heading,
        "points": ex_body,
        "body": ex_body,
        "explanation": ex_expl,
        "narration_is_explanation": not ex_miss,
        "cue_count": ex_cues,
        "cue_bindings": _semantic_cue_bindings(ex_body, role="example_item"),
        "visual_intent": ex_intent,
        "say": ex_say,
    }]

    # Stage 3: Common mistake
    raw_cm = template.get("common_mistake")
    cm: dict[str, Any] = raw_cm if isinstance(raw_cm, dict) else {}
    cm_heading = str(cm.get("heading") or ("सामान्य चूक" if language == "mr" else "Common Mistake")).strip()
    cm_points = [str(p).strip() for p in (cm.get("points") or []) if str(p).strip()]
    cm_expl, cm_miss = _req_text(cm.get("explanation"))
    if cm_miss:
        missing_fields.append("common_mistake.explanation")
    cm_body = cm_points or ["MISSING"]
    cm_say, cm_cues = (
        (["MISSING"], 0)
        if cm_miss
        else _cued_explanation_say(f"{leads.get('common_mistake', '')} {cm_expl}".strip(), cm_body, language, subject=subject)
    )
    slides_by_stage["common_mistake"] = [{
        "id": "s03-common-mistake",
        "kind": "text",
        "language": language,
        "stage": "common_mistake",
        "pedagogy_stage": "misconception",
        "section_id": "common_mistake",
        "teaching_style": style_obj.style_id,
        "heading": cm_heading,
        "points": cm_body,
        "body": cm_body,
        "explanation": cm_expl,
        "common_mistake": cm_expl,
        "narration_is_explanation": not cm_miss,
        "cue_count": cm_cues,
        "cue_bindings": _semantic_cue_bindings(cm_body, role="misconception_point"),
        "visual_intent": {
            "purpose": "misconception_warning",
            "layout_family": style_obj.mistake_layout,
            "stage_label": "सामान्य चूक" if language == "mr" else "Common Mistake",
            "accent": "red",
            "panel_title": "सावधान! परीक्षेतील सामान्य चूक" if language == "mr" else "Exam Trap Alert",
            "callout": {
                "title": "परीक्षेसाठी टिप" if language == "mr" else "Exam Tip",
                "body": cm_body[-1] if cm_body else cm_heading,
                "accent": "orange",
            },
        },
        "say": cm_say,
    }]

    # Source-dependent supporting material (passage, poem, dialogue, advertisement).
    # Preserved verbatim as visible slide(s) before dependent MCQs and linked as evidence.
    previous_source = ""
    source_count = 0
    source_slide_ids: list[str] = []
    # Stage 4: MCQs (exact printed option order, verified answer, method, why_right, why_wrong)
    slides_by_stage["mcq"] = []
    raw_mcqs_val = template.get("mcqs")
    raw_mcqs: list[Any] = raw_mcqs_val if isinstance(raw_mcqs_val, list) else []
    if not raw_mcqs:
        missing_fields.append("mcqs")
    # A new assessment must go through the same answer-key and rationale checks as a worked MCQ.
    seen = {str(q.get("q") or "").strip().casefold() for q in raw_mcqs if isinstance(q, dict)}
    transfer: list[dict[str, Any]] = []
    for candidate in _prac_items:
        if isinstance(candidate, dict) and candidate.get("q") and candidate.get("options"):
            stem = str(candidate["q"]).strip().casefold()
            if stem and stem not in seen:
                transfer.append(candidate)
                seen.add(stem)
    if transfer:
        slides_by_stage["practice"] = []
    for idx, m in enumerate([*raw_mcqs, *transfer], 1):
        if not isinstance(m, dict):
            continue
        independent = idx > len(raw_mcqs)
        stage = "practice" if independent else "mcq"
        if idx == len(raw_mcqs) + 1:
            previous_source = ""
        raw_source_kind, raw_source_text = material(m)
        if not raw_source_text:
            raw_source_kind, raw_source_text = main_source
        raw_source_kind = resolve_source_kind(raw_source_kind, resolved_concept_family)
        if raw_source_text and raw_source_text != previous_source:
            source_slide_ids = []
            _src_spec = source_kind_spec(raw_source_kind)
            src_lines = strip_exam_boilerplate(reading_lines(raw_source_kind, raw_source_text))
            chunk_size = int(_src_spec["chunk_size"])
            src_chunks = [src_lines[i : i + chunk_size] for i in range(0, len(src_lines), chunk_size)] or [src_lines]
            _base_heading = str(_src_spec["heading_mr" if language == "mr" else "heading_en"])
            for _ci, _chunk in enumerate(src_chunks, 1):
                source_count += 1
                source_slide_ids.append(f"s00-source-{source_count}")
                _heading = (
                    f"{_base_heading} ({_ci}/{len(src_chunks)})"
                    if len(src_chunks) > 1
                    else _base_heading
                )
                _chunk_text = "\n".join(_chunk)
                _read_lead = (
                    "हा भाग काळजीपूर्वक वाचा. यावर आधारित प्रश्नांची उत्तरे इथेच आहेत."
                    if language == "mr" and _ci == 1
                    else (
                        "Read this carefully. The answers to the next questions come from this text."
                        if _ci == 1
                        else ("पुढील भाग वाचा." if language == "mr" else "Read the next part.")
                    )
                )
                _src_say: list[Any] = [f"n:{_spoken(_read_lead, language, subject=subject)}|0.4"]
                for _li, _ltxt in enumerate(_chunk, 1):
                    _src_say.append(f"@b{_li} ex:{_spoken(_ltxt, language, subject=subject)}|0.35")
                slides_by_stage[stage].append({
                    "id": source_slide_ids[-1],
                    "kind": "text",
                    "language": language,
                    "stage": "source_material",
                    "pedagogy_stage": "concept",
                    "section_id": "source_material",
                    "teaching_style": style_obj.style_id,
                    "heading": _heading,
                    "source_kind": raw_source_kind,
                    "source_passage": _chunk_text,
                    **({"provenance": {"supporting_passage": dict(m["supporting_passage_source"])}}
                       if isinstance(m.get("supporting_passage_source"), dict) else {}),
                    "points": _chunk,
                    "body": _chunk,
                    "narration_is_explanation": True,
                    "cue_bindings": _semantic_cue_bindings(_chunk, role="source_line"),
                    "visual_intent": {
                        "purpose": "source_evidence",
                        "layout_family": "split_callout",
                        "stage_label": "संदर्भ" if language == "mr" else "Source",
                        "accent": "blue",
                    },
                    "say": _src_say,
                })

        previous_source = raw_source_text
        prompt = str(m.get("q") or "").strip()
        options = [str(o) for o in (m.get("options") or [])]
        ans = m.get("answer")
        ans_valid = _is_valid_answer_value(ans, len(options))
        verification, ver_missing, ver_errors = _verify_syllabus_mcq_answer(
            m, options, idx, sources_root=sources_root,
        )
        missing_fields.extend(ver_missing)
        answer_errors.extend(ver_errors)
        ans_verified = (
            verification.get("status") in {"verified_official_key", "human_verified"}
            or bool(verification.get("local_check"))
        )
        ans_set = (
            set(ans) if isinstance(ans, list) and ans_valid
            else ({ans} if isinstance(ans, int) and ans_valid else set())
        )

        method, m_miss = _req_text(m.get("method"))
        if m_miss:
            missing_fields.append(f"mcqs[{idx}].method")
        why_right, wr_miss = _req_text(m.get("why_right"))
        if wr_miss:
            missing_fields.append(f"mcqs[{idx}].why_right")
        raw_ww_val = m.get("why_wrong")
        raw_ww: dict[Any, Any] = raw_ww_val if isinstance(raw_ww_val, dict) else {}
        why_wrong: dict[str, str] = {}
        for opt_i in range(1, len(options) + 1):
            if opt_i in ans_set:
                continue
            val = raw_ww.get(str(opt_i)) if str(opt_i) in raw_ww else raw_ww.get(opt_i)
            ww_txt, ww_miss = _req_text(val)
            if ww_miss:
                missing_fields.append(f"mcqs[{idx}].why_wrong.{opt_i}")
            why_wrong[str(opt_i)] = ww_txt

        say: list[Any] = [f"@q q:{_spoken(prompt, language)}|0.55"]
        if negative(prompt):
            hint = "प्रश्नात काय नाकारले आहे, ते आधी पाहा." if language == "mr" else "Look for the negative wording first."
            say.append(f"n:{hint}|0.4")
        for o_i, opt in enumerate(options, 1):
            opt_label = f"पर्याय {_spoken_number(o_i, language)}" if language == "mr" else f"Option {o_i}"
            say.append(f"@o{o_i} n:{opt_label}: {_spoken(opt, language)}|0.3")
        default_timer = int(round(style_obj.delivery_policy.thinking_pause_sec))
        say.append({"timer": int(m.get("thinking_seconds") or default_timer)})
        if ans_valid and ans_verified:
            if isinstance(ans, int):
                ans_text = options[ans - 1]
                if language == "mr":
                    say.append(f"@ans ans:बरोबर उत्तर पर्याय {_spoken_number(ans, language)}, {_spoken(ans_text, language)}.|0.5")
                else:
                    say.append(f"@ans ans:The correct answer is option {ans}, {_spoken(ans_text, language)}.|0.5")
            else:
                assert isinstance(ans, list)
                joined = ", ".join(options[a - 1] for a in ans)
                if language == "mr":
                    nums = " आणि ".join(_spoken_number(a, language) for a in ans)
                    say.append(f"@ans ans:बरोबर उत्तरे पर्याय {nums}, {_spoken(joined, language)}.|0.5")
                else:
                    nums = " and ".join(str(a) for a in ans)
                    say.append(f"@ans ans:The accepted answers are options {nums}, {_spoken(joined, language)}.|0.5")
        else:
            say.append("MISSING")
        why_steps: list[dict[str, Any]] = []
        quotes = excerpts(raw_source_text, m) if raw_source_text else []
        from vlp.sources import source_review

        recovered = None
        if not quotes and raw_source_text and sources_root and ans_valid and ans_verified and source_review.mode() == "enforce":
            recovered = source_review.recover_evidence(sources_root, m, raw_source_text)
            if recovered:
                quotes = [recovered]
        if quotes and ans_valid and ans_verified:
            for number, quote in enumerate(quotes, 1):
                cue = f"evidence{number}"
                label = "मूळ मजकूर" if language == "mr" else "Source text"
                say.append(f"@{cue} ex:{_spoken(quote, language, subject=subject)}|0.45")
                why_steps.append({"cue": cue, "kind": "evidence", "label": f"{label} · {number}/{len(quotes)}",
                                  "text": quote})
        if not m_miss:
            say.append(f"@method ex:{_spoken(method, language, subject=subject)}|0.4")
            why_steps.append({
                "cue": "method",
                "kind": "method",
                "label": "सोडवण्याची पद्धत" if language == "mr" else "Solving Method",
                "text": method,
            })
        else:
            say.append("MISSING")
        if not wr_miss:
            say.append(f"@why_right ex:{_spoken(why_right, language, subject=subject)}|0.4")
            why_steps.append({
                "cue": "why_right",
                "kind": "right",
                "option": ans if isinstance(ans, int) else None,
                "label": "बरोबर उत्तर का?" if language == "mr" else "Why Correct",
                "text": why_right,
            })
        else:
            say.append("MISSING")
        for _opt_k, ww_txt in why_wrong.items():
            if ww_txt != "MISSING":
                cue_name = f"why_wrong_{_opt_k}"
                say.append(f"@{cue_name} ex:{_spoken(ww_txt, language, subject=subject)}|0.35")
                why_steps.append({
                    "cue": cue_name,
                    "kind": "wrong",
                    "option": int(_opt_k) if str(_opt_k).isdigit() else None,
                    "label": (
                        f"पर्याय ({_opt_k}) का चुकीचा?"
                        if language == "mr" else f"Why Option ({_opt_k}) Is Wrong"
                    ),
                    "text": ww_txt,
                })
            else:
                say.append("MISSING")

        if ans_valid and isinstance(ans, int):
            answer_texts = [options[ans - 1]]
        elif ans_valid and isinstance(ans, list):
            answer_texts = [options[a - 1] for a in ans]
        else:
            answer_texts = ["MISSING"]

        mcq_cue_bindings: list[dict[str, Any]] = [
            {
                "cue_id": "q",
                "role": "mcq_prompt",
                "target_index": 0,
                "target_text": prompt[:120],
                "visual_action": "show_question",
            }
        ]
        for step in why_steps:
            if step["kind"] == "evidence":
                mcq_cue_bindings.append({"cue_id": step["cue"], "role": "source_line", "target_index": None,
                                         "target_text": step["text"][:120], "visual_action": "highlight_evidence"})
        for o_i, opt in enumerate(options, 1):
            mcq_cue_bindings.append({
                "cue_id": f"o{o_i}",
                "role": "mcq_option",
                "target_index": o_i - 1,
                "target_text": opt[:120],
                "visual_action": "reveal_option",
            })
        if not m_miss:
            mcq_cue_bindings.append({
                "cue_id": "method",
                "role": "solving_method",
                "target_index": None,
                "target_text": method[:120],
                "visual_action": "highlight_method",
            })
        if not wr_miss:
            mcq_cue_bindings.append({
                "cue_id": "why_right",
                "role": "correct_rationale",
                "target_index": (ans - 1) if isinstance(ans, int) and ans_valid else None,
                "target_text": why_right[:120],
                "visual_action": "highlight_correct_option",
            })
        for _opt_k, ww_txt in why_wrong.items():
            if ww_txt != "MISSING":
                mcq_cue_bindings.append({
                    "cue_id": f"why_wrong_{_opt_k}",
                    "role": "distractor_rationale",
                    "target_index": (int(_opt_k) - 1) if str(_opt_k).isdigit() else None,
                    "target_text": ww_txt[:120],
                    "visual_action": "focus_wrong_option",
                })

        mcq_slide: dict[str, Any] = {
            "id": f"s04-mcq-{idx}",
            "kind": "mcq",
            "stage": "mcq",
            "pedagogy_stage": "practice",
            "section_id": "mcq",
            "teaching_style": style_obj.style_id,
            "tag": str(m.get("tag") or ("सराव प्रश्न" if language == "mr" else "Practice MCQ")),
            "q": prompt,
            "options": options,
            "answer": ans if ans_valid else "MISSING",
            "answer_text": answer_texts,
            "answer_verification": verification,
            "method": method,
            "why_right": why_right,
            "why_wrong": why_wrong,
            "why": why_right,
            "why_steps": why_steps,
            **(
                {"source_excerpt": str(m.get("source_excerpt")).strip()}
                if isinstance(m.get("source_excerpt"), str) and str(m.get("source_excerpt")).strip()
                else (
                    {"source_excerpt": " ".join(quotes) or raw_source_text[:400]}
                    if raw_source_text
                    else {}
                )
            ),
            **({"source_slide_ids": list(source_slide_ids)} if raw_source_text else {}),
            "cue_bindings": mcq_cue_bindings,
            "thinking_seconds": int(m.get("thinking_seconds") or round(style_obj.delivery_policy.thinking_pause_sec)),
            "say": say,
            "narration_is_explanation": not (
                not ans_valid or not ans_verified or m_miss or wr_miss or any(v == "MISSING" for v in why_wrong.values())
            ),
        }
        if m.get("question_ref"):
            mcq_slide["question_ref"] = m["question_ref"]
        if m.get("paper_ref"):
            mcq_slide["paper_ref"] = m["paper_ref"]
        if independent:
            mcq_slide.update(id=f"s05-practice-{idx - len(raw_mcqs)}", stage=stage, section_id=stage,
                             tag="स्वतंत्र सराव" if language == "mr" else "Try it yourself")
        if isinstance(m.get("supporting_passage_source"), dict):
            mcq_slide["provenance"] = {"supporting_passage": dict(m["supporting_passage_source"])}
        if recovered:
            mcq_slide.setdefault("provenance", {})["automatic_excerpt"] = recovered
        if isinstance(m.get("evidence_draft"), dict):
            mcq_slide.setdefault("provenance", {})["evidence_draft"] = dict(m["evidence_draft"])
        if (m.get("evidence_quote") or m.get("supporting_passage_source")) and sources_root is not None:
            from vlp.sources.passage_evidence import directive_for_quote, select_direct_quote

            provenance = mcq_slide.setdefault("provenance", {})
            try:
                if answer_keys.check_slide(sources_root, mcq_slide).status != "match":
                    raise LessonError("Verify the question against its official answer key before preparing evidence.")
                quote = m.get("evidence_quote") or select_direct_quote(m)
                provenance["evidence_crop_request"] = directive_for_quote(
                    sources_root, mcq_slide["id"], {**m, "evidence_quote": quote},
                )
            except (LessonError, OSError) as exc:
                provenance["evidence_review"] = str(exc)
        slides_by_stage[stage].append(mcq_slide)

    # Stage 5: Independent student-attempt practice (only from verified existing content, never fabricated)
    if not transfer and style_obj.include_practice and not ex_miss and ex_items and practice_items:
        p_heading = custom_prac_heading or ("स्वतंत्र सराव" if language == "mr" else "Independent Practice")
        p_lead = custom_prac_lead or leads.get("practice") or (
            "आता या प्रश्नांचा स्वतः विचार करून प्रयत्न करा."
            if language == "mr" else "Now try these on your own during the pause."
        )
        p_prompt = (
            f"{p_lead} उदाहरणांचा आधार घ्या आणि योग्य उत्तर मनात ठरवा."
            if language == "mr" else f"{p_lead} Recall the rule and pick your answer before checking."
        )
        masked_items: list[str] = []
        masked_prompts: list[str] = []
        has_masked = False
        for ptxt in practice_items:
            prompt = re.sub(r"^(?:प्रश्न/उदाहरण|question/example)\s*→\s*", "", ptxt, flags=re.I)
            if "→" in prompt:
                question = prompt.split("→", 1)[0].strip()
                masked_items.append(question)
                masked_prompts.append(question)
                has_masked = True
                continue
            split_res: tuple[str, str, str] | None = None
            for sep in (" × ", "×", " ⇄ ", "⇄", " ↔ ", "↔", " -> ", " – ", " — ", " - ", " : "):
                if sep in ptxt:
                    left, right = ptxt.split(sep, 1)
                    left, right = left.strip(), right.strip()
                    if left and right:
                        split_res = (left, sep.strip(), right)
                        break
            if split_res is not None:
                left_tok, sep_tok, _right_tok = split_res
                masked_items.append(f"{left_tok} {sep_tok} ____")
                has_masked = True
                if language == "mr":
                    if sep_tok in ("×", "⇄", "↔"):
                        masked_prompts.append(f"{left_tok} या शब्दाचा विरुद्धार्थी शब्द कोणता?")
                    else:
                        masked_prompts.append(f"{left_tok} साठी योग्य उत्तर कोणते?")
                else:
                    masked_prompts.append(f"What completes {left_tok}?")
            else:
                masked_items.append(ptxt)
                masked_prompts.append(ptxt)

        p_say: list[Any] = [f"q:{_spoken(p_prompt, language, subject=subject)}|0.5"]
        for pi, mp_txt in enumerate(masked_prompts, 1):
            p_say.append(f"@b{pi} n:{_spoken(mp_txt, language, subject=subject)}|0.3")
        p_say.append({"timer": int(round(style_obj.delivery_policy.thinking_pause_sec))})
        if has_masked:
            if language == "mr":
                ans_join = ", आणि ".join(practice_items)
                p_done = f"छान! योग्य उत्तरे पहा: {ans_join}."
            else:
                ans_join = ", and ".join(practice_items)
                p_done = f"Great! Check the answers: {ans_join}."
        else:
            p_done = (
                "छान! तुमचे उत्तर वरच्या नियमांशी जुळवून पहा."
                if language == "mr" else "Great! Check your answer against the key rule."
            )
        p_say.append(f"@p_ans ans:{_spoken(p_done, language, subject=subject)}|0.4")
        practice_slide: dict[str, Any] = {
            "id": "s05-practice",
            "kind": "text",
            "language": language,
            "stage": "practice",
            "pedagogy_stage": "practice",
            "section_id": "practice",
            "teaching_style": style_obj.style_id,
            "heading": p_heading,
            "points": masked_items,
            "body": masked_items,
            "reveal_body": practice_items,
            "reveal_cue": "p_ans",
            "narration_is_explanation": True,
            "cue_bindings": [
                {"cue_id": "practice_prompt", "role": "practice_prompt", "target_index": None,
                 "target_text": p_prompt[:120], "visual_action": "show_challenge"},
                *_semantic_cue_bindings(masked_items, role="practice_item"),
                {"cue_id": "p_ans", "role": "practice_reveal", "target_index": None,
                 "target_text": ", ".join(practice_items)[:120], "visual_action": "reveal_practice_answers"},
            ],
            "visual_intent": {
                "purpose": "independent_practice",
                "layout_family": style_obj.practice_layout,
                "stage_label": "स्वतंत्र सराव" if language == "mr" else "Try It Yourself",
                "accent": "orange",
                "callout": {
                    "title": "विचार करा" if language == "mr" else "Pause & Think",
                    "body": p_prompt,
                    "tone": "orange",
                    "accent": "orange",
                },
            },
            "say": p_say,
        }
        slides_by_stage["practice"] = [practice_slide]

    # Stage 6: Concise revision recap (strictly from verified concept points & POSITIVE avoid takeaway).
    # Never place a raw common mistake sentence directly into revision takeaways.
    if style_obj.include_revision and not c_miss and c_body:
        recap_items = list(c_body[:3])
        explicit_tip = ""
        if isinstance(raw_cm, dict):
            tip_raw = raw_cm.get("revision_tip") or raw_cm.get("correct_action")
            if isinstance(tip_raw, str) and tip_raw.strip() and tip_raw.strip().upper() != "MISSING":
                explicit_tip = tip_raw.strip()
        if explicit_tip:
            recap_items.append(explicit_tip)
        elif cm_body and cm_body[0] != "MISSING":
            _avoid_hints = ("टाळा", "करू नका", "वाचू नका", "निवडू नका", "नको", "avoid", "don't", "do not", "never")
            _cm0 = cm_body[0].strip()
            if any(h in _cm0.lower() for h in _avoid_hints):
                recap_items.append(_cm0)
            else:
                _prefix = "टाळा: " if language == "mr" else "Avoid: "
                recap_items.append(f"{_prefix}{_cm0}")
        r_heading = "उजळणी — मुख्य मुद्दे" if language == "mr" else "Quick Revision"
        r_lead = leads.get("revision") or (
            "चला, आज शिकलेले महत्त्वाचे मुद्दे पटकन लक्षात ठेवूया."
            if language == "mr" else "Let us quickly lock in today's key points."
        )
        r_say: list[Any] = [f"n:{_spoken(r_lead, language, subject=subject)}|0.4"]
        for ri, rtxt in enumerate(recap_items, 1):
            r_say.append(f"@p{ri} ex:{_spoken(rtxt, language, subject=subject)}|0.35")
        slides_by_stage["revision"] = [{
            "id": "s06-revision",
            "kind": "recap",
            "language": language,
            "stage": "revision",
            "pedagogy_stage": "recap",
            "section_id": "revision",
            "teaching_style": style_obj.style_id,
            "heading": r_heading,
            "items": recap_items,
            "points": recap_items,
            "body": recap_items,
            "narration_is_explanation": True,
            "cue_bindings": _semantic_cue_bindings(recap_items, role="revision_takeaway", prefix="p"),
            "visual_intent": {
                "purpose": "revision_recap",
                "layout_family": style_obj.revision_layout,
                "stage_label": "उजळणी" if language == "mr" else "Revision",
                "accent": "green",
            },
            "say": r_say,
        }]

    slides: list[dict[str, Any]] = []
    for stage_key in style_obj.stage_order:
        slides.extend(slides_by_stage.get(stage_key, []))

    # Place supporting source material (passage/poem/dialogue) right after concept across all series
    # so learners see the source BEFORE worked examples, mistakes, and exam questions.
    source_slides = [sl for sl in slides if sl.get("stage") == "source_material"]
    if source_slides:
        non_source = [sl for sl in slides if sl.get("stage") != "source_material"]
        concept_idx = next(
            (i for i, sl in enumerate(non_source) if sl.get("stage") == "concept" or sl.get("section_id") == "concept"),
            -1,
        )
        insert_at = concept_idx + 1 if concept_idx >= 0 else 0
        slides = [*non_source[:insert_at], *source_slides, *non_source[insert_at:]]

    # Visual Asset Selection: verified textbook crop > code-generated diagram > contextual layout.
    from vlp.visuals.visual_asset_router import apply_visual_asset_selection

    for slide in slides:
        slide["delivery_policy"] = style_obj.delivery_policy.to_dict()

    from vlp.qa.educational_qa import check_lesson_structure_and_explanations
    from vlp.subject_strategies import resolve_strategy

    found_kinds = {
        str(item.get('kind') or '')
        for item in source_inventory
        if isinstance(item, dict) and str(item.get('status') or '').upper() == 'FOUND'
    }
    inferred_mode = 'combined' if {'syllabus', 'textbook'}.issubset(found_kinds) else 'syllabus'
    resolved_source_mode = 'blocked' if missing_fields else inferred_mode
    depth_profile = str(budget.get('depth_profile') or 'quick')
    strategy_id = 'not_implemented'
    executed_plan: dict[str, Any] = {
        'executed': False,
        'strategy_id': 'not_implemented',
        'strategy_version': '',
        'plan_status': 'not_applicable',
        'beat_count': 0,
        'beats': [],
    }
    if subject.strip():
        from vlp.lessons.objective_pipeline import normalize_medium

        source_units: list[dict[str, str]] = []
        for sec_name, u_kind in (
            ('concept', 'concept'),
            ('examples', 'item'),
            ('common_mistake', 'rule'),
            ('practice', 'question'),
        ):
            sec_block = template.get(sec_name)
            if isinstance(sec_block, dict):
                raw_pts = sec_block.get('points') or sec_block.get('items') or []
                txt = (
                    ' '.join(str(x) for x in raw_pts if str(x).strip())
                    if isinstance(raw_pts, list)
                    else str(raw_pts or '')
                )
                if not txt.strip():
                    txt = str(sec_block.get('explanation') or '').strip()
                if txt.strip():
                    source_units.append({
                        'unit_id': f'{subtopic_id or "obj"}-{sec_name}',
                        'kind': u_kind,
                        'title': str(sec_block.get('heading') or sec_name),
                        'text': txt.strip(),
                    })
        for mi, m_item in enumerate(template.get('mcqs') or []):
            if isinstance(m_item, dict) and str(m_item.get('q') or '').strip():
                source_units.append({
                    'unit_id': f'{subtopic_id or "obj"}-mcq-{mi}',
                    'kind': 'question',
                    'title': f'MCQ {mi + 1}',
                    'text': str(m_item.get('q') or '').strip(),
                })
                opts = m_item.get('options')
                if isinstance(opts, list) and opts:
                    source_units.append({
                        'unit_id': f'{subtopic_id or "obj"}-mcq-{mi}-opts',
                        'kind': 'options',
                        'title': f'Options {mi + 1}',
                        'text': ', '.join(str(o) for o in opts),
                    })
        strategy_input: dict[str, Any] = {
            'objective_id': subtopic_id or str(syllabus_row.get('episode_id') or 'syllabus-objective'),
            'subject': subject.strip(),
            'medium': normalize_medium(language) or language,
            'topic_title': subtopic_title or str(template.get('title') or ''),
            'source_mode': resolved_source_mode,
            'depth_profile': depth_profile,
            'source_units': source_units,
        }
        strategy = resolve_strategy(strategy_input)
        strategy_id = str(getattr(strategy, 'strategy_id', 'not_implemented') or 'not_implemented')
        if hasattr(strategy, 'plan') and callable(strategy.plan):
            try:
                plan_obj = strategy.plan(strategy_input)
                plan_dict = plan_obj.to_dict() if hasattr(plan_obj, 'to_dict') else {}
                plan_beats = list(plan_dict.get('beats') or [])
                executed_plan = {
                    'executed': True,
                    'strategy_id': str(plan_dict.get('strategy_id') or strategy_id),
                    'strategy_version': str(plan_dict.get('strategy_version') or ''),
                    'plan_status': str(plan_dict.get('status') or 'planned'),
                    'beat_count': len(plan_beats),
                    'beats': [
                        {
                            'beat_id': b.get('beat_id'),
                            'stage': b.get('stage'),
                            'role': b.get('role'),
                            'visual_intent': b.get('visual_intent'),
                        }
                        for b in plan_beats
                        if isinstance(b, dict)
                    ],
                }
            except (ValueError, TypeError, KeyError, AttributeError):
                executed_plan['strategy_id'] = strategy_id

    visual_asset_summary = apply_visual_asset_selection(
        slides,
        template=template,
        subject=resolved_subject,
        language=language,
        concept_family=resolved_concept_family,
        pedagogy_plan=executed_plan if executed_plan.get('executed') else None,
    )
    _populate_semantic_teaching_fields(slides, language=language)

    from vlp.visuals.visual_engine import resolve_visual_engine

    requested_visual_engine = visual_engine if visual_engine is not None else (
        str(template.get("visual_engine")) if template.get("visual_engine") else None
    )
    resolved_visual_engine = resolve_visual_engine(
        requested_visual_engine,
        subject=resolved_subject,
        concept_family=resolved_concept_family,
    )
    title = str(template.get("title") or subtopic_title)
    lesson: dict[str, Any] = {
        "id": str(template.get("id") or syllabus_row.get("episode_id") or f"st-{subtopic_id}"),
        "title": title,
        "language": language,
        "source_mode": resolved_source_mode,
        "youtube": {"title": title},
        "meta": {
            "lesson_mode": "syllabus_concept",
            "syllabus_objective_id": subtopic_id,
            "syllabus_verification_status": str(syllabus_row.get("verification_status") or "registered_only"),
            "unit": unit_title,
            "unit_weight": unit_weight,
            "subtopic_weight": subtopic_weight,
            "depth_profile": depth_profile,
            "subject": subject.strip() or ("marathi" if language == "mr" else ""),
            "source_mode": resolved_source_mode,
            "strategy_id": strategy_id,
            "pedagogy_plan": executed_plan,
            "teaching_style": style_obj.style_id,
            "delivery_policy": style_obj.delivery_policy.to_dict(),
            "teaching_style_recommended": style_meta["recommended_style"],
            "teaching_style_auto": style_meta["auto_selected"],
            "teaching_style_reason": style_meta["reason"],
            "teaching_style_stage_order": list(style_obj.stage_order),
            "visual_engine": resolved_visual_engine,
            "visual_asset_plan": visual_asset_summary,
            "capability_report": {
                "active": sorted({
                    *style_obj.capabilities_required,
                    "cue_bindings",
                    "practice_slide" if "practice" in slides_by_stage else "no_practice",
                    "revision_slide" if "revision" in slides_by_stage else "no_revision",
                    "visual_asset_selection",
                }),
                "deferred": dict(DEFERRED_CAPABILITIES),
            },
            "pedagogy_stages": [str(s.get("pedagogy_stage") or "") for s in slides],
            "weight_source": str(
                syllabus_row.get("weight_source")
                or ("official_subtopic" if subtopic_weight is not None else "unit_only")
            ),
            "duration_budget": budget,
            "source_inventory": source_inventory,
            **({"review_sources": template["review_sources"]} if isinstance(template.get("review_sources"), dict) else {}),
            "authoring_mode": "teacher_template",
            "missing_explanations": missing_fields,
            "answer_verification_errors": answer_errors,
            "render_blocked": bool(missing_fields) or bool(answer_errors),
        },
        "slides": slides,
    }
    qa_findings = check_lesson_structure_and_explanations(lesson)
    lesson['meta']['educational_qa_findings'] = [
        {'code': f.code, 'severity': f.severity, 'message': f.message}
        for f in qa_findings
    ]
    if any(f.severity == 'blocking' for f in qa_findings):
        lesson['meta']['render_blocked'] = True
        lesson['source_mode'] = 'blocked'
        lesson['meta']['source_mode'] = 'blocked'
    return lesson


def syllabus_subtopic_episode(series: Series, episode: str) -> dict[str, Any] | None:
    """The series episode entry when it is one official syllabus sub-topic, else None."""
    try:
        ep = series.episode(episode)
    except (ConfigError, KeyError, ValueError):
        return None
    return ep if isinstance(ep, dict) and ep.get("syllabus_objective_id") else None


def _subject_scope(series: Series) -> tuple[str, str, str, str] | None:
    src = series.data.get("sources")
    if not isinstance(src, dict):
        return None
    keys = ("exam", "class", "paper", "subject")
    if any(not isinstance(src.get(k), str) or not src.get(k) for k in keys):
        return None
    return tuple(str(src[k]) for k in keys)  # type: ignore[return-value]


DEFAULT_TEMPLATE_REL = "src/vlp/assets/templates/syllabus-lesson.default.json"
_LESSON_SECTIONS = ("concept", "examples", "common_mistake")


def packaged_default_template_path() -> Path:
    """The packaged copy of the one shared default template."""
    return Path(__file__).resolve().parents[1] / "assets" / "templates" / "syllabus-lesson.default.json"


def subject_default_template_path(series: Series) -> Path:
    """The one shared default template stored with the subject's templates."""
    return series.subject_dir / "templates" / "syllabus-lesson.default.json"


def default_template_path(series: Series | None = None) -> Path:
    """The one shared default template for anything missing in a syllabus sub-topic lesson.

    A shared default saved in the subject templates folder is used when it is present.
    Otherwise the packaged shared default is used.
    """
    if series is not None:
        shared = subject_default_template_path(series)
        if shared.is_file() and not shared.is_symlink():
            return shared
    return packaged_default_template_path()


def load_default_template(series: Series | None = None) -> dict[str, Any]:
    try:
        data = json.loads(default_template_path(series).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _default_template_label(series: Series | None = None) -> str:
    path = default_template_path(series)
    if series is not None:
        root = series.project.root
        if path.is_relative_to(root):
            return path.relative_to(root).as_posix()
    repo = Path(__file__).resolve().parents[3]
    return path.relative_to(repo).as_posix() if path.is_relative_to(repo) else str(path)


def _is_missing_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip().upper() == "MISSING"
    if isinstance(value, (list, dict)):
        return len(value) == 0 or all(_is_missing_value(v) for v in (value.values() if isinstance(value, dict) else value))
    return False


def apply_default_template(
    template: dict[str, Any], default: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Fill only the still-missing lesson fields of a sub-topic template from the default template.

    The sub-topic template wins for every field it supplies. The default holds only MISSING markers
    and empty lists, so filling never adds teaching content, never invents an answer, and never
    removes a field from the missing list. Returns (merged template, fields taken from the default).
    """
    merged: dict[str, Any] = json.loads(json.dumps(template, ensure_ascii=False))
    raw_ld = default.get("lesson")
    lesson_default: dict[str, Any] = raw_ld if isinstance(raw_ld, dict) else {}
    from_default: list[str] = []
    for section in _LESSON_SECTIONS:
        raw_d_sec = lesson_default.get(section)
        d_sec: dict[str, Any] = raw_d_sec if isinstance(raw_d_sec, dict) else {}
        t_sec = merged.get(section)
        if not isinstance(t_sec, dict):
            t_sec = {}
            merged[section] = t_sec
        for key, d_val in d_sec.items():
            if key == "heading":
                continue  # headings fall back to the syllabus sub-topic title or section label
            if _is_missing_value(t_sec.get(key)):
                t_sec[key] = json.loads(json.dumps(d_val, ensure_ascii=False))
                from_default.append(f"{section}.{key}")
    raw_d_mcqs = lesson_default.get("mcqs")
    d_mcqs: list[Any] = raw_d_mcqs if isinstance(raw_d_mcqs, list) else []
    d_mcq: dict[str, Any] = d_mcqs[0] if d_mcqs and isinstance(d_mcqs[0], dict) else {}
    t_mcqs = merged.get("mcqs")
    if not isinstance(t_mcqs, list) or not t_mcqs:
        from_default.append("mcqs")  # no question is invented; the MCQ slot stays MISSING
    else:
        for idx, m in enumerate(t_mcqs, 1):
            if not isinstance(m, dict):
                continue
            for key in ("q", "options", "answer", "method", "why_right"):
                if key in d_mcq and _is_missing_value(m.get(key)):
                    m[key] = json.loads(json.dumps(d_mcq[key], ensure_ascii=False))
                    from_default.append(f"mcqs[{idx}].{key}")
            raw_opts = m.get("options")
            options: list[Any] = raw_opts if isinstance(raw_opts, list) else []
            ans = m.get("answer")
            raw_ww = m.get("why_wrong")
            ww: dict[Any, Any] = raw_ww if isinstance(raw_ww, dict) else {}
            for opt_i in range(1, len(options) + 1):
                if isinstance(ans, int) and not isinstance(ans, bool) and opt_i == ans:
                    continue
                val = ww.get(str(opt_i)) if str(opt_i) in ww else ww.get(opt_i)
                if _is_missing_value(val):
                    ww[str(opt_i)] = "MISSING"
                    from_default.append(f"mcqs[{idx}].why_wrong.{opt_i}")
            if options or ww:
                m["why_wrong"] = ww
    return merged, from_default


def apply_default_template_to_sources(
    inventory: list[dict[str, Any]], default: dict[str, Any],
) -> list[str]:
    """Missing sources take the default template's MISSING slot. Found sources are left as they are.

    A found source whose page could not be read keeps page MISSING, marked as from the default.
    """
    slots: dict[str, dict[str, Any]] = {
        str(s.get("kind")): s for s in (default.get("sources") or []) if isinstance(s, dict)
    }
    used: list[str] = []
    present = {str(entry.get("kind")) for entry in inventory}
    for kind in slots:
        if kind not in present:
            inventory.append({
                "kind": kind,
                "status": "MISSING",
                "file": "MISSING",
                "page": "MISSING",
                "evidence_level": "missing",
            })
    for entry in inventory:
        slot_opt = slots.get(str(entry.get("kind")))
        if slot_opt is None:
            continue
        slot: dict[str, Any] = slot_opt
        if entry.get("status") == "MISSING":
            entry["status"] = "MISSING"
            entry["file"] = str(slot.get("file") or "MISSING")
            entry["page"] = str(slot.get("page") or "MISSING")
            entry.setdefault("evidence_level", "missing")
            entry["from_default_template"] = True
            used.append(str(entry.get("kind")))
        elif str(entry.get("page") or "").upper() == "MISSING":
            entry["page"] = str(slot.get("page") or "MISSING")
            entry["page_from_default_template"] = True
            used.append(f"{entry.get('kind')}.page")
    return used


def teacher_template_path(series: Series, episode: str) -> Path | None:
    """Teacher-written template for one syllabus sub-topic, if a teacher saved one.

    Looked up in the subject templates folder: templates/<episode>.syllabus-lesson.json, then
    templates/<episode>.json. Nothing is generated when no template exists.
    """
    folder = series.subject_dir / "templates"
    for name in (f"{episode}.syllabus-lesson.json", f"{episode}.json"):
        path = folder / name
        if path.is_file() and not path.is_symlink():
            return path
    return None


def syllabus_source_inventory(
    series: Series,
    row: dict[str, Any],
    template_path: Path | None,
    *,
    verified_refs: dict[str, Any] | None = None,
    scan_pdfs: bool = True,
    shared_reads: dict[Any, Any] | None = None,
) -> list[dict[str, Any]]:
    """Source list for one sub-topic: available files, candidate page matches, and verified evidence.

    Never marks a missing official PDF as FOUND or verified. Pages are candidate matches from
    vlp.source_pages until explicitly confirmed by verified_refs/teacher template.
    """
    from vlp.sources.source_pages import SUBTOPIC_PAGE_TERMS, find_pages, format_pages, pdf_page_texts

    root = series.sources_root
    subject = series.subject_dir
    out: list[dict[str, Any]] = []
    terms = SUBTOPIC_PAGE_TERMS.get(str(row.get("id") or ""), ())
    cache_root = series.project.root
    verified_map = verified_refs if isinstance(verified_refs, dict) else {}

    reads = shared_reads if shared_reads is not None else {}

    def scan_pages(paths: list[Path]) -> tuple[str, list[int]]:
        if not terms:
            return "MISSING", []
        found: list[str] = []
        all_hits: list[int] = []
        for path in paths:
            if path.suffix.lower() != ".pdf" or not path.is_file():
                continue
            key = (path, scan_pdfs)
            if key not in reads:
                reads[key] = (
                    pdf_page_texts(path, cache_root) if scan_pdfs
                    else pdf_page_texts(path, cache_root, cache_only=True)
                )
            pages = reads[key]
            hits = find_pages(pages, terms)
            if hits:
                all_hits.extend(hits)
                found.append(format_pages(hits) if len(paths) == 1 else f"{path.name}: {format_pages(hits)}")
        return ("; ".join(found) if found else "MISSING"), all_hits

    def files(folder: Path, suffixes: tuple[str, ...]) -> list[str]:
        key = (folder, suffixes)
        if key not in reads:
            reads[key] = list_files(folder, suffixes)
        return list(reads[key])

    def list_files(folder: Path, suffixes: tuple[str, ...]) -> list[str]:
        if not folder.is_dir() or folder.is_symlink():
            return []
        return sorted(
            p.name for p in folder.iterdir()
            if p.is_file() and not p.is_symlink() and p.suffix.lower() in suffixes and p.name.lower() != "readme.md"
        )

    def make_entry(kind: str, file_label: str, paths: list[Path]) -> dict[str, Any]:
        page_str, hits = scan_pages(paths)
        if verified_map.get(kind):
            evidence_level = "verified_evidence"
        elif hits:
            evidence_level = "candidate_page_match"
        else:
            evidence_level = "available_file"
        entry: dict[str, Any] = {
            "kind": kind,
            "status": "FOUND",
            "file": file_label,
            "page": page_str,
            "evidence_level": evidence_level,
        }
        if hits:
            entry["candidate_pages"] = hits
        return entry

    syl = files(subject / "syllabus", (".pdf", ".txt", ".md", ".json", ".yaml"))
    source_name = str(row.get("source") or "")
    if source_name and source_name in syl:
        out.append(make_entry("syllabus", source_name, [subject / "syllabus" / source_name]))
    elif syl:
        out.append(make_entry("syllabus", ", ".join(syl), [subject / "syllabus" / name for name in syl]))
    else:
        registered = bool(source_name)
        out.append({
            "kind": "syllabus",
            "status": "MISSING",
            "file": "MISSING",
            "page": "MISSING",
            "evidence_level": "registered_only" if registered else "missing",
            "note": (
                f"Registered syllabus '{source_name}' is not present in sources/ on this machine; not verified."
                if registered else "Official syllabus file is missing in sources/."
            ),
        })

    books: list[str] = []
    try:
        from vlp.dashboard.series_setup import series_books

        for book in series_books(series):
            books.extend(f"{book['folder']}/{name}" for name in book.get("files") or [])
    except Exception:
        books = []
    if books:
        out.append(make_entry("textbook", ", ".join(books), [root / b for b in books]))
    else:
        out.append({
            "kind": "textbook",
            "status": "MISSING",
            "file": "MISSING",
            "page": "MISSING",
            "evidence_level": "missing",
        })

    for kind in ("practice-papers", "previous-papers", "answer-keys", "notes"):
        found = files(subject / kind, (".pdf", ".json", ".txt", ".md", ".yaml"))
        if found:
            out.append(make_entry(kind, ", ".join(found), [subject / kind / name for name in found]))
        else:
            out.append({
                "kind": kind,
                "status": "MISSING",
                "file": "MISSING",
                "page": "MISSING",
                "evidence_level": "missing",
            })

    if template_path is not None:
        rel = template_path.relative_to(root).as_posix() if template_path.is_relative_to(root) else template_path.name
        out.append({
            "kind": "teacher-template",
            "status": "FOUND",
            "file": rel,
            "page": "-",
            "evidence_level": "verified_evidence",
        })
    else:
        out.append({
            "kind": "teacher-template",
            "status": "MISSING",
            "file": "MISSING",
            "page": "MISSING",
            "evidence_level": "missing",
        })
    return out


def build_syllabus_episode_lesson(
    series: Series,
    episode: str,
    ep: dict[str, Any],
    *,
    force: bool = False,
    teaching_style: str | None = None,
) -> dict[str, Any]:
    """Build one syllabus sub-topic lesson from its teacher-written template (Tasks 2, 4, 5, 6).

    Reuses build_syllabus_concept_lesson. Missing teacher explanations or unverified answers stay
    MISSING and the lesson is marked render_blocked; nothing is written by AI.
    """
    from vlp.sources import syllabus as syllabus_mod

    lesson_path = series.lesson_path(episode)
    if lesson_path.is_file() and not force:
        return {"step": "kept", "label": "Lesson already exists", "episode": episode}

    objective = str(ep.get("syllabus_objective_id") or "")
    rows = syllabus_mod.curriculum(series)
    row = next((r for r in rows if str(r.get("id")) == objective), None)
    if row is None:
        row = {
            "id": objective,
            "topic": str(ep.get("unit") or ""),
            "objective": str(ep.get("subtopic") or ep.get("topic") or episode),
            "unit_weight": ep.get("unit_weight"),
            "weight": ep.get("weight"),
            "episode_id": episode,
        }
    from vlp.lessons.lesson_prep import prepared_objective_path

    prep_path = prepared_objective_path(series, episode)
    prepared_record: dict[str, Any] = {}
    if prep_path.is_file():
        try:
            p_loaded = json.loads(prep_path.read_text(encoding="utf-8"))
            if isinstance(p_loaded, dict):
                prepared_record = p_loaded
        except (OSError, ValueError):
            prepared_record = {}

    template_path = teacher_template_path(series, episode)
    teacher_tpl: dict[str, Any] = {}
    if template_path is not None:
        try:
            loaded = json.loads(template_path.read_text(encoding="utf-8"))
            teacher_tpl = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            teacher_tpl = {}

    # Prepared source-driven template forms the base; explicit teacher template always wins.
    template: dict[str, Any] = {}
    if isinstance(prepared_record.get("template"), dict):
        from vlp.lessons.lesson_prep import refine_objective

        prepared_record = copy.deepcopy(prepared_record)
        refine_objective(prepared_record, str(series.data["sources"]["subject"]), series.language)
        template = prepared_record["template"]
    if teacher_tpl:
        for sec in _LESSON_SECTIONS:
            t_sec = teacher_tpl.get(sec)
            if isinstance(t_sec, dict):
                dst_sec = template.setdefault(sec, {})
                for k, v in t_sec.items():
                    if not _is_missing_value(v):
                        dst_sec[k] = copy.deepcopy(v)
        if isinstance(teacher_tpl.get("mcqs"), list) and teacher_tpl["mcqs"]:
            from vlp.sources.reading_evidence import material, retain_reading

            prepared_questions = template.get("mcqs") or []
            template["mcqs"] = copy.deepcopy(teacher_tpl["mcqs"])
            if not material(teacher_tpl)[1]:
                for override in template["mcqs"]:
                    if isinstance(override, dict):
                        retain_reading(override, prepared_questions)
        for extra_k, extra_v in teacher_tpl.items():
            if extra_k not in _LESSON_SECTIONS and extra_k != "mcqs":
                template[extra_k] = copy.deepcopy(extra_v)
    template.setdefault("id", episode)
    # One shared default template for anything still missing. The sub-topic teacher template wins;
    # the default only marks still-missing fields and sources as MISSING and never unblocks rendering.
    default_template = load_default_template(series)
    template, fields_from_default = apply_default_template(template, default_template)
    verified_refs = template.get("verified_sources") if isinstance(template.get("verified_sources"), dict) else None
    inventory = syllabus_source_inventory(series, row, template_path, verified_refs=verified_refs)
    sources_from_default = apply_default_template_to_sources(inventory, default_template)
    src_cfg = series.data.get("sources")
    subject_name = str(src_cfg.get("subject") or "") if isinstance(src_cfg, dict) else ""
    lesson = build_syllabus_concept_lesson(
        template,
        series_data=series.data,
        syllabus_row=row,
        source_inventory=inventory,
        language=series.language,
        sources_root=series.sources_root,
        subject=subject_name,
        teaching_style=teaching_style,
    )
    lesson["id"] = episode
    lesson["meta"]["default_template"] = _default_template_label(series) if default_template else None
    lesson["meta"]["fields_from_default_template"] = fields_from_default
    lesson["meta"]["sources_from_default_template"] = sources_from_default
    if template_path is not None:
        lesson["meta"]["authoring_mode"] = "teacher_template"
    elif prepared_record:
        lesson["meta"]["authoring_mode"] = "prepared_record"
    else:
        lesson["meta"]["authoring_mode"] = "default_template"
    lesson["meta"]["teacher_template"] = (
        template_path.relative_to(series.project.root).as_posix()
        if template_path is not None and template_path.is_relative_to(series.project.root)
        else None
    )
    if prepared_record:
        lesson["meta"]["prepared_record"] = (
            prep_path.relative_to(series.project.root).as_posix()
            if prep_path.is_relative_to(series.project.root)
            else prep_path.as_posix()
        )
        lesson["meta"]["field_statuses"] = dict(prepared_record.get("field_statuses") or {})
        lesson["meta"]["missing_report"] = list(prepared_record.get("missing_report") or [])
        lesson["meta"]["concept_family"] = prepared_record.get("concept_family")
        lesson["meta"]["unsupported_concept"] = bool(prepared_record.get("unsupported_concept"))
        lesson["meta"]["unsupported_concept_reason"] = str(prepared_record.get("unsupported_concept_reason") or "")
        lesson["meta"]["optional_missing_sources"] = list(prepared_record.get("optional_missing_sources") or [])
        if prepared_record.get("stale_bank_items"):
            lesson["meta"]["stale_bank_items"] = list(prepared_record["stale_bank_items"])
            lesson["meta"]["render_blocked"] = True
    from vlp.figures import figures
    from vlp.sources.passage_evidence import prepare_slide_crop

    requests = [slide.get("provenance", {}).get("evidence_crop_request") for slide in lesson["slides"]]
    if any(requests):
        existing = figures.proposals(lesson_path, series.sources_root)
        occupied = {directive["slide"]: directive for directive in existing}
        additions = []
        for slide, request in zip(lesson["slides"], requests, strict=True):
            if not request:
                continue
            previous = occupied.get(slide["id"])
            if previous is None:
                additions.append(request)
            elif previous != request:
                slide["provenance"]["evidence_review"] = "Review the existing crop request before changing the evidence."
        if additions:
            figures.save(lesson_path.with_suffix(".figures.json"), series.sources_root, [*existing, *additions])
        for slide, request in zip(lesson["slides"], requests, strict=True):
            if request and "evidence_review" not in slide["provenance"]:
                prepare_slide_crop(series, episode, slide, request)
    # Keep rendered concept_flow sequence diagrams on source_material slides (do not overwrite with scan crops).
    lesson["meta"]["generated_by"] = "syllabus_concept"
    from vlp.qa.educational_qa import duplicate_teaching_stages

    for peer in series.data.get("episodes") or []:
        peer_id = str(peer.get("id") or "")
        if not peer_id or peer_id == episode:
            continue
        try:
            previous_lesson = json.loads(series.lesson_path(peer_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(previous_lesson, dict) and (repeated := duplicate_teaching_stages(lesson, previous_lesson)):
            lesson["meta"].setdefault("duplicate_teaching", {})[peer_id] = repeated
            lesson["meta"]["educational_qa_findings"].append({
                "code": "duplicate_teaching", "severity": "review",
                "message": f"Similar to {peer_id}: {', '.join(repeated)}",
            })
    if lesson_path.is_file():
        backup = series.episode_dir(episode) / "previous-lesson.json"
        backup.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError, ValueError):
            _write_json_atomic(backup, json.loads(lesson_path.read_text(encoding="utf-8")))
    _write_json_atomic(lesson_path, lesson)
    missing = list(lesson["meta"].get("missing_explanations") or [])
    blocked = bool(lesson["meta"].get("render_blocked"))
    textbook_lesson.write_status(
        series,
        episode,
        "failed" if blocked else "ready",
        message=(
            "MISSING teacher explanation: " + ", ".join(missing) + ". Add it in the teacher template before rendering."
            if blocked else "Syllabus sub-topic lesson built from the teacher template."
        ),
    )
    return {
        "step": "blocked" if blocked else "ready",
        "episode": episode,
        "syllabus_objective_id": objective,
        "render_blocked": blocked,
        "missing_explanations": missing,
        "answer_verification_errors": list(lesson["meta"].get("answer_verification_errors") or []),
        "source_inventory": inventory,
    }


def render_block_reason(lesson_data: dict[str, Any]) -> str | None:
    """Why a syllabus-concept lesson must not render, or None."""
    meta = lesson_data.get("meta") if isinstance(lesson_data, dict) else None
    if not isinstance(meta, dict) or meta.get("lesson_mode") != "syllabus_concept":
        return None
    missing = [str(m) for m in (meta.get("missing_explanations") or [])]
    answer_errors = [str(e) for e in (meta.get("answer_verification_errors") or [])]
    from vlp.qa.educational_qa import check_lesson_structure_and_explanations

    blockers = [f.message for f in check_lesson_structure_and_explanations(lesson_data) if f.severity == "blocking"]
    if meta.get("render_blocked") or missing or answer_errors or blockers:
        parts: list[str] = []
        if missing:
            parts.append("MISSING teacher explanation: " + ", ".join(missing))
        if answer_errors:
            parts.append("Answer verification failed: " + "; ".join(answer_errors))
        parts.extend(blockers)
        if not parts:
            parts.append("MISSING required content")
        return " | ".join(parts) + ". Rendering is blocked."
    return None


_PART_LABELS = {
    "concept.points": "Concept points",
    "concept.explanation": "Concept explanation",
    "examples.items": "Examples",
    "examples.explanation": "Examples explanation",
    "common_mistake.points": "Common mistake points",
    "common_mistake.explanation": "Common mistake explanation",
    "mcqs": "Practice questions (question, options, answer, method, why right, why each other option is wrong)",
}


def syllabus_dashboard_status(
    series: Series, episode: str, *, scan_pdfs: bool = True, shared_reads: dict[Any, Any] | None = None
) -> dict[str, Any] | None:
    """Read-only syllabus sub-topic status for the Dashboard. Writes nothing and generates nothing.

    Shows the source files with pages, which sources and lesson parts are MISSING, the one default
    template used for missing parts, whether the lesson can be built, and whether a video may start.
    Before the lesson is built, the missing parts are worked out in memory with the same builder.
    """
    ep = syllabus_subtopic_episode(series, episode)
    if ep is None:
        return None
    from vlp.sources import syllabus as syllabus_mod

    objective = str(ep.get("syllabus_objective_id") or "")
    reads = shared_reads if shared_reads is not None else {}
    if "curriculum" not in reads:
        try:
            reads["curriculum"] = syllabus_mod.curriculum(series)
        except Exception:
            reads["curriculum"] = []
    rows = reads["curriculum"]
    row = next((r for r in rows if str(r.get("id")) == objective), None) or {
        "id": objective, "topic": str(ep.get("unit") or ""),
        "objective": str(ep.get("subtopic") or ep.get("topic") or episode),
    }
    template_path = teacher_template_path(series, episode)
    lesson_path = series.lesson_path(episode)
    lesson_built = False
    meta: dict[str, Any] = {}
    other_lesson = False
    if lesson_path.is_file():
        try:
            data = json.loads(lesson_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        raw_meta = data.get("meta") if isinstance(data, dict) else None
        if isinstance(raw_meta, dict) and raw_meta.get("lesson_mode") == "syllabus_concept":
            lesson_built = True
            meta = raw_meta
        else:
            from vlp.dashboard.lesson_form import is_untouched_draft

            other_lesson = not is_untouched_draft(data if isinstance(data, dict) else {})
    if lesson_built and isinstance(meta.get("source_inventory"), list):
        inventory = [dict(x) for x in meta["source_inventory"] if isinstance(x, dict)]
        apply_default_template_to_sources(inventory, load_default_template(series))
        missing = [str(m) for m in (meta.get("missing_explanations") or [])]
        blocked = bool(meta.get("render_blocked")) or bool(missing)
    else:
        from vlp.lessons.lesson_prep import prepared_objective_path

        template: dict[str, Any] = {}
        prep_path = prepared_objective_path(series, episode)
        if prep_path.is_file():
            try:
                p_loaded = json.loads(prep_path.read_text(encoding="utf-8"))
                if isinstance(p_loaded, dict) and isinstance(p_loaded.get("template"), dict):
                    template = copy.deepcopy(p_loaded["template"])
            except (OSError, ValueError):
                template = {}
        if template_path is not None:
            try:
                loaded = json.loads(template_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for sec in _LESSON_SECTIONS:
                        t_sec = loaded.get(sec)
                        if isinstance(t_sec, dict):
                            dst_sec = template.setdefault(sec, {})
                            for k, v in t_sec.items():
                                if not _is_missing_value(v):
                                    dst_sec[k] = copy.deepcopy(v)
                    if isinstance(loaded.get("mcqs"), list) and loaded["mcqs"]:
                        template["mcqs"] = copy.deepcopy(loaded["mcqs"])
                    for extra_k, extra_v in loaded.items():
                        if extra_k not in _LESSON_SECTIONS and extra_k != "mcqs":
                            template[extra_k] = copy.deepcopy(extra_v)
            except (OSError, ValueError):
                pass
        template.setdefault("id", episode)
        default_template = load_default_template(series)
        template, _ = apply_default_template(template, default_template)
        verified_refs = template.get("verified_sources") if isinstance(template.get("verified_sources"), dict) else None
        inventory = syllabus_source_inventory(
            series, row, template_path, verified_refs=verified_refs, scan_pdfs=scan_pdfs, shared_reads=reads
        )
        apply_default_template_to_sources(inventory, default_template)
        src_cfg = series.data.get("sources")
        subject_name = str(src_cfg.get("subject") or "") if isinstance(src_cfg, dict) else ""
        preview = build_syllabus_concept_lesson(
            template,
            series_data=series.data,
            syllabus_row=row,
            source_inventory=inventory,
            language=series.language,
            sources_root=series.sources_root,
            subject=subject_name,
        )
        raw_pmeta = preview.get("meta")
        pmeta: dict[str, Any] = raw_pmeta if isinstance(raw_pmeta, dict) else {}
        missing = [str(m) for m in (pmeta.get("missing_explanations") or [])]
        blocked = bool(pmeta.get("render_blocked")) or bool(missing)
    sources = [{
        "kind": str(item.get("kind") or ""),
        "status": str(item.get("status") or "MISSING"),
        "file": str(item.get("file") or "MISSING"),
        "page": str(item.get("page") or "MISSING"),
        "evidence_level": str(item.get("evidence_level") or ("missing" if item.get("status") == "MISSING" else "available_file")),
        "from_default_template": bool(item.get("from_default_template") or item.get("page_from_default_template")),
    } for item in inventory]
    missing_sources = [s["kind"] for s in sources if s["status"] == "MISSING"]
    frozen = _approved_or_protected(series, episode) is not None
    can_build = not frozen and not other_lesson
    if lesson_built:
        build_label = "Rebuild syllabus lesson"
        build_action = "rebuild"
    else:
        build_label = "Build syllabus lesson"
        build_action = "script"
    if not lesson_built:
        video_reason = "Build the syllabus lesson first."
    elif blocked:
        video_reason = "Rendering is blocked: MISSING " + ", ".join(missing or ["required explanations"]) + "."
    elif frozen:
        video_reason = "This lesson is approved or uploaded and is kept as it is."
    else:
        video_reason = ""
    return {
        "episode": episode,
        "syllabus_objective_id": objective,
        "lesson_built": lesson_built,
        "other_lesson": other_lesson,
        "teacher_template": (
            template_path.relative_to(series.project.root).as_posix()
            if template_path is not None and template_path.is_relative_to(series.project.root)
            else (template_path.name if template_path is not None else "MISSING")
        ),
        "default_template": _default_template_label(series),
        "sources": sources,
        "missing_sources": missing_sources,
        "missing_parts": missing,
        "missing_part_labels": [_PART_LABELS.get(m, m) for m in missing],
        "render_blocked": blocked,
        "can_build": can_build,
        "build_label": build_label,
        "build_action": build_action,
        "can_make_video": lesson_built and not blocked and not frozen,
        "video_reason": video_reason,
    }
