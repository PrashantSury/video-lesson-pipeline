"""Official answer keys. They always win over model output and web research.

Key files live at sources/<exam>/<class>/<paper>/<subject>/answer-keys/<year>-<set>.json:
  {"exam": "...", "year": 2026, "set": "A", "source": "official final key PDF name",
   "answers": {"1": 1, "21": 4, "70": [2, 4]}}
A list means the board accepted more than one option.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vlp.util import atomic_write_json, read_json


class AnswerKeyError(LookupError):
    pass


@dataclass
class KeyCheck:
    status: str  # "match" | "mismatch" | "no_key" | "no_question" | "unreferenced"
    detail: str
    accepted: list[int] | None = None


def key_path(sources_root: Path, ref: str) -> Path:
    """ref = 'exam/class/paper/subject/YEAR-SET'."""
    parts = ref.strip("/").split("/")
    if len(parts) != 5:
        raise AnswerKeyError(f"key ref '{ref}' must be exam/class/paper/subject/YEAR-SET")
    *folder, name = parts
    return sources_root.joinpath(*folder, "answer-keys", f"{name}.json")


def load_key(sources_root: Path, ref: str) -> dict[str, Any] | None:
    path = key_path(sources_root, ref)
    if not path.is_file():
        return None
    data = read_json(path)
    if "history" in data or re.fullmatch(r"\d{4}-[\w-]+-[\w-]+-(exam|practice)", ref.split("/")[-1]):
        from vlp.sources.answer_links import valid_release

        if not valid_release(sources_root, ref, data):
            return None
    if not isinstance(data.get("answers"), dict):
        raise AnswerKeyError(f"{path}: 'answers' must be a mapping of question number to option")
    return data


def accepted(answers: dict[str, Any], q: int | str) -> list[int] | None:
    value = answers.get(str(q))
    if value is None:
        return None
    return [int(v) for v in (value if isinstance(value, list) else [value])]


def check_slide(sources_root: Path, slide: dict[str, Any]) -> KeyCheck:
    ref = slide.get("question_ref")
    if not ref:
        return KeyCheck("unreferenced", "original question: no official key exists")
    key = load_key(sources_root, ref["key"])
    if key is None:
        return KeyCheck("no_key", f"answer key {ref['key']} not found in sources")
    if key.get("history") and str(ref["q"]) in key["history"][-1]["disputed"]:
        return KeyCheck("no_question", f"Q{ref['q']} disputed in {ref['key']}")
    ok = accepted(key["answers"], ref["q"])
    if ok is None:
        return KeyCheck("no_question", f"Q{ref['q']} is not in key {ref['key']}")
    ans = slide.get("answer")
    if isinstance(ans, list):
        if ans and all(type(a) is int for a in ans) and sorted(set(ans)) == sorted(ok):
            return KeyCheck("match", f"Q{ref['q']} = {ok} per {ref['key']}", ok)
    elif ans in ok:
        return KeyCheck("match", f"Q{ref['q']} = {ok} per {ref['key']}", ok)
    return KeyCheck("mismatch", f"slide answer {ans} but key {ref['key']} Q{ref['q']} = {ok}", ok)


_PAIR = re.compile(r"(\d+)\s*[:=]\s*(\d+(?:\s*(?:/|or|,)\s*\d+)*)")


def parse_compact(text: str) -> dict[str, Any]:
    """'1:1 2:3 70:2/4' -> {'1': 1, '2': 3, '70': [2, 4]}"""
    answers: dict[str, Any] = {}
    for q, value in _PAIR.findall(text):
        options = [int(v) for v in re.findall(r"\d+", value)]
        answers[q] = options[0] if len(options) == 1 else options
    if not answers:
        raise AnswerKeyError("no 'question:option' pairs found")
    return answers


def parse_checked(text: str) -> dict[str, Any]:
    """Reject partial input, duplicate questions and invalid option numbers."""
    result: dict[str, Any] = {}
    for pair in text.split():
        if not re.fullmatch(r"[1-9]\d*[:=][1-9]\d*(?:[/,][1-9]\d*)*", pair):
            raise AnswerKeyError("Expected space-separated positive pairs such as 1:2 2:1/3")
        entry = parse_compact(pair)
        if result.keys() & entry.keys():
            raise AnswerKeyError("Conflicting or duplicate question number")
        result.update(entry)
    if not result:
        raise AnswerKeyError("No answers supplied")
    return result


def write_key(path: Path, *, exam: str, year: int, set_: str, answers: dict[str, Any], source: str) -> None:
    atomic_write_json(path, {"exam": exam, "year": year, "set": set_, "source": source, "answers": answers})
