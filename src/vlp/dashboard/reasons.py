"""Plain-language reasons for dashboard rows and job cards.

The dashboard used to show only codes such as GENERATION_FAILED. These helpers turn the
underlying cause into one short sentence a non-technical user can act on, without the terminal.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vlp.dashboard.inputs import unchanged_since
from vlp.lessons.lesson import DIGITS, LessonError
from vlp.script.template import spoken_topic

if TYPE_CHECKING:
    from vlp.config import Series

_MESSAGES = {
    "TEMPLATE_MISSING": "No template file for {episode}. Add the template file, or choose “I'll write it myself”. "
                        "Retrying will fail the same way until the file exists.",
    "TEMPLATE_INVALID": "The template file for {episode} has a problem. Fix the file, then try again.",
    "KEY_MISSING": "Needs answer key: {episode} has a question with no official answer key. Add the key to the "
                   "subject's answer-keys folder. Answers are never guessed.",
    "KEY_CONFLICT": "The answer in {episode} does not match the official answer key. Check the question and the key.",
    "SPEECH": "Marathi speech cannot read digits in {episode}. Write the numbers as words in the spoken text.",
    "DRAFT": "Needs content: {episode} is still a draft. Press Finish lesson on its row, fill in every part and "
             "save. If it is waiting in a batch, press Continue afterwards.",
    "MISSING_LESSON": "Needs content: {episode} has no lesson yet. Choose “I'll write it myself” or "
                      "“Build it from a template file”, then press Continue on the Planner.",
    "LESSON_EXISTS": "{episode} already has a lesson, so it was skipped. Nothing was overwritten.",
    "PLAN_EXISTS": "{episode} already has a slide plan, so it was skipped. Nothing was overwritten.",
    "PLAN_MISSING": "{episode} has no saved slide plan. Create the slide plan first.",
    "PLAN_NOT_CREATED": "The slide plan for {episode} was not created. Check the template file.",
    "LESSON_NOT_CREATED": "The lesson file for {episode} was not created. Check the template file.",
    "EPISODE_FROZEN": "{episode} is uploaded or imported, so it is left unchanged.",
    "SERIES_CHANGED": "The series changed while the job was starting. Refresh the planner and try again.",
    "PROJECT_BUSY": "Another job was using the project. Try again when it finishes.",
    "WORKER_START_FAILED": "The background worker could not start. Restart the dashboard and try again.",
    "QA_FAILED": "The video failed its quality checks. Fix the lesson and render again.",
    "RENDER_FAILED": "Rendering {episode} failed. Check the selected voice, connection and provider quota.",
    "TTS_REQUIRED": "The batch voice no longer matches the series. Regenerate with the current narration voice.",
    "OVERFLOW": "Some text in {episode} is too long to fit on its slide. Shorten it.",
    "INVALID_OUTPUT": "The lesson {episode} has problems that stop it from being checked. Fix the lesson.",
    "FIGURE_PENDING": "A figure in {episode} must be checked by a person before it can be used.",
    "STALE_INPUT": "Files changed while {episode} was being processed. Run it again.",
    "CHECK_VIDEO": "The rendered video for {episode} is missing or changed. Render it again.",
    "REIMPORT": "The imported video for {episode} needs to be imported again.",
    "RETRY_LIMIT": "{episode} failed several times. Fix the cause before resuming.",
    "NOT_CONFIGURED": "A setting needed for {episode} is missing. Check the project configuration.",
    "POLICY_DENIED": "External processing is turned off for this project.",
    "TIMEOUT": "A step for {episode} took too long. Try again.",
    "TRANSIENT": "A temporary network problem stopped {episode}. Try again.",
    "QUOTA": "A service limit was reached. Try again later.",
    "PROTECTED": "{episode} is approved or uploaded, so it is left unchanged.",
    "UNKNOWN": "Something unexpected stopped {episode}. Check the dashboard log.",
    "GENERATION_FAILED": "Lesson generation failed for {episode}.",
    "TEXTBOOK_MISSING": "The textbook PDF for {episode} is not on this PC. Add it with Add PDF on the Planner, "
                        "then try again.",
    "TEXTBOOK_CHAPTER_NOT_FOUND": "The chapter for {episode} was not found in the textbook. Make the lesson's topic "
                                  "match the chapter name in the book, then try again.",
    "TEXTBOOK_OCR_MISSING": "Marathi OCR isn't installed on this PC — install Tesseract with Marathi once, "
                            "then try again.",
    "TEXTBOOK_UNREADABLE": "The textbook pages for {episode} could not be read. Check the PDF, or add a template "
                           "file instead.",
    "PROFILE_MISSING": "The exam or subject profile for {episode} is missing. Check the series exam, class, "
                       "subject, and language settings.",
    "PROFILE_UNSUPPORTED": "The selected exam profile does not support {episode}'s subject or language.",
    "OUTLINE_NEEDS_REVIEW": "The exam-prep outline for {episode} needs review before a video can be made.",
    "INSUFFICIENT_SOURCE_CONTENT": "There is not enough readable source content in {episode} to generate a valid lesson.",
    "APPROVED_PROTECTED": "Existing approved or user-authored content for {episode} was protected and not overwritten.",
}


def explain_code(code: str | None, episode: str = "") -> str | None:
    if not code:
        return None
    template = _MESSAGES.get(code)
    if template is None:
        return f"{episode or 'This lesson'} stopped with {code}."
    return template.format(episode=episode or "this lesson")


def _clip(text: str, limit: int = 240) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _speech_errors(errors: list[str]) -> list[str]:
    return [e for e in errors if re.match(r"slide \d+: digits or % in ", e)]


def explain_generation_error(exc: BaseException, episode: str) -> tuple[str, str]:
    """Map a scripting exception to (code, plain message), keeping the real cause."""
    from vlp.lessons.textbook_lesson import TextbookLessonError
    from vlp.script.template import FigurePending, KeyReviewRequired

    if isinstance(exc, TextbookLessonError):
        return exc.code, exc.message
    cause = exc.__cause__ if isinstance(exc, LessonError) and exc.__cause__ else exc
    if isinstance(cause, KeyReviewRequired) or isinstance(exc, KeyReviewRequired):
        error = cause if isinstance(cause, KeyReviewRequired) else exc
        code = getattr(error, "code", "KEY_MISSING")
        detail = str(error).removeprefix("needs_review: ")
        if code == "KEY_MISSING":
            return code, f"Needs answer key: {episode} ({_clip(detail)}). Add the official key; answers are never guessed."
        return code, f"Answer key check failed for {episode}: {_clip(detail)}."
    if isinstance(cause, FigurePending) or isinstance(exc, FigurePending):
        return "FIGURE_PENDING", f"A figure in {episode} needs a person to check it: {_clip(str(exc))}."
    text = str(exc)
    if isinstance(exc, LessonError) and text.startswith("lesson is invalid:"):
        errors = text.split("\n- ")[1:]
        speech = _speech_errors(errors)
        if speech:
            shown = "; ".join(e.split(": write numbers")[0] for e in speech[:3])
            return "SPEECH", (f"Marathi speech cannot read digits in {episode}: {_clip(shown)}. "
                              "Write the numbers as words.")
        return "INVALID_OUTPUT", f"The lesson {episode} has problems: {_clip('; '.join(errors[:3]))}."
    if isinstance(exc, LessonError) and text.startswith("template input "):
        detail = str(exc.__cause__) if exc.__cause__ else text
        if isinstance(exc.__cause__, FileNotFoundError):
            return "TEMPLATE_MISSING", explain_code("TEMPLATE_MISSING", episode) or ""
        return "TEMPLATE_INVALID", f"The template file for {episode} has a problem: {_clip(detail)}."
    if isinstance(exc, LessonError) and text.startswith("STALE_INPUT"):
        return "STALE_INPUT", explain_code("STALE_INPUT", episode) or ""
    return "GENERATION_FAILED", f"Lesson generation failed for {episode}: {_clip(text) or type(exc).__name__}."


def template_blockers(series: Series, episode: str, topic: str = "", *, lesson_checks: bool = True) -> list[tuple[str, str]]:
    """Problems that make a Local template run fail, found before the run.

    lesson_checks=False (slide plan only) checks just the template file; answer keys and spoken
    digits matter only when the lesson itself is built.
    """
    from vlp.figures.figures import safe_path
    from vlp.script.template import Question, parse_records, resolve_answer
    from vlp.util import read_json

    try:
        template = safe_path(series.subject_dir, f"templates/{episode}.json")
    except LessonError:
        return [("TEMPLATE_INVALID", f"The template path for {episode} is not safe.")]
    if not template.is_file():
        return [("TEMPLATE_MISSING", explain_code("TEMPLATE_MISSING", episode) or "")]
    blockers: list[tuple[str, str]] = []
    try:
        records = parse_records(read_json(template))
    except (OSError, ValueError) as exc:
        return [("TEMPLATE_INVALID", f"The template file for {episode} has a problem: {_clip(str(exc))}.")]
    if lesson_checks:
        for record in records.values():
            if not isinstance(record, Question):
                continue
            result = resolve_answer(series.sources_root, record)
            if result.answer is None:
                missing = result.needs_review in ("Missing official answer key", "Question missing from official key")
                blockers.append((
                    "KEY_MISSING" if missing else "KEY_CONFLICT",
                    f"Needs answer key: {episode} question {record.q} ({record.key}): {result.needs_review}."
                    if missing else
                    f"Answer key problem for {episode} question {record.q} ({record.key}): {result.needs_review}.",
                ))
    rules = (series.style().get("speech_rules") or {}).get(series.language) or {}
    spoken = spoken_topic(topic) if topic else ""
    if lesson_checks and rules.get("forbid_digits") and spoken and DIGITS.search(spoken):
        blockers.append(("SPEECH", f"The topic of {episode} has digits that Marathi speech cannot read "
                                   f"('{_clip(spoken, 60)}'). Write the numbers as words."))
    return blockers


def retry_note(series: Series, episode: str, topic: str, provider: str, action: str) -> str | None:
    """Why a retry cannot help yet, or None when the cause may be fixed and a retry can help.

    Checked against the inputs as they are now, so the note disappears once the template file,
    the answer key or the topic is fixed.
    """
    lesson = series.lesson_path(episode)
    if action != "plan-only" and lesson.is_file():
        return f"{episode} now has a lesson file, so there is nothing to retry. Press Check lesson on its row."
    if provider not in ("template", "textbook"):
        return None
    if provider == "textbook" and not (series.subject_dir / "templates" / f"{episode}.json").is_file():
        return None  # the template is built from the textbook on the next try
    try:
        blockers = template_blockers(series, episode, topic, lesson_checks=action != "plan-only")
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not blockers:
        return None
    return "Retrying will not help until this is fixed: " + " ".join(message for _, message in blockers)


def annotate_generation_job(series: Series, job: dict[str, Any]) -> dict[str, Any]:
    """Keep the real reason on every failed result and say when a retry cannot help."""
    topics = {str(ep.get("id")): str(ep.get("topic", "")) for ep in series.data.get("episodes", [])}
    results = []
    for result in job.get("results", []):
        result = dict(result)
        if result.get("status") == "failed":
            if not result.get("message"):
                result["message"] = explain_code(result.get("error_code"), result.get("episode", ""))
            episode = str(result.get("episode", ""))
            if episode in topics:
                note = retry_note(series, episode, topics[episode], str(job.get("provider")), str(job.get("action")))
                if note is None and unchanged_since(series, episode, result.get("error_code"), job.get("updated_utc")):
                    # Retry redoes only lessons whose inputs changed; the same inputs fail the same way.
                    note = (f"Nothing changed since {episode} failed, so a retry would fail the same way. "
                            "Fix the cause shown above first.")
                result["retry_note"] = note
        results.append(result)
    return {**job, "results": results}


def _minutes(seconds: float) -> str:
    whole = int(seconds)
    minutes, rest = divmod(whole, 60)
    if not minutes:
        return f"{rest} s"
    return f"{minutes} min" if not rest else f"{minutes} min {rest} s"


def qa_problems(report: dict[str, Any], style: dict[str, Any] | None = None) -> list[str]:
    """Failed QA checks in plain words, with the real measured value."""
    problems = []
    for name, check in report.items():
        if not isinstance(check, dict) or check.get("pass") is not False:
            continue
        value = check.get("value")
        match = re.fullmatch(r"duration_([\d.]+)_([\d.]+)s", name)
        if match:
            low, high = float(match[1]), float(match[2])
            seconds = float(value) if isinstance(value, (int, float)) else None
            if seconds is not None and seconds < low:
                problems.append(
                                    f"Too short: the video is {seconds:g} seconds long, under the "
                                    f"{low:g}–{high:g} second ({_minutes(low)}–{_minutes(high)}) range set for this "
                                    "series. Nothing was added to pad it. You can still watch it; to allow shorter "
                                    "videos, the series' minimum length would have to be lowered.")
            elif seconds is not None:
                problems.append(f"The video is {seconds:g} seconds long; it must be at most {high:g} seconds. "
                                "Shorten the lesson.")
            else:
                problems.append(f"The video length must be {low:g}–{high:g} seconds.")
        elif name == "chapters_valid":
            problems.append("YouTube chapters must start at 0:00, number at least 3 and be at least 10 seconds apart.")
        elif name == "no_digits_in_spoken_text":
            problems.append("Marathi speech contains digits. Write the numbers as words.")
        elif name == "no_text_overflow":
            problems.append("Some text is too long to fit on its slide. Shorten it.")
        elif name == "audio_present":
            problems.append("The video has no audio track.")
        elif name == "glyphs_all_covered":
            problems.append("Some characters cannot be drawn with the configured fonts.")
        elif name == "no_untransliterated_english_in_speech":
            problems.append("Spoken Marathi contains English words without a Devanagari spelling.")
        elif name == "g1b_voice_sync" and str(value or "").upper() == "BLOCKED":
            voice = (report.get("_v2_qa") or {}).get("g1b_voice_sync") or {}
            asr = voice.get("asr") or {}
            reason = asr.get("detail") or {
                "missing_audio": "Rendered audio is missing.",
                "no_speech": "Local ASR detected no speech.",
            }.get(str(asr.get("status")), "Check the audio and caption evidence in qa.json.")
            problems.append(f"Voice verification (g1b_voice_sync) is incomplete. {reason}")
        else:
            problems.append(f"Quality check {name} failed.")
    return problems


def read_qa_problems(ep_dir: Path) -> list[str]:
    try:
        report = json.loads((ep_dir / "qa.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return qa_problems(report) if isinstance(report, dict) else []


def read_review_errors(ep_dir: Path, *, limit: int = 3) -> list[str]:
    """Extract bullet lines from ``## Errors`` in review.md so Batch shows the exact cause."""
    try:
        text = (ep_dir / "review.md").read_text(encoding="utf-8")
    except OSError:
        return []
    errors: list[str] = []
    seen: set[str] = set()
    in_errors = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            in_errors = stripped.lower().startswith("## errors")
            continue
        if in_errors and stripped.startswith("- "):
            item = stripped[2:].strip()
            if item and item.lower() != "none":
                clipped = _clip(item, 180)
                if clipped not in seen:
                    seen.add(clipped)
                    errors.append(clipped)
                    if len(errors) >= limit:
                        break
    return errors


def workflow_reason(code: str | None, episode: str, series: Series | None = None) -> str | None:
    """Explain a batch (workflow) reason code, adding real QA/review details when available."""
    message = explain_code(code, episode)
    if code and (
        code.startswith("TEXTBOOK_")
        or code in {
            "PROFILE_MISSING",
            "PROFILE_UNSUPPORTED",
            "OUTLINE_NEEDS_REVIEW",
            "INSUFFICIENT_SOURCE_CONTENT",
            "APPROVED_PROTECTED",
        }
    ) and series is not None:
        from vlp.lessons.textbook_lesson import read_status

        try:
            status = read_status(series, episode) or {}
        except (OSError, ValueError):
            status = {}
        if status.get("code") == code and status.get("message"):
            message = str(status["message"])
    if code == "QA_FAILED" and series is not None:
        problems = read_qa_problems(series.episode_dir(episode))
        if problems:
            message = " ".join(problems)
    if code in {"OVERFLOW", "INVALID_OUTPUT"} and series is not None:
        review_errors = read_review_errors(series.episode_dir(episode))
        if review_errors:
            message = f"{message} Exact cause: {'; '.join(review_errors)}"
    return message
