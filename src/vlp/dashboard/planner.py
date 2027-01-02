"""Local series planning. Only explicit starts reserve workflow jobs."""

import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from typing import Any

import yaml  # type: ignore[import-untyped]

from vlp.config import Project, parse_yaml
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.inputs import record_topic_edit, resume_selection, topic_edits, unchanged_since
from vlp.dashboard.lesson_form import (
    FormError,
    form_shape,
    form_values,
    is_untouched_draft,
    missing_parts,
    move_draft_aside,
    plain_problem,
    save_form,
)
from vlp.dashboard.media import media_info
from vlp.dashboard.reasons import explain_code, explain_generation_error, template_blockers, workflow_reason
from vlp.dashboard.snapshot import IDENT
from vlp.dashboard.source_jobs import SourceError, SourceStore, list_sources
from vlp.dashboard.status import derive_status, validated_render_provenance
from vlp.lessons import exam_lesson, textbook_lesson
from vlp.lessons.lesson import Lesson, LessonError
from vlp.manifest import StateStore
from vlp.orchestrator.checkpoints import WorkflowError, WorkflowStore
from vlp.util import atomic_write_bytes, atomic_write_json
from vlp.yaml_cache import load_yaml_cached

# Codes that mean "a person must add or finish the lesson". Continue can only help once that is done.
_CONTENT_CODES = ("DRAFT", "MISSING_LESSON")
_VOICES = ("silent", "edge")


class PageError(ValueError):
    """Invalid list controls, distinct from a missing series."""


