"""Finish a lesson in the Planner without editing JSON.

The form has six parts: opening (hook), explanation, practice question, options, answer and recap.
Every word comes from the person filling the form. Nothing here writes lesson content by itself;
it only places the person's own text into the lesson file in the shape the pipeline expects.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from vlp.lessons.lesson import DIGITS
from vlp.script.providers import manual_scaffold_slides
from vlp.util import atomic_write_json

if TYPE_CHECKING:
    from vlp.config import Series

FORM_MARK = "planner form"
MAX_TEXT = 600
MAX_POINTS = 6
SECTIONS = {1: "Opening", 2: "Explanation", 3: "Practice question", 4: "Recap"}
FIELDS = ("title", "hook", "heading", "points", "question", "options", "answer", "why",
          "recap_heading", "recap_points")
LABELS = {
    "title": "Title on screen", "hook": "Opening (what the video says first)",
    "heading": "Explanation heading", "points": "Explanation points",
    "question": "Practice question", "options": "Options", "answer": "Correct option",
    "why": "Why this answer is right", "recap_heading": "Recap heading", "recap_points": "Recap points",
}


class FormError(ValueError):
    """A plain-language refusal that is safe to show as is."""


def _todo(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip() or value.strip().upper().startswith("TODO")


def _clean(value: Any) -> str:
    return "" if _todo(value) else " ".join(str(value).split())


def is_draft(data: Any) -> bool:
    meta = data.get("meta") if isinstance(data, dict) else None
    return isinstance(meta, dict) and meta.get("status") == "draft"


def is_untouched_draft(data: Any) -> bool:
    """True only for the empty manual scaffold, exactly as it was created."""
    if not is_draft(data) or data["meta"].get("generated_by") != "manual":
        return False
    slides = data.get("slides")
    if not isinstance(slides, list) or not slides or not isinstance(slides[0], dict):
        return False
    youtube = data.get("youtube") if isinstance(data.get("youtube"), dict) else {}
    return slides == manual_scaffold_slides(str(slides[0].get("title", ""))) and youtube.get("intro") == "TODO"


def form_shape(data: Any) -> bool:
    """The form can edit drafts made by "I'll write it myself" and lessons it saved before."""
    if not isinstance(data, dict) or not isinstance(data.get("slides"), list):
        return False
    kinds = [s.get("kind") if isinstance(s, dict) else None for s in data["slides"]]
    meta = data.get("meta")
    if not isinstance(meta, dict):
        meta = {}
    return kinds == ["hook", "steps", "practice", "recap"] and (
        is_draft(data) or meta.get("edited_with") == FORM_MARK
    )


def _say(slide: dict[str, Any], cue: str) -> str:
    for item in slide.get("say", []):
        if isinstance(item, dict) and item.get("cue") == cue:
            return _clean(item.get("text"))
        if isinstance(item, str) and item.startswith("@" + cue + " "):
            return _clean(item[len(cue) + 2:])
    return ""


def form_values(data: dict[str, Any]) -> dict[str, Any]:
    """The person's current text for each form field; TODO placeholders come back empty."""
    hook, steps, practice, recap = data["slides"]
    options = practice.get("options") if isinstance(practice.get("options"), list) else []
    placeholder = [str(o) for o in options] == ["a", "b", "c", "d"]
    answer = practice.get("answer")
    return {
        "title": _clean(hook.get("title")),
        "hook": _say(hook, "title"),
        "heading": _clean(steps.get("heading")),
        "points": [p for p in (_clean(r.get("t")) for r in steps.get("rows", []) if isinstance(r, dict)) if p],
        "question": _clean(practice.get("q")),
        "options": [] if placeholder else [_clean(o) for o in options],
        "answer": answer if isinstance(answer, int) and not placeholder else None,
        "why": _clean(practice.get("why")),
        "recap_heading": _clean(recap.get("heading")),
        "recap_points": [p for p in (_clean(x) for x in recap.get("points", [])) if p],
    }


def _text(raw: dict[str, Any], key: str) -> str:
    value = raw.get(key, "")
    if not isinstance(value, str):
        raise FormError(f"{LABELS[key]} must be text.")
    value = " ".join(value.split())
    if len(value) > MAX_TEXT:
        raise FormError(f"{LABELS[key]} is too long. Keep it under {MAX_TEXT} characters.")
    return value


