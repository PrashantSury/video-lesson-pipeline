"""Versioned exam profiles and subject profiles for exam-prep lesson outlines. Rule-based, no AI.

Exam profiles live at ``sources/<exam>/<class>/exam-profile.yaml`` and hold what the official exam papers and
notices say (papers, subjects, question counts, marks, duration, medium, year), each with its source URL, plus
which lesson sections apply to each subject. ``unknown`` means no official source we could read states the value.

Subject profiles live at ``sources/subjects/<subject>.yaml`` and hold the sections and rules for one subject.
The sections actually used are the ones both profiles list.
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

PROFILE_VERSION = 1
SECTIONS = ("hook", "key_points", "words_and_meanings", "poem_notes", "how_its_asked", "practice_mcqs", "quick_revision")
SECTION_TITLES = {
    "hook": "Hook",
    "key_points": "Key points",
    "words_and_meanings": "Words and meanings",
    "poem_notes": "Poem notes",
    "how_its_asked": "How it's asked",
    "practice_mcqs": "Practice MCQs",
    "quick_revision": "Quick revision",
}
SECTION_TITLES_MR = {
    "hook": "प्रास्ताविक",
    "key_points": "महत्त्वाचे मुद्दे",
    "words_and_meanings": "शब्द आणि अर्थ",
    "poem_notes": "कवितेविषयी माहिती",
    "how_its_asked": "परीक्षेत प्रश्न कसे विचारतात?",
    "practice_mcqs": "सराव प्रश्न",
    "quick_revision": "उजळणी",
}
QUESTION_TYPE_TITLES_MR = {
    "word-meaning": "अधोरेखित शब्दाचा अर्थ",
    "one-word": "शब्दसमूहाबद्दल एक शब्द",
    "grammar": "व्याकरण",
    "word-forms": "शब्द रूपे आणि जोडशब्द",
    "idiom-proverb": "वाक्प्रचार आणि म्हणी",
    "passage": "उताऱ्यावरील प्रश्न",
    "poem": "कवितेवरील प्रश्न",
}
# Exam subject names that share a subject profile.
SUBJECT_ALIASES = {"arithmetic": "maths", "mental-ability": "intelligence"}
LANGUAGE_SUBJECTS = {"mr": "marathi", "marathi": "marathi", "en": "english", "english": "english"}
UNKNOWN = "unknown"


class ProfileError(ValueError):
    """A profile is missing or not valid. The message is plain English."""


@dataclass
class ExamProfile:
    id: str
    exam: str
    class_: str
    name: str
    data: dict[str, Any]
    path: Path

    @property
    def papers(self) -> list[dict[str, Any]]:
        return list(self.data.get("papers") or [])

    def sections_for(self, subject: str) -> list[str]:
        table = self.data.get("lesson_sections") or {}
        return list(table.get(subject) or table.get(SUBJECT_ALIASES.get(subject, subject)) or [])

    def question_types(self, subject: str) -> dict[str, Any] | None:
        table = self.data.get("question_types") or {}
        found = table.get(subject) or table.get(SUBJECT_ALIASES.get(subject, subject))
        return found if isinstance(found, dict) else None

    def verified_questions(self) -> list[dict[str, Any]]:
        return [q for q in self.data.get("verified_questions") or [] if isinstance(q, dict)]

    def unknowns(self) -> list[str]:
        """Dotted names of every value recorded as unknown."""
        found: list[str] = []

        def walk(value: Any, where: str) -> None:
            if isinstance(value, dict):
                for k, v in value.items():
                    walk(v, f"{where}.{k}" if where else str(k))
            elif isinstance(value, list):
                for i, v in enumerate(value):
                    label = v.get("id", i) if isinstance(v, dict) else i
                    walk(v, f"{where}[{label}]")
            elif value == UNKNOWN and not where.endswith("_note"):
                found.append(where)

        walk(self.data, "")
        return found


@dataclass
class SubjectProfile:
    id: str
    sections: list[str]
    poem_detection: str = "title"
    vocabulary: str = "book_word_list"
    mcq_templates: list[str] = field(default_factory=list)
    vocabulary_max_entries: int = 3
    vocabulary_max_words: int = 25
    long_definition_words: int = 8
    key_point_markers: list[str] = field(default_factory=list)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ProfileError(f"Profile not found: {path}")
    try:
        from vlp.yaml_cache import load_yaml_cached

        data = load_yaml_cached(path)
    except (OSError, yaml.YAMLError) as exc:
        raise ProfileError(f"{path.name}: could not be read ({exc.__class__.__name__})") from exc
    if not isinstance(data, dict):
        raise ProfileError(f"{path.name}: must be a mapping")
    if data.get("version") != PROFILE_VERSION:
        raise ProfileError(f"{path.name}: version {data.get('version')!r} is not supported (expected {PROFILE_VERSION})")
    return data


def _check_sections(path: Path, sections: Any) -> list[str]:
    if not isinstance(sections, list) or not sections:
        raise ProfileError(f"{path.name}: sections must be a non-empty list")
    if any(not isinstance(s, str) for s in sections):
        raise ProfileError(f"{path.name}: each lesson section must be a string")
    bad = [s for s in sections if s not in SECTIONS]
    if bad:
        raise ProfileError(f"{path.name}: unknown lesson section(s) {bad}")
    if len(set(sections)) != len(sections):
        raise ProfileError(f"{path.name}: a lesson section is listed twice")
    if sections != [s for s in SECTIONS if s in sections]:
        raise ProfileError(f"{path.name}: lesson sections must follow the shared order {list(SECTIONS)}")
    return list(sections)


def _positive_number(value: Any, *, allow_decimal: bool = False) -> bool:
    if value == UNKNOWN:
        return True
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value > 0 and (allow_decimal or isinstance(value, int))


def _validate_papers(path: Path, papers: list[Any]) -> None:
    paper_ids: set[str] = set()
    numeric_fields = ("questions", "marks", "duration_minutes", "options_per_question")
    for paper in papers:
        if not isinstance(paper, dict):
            raise ProfileError(f"{path.name}: every paper must be a mapping")
        paper_id = paper.get("id")
        if not isinstance(paper_id, str) or not paper_id.strip():
            raise ProfileError(f"{path.name}: every paper needs a non-empty 'id'")
        if paper_id in paper_ids:
            raise ProfileError(f"{path.name}: duplicate paper id '{paper_id}'")
        paper_ids.add(paper_id)
        if not isinstance(paper.get("source"), str) or not paper["source"].strip():
            raise ProfileError(f"{path.name}: paper {paper_id} needs a source reference")
        for field_name in numeric_fields:
            if field_name in paper and not _positive_number(paper[field_name]):
                raise ProfileError(f"{path.name}: paper {paper_id} has invalid {field_name}")
        if "marks_per_question" in paper and not _positive_number(
            paper["marks_per_question"], allow_decimal=True
        ):
            raise ProfileError(f"{path.name}: paper {paper_id} has invalid marks_per_question")
        sections = paper.get("sections", [])
        if not isinstance(sections, list):
            raise ProfileError(f"{path.name}: paper {paper_id} sections must be a list")
        for section in sections:
            if not isinstance(section, dict) or not isinstance(section.get("subject"), str):
                raise ProfileError(f"{path.name}: paper {paper_id} has a section without a subject")
            for field_name in ("questions", "marks", "from_question", "to_question"):
                if field_name in section and not _positive_number(section[field_name]):
                    raise ProfileError(
                        f"{path.name}: paper {paper_id} section {section['subject']} has invalid {field_name}"
                    )


def _validate_question_types(path: Path, question_types: Any) -> None:
    if question_types is None:
        return
    if not isinstance(question_types, dict):
        raise ProfileError(f"{path.name}: question_types must map subjects to question type records")
    for subject, record in question_types.items():
        if not isinstance(record, dict) or not isinstance(record.get("types"), list):
            raise ProfileError(f"{path.name}: question_types.{subject}.types must be a list")
        if not isinstance(record.get("source"), str) or not record["source"].strip():
            raise ProfileError(f"{path.name}: question_types.{subject} needs a source reference")
        type_ids: set[str] = set()
        for question_type in record["types"]:
            if not isinstance(question_type, dict):
                raise ProfileError(f"{path.name}: question_types.{subject} entries must be mappings")
            type_id = question_type.get("id")
            label = question_type.get("label")
            if not isinstance(type_id, str) or not type_id.strip() or not isinstance(label, str) or not label.strip():
                raise ProfileError(f"{path.name}: question_types.{subject} entries need id and label")
            if type_id in type_ids:
                raise ProfileError(f"{path.name}: duplicate question type '{type_id}' for {subject}")
            type_ids.add(type_id)


def _validate_verified_questions(path: Path, groups: Any) -> None:
    if groups is None:
        return
    if not isinstance(groups, list):
        raise ProfileError(f"{path.name}: verified_questions must be a list")
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("key"), str) or not group["key"].strip():
            raise ProfileError(f"{path.name}: each verified question group needs an answer-key reference")
        items = group.get("items")
        if not isinstance(items, list):
            raise ProfileError(f"{path.name}: verified question group {group['key']} needs an items list")
        for item in items:
            if not isinstance(item, dict):
                raise ProfileError(f"{path.name}: verified question entries must be mappings")
            q = item.get("q")
            if not isinstance(q, int) or isinstance(q, bool) or q < 1:
                raise ProfileError(f"{path.name}: question numbers must be positive integers")
            if not isinstance(item.get("prompt"), str) or not item["prompt"].strip():
                raise ProfileError(f"{path.name}: question {q} needs a prompt")
            options = item.get("options")
            if not isinstance(options, list) or len(options) < 2 or any(
                not isinstance(option, str) or not option.strip() for option in options
            ):
                raise ProfileError(f"{path.name}: question {q} needs at least two non-empty options")
            normalized = [
                unicodedata.normalize("NFC", " ".join(option.split())).casefold()
                for option in options
            ]
            if len(set(normalized)) != len(normalized):
                raise ProfileError(f"{path.name}: question {q} needs distinct options")
            if item.get("answer") is not None:
                answers = item["answer"] if isinstance(item["answer"], list) else [item["answer"]]
                if not answers or any(
                    not isinstance(answer, int) or isinstance(answer, bool)
                    or not 1 <= answer <= len(options) for answer in answers
                ):
                    raise ProfileError(f"{path.name}: question {q} has an invalid answer index")


def load_exam_profile(sources_root: Path, exam: str, class_: str) -> ExamProfile:
    path = sources_root / exam / class_ / "exam-profile.yaml"
    data = _read_yaml(path)
    for key in ("id", "exam", "class", "name", "papers", "lesson_sections"):
        if key not in data:
            raise ProfileError(f"{path.name}: '{key}' is required")
    for key in ("id", "exam", "class", "name"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ProfileError(f"{path.name}: '{key}' must be a non-empty string")
    if data["exam"] != exam or data["class"] != class_:
        raise ProfileError(f"{path.name}: exam/class do not match the folder {exam}/{class_}")
    if "effective_year" in data and not _positive_number(data["effective_year"]):
        raise ProfileError(f"{path.name}: effective_year must be a positive year or 'unknown'")
    if data.get("effective_year", UNKNOWN) != UNKNOWN and not data.get("effective_year_source"):
        raise ProfileError(f"{path.name}: effective_year_source is required when effective_year is known")
    if "medium" in data and (
        not isinstance(data["medium"], (str, list)) or not data["medium"]
    ):
        raise ProfileError(f"{path.name}: medium must be a non-empty string or language list")
    if data.get("medium", UNKNOWN) != UNKNOWN and not data.get("medium_source"):
        raise ProfileError(f"{path.name}: medium_source is required when medium is known")
    supported_languages = data.get("supported_languages")
    if supported_languages is not None and (
        not isinstance(supported_languages, list)
        or not supported_languages
        or any(not isinstance(language, str) or not language.strip() for language in supported_languages)
        or len(set(supported_languages)) != len(supported_languages)
    ):
        raise ProfileError(f"{path.name}: supported_languages must be a non-empty list of unique language names")
    if not isinstance(data["papers"], list) or not data["papers"]:
        raise ProfileError(f"{path.name}: 'papers' must be a non-empty list")
    _validate_papers(path, data["papers"])
    table = data["lesson_sections"]
    if not isinstance(table, dict) or not table:
        raise ProfileError(f"{path.name}: 'lesson_sections' must map subjects to sections")
    for sections in table.values():
        _check_sections(path, sections)
    _validate_question_types(path, data.get("question_types"))
    _validate_verified_questions(path, data.get("verified_questions"))
    return ExamProfile(str(data["id"]), exam, class_, str(data["name"]), data, path)


def load_subject_profile(sources_root: Path, subject: str, *, language: str | None = None) -> SubjectProfile:
    folder = sources_root / "subjects"
    name = subject if (folder / f"{subject}.yaml").is_file() else SUBJECT_ALIASES.get(subject, subject)
    if name == "language" and not (folder / "language.yaml").is_file():
        if language is None or language.casefold() not in LANGUAGE_SUBJECTS:
            raise ProfileError("A generic language subject requires an explicit supported lesson language")
        name = LANGUAGE_SUBJECTS[language.casefold()]
    path = folder / f"{name}.yaml"
    data = _read_yaml(path)
    sections = _check_sections(path, data.get("sections"))
    templates = data.get("mcq_templates") or []
    if not isinstance(templates, list) or any(t not in ("word_meaning", "arithmetic") for t in templates):
        raise ProfileError(f"{path.name}: mcq_templates contains an unsupported question generator")
    if len(set(templates)) != len(templates):
        raise ProfileError(f"{path.name}: mcq_templates contains duplicates")
    if not isinstance(data.get("id", name), str) or not data.get("id", name).strip():
        raise ProfileError(f"{path.name}: id must be a non-empty string")
    poem_detection = data.get("poem_detection", "title")
    if poem_detection not in ("title", "never"):
        raise ProfileError(f"{path.name}: poem_detection must be 'title' or 'never'")
    vocabulary = data.get("vocabulary", "book_word_list")
    if vocabulary not in ("book_word_list", "none"):
        raise ProfileError(f"{path.name}: vocabulary must be 'book_word_list' or 'none'")
    vocab_max = data.get("vocabulary_max_entries", 3)
    vocab_words = data.get("vocabulary_max_words", 25)
    long_words = data.get("long_definition_words", 8)
    key_point_markers = data.get("key_point_markers", [])
    if not isinstance(vocab_max, int) or isinstance(vocab_max, bool) or not 1 <= vocab_max <= 3:
        raise ProfileError(f"{path.name}: vocabulary_max_entries must be an integer from 1 to 3")
    if not isinstance(vocab_words, int) or isinstance(vocab_words, bool) or not 9 <= vocab_words <= 25:
        raise ProfileError(f"{path.name}: vocabulary_max_words must be an integer from 9 to 25")
    if not isinstance(long_words, int) or isinstance(long_words, bool) or long_words < 1:
        raise ProfileError(f"{path.name}: long_definition_words must be a positive integer")
    if (not isinstance(key_point_markers, list)
            or any(not isinstance(marker, str) or not marker.strip() for marker in key_point_markers)
            or len(set(key_point_markers)) != len(key_point_markers)):
        raise ProfileError(f"{path.name}: key_point_markers must be a list of unique non-empty strings")
    return SubjectProfile(data.get("id", name), sections, poem_detection, vocabulary, list(templates),
                          vocab_max, vocab_words, long_words, list(key_point_markers))


def sections_for(exam: ExamProfile, subject: SubjectProfile, subject_name: str) -> list[str]:
    """Sections both profiles allow, in the shared order."""
    allowed = set(exam.sections_for(subject_name)) & set(subject.sections)
    return [s for s in SECTIONS if s in allowed]