@dataclass(frozen=True)
class PlannerPage:
    page: int = 0
    size: int = 10
    search: str = ""
    status: str = ""
    sort: str = "position"
    direction: str = "asc"

    @classmethod
    def parse(cls, query: dict[str, list[str]]) -> "PlannerPage | None":
        names = ("page", "size", "search", "status", "sort", "direction")
        if not any(name in query for name in names):
            return None  # Existing callers expect every row.
        if any(len(query[name]) != 1 for name in names if name in query):
            raise PageError("Duplicate planner parameter.")
        values = {name: query[name][0] for name in names if name in query}
        page, size = values.get("page", "0"), values.get("size", "10")
        if not re.fullmatch(r"[0-9]{1,9}", page) or size not in ("5", "10", "25", "50", "100"):
            raise PageError("Use a non-negative page and a size of 5, 10, 25, 50 or 100.")
        sort, direction = values.get("sort", "position"), values.get("direction", "asc")
        if sort not in ("position", "topic", "episode", "status") or direction not in ("asc", "desc"):
            raise PageError("Invalid planner sort or direction.")
        search, status = values.get("search", "").strip(), values.get("status", "").strip()
        if len(search) > 200 or len(status) > 100:
            raise PageError("Planner filter too long.")
        return cls(int(page), int(size), search, status, sort, direction)

    def project(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        # Keep compact series-wide data for approvals, job labels and selection reconciliation.
        summary = [
            {key: row[key] for key in ("episode", "topic", "display_status", "preview", "status")}
            for row in rows
        ]
        term = self.search.casefold()
        matches = [
            row for row in rows
            if (not self.status or self.status.casefold() == row["display_status"].casefold())
            and (term in row["episode"].casefold() or term in row["topic"].casefold())
        ]
        key = "display_status" if self.sort == "status" else self.sort
        # Python's stable sort retains production order for equal values in either direction.
        matches.sort(key=lambda row: row[key] if key == "position" else row[key].casefold(),
                     reverse=self.direction == "desc")
        pages = (len(matches) + self.size - 1) // self.size
        page = min(self.page, max(0, pages - 1))
        start = page * self.size
        return {
            "rows": matches[start:start + self.size], "summary": summary,
            "page": page, "size": self.size, "totalElements": len(matches), "totalPages": pages,
            "first": page == 0, "last": page + 1 >= pages,
        }


def _group_videos_by_syllabus_hierarchy(
    series: Any,
    rows: list[dict[str, Any]],
    syllabus_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Group videos by exam > class > paper > subject > syllabus topic and attach source files."""
    from vlp.dashboard.series_setup import nice, series_files

    src = series.data.get("sources") if isinstance(series.data.get("sources"), dict) else {}
    exam = str(src.get("exam") or "")
    klass = str(src.get("class") or "")
    paper = str(src.get("paper") or "")
    subject = str(src.get("subject") or "")

    rows_by_ep = {str(r["episode"]): r for r in rows}
    mapped_eps: set[str] = set()
    units: dict[str, dict[str, Any]] = {}

    for srow in syllabus_rows:
        unit_name = str(srow.get("topic") or "General")
        if unit_name not in units:
            units[unit_name] = {
                "unit": unit_name,
                "unit_weight": srow.get("unit_weight") or srow.get("weight"),
                "subtopics": [],
            }
        raw_ep_map = srow.get("episodes")
        ep_map: dict[str, Any] = raw_ep_map if isinstance(raw_ep_map, dict) else {}
        matched_rows = [rows_by_ep[ep_id] for ep_id in ep_map if ep_id in rows_by_ep]
        for r in matched_rows:
            mapped_eps.add(str(r["episode"]))
        units[unit_name]["subtopics"].append({
            "id": str(srow.get("id") or ""),
            "objective": str(srow.get("objective") or ""),
            "weight": srow.get("weight"),
            "stage": str(srow.get("stage") or "Uncovered"),
            "source": str(srow.get("source") or ""),
            "videos": matched_rows,
        })

    unmapped = [r for r in rows if str(r["episode"]) not in mapped_eps]
    return {
        "hierarchy": [x for x in (exam, klass, paper, subject) if x],
        "exam": exam,
        "exam_label": nice(exam) if exam else "",
        "class": klass,
        "class_label": nice(klass) if klass else "",
        "paper": paper,
        "paper_label": nice(paper) if paper else "",
        "subject": subject,
        "subject_label": nice(subject) if subject else "",
        "source_files": series_files(series),
        "syllabus_topics": list(units.values()),
        "unmapped_videos": unmapped,
    }


def _series_has_textbook(series: Any) -> bool:
    try:
        return textbook_lesson.has_textbook(series)
    except (OSError, ValueError, TypeError, KeyError):
        return False


def _series_hierarchy(key: str, data: dict[str, Any] | None, *, active: bool = False) -> dict[str, Any]:
    """Build compact display hierarchy metadata for a series without fabricating missing papers."""
    if not isinstance(data, dict):
        return {
            "key": key, "title": key, "exam": "", "level": "", "paper": "",
            "subject": "", "language": "", "episode_count": 0, "active": active, "invalid": True,
        }
    raw_sources = data.get("sources")
    sources: dict[str, Any] = raw_sources if isinstance(raw_sources, dict) else {}
    raw_playlist = data.get("playlist")
    playlist: dict[str, Any] = raw_playlist if isinstance(raw_playlist, dict) else {}
    raw_episodes = data.get("episodes")
    episodes: list[Any] = raw_episodes if isinstance(raw_episodes, list) else []
    raw_title = playlist.get("title")
    title = str(raw_title).strip() if isinstance(raw_title, str) and raw_title.strip() else key
    level = sources.get("class") or sources.get("level") or ""
    paper = sources.get("paper") or ""
    return {
        "key": key,
        "title": title,
        "exam": str(sources.get("exam") or "").strip(),
        "level": str(level).strip(),
        "paper": str(paper).strip(),
        "subject": str(sources.get("subject") or "").strip(),
        "language": str(data.get("language") or "").strip(),
        "episode_count": len(episodes),
        "active": active,
        "invalid": False,
    }


class PlanError(ValueError):
    """A planner refusal whose message is plain language and safe to show as is."""


def suggest_prefix(ids: list[str], fallback: str) -> str:
    for episode_id in ids:
        match = re.fullmatch(r"(.*?)(\d+)", episode_id)
        if match and 0 < len(match.group(1)) <= 120 and IDENT.fullmatch(match.group(1)):
            return match.group(1)
    return fallback[:110] + "-"


def mint_episode_ids(prefix: str, count: int, reserved: set[str]) -> list[str]:
    if not IDENT.fullmatch(prefix) or len(prefix) > 120 or not 1 <= count <= 32:
        raise ValueError("Use a short episode ID prefix and add 1 to 32 topics.")
    width = 2
    largest = 0
    for episode_id in reserved:
        if episode_id.casefold().startswith(prefix.casefold()):
            suffix = episode_id[len(prefix):]
            if suffix.isdigit():
                largest = max(largest, int(suffix))
                width = max(width, len(suffix))
    ids: list[str] = []
    number = largest + 1
    while len(ids) < count:
        episode_id = f"{prefix}{number:0{width}d}"
        if len(episode_id) > 128:
            raise ValueError("Episode ID exceeds the supported length.")
        if episode_id.casefold() not in reserved:
            ids.append(episode_id)
            reserved.add(episode_id.casefold())
        number += 1
    return ids


class Plan:
    def __init__(self, project: Project, key: str):
        folder = project.root / "content/series"
        self.keys = sorted(p.stem for p in folder.glob("*.yaml")
                           if IDENT.fullmatch(p.stem) and p.resolve().parent == folder.resolve()
                           and not p.is_symlink())
        if not self.keys or (key and key not in self.keys):
            raise ValueError("Select an existing series.")
        self.key = key or self.keys[0]
        s = self.series = project.series(self.key)
        self.project_root = project.root
        if not IDENT.fullmatch(s.name) or not s.out_dir.resolve().is_relative_to(project.output_dir.resolve()):
            raise ValueError("Invalid series name.")
        self.source = s.path.read_bytes()
        if parse_yaml(self.source) != s.data:
            raise ValueError("Series changed. Refresh the planner.")
        self.path = s.path.relative_to(project.root).as_posix()
        self.order = s.out_dir / "planner-order.json"
        self.db = project.output_dir / "autopilot.db"
        self.runs: list[tuple[str, str, str]] = []
        self.redo: list[str] | None = None
        reasons: dict[str, str | None] = {}
        # When each lesson's latest batch job last changed, to tell whether its inputs changed since.
        stopped: dict[str, float | None] = {}
        if self.db.exists():
            with closing(sqlite3.connect(self.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                for episode, status, run, code, updated in db.execute(
                    """SELECT episode,status,run_id,error_code,updated_utc FROM jobs JOIN runs USING(run_id)
                       WHERE series=? ORDER BY created_utc""", (self.path,)
                ).fetchall():
                    self.runs.append((episode, status, run))
                    reasons[episode] = code
                    stopped[episode] = updated
        latest_runs = {episode: (status, run) for episode, status, run in self.runs}
        active = {
            episode: (status, run) for episode, (status, run) in latest_runs.items()
            if status not in ("failed", "ready_for_review", "skipped")
            # A run pins its provider. Regeneration must use the current series voice.
            and not (status == "needs_input" and reasons.get(episode) == "TTS_REQUIRED")
        }
        latest_jobs = {episode: status for episode, (status, _) in latest_runs.items()}
        edits = topic_edits(s)
        # A lesson whose last batch stopped for a content reason, with nothing changed since, would stop again.
        self.unchanged: dict[str, str] = {}
        for episode, status in latest_jobs.items():
            code = reasons.get(episode)
            if status in ("failed", "needs_input") and unchanged_since(s, episode, code, stopped.get(episode), edits):
                self.unchanged[episode] = workflow_reason(code, episode, s) or explain_code(code, episode) or ""
        generation_latest: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        # The last failed generation per lesson, so a retry keeps showing the real reason while it runs.
        last_failure: dict[str, dict[str, Any]] = {}
        for generation in GenerationStore(
            project.output_dir / "dashboard-generation.sqlite", create=False
        ).list(self.key, limit=50):
            for result in generation["results"]:
                generation_latest.setdefault(result["episode"], (generation, result))
                if result.get("status") == "failed":
                    last_failure.setdefault(result["episode"], result)
        with StateStore(s.out_dir).open(read_only=True) as store:
            states = {ep.id: ep for ep in store.all()}
        from vlp.sources.syllabus import coverage

        self.syllabus_error = ""
        try:
            self.syllabus = coverage(s, states)
        except LessonError as exc:
            self.syllabus = []
            self.syllabus_error = str(exc)
        episodes = {ep["id"]: ep for ep in s.data["episodes"]}
        self.topics = {key: str(ep.get("topic", "")) for key, ep in episodes.items()}
        self.reserved_ids = {str(e) for e in [*states, *self.topics]}
        self.reserved = {e.casefold() for e in self.reserved_ids}
        self.suggested_prefix = suggest_prefix(list(self.topics), "lesson") if self.topics else "lesson-"
        try:
            source_rows = list_sources(
                project, self.key,
                SourceStore(project.output_dir / "dashboard-sources.sqlite", create=False),
            )
        except SourceError as exc:
            if exc.code == "SOURCE_MAPPING_REQUIRED":
                source_rows = []
                self.source_readiness = "not_configured"
            else:
                raise
        else:
            self.source_readiness = (
                "ready" if any(row["indexed"] for row in source_rows)
                else "processing" if any(row["status"] == "processing" for row in source_rows)
                else "failed" if any(row["status"] == "failed" for row in source_rows)
                else "missing"
            )
        saved = json.loads(self.order.read_bytes()) if self.order.exists() else []
        self.ids = list(dict.fromkeys([e for e in saved if e in self.topics] + list(self.topics)))
        self.ready: list[str] = []
        self.skipped: list[dict[str, str]] = []
        self.info: dict[str, dict[str, Any]] = {}
        self.continue_runs: dict[str, str | None] = {}
        self.rows = {}
        self.statuses = {}
        self.job_ids = {}
        self.reasons: dict[str, str | None] = {}
        self.forms: dict[str, dict[str, Any] | None] = {}
        self.movable: dict[str, bool] = {}
        self.playable: dict[str, bool] = {}
        self.result: dict[str, Any] | None = None
        self.textbooks: dict[str, dict[str, Any] | None] = {}
        self.exam_info: dict[str, dict[str, Any]] = {}
        series_textbook: bool | None = None  # looked up once, only when a lesson needs it
        shared_reads: dict[Any, Any] = {}
        for e in self.ids:
            ep = states.get(e)
            run = ""
            generation, generation_result = generation_latest.get(e, ({}, {}))
            generation_active = generation.get("status") in {"queued", "running"} and (
                generation_result.get("status") in {"queued", "running"}
            )
            generation_failed = generation_result.get("status") == "failed"
            provenance = validated_render_provenance(ep.data.get("render_provenance")) if ep else None
            preview_only = bool(provenance and provenance["preview_only"])
            provenance_error = bool(
                ep and not ep.imported and ep.state in {"qa_passed", "approved"} and provenance is None
            )
            lesson_path = s.lesson_path_for(episodes[e])
            lesson_exists = lesson_path.is_file()
            template_exists = (s.subject_dir / "templates" / f"{e}.json").is_file()
            textbook_ready = False
            if not lesson_exists and not template_exists and IDENT.fullmatch(e):
                if series_textbook is None:
                    series_textbook = textbook_lesson.has_textbook(s)
                textbook_ready = series_textbook
            lesson_available = lesson_exists or template_exists or textbook_ready
            draft = False
            lesson_error = False
            untouched = False
            form: dict[str, Any] | None = None
            if lesson_exists:
                try:
                    lesson_data = json.loads(lesson_path.read_text(encoding="utf-8"))
                    meta = lesson_data.get("meta", {})
                    draft = isinstance(meta, dict) and meta.get("status") == "draft"
                    untouched = is_untouched_draft(lesson_data)
                    frozen = bool(ep and (ep.at_least("approved") or ep.data.get("upload") or ep.imported))
                    if form_shape(lesson_data) and not frozen:
                        form = form_values(lesson_data)
                except (OSError, ValueError, TypeError, AttributeError, KeyError):
                    lesson_error = True
            # A parked batch job (needs_input) is waiting for a person, not running.
            workflow_status, workflow_run = active.get(e, ("", ""))
            parked = workflow_status == "needs_input"
            workflow_code = reasons.get(e) if e in latest_runs else None
            blockers: list[tuple[str, str]] = []
            if template_exists and not lesson_exists and IDENT.fullmatch(e):
                try:
                    blockers = template_blockers(s, e, self.topics[e])
                except (OSError, ValueError, TypeError, KeyError):
                    blockers = [("TEMPLATE_INVALID", explain_code("TEMPLATE_INVALID", e) or "")]
            # A parked job can continue once its lesson is finished, or at once if it was only paused.
            content_wait = parked and workflow_code in _CONTENT_CODES
            finished = lesson_exists and not draft and not lesson_error
            # The draft was moved aside (or never existed): a template file or the textbook can build it.
            buildable = not lesson_exists and (template_exists or textbook_ready) and not blockers
            content_ready = finished or buildable
            continue_run = workflow_run if (
                workflow_status == "paused" or (parked and (not content_wait or content_ready))
            ) else None
            reason: str | None = None
            if content_wait and finished:
                reason = f"The lesson {e} is finished. Press Continue to resume its batch."
            elif content_wait and buildable:
                source = "the template file" if template_exists else "the textbook"
                reason = (f"{e} has no draft in the way now. Press Continue to resume its batch; "
                          f"the lesson is built from {source} automatically.")
            elif untouched and template_exists:
                reason = (f"{e} has an empty draft from “I'll write it myself”. It stops "
                          "“Build it from a template file”. Press Move draft aside (a backup is kept), "
                          "then build it from the template, or press Finish lesson to write it yourself.")
            elif draft and untouched and not template_exists and _series_has_textbook(s):
                reason = (f"{e} has an empty draft from “I'll write it myself”. It stops the lesson from "
                          "being built from the textbook. Press Move draft aside (a backup is kept)"
                          + (", then press Continue to resume its batch." if parked
                             else ", then select it and press Make videos.")
                          + " Or press Finish lesson to write it yourself.")
            elif draft:
                reason = explain_code("DRAFT", e)
            elif generation_active and e in last_failure and not lesson_exists:
                failed = last_failure[e]
                reason = "Trying again. Last time: " + (
                    failed.get("message") or explain_code(failed.get("error_code"), e) or "it failed."
                )
            elif generation_failed and not lesson_exists:
                reason = generation_result.get("message") or explain_code(generation_result.get("error_code"), e)
            elif latest_jobs.get(e) in ("failed", "needs_input") and workflow_code:
                reason = workflow_reason(workflow_code, e, s)
            elif blockers:
                reason = " ".join(message for _, message in blockers)
            if not IDENT.fullmatch(e):
                label = "Check ID"
            elif draft and (parked or e not in active) and not generation_active:
                label, run = "Needs content", workflow_run
            elif content_wait and content_ready:
                label, run = "Ready to continue", workflow_run
            elif e in active:
                label, run = active[e]
            elif generation_active:
                label = "In progress"
            elif ep and (ep.at_least("qa_passed") or ep.data.get("upload") or ep.imported):
                label = ep.state
            elif lesson_error:
                label = "Check lesson"
            elif blockers and not lesson_exists:
                label = "Needs input"
            elif lesson_available:
                label = "Available"
                self.ready.append(e)
            else:
                label = "Needs input"
            self.rows[e] = (label, run)
            # An approved lesson is compared with what was approved, as the upload check does.
            drift = None
            if ep is not None and ep.state == "approved" and not ep.imported and isinstance(
                    ep.data.get("approval"), dict):
                try:
                    drift = Lesson.load(lesson_path).sha256() != ep.data["approval"].get("lesson_sha256")
                except (OSError, ValueError, KeyError, TypeError, LessonError):
                    drift = None
            self.statuses[e] = derive_status(
                ep.state if ep else None,
                drift=drift,
                upload_unfinished=bool(ep and ep.state == "approved" and ep.data.get("upload")),
                has_lesson=lesson_exists,
                source_readiness=self.source_readiness,
                source_required=bool(s.data.get("sources")) and not template_exists,
                active_job="generation" if generation_active else "workflow" if e in active and not parked else None,
                open_review=bool(ep and ep.open_review_items()),
                draft=draft,
                plan_ready=generation_result.get("status") == "plan_ready",
                preview_only=preview_only,
                voice_unrecorded=provenance_error,
                error=(
                    lesson_error or latest_jobs.get(e) == "failed"
                    or (provenance_error and ep is not None and ep.state == "approved")
                    or (generation_failed and not lesson_exists)
                    or (parked and not draft and workflow_code not in (None, "DRAFT", "MISSING_LESSON"))
                ),
                blocked=bool(blockers) and not lesson_exists,
            )
            is_syllabus_subtopic = bool(episodes[e].get("syllabus_objective_id"))
            if textbook_ready and label == "Available" and not reason and not is_syllabus_subtopic:
                self.statuses[e] = {
                    **self.statuses[e],
                    "display_status": "Ready (from textbook)",
                    "next_action": "Select it and press Make videos. The lesson is built from the textbook "
                                   "automatically",
                }
            if is_syllabus_subtopic and not generation_active:
                blocked_missing: list[str] | None = None
                if lesson_exists and not lesson_error:
                    try:
                        lesson_meta = json.loads(lesson_path.read_text(encoding="utf-8")).get("meta") or {}
                    except (OSError, ValueError, AttributeError):
                        lesson_meta = {}
                    if isinstance(lesson_meta, dict) and lesson_meta.get("lesson_mode") == "syllabus_concept":
                        miss = [str(m) for m in (lesson_meta.get("missing_explanations") or [])]
                        if lesson_meta.get("render_blocked") or miss:
                            blocked_missing = miss
                elif not lesson_exists and exam_lesson.teacher_template_path(s, e) is None:
                    blocked_missing = ["teacher template"]
                if blocked_missing is not None and not (ep and (ep.at_least("approved") or ep.imported)):
                    self.statuses[e] = {
                        **self.statuses[e],
                        "display_status": "Needs teacher explanation",
                        "next_action": "MISSING teacher explanation: " + ", ".join(blocked_missing)
                                       + ". Add it in the teacher template. Rendering is blocked.",
                    }
                    if e in self.ready:
                        self.ready.remove(e)
                elif not lesson_exists and label == "Available" and not reason:
                    self.statuses[e] = {
                        **self.statuses[e],
                        "display_status": "Ready (syllabus lesson)",
                        "next_action": "Select it and press Make videos. The lesson is built from the "
                                       "teacher template automatically",
                    }
            self.textbooks[e] = self._textbook_row(e) if IDENT.fullmatch(e) else None
            ex: dict[str, Any] = exam_lesson.inspect_lesson_row(s, e) if (
                IDENT.fullmatch(e) and (s.data.get("sources") or s.data.get("exam") or lesson_exists)
            ) else {}
            tb = self.textbooks[e]
            if tb:
                for k in ("exam_profile", "quality_status", "slide_count", "mcq_count",
                          "estimated_seconds", "duration_note"):
                    if ex.get(k) is None and tb.get(k) is not None:
                        ex[k] = tb[k]
                if not ex.get("quality_warnings") and tb.get("warnings"):
                    ex["quality_warnings"] = list(tb["warnings"])
            fail_code = (
                generation_result.get("error_code") if generation_failed and not lesson_exists
                else (workflow_code if (parked or latest_jobs.get(e) == "failed") else None)
            )
            if fail_code == "INSUFFICIENT_SOURCE_CONTENT":
                self.statuses[e] = {
                    **self.statuses[e],
                    "display_status": "Not enough source content",
                    "next_action": "Add readable textbook source pages for this chapter before making a video.",
                }
                ex.setdefault("quality_status", "Insufficient source content")
            elif fail_code == "OUTLINE_NEEDS_REVIEW":
                self.statuses[e] = {
                    **self.statuses[e],
                    "display_status": "Needs review",
                    "next_action": "Review the source content and practice questions, then try again.",
                }
                ex.setdefault("quality_status", "Needs review")
            elif fail_code in {"PROFILE_MISSING", "PROFILE_UNSUPPORTED"}:
                self.statuses[e] = {
                    **self.statuses[e],
                    "display_status": "Needs attention",
                    "next_action": "Check the series exam profile, subject, and language settings.",
                }
            elif generation_active and tb and tb.get("label"):
                self.statuses[e] = {
                    **self.statuses[e],
                    "next_action": str(tb["label"]),
                }
            if lesson_exists and not lesson_error and isinstance(meta, dict) and meta.get("generated_by") == "exam_prep":
                from vlp.figures.image_mapping import panel

                try:
                    ex.update(panel(s, e, lesson_data))
                except (ValueError, OSError, KeyError, TypeError):
                    ex["image_warning"] = "Check the saved images and their source files."
            if is_syllabus_subtopic:
                try:
                    status = exam_lesson.syllabus_dashboard_status(s, e, scan_pdfs=False, shared_reads=shared_reads)
                except (OSError, ValueError, KeyError, TypeError):
                    status = None
                if status is not None:
                    ex["syllabus_lesson"] = status
            self.exam_info[e] = ex
            if draft and form is None and not continue_run:
                self.statuses[e] = {
                    **self.statuses[e],
                    "next_action": "This draft has its own layout, so the form can't open it. "
                                   "Finish the draft in its lesson file, then press Check lesson",
                }
            if continue_run:
                self.statuses[e] = {
                    **self.statuses[e],
                    "display_status": "Ready to continue" if content_wait or workflow_status == "paused"
                    else self.statuses[e]["display_status"],
                    "next_action": "Press Continue to resume its batch" if content_wait or workflow_status == "paused"
                    else "Fix the problem shown, then press Continue",
                }
            self.job_ids[e] = generation.get("id")
            self.reasons[e] = reason
            self.forms[e] = form
            self.movable[e] = untouched and not generation_active and not (workflow_run and not parked)
            self.continue_runs[e] = continue_run
            # Only a video that was actually rendered gets a preview link.
            self.playable[e] = bool(ep and IDENT.fullmatch(e) and media_info(s, e, ep.state)[0])
            self.info[e] = {
                "state": ep, "draft": draft, "lesson_exists": lesson_exists, "lesson_error": lesson_error,
                "template_exists": template_exists, "blockers": blockers, "generation_active": generation_active,
                "workflow_status": workflow_status, "workflow_run": workflow_run, "parked": parked,
                "preview_only": preview_only, "provenance": provenance, "textbook_ready": textbook_ready,
            }
        self.rev = hashlib.sha256(
            self.source + json.dumps([self.rows, self.statuses, self.reasons, self.continue_runs, self.textbooks]).encode()
        ).hexdigest()

    def readiness(self, e: str, *, validate: bool = True) -> str | None:
        """None when the end-to-end run can start this lesson, otherwise one plain reason.

        Cheap checks first; with validate=True a finished lesson is also checked like "vlp script".
        """
        if not IDENT.fullmatch(e) or e not in self.info:
            return f"{e} has an invalid episode ID. Fix the ID in the series file."
        syllabus_status = (self.exam_info.get(e) or {}).get("syllabus_lesson")
        if (
            isinstance(syllabus_status, dict)
            and not syllabus_status.get("can_make_video")
            and syllabus_status.get("video_reason")
        ):
            return f"{e}: {syllabus_status['video_reason']} " + (
                "Add the missing teacher explanations in the teacher template, then rebuild the lesson."
                if syllabus_status.get("lesson_built") else "Press Build syllabus lesson on its row."
            )
        i = self.info[e]
        ep = i["state"]
        if i["workflow_run"]:
            if i["parked"] or i["workflow_status"] == "paused":
                if (
                    i["workflow_status"] == "needs_input"
                    or (ep is not None and ep.state in {"qa_passed", "rendered"})
                ):
                    pass
                else:
                    why = self.reasons.get(e)
                    if why:
                        return f"{e} is paused in batch {i['workflow_run']}: {why} Press Continue to resume its batch."
                    return (
                        f"{e} is waiting in earlier batch {i['workflow_run']}. "
                        "Open Batch History or press Continue on Planner."
                    )
            else:
                return f"{e} is already running in batch {i['workflow_run']}."
        if i["generation_active"]:
            return f"{e} is still being generated. Wait for it to finish."
        if ep is not None and (ep.at_least("approved") or ep.data.get("upload")):
            return explain_code("PROTECTED", e)
        if ep is not None and ep.imported:
            return explain_code("EPISODE_FROZEN", e)
        if ep is not None and ep.state == "qa_passed" and i["provenance"] and not i["preview_only"]:
            try:
                unchanged = Lesson.load(self.series.lesson_path(e)).sha256() == ep.data["hashes"].get("lesson")
            except (OSError, ValueError, KeyError, TypeError):
                unchanged = True
            if unchanged:
                return f"{e} already passed QA with a real voice. It is waiting for your review."
        if i["lesson_error"]:
            return f"The lesson file for {e} cannot be read. Fix the file, then try again."
        if i["draft"]:
            return explain_code("DRAFT", e)
        if e in self.unchanged:
            return (f"Nothing changed since {e} last stopped, so it would stop the same way. "
                    f"{self.unchanged[e]} Fix that first, then try again.").replace("  ", " ")
        if not i["lesson_exists"]:
            if not i["template_exists"] and i["textbook_ready"]:
                return None  # the template is built from the textbook when the run starts
            if not i["template_exists"]:
                return (f"Needs content: {e} has no lesson file and no template file yet. "
                        "Write the lesson or add its template file first.")
            if i["blockers"]:
                return " ".join(message for _, message in i["blockers"])
            return None
        if validate:
            from vlp.pipeline import Pipeline

            try:
                Pipeline(self.series)._validate_script(Lesson.load(self.series.lesson_path(e)))
            except LessonError as exc:
                code, message = explain_generation_error(exc, e)
                if code == "GENERATION_FAILED":
                    detail = " ".join(str(exc).split())[:200]
                    message = f"The lesson file for {e} has a problem: {detail}. Fix the file, then try again."
                return message
            except (OSError, ValueError, KeyError, TypeError):
                return f"The lesson file for {e} cannot be checked. Fix the file, then try again."
        return None

    def check(self, e: str) -> dict[str, Any]:
        """"Check lesson": every problem in plain words, without the terminal."""
        if not IDENT.fullmatch(e) or e not in self.info:
            raise PlanError("Choose a lesson from this planner.")
        i = self.info[e]
        problems: list[str] = []
        notes: list[str] = []
        syllabus_status = (self.exam_info.get(e) or {}).get("syllabus_lesson")
        if isinstance(syllabus_status, dict) and not i["lesson_exists"]:
            if syllabus_status.get("missing_part_labels"):
                problems.append(
                    f"{e} has no lesson yet and is missing: "
                    + ", ".join(syllabus_status["missing_part_labels"])
                    + ". Open Lesson Prep to fill the missing fields, then press Build syllabus lesson."
                )
            else:
                notes.append(f"{e} has no lesson yet. Press Build syllabus lesson on its row.")
        elif not i["lesson_exists"]:
            if not i["template_exists"] and i["textbook_ready"]:
                notes.append(f"{e} has no lesson yet. It will be built from the textbook when you select it "
                             "and press Make videos.")
            elif not i["template_exists"]:
                problems.append(f"{e} has no lesson yet. Choose “I'll write it myself” or "
                                "“Build it from a template file”.")
            else:
                problems += [message for _, message in i["blockers"]]
                if not problems:
                    notes.append(f"The template file for {e} is ready. Build it from the template, "
                                 "or select it and press Make videos.")
        elif i["lesson_error"]:
            problems.append(f"The lesson file for {e} cannot be read.")
        else:
            try:
                return self._check_lesson_file(e, problems, notes)
            except (OSError, ValueError, KeyError, TypeError) as exc:  # LessonError is a ValueError
                problems.append(f"The lesson file for {e} cannot be checked: {' '.join(str(exc).split())[:200]}")
        return {"episode": e, "ok": not problems, "problems": problems, "notes": notes}

    def _check_lesson_file(self, e: str, problems: list[str], notes: list[str]) -> dict[str, Any]:
        s = self.series
        syllabus_status = (self.exam_info.get(e) or {}).get("syllabus_lesson")
        data = json.loads(s.lesson_path(e).read_text(encoding="utf-8"))
        form = form_shape(data)
        if self.info[e]["draft"]:
            if form:
                missing = missing_parts(form_values(data))
                problems += [f"Still empty: {part}." for part in missing]
                if not missing:
                    problems.append("Every part is filled in. Press Save in Finish lesson to finish the draft.")
            else:
                problems.append(explain_code("DRAFT", e) or "")
        elif isinstance(syllabus_status, dict) and syllabus_status.get("lesson_built"):
            if syllabus_status.get("missing_part_labels"):
                problems.append("MISSING teacher explanation: "
                                + ", ".join(syllabus_status["missing_part_labels"])
                                + ". Add it in the teacher template, then press Rebuild syllabus lesson. "
                                "Rendering is blocked.")
            if syllabus_status.get("missing_sources"):
                notes.append("Missing sources: " + ", ".join(syllabus_status["missing_sources"]) + ".")
            if not problems:
                return Plan._check_finished(self, e, s, notes)
        else:
            from vlp.lessons.lesson import validate
            from vlp.pipeline import Pipeline

            pipe = Pipeline(s)
            lesson = Lesson.load(s.lesson_path(e))
            sty = pipe.style_for(lesson)
            errors = validate(lesson, sty.get("speech_rules", {}), sty["voices"], sty, theme=pipe.theme(lesson))
            problems += list(dict.fromkeys(plain_problem(err, form=form) for err in errors))
            if not problems:
                low = (s.style().get("qa") or {}).get("duration_min")
                notes.append("No problems found. Select it and press Make videos.")
                if isinstance(low, (int, float)) and low > 0:
                    notes.append(f"The finished video must last at least {int(low) // 60} min {int(low) % 60} s. "
                                 "The quality check measures this after the video is made; "
                                 "if it is too short, add more explanation.")
        return {"episode": e, "ok": not problems, "problems": problems, "notes": notes}

    def _check_finished(self, e: str, s: Any, notes: list[str]) -> dict[str, Any]:
        problems: list[str] = []
        from vlp.lessons.lesson import validate
        from vlp.pipeline import Pipeline

        pipe = Pipeline(s)
        lesson = Lesson.load(s.lesson_path(e))
        sty = pipe.style_for(lesson)
        errors = validate(lesson, sty.get("speech_rules", {}), sty["voices"], sty, theme=pipe.theme(lesson))
        problems += list(dict.fromkeys(plain_problem(err, form=False) for err in errors))
        if not problems:
            notes.append("No problems found. Select it and press Make videos.")
        return {"episode": e, "ok": not problems, "problems": problems, "notes": notes}

    def _own_run(self, run: str) -> list[Any]:
        if not IDENT.fullmatch(run):
            raise PlanError("Choose a batch from this planner.")
        if not self.db.exists():
            raise PlanError("That batch no longer exists. Refresh the planner.")
        db = WorkflowStore(self.db)
        try:
            row = db.run(run)
            jobs = db.jobs(run)
        except WorkflowError as exc:
            raise PlanError("That batch no longer exists. Refresh the planner.") from exc
        if row["series"] != self.path:
            raise PlanError("That batch belongs to another series. Refresh the planner.")
        return list(jobs)

    def _stale_running(self, run: str, jobs: list[Any]) -> list[str]:
        """Episodes left 'running' whose worker lease is missing or expired (same rule as the batch view)."""
        running = [j["episode"] for j in jobs if j["status"] == "running"]
        if not running:
            return []
        with closing(sqlite3.connect(self.db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            leases = dict(db.execute(
                "SELECT j.episode, l.expires_utc FROM jobs j LEFT JOIN leases l ON l.thread_id=j.thread_id"
                " WHERE j.run_id=?", (run,)
            ).fetchall())
        now = time.time()
        return [e for e in running if leases.get(e) is None or leases[e] <= now]

    def change(self, fields: dict[str, str]) -> str:
        action = fields.get("action")
        # Pause and Continue act on one batch of this series and are checked against it below, so a
        # live-tracking page never has to refresh first. Every other change needs the current queue.
        if self.series.path.read_bytes() != self.source or (
            action not in ("pause", "continue") and fields.get("rev") != self.rev
        ):
            raise ValueError("Queue changed. Refresh and try again.")
        e = fields.get("episode", "").strip()
        if action in ("run_selected", "start"):
            # One button: check every selected lesson, start the ready ones, and say why others wait.
            # LangGraph then runs review, render, QA and preview and stops at "ready for review".
            # Nothing is approved or uploaded here. The older "start" action used to take the first N
            # available lessons in Planner order; it now also starts only the lessons the user selected.
            if "episodes" not in fields:
                raise PlanError("Select lessons in the table first. Only the lessons you select are started.")
            voice = fields.get("voice", "edge" if action == "run_selected" else "silent")
            if voice not in _VOICES:
                raise PlanError("Choose the real voice, or the silent preview.")
            try:
                selected = json.loads(fields.get("episodes", ""))
            except json.JSONDecodeError as exc:
                raise PlanError("Select lessons in the table first.") from exc
            if (
                not isinstance(selected, list) or not 1 <= len(selected) <= 100
                or any(not isinstance(item, str) for item in selected)
                or len(set(selected)) != len(selected)
            ):
                raise PlanError("Select 1 to 100 lessons in the table first.")
            unknown = [item for item in selected if item not in self.topics]
            if unknown:
                raise PlanError("Some selected lessons are not in this series. Refresh the planner.")
            chosen = set(selected)
            ready: list[str] = []
            self.skipped = []
            for episode in self.ids:
                if episode not in chosen:
                    continue
                reason = self.readiness(episode)
                if reason is None:
                    ready.append(episode)
                else:
                    self.skipped.append({"episode": episode, "reason": reason})
            if not ready:
                raise PlanError("Nothing was started. " + " ".join(item["reason"] for item in self.skipped))
            if voice == "edge":
                from vlp.audio.voice_presets import get_voice_preset, missing_voice_key

                preset = get_voice_preset(self.series.voice_preset)
                if preset and preset["provider"] in ("google", "gemini", "grok"):
                    voice = preset["provider"]
                    missing = missing_voice_key(voice)
                    if missing:
                        raise PlanError(f"Set {missing} in .env and restart VLP.")
            return WorkflowStore(self.db).start(self.path, ready, config={"tts": voice})
        if action == "check_lesson":
            self.result = self.check(e)
            return ""
        if action in ("save_lesson", "move_draft", "import_workspace"):
            if not IDENT.fullmatch(e) or e not in self.info:
                raise PlanError("Choose a lesson from this planner.")
            info: dict[str, Any] = self.info[e]
            if info["generation_active"] or (info["workflow_run"] and not info["parked"]):
                raise PlanError(f"{e} is being worked on. Wait for it to finish, or pause its batch.")
            ep = info["state"]
            if ep is not None and (ep.at_least("approved") or ep.data.get("upload") or ep.imported):
                raise PlanError(explain_code("PROTECTED", e) or "")
            try:
                if action == "import_workspace":
                    from vlp.dashboard.workspace import import_workspace

                    if not self.can_import(e):
                        raise PlanError("Choose an empty episode outside an active batch.")
                    import_workspace(self.series, e, fields.get("lesson", ""), fields.get("figures", "{}"))
                    self.result = {"episode": e, "message": f"Imported {e}. Check lesson, then choose a voice and Make videos."}
                    return ""
                if action == "move_draft":
                    backup = move_draft_aside(self.series, e)
                    self.result = {"episode": e, "moved": backup, "message": (
                        f"The empty draft of {e} was moved aside to {backup} in the series output folder. "
                        + ("You can now build it from the template file." if info["template_exists"]
                           else "It can now be built from the textbook automatically."
                           if info["textbook_ready"] or _series_has_textbook(self.series)
                           else "")
                        + (" Press Continue to resume its batch." if info["parked"]
                           else " Select it and press Make videos."))}
                    return ""
                try:
                    raw = json.loads(fields.get("lesson", ""))
                except json.JSONDecodeError as exc:
                    raise PlanError("The lesson form is invalid. Reload the Planner and try again.") from exc
                saved = save_form(self.series, e, raw)
            except FormError as exc:
                raise PlanError(str(exc)) from exc
            if saved["finished"]:
                message = f"{e} is finished. Press Check lesson, then Make videos"
                message += " (or Continue, if it is waiting in a batch)." if info["parked"] else "."
            else:
                message = f"Saved. {e} is still a draft until every part is filled in."
            self.result = {"episode": e, **saved, "message": message}
            return ""
        if action == "continue":
            run = fields.get("run", "").strip()
            jobs = self._own_run(run)
            waiting = [j for j in jobs if j["status"] in ("needs_input", "paused", "retry_wait")]
            # A lesson stuck "running" after its worker died has an expired lease; the resumed
            # worker re-claims it, so it counts as something to continue.
            stale = self._stale_running(run, jobs)
            if not waiting and not stale:
                raise PlanError("This batch has nothing waiting to continue.")
            # Resume redoes only lessons whose inputs changed since they stopped. Paused lessons continue.
            redo, unchanged = resume_selection(self.series, jobs)
            blocked: list[str] = []
            self.skipped = []
            for job in waiting:
                episode = job["episode"]
                job_info = self.info.get(episode)
                reason = ""
                buildable = job_info is not None and not job_info["lesson_exists"] and not job_info["blockers"] and bool(
                    job_info["template_exists"] or job_info["textbook_ready"]
                )
                if job["status"] == "needs_input" and job["error_code"] in _CONTENT_CODES and not buildable and (
                    job_info is None or not job_info["lesson_exists"] or job_info["draft"]
                    or job_info["lesson_error"]
                ):
                    reason = explain_code(job["error_code"], episode) or episode
                elif episode in unchanged and not (
                    buildable and job["status"] == "needs_input" and job["error_code"] in _CONTENT_CODES
                ):
                    reason = (f"Nothing changed since {episode} stopped, so it was left waiting. "
                              + (workflow_reason(job["error_code"], episode, self.series) or ""))
                if reason:
                    blocked.append(reason.strip())
                    self.skipped.append({"episode": episode, "reason": reason.strip()})
                    if episode in redo:
                        redo.remove(episode)
                elif buildable and episode not in redo and job["status"] == "needs_input":
                    # Removing the draft deletes the file, so its time stamp cannot show the change.
                    redo.append(episode)
            if len(blocked) == len(waiting) and not stale:
                raise PlanError("Nothing can continue yet. " + " ".join(blocked))
            # Nothing held back means every stopped lesson is redone, which the plain resume command does.
            self.redo = redo if self.skipped else None
            return run
        if action == "pause":
            run = fields.get("run", "").strip()
            self._own_run(run)
            WorkflowStore(self.db).control(run, pause=True)
            return ""
        if action in ("up", "down") and e in self.ids:
            i = self.ids.index(e)
            j = i + (1 if action == "down" else -1)
            if 0 <= j < len(self.ids):
                self.ids[i], self.ids[j] = self.ids[j], self.ids[i]
                atomic_write_json(self.order, self.ids)
        elif action == "add":
            topic = fields.get("topic", "").strip()
            if (not IDENT.fullmatch(e) or e.casefold() in self.reserved or not 0 < len(topic) <= 200
                    or not topic.isprintable()):
                raise ValueError("Use a unique episode ID and a short topic.")
            record = {"id": e, "topic": topic, "lesson": f"content/lessons/{self.series.name}/{e}.json"}
            self._append_records([record])
        elif action == "edit_topic":
            self._edit_topic(e, fields.get("topic", ""))
        elif action == "add_many":
            topics = [topic.strip() for topic in fields.get("topics", "").splitlines() if topic.strip()]
            mode = fields.get("mode", "bulk")
            prefix = fields.get("prefix", self.suggested_prefix).strip()
            if not topics or (mode == "single" and len(topics) != 1) or mode not in {"single", "bulk"}:
                raise ValueError("Single mode needs one topic; bulk mode needs at least one topic.")
            if len(topics) > 32 or any(len(topic) > 200 or not topic.isprintable() for topic in topics):
                raise ValueError("Add at most 32 topics, each no longer than 200 printable characters.")
            mint_episode_ids(prefix, len(topics), set(self.reserved))
            try:
                ids = json.loads(fields.get("ids", ""))
            except json.JSONDecodeError as exc:
                raise ValueError("Episode ID preview is invalid. Refresh and try again.") from exc
            if (
                not isinstance(ids, list) or len(ids) != len(topics)
                or any(not isinstance(episode_id, str) or not IDENT.fullmatch(episode_id) for episode_id in ids)
            ):
                raise ValueError("Episode ID preview does not match the topic list.")
            if len({episode_id.casefold() for episode_id in ids}) != len(ids) or any(
                episode_id.casefold() in self.reserved for episode_id in ids
            ):
                raise ValueError("Episode IDs must be unique and unused.")
            if any(not episode_id.casefold().startswith(prefix.casefold()) for episode_id in ids):
                raise ValueError("Episode IDs must match the selected prefix.")
            records = [
                {"id": episode_id, "topic": topic,
                 "lesson": f"content/lessons/{self.series.name}/{episode_id}.json"}
                for episode_id, topic in zip(ids, topics, strict=True)
            ]
            self._append_records(records)
        elif action == "add_chapters":
            # Lessons ticked in "Lessons from the textbook". Titles and pages are read again from the book.
            from vlp.dashboard.series_setup import SetupError, chapter_records

            try:
                refs = json.loads(fields.get("chapters", ""))
                picked = chapter_records(self.series, refs)
            except (json.JSONDecodeError, SetupError) as exc:
                raise PlanError(str(exc) if isinstance(exc, SetupError) else "Tick at least one lesson.") from exc
            known_topics = {" ".join(topic.split()).casefold() for topic in self.topics.values()}
            picked = [item for item in picked if " ".join(item["topic"].split()).casefold() not in known_topics]
            if not picked:
                raise PlanError("Those lessons are already in this series.")
            prefix = self.suggested_prefix
            reserved = set(self.reserved)
            new_ids: list[str] = []
            while len(new_ids) < len(picked):
                new_ids += mint_episode_ids(prefix, min(32, len(picked) - len(new_ids)), reserved)
            chapter_rows = [
                {"id": episode_id, "topic": item["topic"],
                 "lesson": f"content/lessons/{self.series.name}/{episode_id}.json", "textbook": item["textbook"]}
                for episode_id, item in zip(new_ids, picked, strict=True)
            ]
            self._append_records(chapter_rows)
            self.result = {"message": f"Added {len(chapter_rows)} lesson{'s' if len(chapter_rows) != 1 else ''} "
                                      "from the textbook."}
        elif action == "sync_syllabus":
            from vlp.dashboard.series_setup import sync_series_syllabus_episodes

            notes = sync_series_syllabus_episodes(Project(self.project_root), self.key)
            self.result = {
                "message": " ".join(notes) if notes else "All official syllabus lessons are already up to date.",
                "notes": notes,
            }
        else:
            raise ValueError("Invalid queue action.")
        return ""

    def topic_locked(self, e: str) -> str | None:
        """Why this lesson's topic cannot be edited now, or None."""
        info = self.info.get(e)
        if info is None or not IDENT.fullmatch(e):
            return "Choose a lesson from this planner."
        if info["generation_active"] or (info["workflow_run"] and not info["parked"]
                                         and info["workflow_status"] != "paused"):
            return f"{e} is being worked on. Wait for it to finish, or pause its batch."
        ep = info["state"]
        if ep is not None and (ep.at_least("approved") or ep.data.get("upload") or ep.imported):
            return explain_code("PROTECTED", e)
        return None

    def _edit_topic(self, e: str, raw: str) -> None:
        # Change only this lesson's topic text. Preserve comments, quoting and unrelated YAML.
        locked = self.topic_locked(e)
        if locked:
            raise PlanError(locked)
        topic = " ".join(raw.split())
        if not 0 < len(topic) <= 200 or not topic.isprintable():
            raise PlanError("Write a topic of 1 to 200 characters on one line.")
        if topic == self.topics[e]:
            self.result = {"episode": e, "message": f"The topic of {e} is unchanged."}
            return
        text = self.source.decode("utf-8")
        root = yaml.compose(text)
        node = None
        if isinstance(root, yaml.MappingNode):
            episodes = next((v for k, v in root.value if k.value == "episodes"), None)
            for item in episodes.value if isinstance(episodes, yaml.SequenceNode) else []:
                if not isinstance(item, yaml.MappingNode):
                    continue
                values = {k.value: v for k, v in item.value if isinstance(k, yaml.ScalarNode)}
                if isinstance(values.get("id"), yaml.ScalarNode) and values["id"].value == e:
                    node = values.get("topic")
                    break
        if not isinstance(node, yaml.ScalarNode):
            raise PlanError(f"The topic of {e} can't be changed here because of how the series file is written. "
                            "Change it in the series file.")
        updated = text[:node.start_mark.index] + json.dumps(topic, ensure_ascii=False) + text[node.end_mark.index:]
        expected = {**self.series.data, "episodes": [
            {**item, "topic": topic} if str(item.get("id")) == e else item for item in self.series.data["episodes"]
        ]}
        try:
            same = yaml.safe_load(updated) == expected
        except yaml.YAMLError:
            same = False
        if not same:
            raise PlanError(f"The topic of {e} can't be changed here because of how the series file is written. "
                            "Change it in the series file.")
        atomic_write_bytes(self.series.path, updated.encode())
        record_topic_edit(self.series, e, time.time())
        note = ""
        if self.info[e]["lesson_exists"]:
            note = " The lesson file is not changed; edit its title with Finish lesson if needed."
        self.result = {"episode": e, "topic": topic, "message": f"Topic of {e} saved.{note}"}

    def _append_records(self, records: list[dict[str, Any]]) -> None:
        # Insert only new items. Preserve comments, quoting and unrelated YAML.
        text = self.source.decode("utf-8")
        root = yaml.compose(text)
        assert isinstance(root, yaml.MappingNode)
        node = next(v for k, v in root.value if k.value == "episodes")
        items = [json.dumps(record, ensure_ascii=False) for record in records]
        if node.flow_style:
            pos = node.end_mark.index - 1
            insert = (", " if self.ids else "") + ", ".join(items)
        else:
            pos = node.end_mark.index - node.end_mark.column
            if node.end_mark.index == len(text):
                pos = len(text)
            nl = "\r\n" if "\r\n" in text else "\n"
            insert = "".join(
                ("" if text[:pos].endswith(nl) or text[:pos].endswith("\n") else nl)
                + " " * node.start_mark.column + "- " + item + nl
                for item in items
            )
        updated = text[:pos] + insert + text[pos:]
        expected = {**self.series.data, "episodes": [*self.series.data["episodes"], *records]}
        if yaml.safe_load(updated) != expected:
            raise ValueError("Unsupported YAML layout. Add the lesson manually.")
        atomic_write_bytes(self.series.path, updated.encode())

    def _textbook_row(self, e: str) -> dict[str, Any] | None:
        """What the textbook step did for this lesson, for its card (None when it never ran)."""
        try:
            status = textbook_lesson.read_status(self.series, e)
            if not status:
                return None
            has_text = textbook_lesson.source_text_path(self.series, e).is_file()
        except (OSError, ValueError):
            return None
        return {
            "step": status.get("step"), "label": status.get("label"), "chapter": status.get("chapter"),
            "pages": status.get("pages"), "book": status.get("book"), "message": status.get("message"),
            "has_text": has_text,
            "exam_profile": status.get("exam_profile"),
            "quality_status": status.get("quality_status"),
            "warnings": status.get("warnings"),
            "slide_count": status.get("slide_count"),
            "mcq_count": status.get("mcq_count"),
            "estimated_seconds": status.get("estimated_seconds"),
            "duration_note": status.get("duration_note"),
        }

    def can_import(self, episode: str) -> bool:
        info = self.info[episode]
        ep = info["state"]
        return bool(not (info["lesson_exists"] or info["generation_active"] or info["workflow_run"])
                    and (ep is None or (ep.state == "planned" and not ep.imported and not ep.data.get("upload"))))

    def _limit_syllabus_video_button(self, e: str, row: dict[str, Any]) -> None:
        """A syllabus card offers Make video only when a run can really start this lesson.

        The syllabus status alone knows about the lesson file, missing explanations and approval.
        It does not know that the video is already built and waiting for approval, running in a
        batch, or otherwise refused by readiness, so the card used to offer a button that the
        run then rejected.
        """
        info = row.get("syllabus_lesson")
        if not isinstance(info, dict) or row.get("can_run") or not info.get("can_make_video"):
            return
        reason = self.readiness(e, validate=False) or ""
        for prefix in (f"{e}: ", f"{e} "):
            if reason.startswith(prefix):
                reason = reason[len(prefix):]
                break
        reason = reason.strip()
        if reason:
            reason = reason[0].upper() + reason[1:]
        else:
            status = str(row.get("display_status") or row.get("status") or "").strip()
            reason = (f"A new video cannot start now. Current status: {status}." if status
                      else "A new video cannot start for this lesson right now.")
        # Copy so the stored syllabus status that readiness() reads stays unchanged.
        row["syllabus_lesson"] = {**info, "can_make_video": False, "video_reason": reason}

    def snapshot(self, page: PlannerPage | None = None) -> dict:
        rows = []
        for i, e in enumerate(self.ids):
            label, run = self.rows[e]
            rows.append({
                "position": i + 1,
                "episode": e,
                "topic": self.topics[e],
                "status": label,
                **self.statuses[e],
                "job_id": self.job_ids[e],
                "reason": self.reasons[e],
                "run_id": run or None,
                "continue_run": self.continue_runs[e],
                "can_run": self.readiness(e, validate=False) is None,
                "form": self.forms[e],
                "can_move_draft": self.movable[e],
                "can_import_workspace": self.can_import(e),
                "lesson_exists": bool(self.info[e]["lesson_exists"]),
                "silent_preview": self.info[e]["preview_only"],
                "can_edit_topic": self.topic_locked(e) is None,
                "preview": self.playable[e],
                "can_move_up": i > 0,
                "can_move_down": i + 1 < len(self.ids),
                "textbook": self.textbooks[e],
                **self.exam_info.get(e, {}),
            })
            self._limit_syllabus_video_button(e, rows[-1])
        series_catalog: list[dict[str, Any]] = []
        folder = self.project_root / "content/series"
        for key in self.keys:
            if key == self.key:
                series_catalog.append(_series_hierarchy(key, self.series.data, active=True))
                continue
            try:
                raw = load_yaml_cached(folder / f"{key}.yaml")
                parsed = raw if isinstance(raw, dict) else None
            except (OSError, yaml.YAMLError, ValueError, TypeError):
                parsed = None
            series_catalog.append(_series_hierarchy(key, parsed))
        recent = list(dict.fromkeys(run for _, _, run in reversed(self.runs)))[:5]
        textbook_available = bool(textbook_lesson.has_textbook(self.series))
        grouped_videos = _group_videos_by_syllabus_hierarchy(self.series, rows, self.syllabus)
        return {
            "series": self.key,
            "series_options": self.keys,
            "series_catalog": series_catalog,
            "series_theme": self.series.data.get("theme"),
            "syllabus": self.syllabus,
            "syllabus_error": self.syllabus_error,
            "grouped_videos": grouped_videos,
            "source_files": grouped_videos["source_files"],
            "default_missing_template": (
                {
                    "path": exam_lesson._default_template_label(self.series),
                    "content": exam_lesson.load_default_template(self.series),
                }
                if any(isinstance(x.get("syllabus_lesson"), dict) for x in self.exam_info.values()) else None
            ),
            "revision": self.rev,
            "suggested_prefix": self.suggested_prefix,
            "suggested_ids": mint_episode_ids(self.suggested_prefix, 32, set(self.reserved)),
            "reserved_ids": sorted(self.reserved_ids, key=str.casefold),
            "source_readiness": self.source_readiness,
            "available_count": len(self.ready),
            "total_count": len(self.ids),
            "textbook_available": textbook_available,
            "has_textbook": textbook_available,
            **(page.project(rows) if page else {"rows": rows}),
            "recent_runs": recent,
        }
