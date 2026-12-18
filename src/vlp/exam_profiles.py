"""Versioned exam profiles and subject profiles for exam-prep lesson outlines. Rule-based, no AI.

Exam profiles live at ``sources/<exam>/<class>/exam-profile.yaml`` and hold what the official exam papers and
notices say (papers, subjects, question counts, marks, duration, medium, year), each with its source URL, plus
which lesson sections apply to each subject. ``unknown`` means no official source we could read states the value.

Subject profiles live at ``sources/subjects/<subject>.yaml`` and hold the sections and rules for one subject.
The sections actually used are the ones both profiles list.
"""

from __future__ import annotations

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


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ProfileError(f"Profile not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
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
    bad = [s for s in sections if s not in SECTIONS]
    if bad:
        raise ProfileError(f"{path.name}: unknown lesson section(s) {bad}")
    if len(set(sections)) != len(sections):
        raise ProfileError(f"{path.name}: a lesson section is listed twice")
    if sections != [s for s in SECTIONS if s in sections]:
        raise ProfileError(f"{path.name}: lesson sections must follow the shared order {list(SECTIONS)}")
    return list(sections)


def load_exam_profile(sources_root: Path, exam: str, class_: str) -> ExamProfile:
    path = sources_root / exam / class_ / "exam-profile.yaml"
    data = _read_yaml(path)
    for key in ("id", "exam", "class", "name", "papers", "lesson_sections"):
        if key not in data:
            raise ProfileError(f"{path.name}: '{key}' is required")
    if data["exam"] != exam or data["class"] != class_:
        raise ProfileError(f"{path.name}: exam/class do not match the folder {exam}/{class_}")
    if not isinstance(data["papers"], list) or not data["papers"]:
        raise ProfileError(f"{path.name}: 'papers' must be a non-empty list")
    for paper in data["papers"]:
        if not isinstance(paper, dict) or "id" not in paper:
            raise ProfileError(f"{path.name}: every paper needs an 'id'")
        if not paper.get("source"):
            raise ProfileError(f"{path.name}: paper {paper['id']} needs a 'source' URL")
    table = data["lesson_sections"]
    if not isinstance(table, dict) or not table:
        raise ProfileError(f"{path.name}: 'lesson_sections' must map subjects to sections")
    for sections in table.values():
        _check_sections(path, sections)
    for group in data.get("verified_questions") or []:
        for item in group.get("items") or []:
            options = item.get("options") or []
            if len(options) < 2 or len(set(options)) != len(options):
                raise ProfileError(f"{path.name}: question {item.get('q')} needs distinct options")
            if item.get("answer") is not None:
                answers = item["answer"] if isinstance(item["answer"], list) else [item["answer"]]
                if any(not isinstance(a, int) or not 1 <= a <= len(options) for a in answers):
                    raise ProfileError(f"{path.name}: question {item.get('q')} has an invalid answer index")
    return ExamProfile(str(data["id"]), exam, class_, str(data["name"]), data, path)


def load_subject_profile(sources_root: Path, subject: str) -> SubjectProfile:
    folder = sources_root / "subjects"
    name = subject if (folder / f"{subject}.yaml").is_file() else SUBJECT_ALIASES.get(subject, subject)
    path = folder / f"{name}.yaml"
    data = _read_yaml(path)
    sections = _check_sections(path, data.get("sections"))
    templates = data.get("mcq_templates") or []
    if not isinstance(templates, list) or any(t not in ("word_meaning", "arithmetic") for t in templates):
        raise ProfileError(f"{path.name}: mcq_templates may only use word_meaning and arithmetic")
    vocab_max = data.get("vocabulary_max_entries", 3)
    vocab_words = data.get("vocabulary_max_words", 25)
    long_words = data.get("long_definition_words", 8)
    if not isinstance(vocab_max, int) or isinstance(vocab_max, bool) or not 1 <= vocab_max <= 3:
        raise ProfileError(f"{path.name}: vocabulary_max_entries must be an integer from 1 to 3")
    if not isinstance(vocab_words, int) or isinstance(vocab_words, bool) or not 1 <= vocab_words <= 25:
        raise ProfileError(f"{path.name}: vocabulary_max_words must be an integer from 1 to 25")
    if not isinstance(long_words, int) or isinstance(long_words, bool) or long_words < 1:
        raise ProfileError(f"{path.name}: long_definition_words must be a positive integer")
    return SubjectProfile(str(data.get("id", name)), sections, str(data.get("poem_detection", "title")),
                          str(data.get("vocabulary", "book_word_list")), list(templates),
                          vocab_max, vocab_words, long_words)


def sections_for(exam: ExamProfile, subject: SubjectProfile, subject_name: str) -> list[str]:
    """Sections both profiles allow, in the shared order."""
    allowed = set(exam.sections_for(subject_name)) & set(subject.sections)
    return [s for s in SECTIONS if s in allowed]
