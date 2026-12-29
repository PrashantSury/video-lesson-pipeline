"""Structured paper questions for offline lesson templates."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from vlp.figures import figures
from vlp.lessons import teaching
from vlp.lessons.lesson import FIGURE_NAME, SLIDE_ID, LessonError
from vlp.sources import answer_keys


@dataclass(frozen=True)
class Question:
    id: str
    key: str
    q: int
    prompt: str
    options: tuple[str, ...]
    language: str
    proposed_answer: int | None = None
    why: str = ""


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} requires nonempty text")
    return value.strip()


def parse_questions(records: object) -> list[Question]:
    """Validate an ordered JSON array without inferring option positions from prose."""
    if not isinstance(records, list) or not records:
        raise ValueError("expected a nonempty list of questions")
    questions = []
    ids: set[str] = set()
    refs: set[tuple[str, int]] = set()
    for i, row in enumerate(records, 1):
        if not isinstance(row, dict) or set(row) - Question.__annotations__.keys():
            raise ValueError(f"record {i}: expected a question object with known fields")
        sid = _text(row.get("id"), f"record {i} id")
        if not SLIDE_ID.fullmatch(sid) or sid in ids:
            raise ValueError(f"invalid or duplicate id {sid}")
        key = _text(row.get("key"), f"{sid} key")
        if not re.fullmatch(r"(?:[\w-]+/){4}[0-9]{4}-[\w-]+", key):
            raise ValueError(f"{sid}: expected exam/class/paper/subject/YEAR-SET")
        q = row.get("q")
        if type(q) is not int or q < 1 or (key, q) in refs:
            raise ValueError(f"{sid}: invalid or duplicate question reference")
        language = row.get("language")
        if language not in ("en", "mr"):
            raise ValueError(f"{sid}: expected language en or mr")
        raw = row.get("options")
        if not isinstance(raw, list) or len(raw) < 2:
            raise ValueError(f"{sid}: expected at least two ordered options")
        options = tuple(_text(option, f"{sid} option") for option in raw)
        if len({option.casefold() for option in options}) != len(options):
            raise ValueError(f"{sid}: options must be distinct")
        proposed = row.get("proposed_answer")
        if proposed is not None and (type(proposed) is not int or not 1 <= proposed <= len(options)):
            raise ValueError(f"{sid}: proposed_answer must be a one-based option number")
        why = _text(row["why"], f"{sid} why") if "why" in row else ""
        questions.append(Question(sid, key, q, _text(row.get("prompt"), f"{sid} prompt"),
                                  options, language, proposed, why))
        ids.add(sid)
        refs.add((key, q))
    return questions


@dataclass(frozen=True)
class AnswerResolution:
    question: Question
    answer: int | None
    needs_review: str | None

    @property
    def question_ref(self) -> dict[str, str | int]:
        return {"key": self.question.key, "q": self.question.q}


class KeyReviewRequired(LessonError):
    def __init__(self, message: str, result: AnswerResolution):
        super().__init__(message)
        missing = result.needs_review in ("Missing official answer key", "Question missing from official key")
        self.code = "KEY_MISSING" if missing else "KEY_CONFLICT"


class FigurePending(LessonError):
    """Only a human can verify this illustration."""


def resolve_answer(sources_root: Path, question: Question) -> AnswerResolution:
    """Only a single unambiguous official option can populate a single-answer slide."""
    try:
        key = answer_keys.load_key(sources_root, question.key)
    except (answer_keys.AnswerKeyError, ValueError, AttributeError):
        return AnswerResolution(question, None, "Invalid answer key format")
    if key is None:
        return AnswerResolution(question, None, "Missing official answer key")
    raw = key["answers"].get(str(question.q))
    if raw is None:
        return AnswerResolution(question, None, "Question missing from official key")
    values = raw if isinstance(raw, list) else [raw]
    if not values or any(type(v) is not int or not 1 <= v <= len(question.options) for v in values):
        return AnswerResolution(question, None, "Invalid official option number")
    if len(set(values)) != 1:
        return AnswerResolution(question, None, "Multiple accepted answers require human review")
    return AnswerResolution(question, values[0], None)


def slide_plan(topics: dict[str, str]) -> str:
    """Use the standard plan markers. The ID, not the displayed number, controls order."""
    if not topics or {"hook", "recap"} & topics.keys():
        raise LessonError("provide at least one topic and reserve IDs hook and recap")
    entries = {"hook": "Introduction", **topics, "recap": "Recap"}
    lines = ["# Template slide plan"]
    for n, (sid, text) in enumerate(entries.items(), 1):
        summary = " ".join(text.split()).replace("[Slide ", "(Slide ")
        lines.append(f"[Slide {n}] id={sid} — {summary}")
    return "\n\n".join(lines)


T = TypeVar("T")

# A printed topic number such as "2." or "३)" at the start of a topic.
LEADING_NUMBER = re.compile(r"^\s*[0-9०-९]+\s*[.)]\s*")


def spoken_topic(topic: str) -> str:
    """The topic as read aloud. A leading printed number such as "2." stays on screen only."""
    stripped = LEADING_NUMBER.sub("", topic, count=1).strip()
    return stripped or topic.strip()


def plan_order(records: dict[str, T], markdown: str) -> list[T]:
    ids = figures.plan_ids(markdown, required=True)
    if re.findall(r"\[Slide [^\]]+\]\s+id=(\S+)", markdown) != ids:
        raise LessonError("template plan IDs must be complete slide slugs")
    if ids[0] != "hook" or ids[-1] != "recap" or set(ids[1:-1]) != records.keys():
        raise LessonError("plan must contain hook, every template record exactly once, then recap")
    return [records[sid] for sid in ids[1:-1]]


@dataclass(frozen=True)
class Passage:
    id: str
    language: str
    heading: str
    body: tuple[str, ...]
    figure: str | None
    kind: str


Record = Question | Passage


def _passage(row: dict[str, Any]) -> Passage:
    sid = _text(row.get("id"), "id")
    if not SLIDE_ID.fullmatch(sid) or row.get("language") not in ("en", "mr"):
        raise ValueError(f"{sid}: expected a slide ID and language en or mr")
    fields = {"kind", "id", "language", "figure"}
    body: tuple[str, ...]
    if row["kind"] == "vocabulary":
        fields.update(("word", "meaning"))
        heading = _text(row.get("word"), f"{sid} word")
        body = (_text(row.get("meaning"), f"{sid} meaning"),)
    else:
        fields.update(("heading", "body"))
        heading = _text(row.get("heading"), f"{sid} heading")
        if not isinstance(row.get("body"), list) or not row["body"]:
            raise ValueError(f"{sid}: reading body must be a nonempty array")
        body = tuple(_text(line, f"{sid} body") for line in row["body"])
    if row.keys() - fields:
        raise ValueError(f"{sid}: unexpected fields {sorted(row.keys() - fields)}")
    name = row.get("figure")
    if name is not None and (not isinstance(name, str) or not FIGURE_NAME.fullmatch(name)):
        raise ValueError(f"{sid}: expected a PNG asset name")
    return Passage(sid, row["language"], heading, body, name, row["kind"])


def parse_records(rows: object) -> dict[str, Record]:
    """Keep paper-reference validation across the whole batch, including mixed lessons."""
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError("expected a nonempty JSON array of template records")
    questions = [{k: v for k, v in row.items() if k != "kind"}
                 for row in rows if row.get("kind", "mcq") == "mcq"]
    parsed = iter(parse_questions(questions) if questions else [])
    records: dict[str, Record] = {}
    for row in rows:
        kind = row.get("kind", "mcq")
        record: Record
        if kind == "mcq":
            record = next(parsed)
        elif kind in teaching.READING or kind in teaching.CONCEPTS:
            record = _passage(row)
        else:
            raise ValueError(f"unsupported template kind {kind}")
        if record.id in records:
            raise ValueError(f"duplicate slide id {record.id}")
        records[record.id] = record
    return records


def compose(brief: dict[str, Any], records: list[Record], root: Path) -> dict[str, Any]:
    if not records:
        raise LessonError("template lesson requires at least one record")
    ep = brief["episode"]
    title = _text(ep.get("topic"), "episode topic")
    if len(title) > 100:
        raise LessonError("shorten the episode topic for the YouTube title (100 characters)")
    lang = brief["language"]
    if lang not in ("en", "mr"):
        raise LessonError("template lessons require series language en or mr")
    mr = lang == "mr"
    intro = "ओळख" if mr else "Introduction"
    recap = "उजळणी" if mr else "Recap"
    practice = "सराव" if mr else "Practice"
    labels = {"answer": "उत्तर" if mr else "Answer", "option": "पर्याय" if mr else "Option",
              **brief.get("labels", {})}
    slides: list[dict[str, Any]] = [
        {"kind": "hook", "id": "hook", "title": title, "subtitle": practice, "badge": "", "chapter": intro,
         "say": [_phrase("title", ("आजचा विषय आहे " if mr else "Today we’ll explore ") + spoken_topic(title) + ".", lang, "hook")]}
    ]
    points = []
    for record in records:
        slide: dict[str, Any] = {"id": record.id}
        if isinstance(record, Question):
            result = resolve_answer(root, record)
            if result.answer is None:
                raise KeyReviewRequired(f"needs_review: {record.id} ({record.key} Q{record.q}): {result.needs_review}", result)
            chapter = ("प्रश्न " if mr else "Question ") + str(record.q)
            slide.update(kind="mcq", tag=practice, chapter=chapter, q=record.prompt, options=list(record.options),
                         answer=result.answer, question_ref=result.question_ref, why=record.why)
            answer = record.options[result.answer - 1]
            points.append(record.why if record.why and len(record.why) <= 75 else answer)
        else:
            slide.update(kind="text", chapter=record.heading, heading=record.heading, body=list(record.body))
            if record.figure:
                item = next((f for f in brief["verified_figures"]
                             if f["filename"] == record.figure and f["slide"] == record.id), None)
                if not item:
                    raise FigurePending(f"{record.id}: figure {record.figure} requires human verification for this slide")
                slide.update(figure=record.figure, figure_layout=item["figure_layout"])
            point = (f"{record.heading} — {record.body[0]}" if record.kind == "vocabulary"
                     else record.body[0])
            points.append(point if len(point) <= 75 else record.heading)
        if isinstance(record, Passage):
            teaching.prepare(slide, record.kind)
        else:
            teaching.classify(slide)
        slide["say"] = narration(slide, record.language)
        slides.append(slide)
    slides[1]["chapter"] = practice
    recap_say = [_phrase(None, "चला, पुन्हा आठवूया." if mr else "Let’s review what we learned.", lang)]
    recap_say.extend(_phrase(f"p{i}", point, record.language)
                     for i, (point, record) in enumerate(zip(points[:3], records[:3], strict=True), 1))
    slides.append({"kind": "recap", "id": "recap", "heading": recap, "chapter": recap,
                   "points": points[:3], "say": recap_say})
    return {"id": ep["id"], "slug": ep.get("slug", ep["id"]), "title": title, "language": lang,
            "theme": brief["theme"], "header": brief.get("header", {}), "labels": labels, "slides": slides,
            "thumb": {"primary": title, "secondary": practice, "badge": ""},
            "youtube": {"title": title, "intro": title, "tags": [practice], "hashtags": []}}


def _phrase(cue: str | None, text: str, language: str, style: str = "n") -> dict[str, Any]:
    # Structured phrases keep source punctuation and leading @ or ~ literal.
    return {"cue": cue, "text": text, "lang": language, "style": style}


def narration(slide: dict[str, Any], language: str) -> list[dict[str, Any]]:
    if slide["kind"] == "steps":
        return [_phrase(None, slide["heading"], language),
                *(_phrase(f"r{i}", row["t"], language, "ex") for i, row in enumerate(slide["rows"], 1))]
    if slide["kind"] == "text":
        return [_phrase(None, slide["heading"], language),
                *(_phrase(f"b{i}", line, language) for i, line in enumerate(slide["body"], 1))]
    options = slide["options"]
    answer = options[slide["answer"] - 1]
    lead = "योग्य उत्तर आहे " if language == "mr" else "The correct answer is "
    say = [_phrase("q", slide["q"], language, "q")]
    say.extend(_phrase(f"o{i}", option, language) for i, option in enumerate(options, 1))
    say.append({"timer": 5})
    say.append(_phrase("ans", lead + answer, language, "ans"))
    if slide.get("why"):
        say.append(_phrase("why", slide["why"], language, "ex"))
    return say
