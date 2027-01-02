"""When a lesson's inputs last changed, so Resume and Retry redo only lessons a person fixed.

A lesson that stopped because of its content (a draft, a missing answer key, digits in Marathi speech, a failed
quality check...) fails the same way again until its inputs change. Its inputs are the lesson file, its slide
plan, its template file, the subject's answer keys, its topic and the project style settings.
Network, quota and worker problems are not input problems, so those lessons are always tried again.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

from vlp.config import ConfigError
from vlp.util import atomic_write_json

if TYPE_CHECKING:
    from vlp.config import Series

# Reasons that only a change to the lesson's own inputs can fix.
INPUT_CODES = frozenset({
    "DRAFT", "MISSING_LESSON", "TEMPLATE_MISSING", "TEMPLATE_INVALID", "KEY_MISSING", "KEY_CONFLICT", "SPEECH",
    "OVERFLOW", "INVALID_OUTPUT", "FIGURE_PENDING", "QA_FAILED", "LESSON_NOT_CREATED", "PLAN_NOT_CREATED",
    "PLAN_MISSING", "GENERATION_FAILED", "PROFILE_MISSING", "PROFILE_UNSUPPORTED", "OUTLINE_NEEDS_REVIEW",
    "INSUFFICIENT_SOURCE_CONTENT", "APPROVED_PROTECTED",
})
TOPIC_EDITS = "topic-edits.json"
_KEY_LIMIT = 500


def parse_utc(value: Any) -> float | None:
    """A workflow (epoch seconds) or generation (ISO, Z) timestamp as epoch seconds, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _mtime(path: Any) -> float:
    try:
        return float(path.stat().st_mtime)
    except (OSError, AttributeError):
        return 0.0


def topic_edits(series: Series) -> dict[str, float]:
    try:
        data = json.loads((series.out_dir / TOPIC_EDITS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): float(v) for k, v in data.items()
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)}


def record_topic_edit(series: Series, episode: str, when: float) -> None:
    edits = topic_edits(series)
    edits[episode] = when
    series.out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(series.out_dir / TOPIC_EDITS, edits)


def inputs_changed_at(series: Series, episode: str, edits: Mapping[str, float] | None = None) -> float:
    """The latest time any input of this lesson changed (0 when none can be read)."""
    latest = (edits if edits is not None else topic_edits(series)).get(episode, 0.0)
    try:
        lesson = series.lesson_path(episode)
    except (ConfigError, ValueError, KeyError, TypeError):  # an unknown episode has no lesson inputs
        lesson = None
    if lesson is not None:
        latest = max(latest, _mtime(lesson), _mtime(lesson.with_suffix(".slide-plan.md")))
    subject = series.subject_dir
    latest = max(latest, _mtime(subject / "templates" / f"{episode}.json"))
    latest = max(latest, _mtime(subject / "templates" / f"{series.name}.syllabus.json"))
    src = dict(series.data.get("sources") or {})
    exam = str(series.data.get("exam") or src.get("exam") or "").strip()
    class_ = str(series.data.get("class") or src.get("class") or "").strip()
    subj_name = str(series.data.get("subject") or src.get("subject") or "").strip()
    if exam and class_:
        ep_prof_path = series.sources_root / exam / class_ / "exam-profile.yaml"
        latest = max(latest, _mtime(ep_prof_path))
        if ep_prof_path.is_file():
            try:
                from vlp.lessons.exam_profiles import load_exam_profile
                from vlp.sources import answer_keys

                ep_prof = load_exam_profile(series.sources_root, exam, class_)
                for group in ep_prof.verified_questions():
                    ref = str(group.get("key") or "").strip()
                    if ref:
                        latest = max(latest, _mtime(answer_keys.key_path(series.sources_root, ref)))
            except Exception:
                pass
    if subj_name:
        latest = max(latest, _mtime(series.sources_root / "subjects" / f"{subj_name}.yaml"))
    try:
        from vlp.lessons import textbook_lesson

        _, pdf_path, _ = textbook_lesson.find_chapter(series, episode)
        latest = max(latest, _mtime(pdf_path))
    except Exception:
        pass
    # Project style holds the quality-check limits (for example the minimum video length).
    latest = max(latest, _mtime(series.project.root / "config" / "style.yaml"))
    keys = subject / "answer-keys"
    try:
        for count, path in enumerate(keys.glob("*.json")):
            if count >= _KEY_LIMIT:
                break
            latest = max(latest, _mtime(path))
    except OSError:
        pass
    return latest


def _only_unverified_g1b_block(series: Series, episode: str) -> bool:
    """True when qa.json failed solely because g1b_voice_sync is BLOCKED (no ASR transcript yet).

    Real audio/sync defects (g1b_voice_sync == FAIL) or any other failed check keep the retry guard active.
    """
    qa_path = series.out_dir / episode / "qa.json"
    if not qa_path.is_file():
        return False
    try:
        data = json.loads(qa_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    failed = [
        (k, v)
        for k, v in data.items()
        if isinstance(v, dict) and v.get("pass") is False
    ]
    return (
        len(failed) == 1
        and failed[0][0] == "g1b_voice_sync"
        and str(failed[0][1].get("value") or "").upper() == "BLOCKED"
    )


def unchanged_since(series: Series | None, episode: str, code: str | None, stopped: Any,
                    edits: Mapping[str, float] | None = None) -> bool:
    """True when the lesson stopped for an input reason and nothing it reads has changed since."""
    if series is None or code not in INPUT_CODES:
        return False
    if code == "QA_FAILED" and _only_unverified_g1b_block(series, episode):
        return False
    when = parse_utc(stopped)
    if when is None:
        return False
    return inputs_changed_at(series, episode, edits) <= when


def resume_selection(series: Series | None, jobs: Iterable[Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    """Split a batch's lessons that need a person into (redo, left waiting).

    Paused and retry-waiting lessons were interrupted, not stopped, so Resume always continues them;
    they are in neither list.
    """
    edits = topic_edits(series) if series is not None else {}
    redo: list[str] = []
    waiting: list[str] = []
    for job in jobs:
        if job["status"] != "needs_input":
            continue
        episode = str(job["episode"])
        if unchanged_since(series, episode, job["error_code"], job["updated_utc"], edits):
            waiting.append(episode)
        else:
            redo.append(episode)
    return redo, waiting