def _lines(raw: dict[str, Any], key: str, limit: int) -> list[str]:
    value = raw.get(key, [])
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise FormError(f"{LABELS[key]} must be text, one per line.")
    items = [" ".join(v.split()) for v in value if v.strip()]
    if len(items) > limit:
        raise FormError(f"{LABELS[key]}: use at most {limit} lines.")
    if any(len(v) > MAX_TEXT for v in items):
        raise FormError(f"{LABELS[key]}: each line must be under {MAX_TEXT} characters.")
    return items


def parse_form(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) - set(FIELDS):
        raise FormError("The lesson form is invalid. Reload the Planner and try again.")
    values: dict[str, Any] = {k: _text(raw, k) for k in
                              ("title", "hook", "heading", "question", "why", "recap_heading")}
    values["points"] = _lines(raw, "points", MAX_POINTS)
    values["recap_points"] = _lines(raw, "recap_points", MAX_POINTS)
    values["options"] = _lines(raw, "options", 4)
    answer = raw.get("answer")
    if answer in ("", None):
        values["answer"] = None
    else:
        try:
            values["answer"] = int(str(answer))
        except (TypeError, ValueError) as exc:
            raise FormError("Choose the correct option by its number.") from exc
    return values


def missing_parts(values: dict[str, Any]) -> list[str]:
    """Plain names of the parts that still need text. Empty means the lesson is complete."""
    missing = [LABELS[k] for k in ("title", "hook", "heading", "points", "question") if not values[k]]
    options = values["options"]
    if len(options) < 2:
        missing.append("Options (at least two)")
    elif len({o.casefold() for o in options}) != len(options):
        missing.append("Options (each option must be different)")
    if not isinstance(values["answer"], int) or not 1 <= values["answer"] <= max(len(options), 1):
        missing.append(LABELS["answer"])
    missing += [LABELS[k] for k in ("why", "recap_heading", "recap_points") if not values[k]]
    return missing


def digit_warnings(values: dict[str, Any], forbid: bool) -> list[str]:
    """Spoken parts that contain digits. Marathi speech cannot read digits; write them as words."""
    if not forbid:
        return []
    spoken = {"hook": [values["hook"]], "points": values["points"], "question": [values["question"]],
              "options": values["options"], "why": [values["why"]], "recap_points": values["recap_points"]}
    return [
        f"{LABELS[key]}: \u201c{text[:40]}\u201d has digits. Write numbers as words so the voice can read them."
        for key, texts in spoken.items() for text in texts if text and DIGITS.search(text)
    ]


def apply_form(data: dict[str, Any], values: dict[str, Any], *, complete: bool) -> dict[str, Any]:
    """The lesson with the person's text. Empty parts stay TODO so the lesson stays a draft."""
    def or_todo(value: str) -> str:
        return value or "TODO"

    hook, steps, practice, recap = (dict(s) for s in data["slides"])
    hook.update(title=or_todo(values["title"]),
                say=[{"cue": "title", "text": or_todo(values["hook"])}])
    points = values["points"] or ["TODO"]
    steps.update(heading=or_todo(values["heading"]),
                 rows=[{"t": p, "color": "blue"} for p in points],
                 say=[{"cue": f"r{i}", "text": p} for i, p in enumerate(points, 1)])
    steps.pop("tip", None)
    options = values["options"] if len(values["options"]) >= 2 else ["a", "b", "c", "d"]
    answer = values["answer"] if isinstance(values["answer"], int) and 1 <= values["answer"] <= len(options) else 1
    practice.update(
        q=or_todo(values["question"]), options=options, answer=answer, why=or_todo(values["why"]),
        say=[{"cue": "q", "text": or_todo(values["question"])},
             *({"cue": f"o{i}", "text": o} for i, o in enumerate(options, 1)),
             {"timer": 5},
             {"cue": "ans", "text": options[answer - 1]},
             {"cue": "why", "text": or_todo(values["why"])}],
    )
    recap_points = values["recap_points"] or ["TODO"]
    recap.update(heading=or_todo(values["recap_heading"]), points=recap_points,
                 say=[{"cue": f"p{i}", "text": p} for i, p in enumerate(recap_points, 1)])
    recap.pop("next", None)
    out = dict(data)
    out["slides"] = [hook, steps, practice, recap]
    out["title"] = values["title"] or data.get("title", "")
    youtube = dict(data.get("youtube") or {})
    youtube["title"] = values["title"] or youtube.get("title") or "TODO"
    youtube["intro"] = values["hook"] or "TODO"
    out["youtube"] = youtube
    thumb = dict(data.get("thumb") or {})
    if values["title"]:
        thumb["primary"] = values["title"]
    out["thumb"] = thumb
    meta = {k: v for k, v in dict(data.get("meta") or {}).items() if k != "status"}
    meta["edited_with"] = FORM_MARK
    if not complete:
        meta["status"] = "draft"
    out["meta"] = meta
    return out


