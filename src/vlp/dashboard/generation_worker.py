"""Offline child worker for manual or template lesson scripting."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
from pathlib import Path

from filelock import FileLock, Timeout

from vlp.config import ConfigError, Project
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.reasons import explain_code, explain_generation_error, template_blockers
from vlp.lessons import exam_lesson, textbook_lesson
from vlp.lessons.lesson import LessonError
from vlp.manifest import StateError, StateStore
from vlp.pipeline import Pipeline

log = logging.getLogger("vlp.dashboard.generation")


def _untouched_manual_draft(path: Path) -> bool:
    """True for the empty draft that "I'll write it myself" / manual script leaves behind."""
    try:
        from vlp.dashboard.lesson_form import is_untouched_draft

        return bool(is_untouched_draft(json.loads(path.read_text(encoding="utf-8"))))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def _fail(
    store: GenerationStore, job_id: str, episode: str, code: str, progress: int, message: str | None = None,
) -> None:
    store.update(
        job_id, episode=episode, result_status="failed", result_error=code,
        status="running", progress=progress, error_code=code,
        result_message=message or explain_code(code, episode),
    )


def _skip(store: GenerationStore, job_id: str, episode: str, code: str, progress: int) -> None:
    """An existing lesson or plan is never overwritten; name it and continue with the others."""
    store.update(
        job_id, episode=episode, result_status="skipped", result_error=code,
        status="running", progress=progress, result_message=explain_code(code, episode),
    )


def process(project: Project, job_id: str) -> None:
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    row = store.get(job_id)
    if row is None:
        raise ValueError("unknown generation job")
    accepted = {"manual", "template", "textbook"}
    actions = {"script", "plan-only", "use-plan", "rebuild"}
    if row["provider"] not in accepted or row["action"] not in actions:
        raise ValueError("invalid generation job")
    if row["action"] == "rebuild" and row["provider"] != "textbook":
        raise ValueError("rebuild requires the textbook provider")
    if row["action"] not in ("script", "rebuild") and row["provider"] != "template":
        raise ValueError("selected script provider does not support this action")
    store.update(job_id, status="running", progress=0)
    try:
        series = project.series(row["series"])
        configured_ids = {str(item["id"]) for item in series.data["episodes"]}
        if any(episode not in configured_ids for episode in row["episodes"]):
            raise ValueError("generation episode is no longer in the series")
    except (ConfigError, OSError, ValueError, KeyError, TypeError) as exc:
        log.error("generation setup failed for job %s (%s)", job_id, type(exc).__name__)
        for index, episode in enumerate(row["episodes"]):
            _fail(store, job_id, episode, "SERIES_CHANGED", int(index * 100 / len(row["episodes"])))
        store.update(job_id, status="failed", progress=100, error_code="SERIES_CHANGED")
        return
    lock = FileLock(str(project.output_dir / "autopilot.db") + ".lock", timeout=0)
    try:
        with lock:
            pipeline = Pipeline(series)
            total = len(row["episodes"])
            for index, episode in enumerate(row["episodes"]):
                progress = int(index * 100 / total)
                try:
                    lesson_path = series.lesson_path(episode)
                    plan_path = lesson_path.with_suffix(".slide-plan.md")
                    with StateStore(series.out_dir).open(read_only=True) as states:
                        state = states.episode(episode)
                        if state.state in {"approved", "uploaded"} or state.imported:
                            _fail(store, job_id, episode, "EPISODE_FROZEN", progress)
                            continue
                    is_textbook_job = row["provider"] in ("textbook", "exam_prep")
                    # A syllabus sub-topic is always built by the syllabus lesson builder (teacher
                    # template), whichever lesson option was chosen and even without a textbook.
                    is_syllabus_job = exam_lesson.syllabus_subtopic_episode(series, episode) is not None
                    if is_syllabus_job:
                        is_textbook_job = True
                    existing = plan_path if row["action"] == "plan-only" else lesson_path
                    is_rebuild = is_textbook_job and row["action"] == "rebuild"
                    rebuild_existing = is_rebuild or (
                        is_textbook_job and row["action"] == "script" and exam_lesson.needs_regeneration(series, episode)
                    ) or (is_syllabus_job and row["action"] != "plan-only" and existing.exists()
                          and _untouched_manual_draft(existing))
                    if existing.exists():
                        if rebuild_existing:
                            pass
                        else:
                            _skip(store, job_id, episode,
                                  "PLAN_EXISTS" if row["action"] == "plan-only" else "LESSON_EXISTS", progress)
                            continue
                    if is_textbook_job:
                        exam_lesson.build_exam_lesson(
                            series, episode,
                            force=is_rebuild or (is_syllabus_job and lesson_path.is_file()),
                        )
                    elif row["provider"] == "template":
                        topic = str(series.episode(episode).get("topic", ""))
                        blockers = template_blockers(
                            series, episode, topic, lesson_checks=row["action"] != "plan-only",
                        )
                        if blockers:
                            _fail(store, job_id, episode, blockers[0][0], progress,
                                  " ".join(message for _, message in blockers))
                            continue
                    if row["action"] == "plan-only":
                        pipeline.script(episode, "template", offline=True, plan_only=True)
                        if not plan_path.is_file() or not plan_path.read_text(encoding="utf-8").strip():
                            _fail(store, job_id, episode, "PLAN_NOT_CREATED", progress)
                            continue
                        result_status, result_path = "plan_ready", plan_path.relative_to(project.root).as_posix()
                    else:
                        if row["action"] == "use-plan" and (
                            not plan_path.is_file() or not plan_path.read_text(encoding="utf-8").strip()
                        ):
                            _fail(store, job_id, episode, "PLAN_MISSING", progress)
                            continue
                        if not is_textbook_job:
                            pipeline.script(
                                episode, row["provider"], offline=True,
                                use_plan=row["action"] == "use-plan", create_only=True,
                            )
                        if not lesson_path.is_file():
                            _fail(store, job_id, episode, "LESSON_NOT_CREATED", progress)
                            continue
                        content = json.loads(lesson_path.read_text(encoding="utf-8"))
                        meta = content.get("meta", {})
                        result_status = "draft" if isinstance(meta, dict) and meta.get("status") == "draft" else "generated"
                        result_path = lesson_path.relative_to(project.root).as_posix()
                    store.update(
                        job_id, episode=episode, result_status=result_status, result_error=None,
                        result_path=result_path, status="running",
                        progress=int((index + 1) * 100 / total), error_code=None,
                    )
                except FileExistsError:
                    _skip(store, job_id, episode, "LESSON_EXISTS", progress)
                except textbook_lesson.TextbookLessonError as exc:
                    log.error("textbook lesson failed for job %s episode %s (%s)", job_id, episode, exc.code)
                    _fail(store, job_id, episode, exc.code, progress, exc.message)
                except (ConfigError, LessonError, StateError, OSError, sqlite3.Error, ValueError, RuntimeError,
                        KeyError, TypeError, ImportError) as exc:
                    log.error("generation failed for job %s episode %s (%s)", job_id, episode, type(exc).__name__)
                    code, message = explain_generation_error(exc, episode)
                    _fail(store, job_id, episode, code, progress, message)
    except Timeout:
        for index, episode in enumerate(row["episodes"]):
            _fail(store, job_id, episode, "PROJECT_BUSY", int(index * 100 / len(row["episodes"])))
        store.update(job_id, status="failed", progress=100, error_code="PROJECT_BUSY")
        return
    except (ConfigError, OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        log.error("generation setup failed for job %s (%s)", job_id, type(exc).__name__)
        latest = store.get(job_id)
        results = latest["results"] if latest else []
        unfinished = [item["episode"] for item in results if item["status"] in {"queued", "running"}]
        for index, episode in enumerate(unfinished):
            _fail(store, job_id, episode, "GENERATION_FAILED", int(index * 100 / len(row["episodes"])))
    latest = store.get(job_id)
    results = latest["results"] if latest else []
    failed = sum(item["status"] == "failed" for item in results)
    status = "failed" if failed == len(results) else "partial" if failed else "completed"
    store.update(
        job_id, status=status, progress=100,
        error_code="GENERATION_FAILED" if failed else None,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--job", required=True)
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{32}", args.job):
        parser.error("invalid job id")
    process(Project(args.root.resolve()), args.job)
    return 0


if __name__ == "__main__":
    sys.exit(main())