def save_form(series: Series, episode: str, raw: Any) -> dict[str, Any]:
    """Save the person's text. Returns {"finished", "missing", "warnings"}.

    The draft flag is removed only when every part is filled in. A finished lesson made outside
    the form (another layout) is never touched.
    """
    path = series.lesson_path(episode)
    if path.is_symlink() or not path.is_file():
        raise FormError(f"{episode} has no lesson file yet. Choose \u201cI'll write it myself\u201d first.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FormError(f"The lesson file for {episode} cannot be read, so the form cannot open it.") from exc
    if not form_shape(data):
        raise FormError(f"{episode} was not written with the form, so it can't be edited here. "
                        "It was left unchanged.")
    values = parse_form(raw)
    missing = missing_parts(values)
    forbid = bool(series_speech_forbids_digits(series))
    warnings = digit_warnings(values, forbid)
    atomic_write_json(path, apply_form(data, values, complete=not missing))
    return {"finished": not missing, "missing": missing, "warnings": warnings}


def series_speech_forbids_digits(series: Series) -> bool:
    try:
        style = series.style()
    except (OSError, ValueError, TypeError, KeyError):
        return series.language == "mr"
    rules = (style.get("speech_rules") or {}).get(series.language, {})
    return bool(rules.get("forbid_digits", series.language == "mr"))


_PLAIN = [
    (re.compile(r"digits or % in '[^']*' speech \('(?P<t>.*?)'\)"),
     "the spoken text has digits (\u201c{t}\u201d). Write numbers as words."),
    (re.compile(r"no narration in 'say'"), "there is nothing to say on this part."),
    (re.compile(r"English word\(s\) (?P<t>\[.*?\]) have no spoken"),
     "English words {t} have no Marathi spelling for the voice. Write them in Marathi."),
    (re.compile(r"answer must be an option number"), "choose which option is correct."),
    (re.compile(r"options must be distinct"), "each option must be different."),
    (re.compile(r"needs a list of options"), "add at least two options."),
]


def plain_problem(error: str, *, form: bool) -> str:
    """One validation error in plain words, naming the form part when the form made the lesson."""
    match = re.match(r"slide (\d+): (.*)", error, re.S)
    if not match:
        if "youtube.title" in error:
            return "The video title is missing."
        if "chapters" in error:
            return "The lesson needs at least three parts."
        return " ".join(error.split())[:240]
    number, rest = int(match.group(1)), match.group(2)
    where = SECTIONS.get(number, f"Part {number}") if form else f"Slide {number}"
    for pattern, text in _PLAIN:
        found = pattern.search(rest)
        if found:
            return f"{where}: " + text.format(**found.groupdict())
    return f"{where}: " + " ".join(rest.split())[:200]


def move_draft_aside(series: Series, episode: str) -> str:
    """Move an untouched draft into a backup folder so a template can build the lesson.

    Refuses anything edited or finished; those are never moved or overwritten.
    """
    path = series.lesson_path(episode)
    if path.is_symlink() or not path.is_file():
        raise FormError(f"{episode} has no draft to move.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FormError(f"The lesson file for {episode} cannot be read, so it was left unchanged.") from exc
    if not is_untouched_draft(data):
        raise FormError(f"{episode} has been edited or finished, so it was left unchanged. "
                        "Only an empty draft can be moved aside.")
    folder = series.out_dir / "draft-backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup = folder / f"{episode}-{stamp}.json"
    n = 1
    while backup.exists():
        n += 1
        backup = folder / f"{episode}-{stamp}-{n}.json"
    shutil.copy2(path, backup)
    if json.loads(backup.read_text(encoding="utf-8")) != data:
        backup.unlink(missing_ok=True)
        raise FormError(f"The backup of {episode} could not be checked, so the draft was left in place.")
    path.unlink()
    return f"draft-backups/{backup.name}"
