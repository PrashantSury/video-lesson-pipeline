"""Dashboard Teacher-Review Workspace service for Milestone 1 Step G.

Provides the guided flow:
  Select exam -> Select subject -> Select syllabus objective ->
  Prepare content -> Review missing content -> Build lesson -> Make video

Integrates directly with vlp.lesson_prep when available (after merging
feat/m1-source-prep-core or when injected in tests), and falls back cleanly
to a deterministic, read-safe local-file implementation so this branch passes
ruff, mypy, and tests independently before merge.

Hard rules:
- Zero AI-generated explanations or fabricated answers; missing content stays MISSING.
- Approve, signoff, and upload remain terminal-only human gates and stay disabled.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from vlp.config import ConfigError, Project, Series
from vlp.dashboard.planner import _series_hierarchy
from vlp.dashboard.snapshot import IDENT
from vlp.lessons import exam_lesson
from vlp.manifest import StateStore

FIELD_STATUSES: tuple[str, ...] = (
    "SOURCE_EXTRACTED",
    "VERIFIED",
    "DETERMINISTICALLY_PREPARED",
    "TEACHER_SUPPLIED",
    "TEACHER_REVIEWED",
    "NEEDS_REVIEW",
    "MISSING",
    "CONFLICTING",
    "NOT_APPLICABLE",
)

BLOCKING_FIELD_STATUSES: frozenset[str] = frozenset({"MISSING", "CONFLICTING"})

READY_FIELD_STATUSES: frozenset[str] = frozenset(
    {
        "SOURCE_EXTRACTED",
        "VERIFIED",
        "DETERMINISTICALLY_PREPARED",
        "TEACHER_SUPPLIED",
        "TEACHER_REVIEWED",
        "NOT_APPLICABLE",
    }
)

FIELD_STATUS_META: dict[str, dict[str, str]] = {
    "SOURCE_EXTRACTED": {"label": "From official source", "tone": "info"},
    "VERIFIED": {"label": "Verified", "tone": "success"},
    "DETERMINISTICALLY_PREPARED": {"label": "Prepared from sources", "tone": "info"},
    "TEACHER_SUPPLIED": {"label": "Teacher written", "tone": "success"},
    "TEACHER_REVIEWED": {"label": "Teacher reviewed", "tone": "success"},
    "NEEDS_REVIEW": {"label": "Needs teacher review", "tone": "warning"},
    "MISSING": {"label": "Missing", "tone": "danger"},
    "CONFLICTING": {"label": "Conflicting source", "tone": "danger"},
    "NOT_APPLICABLE": {"label": "Not required", "tone": "muted"},
}

GUIDED_STEPS: tuple[dict[str, str], ...] = (
    {"id": "select_exam", "label": "Select exam"},
    {"id": "select_subject", "label": "Select subject"},
    {"id": "select_objective", "label": "Select syllabus objective"},
    {"id": "prepare_content", "label": "Prepare content"},
    {"id": "review_missing", "label": "Review missing content"},
    {"id": "build_lesson", "label": "Build lesson"},
    {"id": "make_video", "label": "Make video"},
)

PROTECTED_STATES: frozenset[str] = frozenset({"approved", "uploaded", "published"})


class PrepWorkspaceError(ValueError):
    """Structured error raised by prep workspace operations."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@runtime_checkable
class LessonPrepBackend(Protocol):
    """Contract exposed by vlp.lesson_prep."""

    def prepare_objective(
        self, series: Series, episode_id: str, *, force: bool = False
    ) -> dict[str, Any]: ...

    def load_prepared_objective(self, series: Series, episode_id: str) -> dict[str, Any]: ...

    def save_teacher_field_edits(
        self,
        series: Series,
        episode_id: str,
        edits: dict[str, Any],
        *,
        reviewer: str = "teacher",
        save_to_bank: bool = False,
    ) -> dict[str, Any]: ...

    def prepare_series_bulk(
        self, series: Series, *, force: bool = False, resume: bool = True
    ) -> dict[str, Any]: ...


def human_gate_flags() -> dict[str, Any]:
    """Terminal-only human gate flags enforced across every prep workspace response."""
    return {
        "approve_enabled": False,
        "signoff_enabled": False,
        "upload_enabled": False,
        "human_gate_note": (
            "Signoff, approve, and upload are terminal-only human gates and remain disabled here."
        ),
    }


def resolve_lesson_prep_backend() -> Any | None:
    """Return vlp.lesson_prep if installed/merged, otherwise None."""
    try:
        module = importlib.import_module("vlp.lessons.lesson_prep")
    except ModuleNotFoundError as exc:
        if exc.name in {"vlp.lessons.lesson_prep", "lesson_prep"}:
            return None
        raise
    required = (
        "prepare_objective",
        "load_prepared_objective",
        "save_teacher_field_edits",
        "prepare_series_bulk",
    )
    if all(callable(getattr(module, attr, None)) for attr in required):
        return module
    return None


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        tmp_path.replace(path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _is_missing_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip().upper() == "MISSING"
    if isinstance(value, list):
        return len(value) == 0 or all(_is_missing_value(item) for item in value)
    if isinstance(value, dict):
        return len(value) == 0 or all(_is_missing_value(item) for item in value.values())
    return False


def _resolve_series_and_episode(
    project: Project, series_key: str, episode_id: str
) -> tuple[Series, dict[str, Any]]:
    key = series_key.strip()
    ep_id = episode_id.strip()
    if not key or not IDENT.fullmatch(key):
        raise PrepWorkspaceError("Choose a valid series.", status=400)
    if not ep_id or not IDENT.fullmatch(ep_id):
        raise PrepWorkspaceError("Choose a valid syllabus objective.", status=400)
    try:
        series = project.series(key)
    except (ConfigError, OSError, ValueError) as exc:
        raise PrepWorkspaceError(f"Series '{key}' was not found.", status=404) from exc
    try:
        episode = series.episode(ep_id)
    except (ConfigError, KeyError, ValueError) as exc:
        raise PrepWorkspaceError(
            f"Objective '{ep_id}' was not found in series '{key}'.", status=404
        ) from exc
    return series, episode


def _fallback_template_path(series: Series, episode_id: str) -> Path:
    existing = exam_lesson.teacher_template_path(series, episode_id)
    if existing is not None:
        return existing
    return series.subject_dir / "templates" / f"{episode_id}.syllabus-lesson.json"


def _fallback_state_path(series: Series, episode_id: str) -> Path:
    return series.subject_dir / "templates" / ".prep-state" / f"{episode_id}.json"


def _fallback_bank_path(series: Series, episode_id: str) -> Path:
    return series.subject_dir / "teaching_bank" / f"{episode_id}.json"


def _load_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _scan_series_sources(series: Series) -> list[dict[str, Any]]:
    """Inspect real source files under the series subject directory (read-only)."""
    sources: list[dict[str, Any]] = []
    subject_dir = series.subject_dir
    source_groups = (
        ("syllabus", "Syllabus", subject_dir / "syllabus"),
        ("textbook", "Textbook", subject_dir / "textbooks"),
        ("pyq", "Past Exam Papers", subject_dir / "pyqs"),
        ("answer_key", "Official Answer Keys", subject_dir / "answer-keys"),
        ("notes", "Teacher Notes", subject_dir / "notes"),
        ("practice", "Practice Papers", subject_dir / "practice"),
    )
    for kind, label, folder in source_groups:
        files: list[str] = []
        if folder.is_dir():
            files = sorted(
                p.name
                for p in folder.iterdir()
                if p.is_file() and not p.name.startswith(".") and not p.is_symlink()
            )
        sources.append(
            {
                "kind": kind,
                "label": label,
                "status": "AVAILABLE" if files else "MISSING",
                "verified": False,
                "status_label": "Available" if files else "Missing",
                "files": files,
                "count": len(files),
            }
        )
    return sources


def _normalize_template_structure(raw: Mapping[str, Any], topic_title: str) -> dict[str, Any]:
    template: dict[str, Any] = json.loads(json.dumps(dict(raw), ensure_ascii=False)) if raw else {}
    for section in ("concept", "examples", "common_mistake"):
        sec = template.get(section)
        if not isinstance(sec, dict):
            sec = {}
            template[section] = sec
        if section == "concept":
            sec.setdefault("heading", topic_title)
            sec.setdefault("explanation", "MISSING")
        elif section == "examples":
            sec.setdefault("items", [])
            sec.setdefault("explanation", "MISSING")
        elif section == "common_mistake":
            sec.setdefault("explanation", "MISSING")
    mcqs = template.get("mcqs")
    if not isinstance(mcqs, list):
        template["mcqs"] = []
    return template


def _evaluate_fallback_statuses(
    template: Mapping[str, Any],
    saved_statuses: Mapping[str, str],
) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute honest field statuses, missing report, and mapped questions without inventing data."""
    field_statuses: dict[str, str] = {}
    missing_report: list[dict[str, Any]] = []
    mapped_questions: list[dict[str, Any]] = []

    def classify(field_key: str, value: Any, label: str) -> None:
        recorded = saved_statuses.get(field_key)
        if _is_missing_value(value):
            status = "MISSING"
        elif recorded in FIELD_STATUSES and recorded != "MISSING":
            status = recorded
        else:
            status = "TEACHER_SUPPLIED"
        field_statuses[field_key] = status
        if status in BLOCKING_FIELD_STATUSES:
            missing_report.append(
                {
                    "field": field_key,
                    "label": label,
                    "status": status,
                    "reason": (
                        f"{label} is missing. Add teacher-written content before building the video."
                        if status == "MISSING"
                        else f"{label} needs review ({status})."
                    ),
                }
            )

    raw_concept = template.get("concept")
    concept: dict[str, Any] = raw_concept if isinstance(raw_concept, dict) else {}
    raw_examples = template.get("examples")
    examples: dict[str, Any] = raw_examples if isinstance(raw_examples, dict) else {}
    raw_mistake = template.get("common_mistake")
    mistake: dict[str, Any] = raw_mistake if isinstance(raw_mistake, dict) else {}

    classify("concept.explanation", concept.get("explanation"), "Concept explanation")
    classify("examples.items", examples.get("items"), "Worked examples")
    classify("examples.explanation", examples.get("explanation"), "Examples explanation")
    classify("common_mistake.explanation", mistake.get("explanation"), "Common mistake explanation")

    raw_mcqs = template.get("mcqs")
    mcqs: list[Any] = raw_mcqs if isinstance(raw_mcqs, list) else []
    if not mcqs:
        field_statuses["mcqs"] = "MISSING"
        missing_report.append(
            {
                "field": "mcqs",
                "label": "Practice / Past Exam Questions",
                "status": "MISSING",
                "reason": "No mapped past-exam or teacher-verified questions are present yet.",
            }
        )
    else:
        for idx, item in enumerate(mcqs, start=1):
            if not isinstance(item, dict):
                continue
            prefix = f"mcqs[{idx}]"
            classify(f"{prefix}.q", item.get("q"), f"Question {idx} text")
            classify(f"{prefix}.options", item.get("options"), f"Question {idx} options")
            ans_val = item.get("answer")
            ans_status = saved_statuses.get(f"{prefix}.answer")
            if _is_missing_value(ans_val):
                field_statuses[f"{prefix}.answer"] = "MISSING"
                missing_report.append(
                    {
                        "field": f"{prefix}.answer",
                        "label": f"Question {idx} verified answer",
                        "status": "MISSING",
                        "reason": f"Question {idx} does not have a verified answer key yet.",
                    }
                )
            elif ans_status in FIELD_STATUSES and ans_status != "MISSING":
                field_statuses[f"{prefix}.answer"] = ans_status
            else:
                field_statuses[f"{prefix}.answer"] = "VERIFIED"
            classify(f"{prefix}.method", item.get("method"), f"Question {idx} solving method")
            classify(
                f"{prefix}.why_right",
                item.get("why_right"),
                f"Question {idx} why the answer is right",
            )
            why_wrong = item.get("why_wrong")
            classify(
                f"{prefix}.why_wrong",
                why_wrong,
                f"Question {idx} why other options are wrong",
            )
            mapped_questions.append(
                {
                    "index": idx,
                    "question": item.get("q", ""),
                    "options": item.get("options", []),
                    "answer": ans_val,
                    "answer_status": field_statuses[f"{prefix}.answer"],
                    "paper_ref": item.get("paper_ref", ""),
                    "method": item.get("method", ""),
                    "why_right": item.get("why_right", ""),
                    "why_wrong": why_wrong if isinstance(why_wrong, dict) else {},
                }
            )

    return field_statuses, missing_report, mapped_questions


def _fallback_load_or_prepare(
    series: Series, episode_id: str, *, force: bool = False, mark_prepared: bool = False
) -> dict[str, Any]:
    episode = series.episode(episode_id)
    subtopic = exam_lesson.syllabus_subtopic_episode(series, episode_id) or {}
    objective_id = str(
        subtopic.get("subtopic_id")
        or episode.get("syllabus_subtopic_id")
        or episode.get("objective_id")
        or episode_id
    )
    topic_title = str(
        subtopic.get("title") or episode.get("topic") or episode.get("title") or episode_id
    )

    tpl_path = _fallback_template_path(series, episode_id)
    raw_tpl = _load_json_dict(tpl_path)
    default_tpl = exam_lesson.load_default_template(series)
    merged_tpl, _ = exam_lesson.apply_default_template(raw_tpl, default_tpl)
    template = _normalize_template_structure(merged_tpl, topic_title)

    state_path = _fallback_state_path(series, episode_id)
    state = _load_json_dict(state_path)
    saved_statuses_raw = state.get("field_statuses")
    saved_statuses: dict[str, str] = (
        {str(k): str(v) for k, v in saved_statuses_raw.items()}
        if isinstance(saved_statuses_raw, dict)
        else {}
    )

    sources = _scan_series_sources(series)
    field_statuses, missing_report, mapped_questions = _evaluate_fallback_statuses(
        template, saved_statuses
    )

    has_blocking = any(st in BLOCKING_FIELD_STATUSES for st in field_statuses.values())
    render_eligible = not has_blocking and len(missing_report) == 0
    if render_eligible:
        review_status = "ready"
    elif any(st == "CONFLICTING" for st in field_statuses.values()):
        review_status = "conflicting"
    elif any(st == "MISSING" for st in field_statuses.values()):
        review_status = "missing_content"
    else:
        review_status = "needs_review"

    provenance: dict[str, Any] = {
        "backend": "fallback",
        "template_path": str(tpl_path),
        "template_exists": tpl_path.is_file(),
        "prepared_at_utc": _utc_now() if mark_prepared else state.get("prepared_at_utc"),
        "force": force,
    }
    if mark_prepared:
        state_payload = {
            "episode_id": episode_id,
            "objective_id": objective_id,
            "prepared_at_utc": provenance["prepared_at_utc"],
            "field_statuses": field_statuses,
            "review_status": review_status,
            "render_eligible": render_eligible,
        }
        _atomic_write_json(state_path, state_payload)

    return {
        "episode_id": episode_id,
        "objective_id": objective_id,
        "template": template,
        "field_statuses": field_statuses,
        "missing_report": missing_report,
        "sources": sources,
        "mapped_questions": mapped_questions,
        "render_eligible": render_eligible,
        "review_status": review_status,
        "provenance": provenance,
    }


def _apply_dotted_edit(template: dict[str, Any], field_path: str, value: Any) -> None:
    """Apply one field edit like concept.explanation, dialogue, or mcqs[1].method."""
    parts = [part for part in field_path.split(".") if part]
    if not parts:
        raise PrepWorkspaceError("Field name cannot be empty.", status=400)
    if len(parts) == 1 and parts[0] in _TOP_LEVEL_SOURCE_FIELDS:
        template[parts[0]] = value
        return
    if parts[0] in {"concept", "examples", "common_mistake"} and len(parts) == 2:
        section = template.setdefault(parts[0], {})
        if not isinstance(section, dict):
            section = {}
            template[parts[0]] = section
        key = parts[1]
        if parts[0] == "examples" and key == "items" and isinstance(value, str):
            section[key] = [line.strip() for line in value.splitlines() if line.strip()]
        else:
            section[key] = value
        return
    if parts[0].startswith("mcqs[") and parts[0].endswith("]") and len(parts) >= 2:
        index_str = parts[0][5:-1]
        if not index_str.isdigit() or int(index_str) < 1:
            raise PrepWorkspaceError(f"Invalid question index in '{field_path}'.", status=400)
        idx = int(index_str) - 1
        mcqs = template.setdefault("mcqs", [])
        if not isinstance(mcqs, list):
            mcqs = []
            template["mcqs"] = mcqs
        while len(mcqs) <= idx:
            mcqs.append({})
        mcq = mcqs[idx]
        if not isinstance(mcq, dict):
            mcq = {}
            mcqs[idx] = mcq
        if parts[1] == "why_wrong" and len(parts) == 3:
            ww = mcq.setdefault("why_wrong", {})
            if not isinstance(ww, dict):
                ww = {}
                mcq["why_wrong"] = ww
            ww[parts[2]] = value
        elif parts[1] == "options" and isinstance(value, str):
            mcq["options"] = [line.strip() for line in value.splitlines() if line.strip()]
        else:
            mcq[parts[1]] = value
        return
    raise PrepWorkspaceError(f"Unsupported field path '{field_path}'.", status=400)


def _fallback_save_teacher_edits(
    series: Series,
    episode_id: str,
    edits: Mapping[str, Any],
    *,
    reviewer: str = "teacher",
    save_to_bank: bool = False,
) -> dict[str, Any]:
    current = _fallback_load_or_prepare(series, episode_id)
    template = dict(current["template"])
    state_path = _fallback_state_path(series, episode_id)
    state = _load_json_dict(state_path)
    saved_statuses_raw = state.get("field_statuses")
    saved_statuses: dict[str, str] = (
        {str(k): str(v) for k, v in saved_statuses_raw.items()}
        if isinstance(saved_statuses_raw, dict)
        else dict(current["field_statuses"])
    )

    for field_path, val in edits.items():
        _apply_dotted_edit(template, field_path, val)
        saved_statuses[field_path] = "MISSING" if _is_missing_value(val) else "TEACHER_SUPPLIED"

    tpl_path = _fallback_template_path(series, episode_id)
    _atomic_write_json(tpl_path, template)

    field_statuses, missing_report, mapped_questions = _evaluate_fallback_statuses(
        template, saved_statuses
    )
    render_eligible = not any(st in BLOCKING_FIELD_STATUSES for st in field_statuses.values())
    review_status = "ready" if render_eligible else "missing_content"

    state_payload: dict[str, Any] = {
        "episode_id": episode_id,
        "objective_id": current["objective_id"],
        "prepared_at_utc": state.get("prepared_at_utc") or _utc_now(),
        "last_edited_utc": _utc_now(),
        "reviewer": reviewer,
        "field_statuses": field_statuses,
        "review_status": review_status,
        "render_eligible": render_eligible,
    }
    _atomic_write_json(state_path, state_payload)

    bank_path: str | None = None
    if save_to_bank:
        bpath = _fallback_bank_path(series, episode_id)
        _atomic_write_json(
            bpath,
            {
                "episode_id": episode_id,
                "objective_id": current["objective_id"],
                "saved_at_utc": _utc_now(),
                "reviewer": reviewer,
                "template": template,
            },
        )
        bank_path = str(bpath)

    return {
        "episode_id": episode_id,
        "objective_id": current["objective_id"],
        "template": template,
        "field_statuses": field_statuses,
        "missing_report": missing_report,
        "sources": current["sources"],
        "mapped_questions": mapped_questions,
        "render_eligible": render_eligible,
        "review_status": review_status,
        "provenance": {
            "backend": "fallback",
            "template_path": str(tpl_path),
            "reviewer": reviewer,
            "saved_to_bank": save_to_bank,
            "bank_path": bank_path,
        },
    }



_SOURCE_LABELS: dict[str, str] = {
    "syllabus": "Syllabus",
    "textbook": "Textbook",
    "previous-papers": "Past exam papers",
    "answer-keys": "Official answer keys",
    "practice-papers": "Practice papers",
    "notes": "Teacher notes",
    "books": "Reference books",
    "teacher-template": "Teacher template",
}
_OPTIONAL_SOURCE_KINDS: frozenset[str] = frozenset({"practice-papers", "notes", "teacher-template"})
_ANSWER_STATUS_BY_VERIFICATION: dict[str, str] = {
    "verified": "VERIFIED",
    "conflicting": "CONFLICTING",
}
_BRACKET_MCQ_KEY = re.compile(r"^mcqs\[(\d+)\](?:\.(.+))?$")
_SECTION_FIELDS: dict[str, frozenset[str]] = {
    "concept": frozenset({"heading", "points", "explanation"}),
    "examples": frozenset({"heading", "items", "explanation"}),
    "common_mistake": frozenset({"heading", "points", "explanation", "revision_tip"}),
}
_MCQ_FIELDS: frozenset[str] = frozenset({
    "q", "options", "answer", "method", "why_right", "why_wrong",
    "supporting_passage", "supporting_passage_source",
    "evidence_sentences", "evidence_quote",
    "paper_ref", "question_ref", "answer_verification",
})
_TOP_LEVEL_SOURCE_FIELDS: frozenset[str] = frozenset({
    "passage", "source_passage", "poem", "dialogue", "advertisement", "supporting_passage",
})


_SUPPORTING_SPECS: dict[str, dict[str, Any]] = {
    "comprehension_dialogue": {
        "required": True,
        "key": "dialogue",
        "label": "Dialogue (संवाद)",
        "hint": "Paste the complete dialogue shown before dependent questions.",
    },
    "comprehension_passage": {
        "required": True,
        "key": "source_passage",
        "label": "Reading passage (उतारा)",
        "hint": "Paste the complete passage shown before dependent questions.",
    },
    "comprehension_poetry": {
        "required": True,
        "key": "poem",
        "label": "Poem (कविता)",
        "hint": "Paste the poem preserving line and stanza order.",
    },
    "comprehension_advertisement": {
        "required": True,
        "key": "advertisement",
        "label": "Advertisement (जाहिरात)",
        "hint": "Paste the complete advertisement text shown before dependent questions.",
    },
}

_GENERIC_INSTRUCTION_ENDINGS: tuple[str, ...] = (
    "ओळखा.", "ओळखा", "समजून घ्या.", "समजून घ्या", "लक्ष द्या.", "लक्ष द्या",
    "वाचा.", "वाचा", "शोधा.", "शोधा", "पहा.", "पहा",
    "identify the", "read carefully", "understand the", "pay attention to",
)


def supporting_material_spec(concept_family: str, topic_title: str = "") -> dict[str, Any]:
    """Return concept-aware supporting material metadata for the editor."""
    cf = str(concept_family or "").strip().lower()
    if cf in _SUPPORTING_SPECS:
        return dict(_SUPPORTING_SPECS[cf])
    title = str(topic_title or "").strip().lower()
    if "संवाद" in title or "dialogue" in title:
        return dict(_SUPPORTING_SPECS["comprehension_dialogue"])
    if "कविता" in title or "poem" in title or "poetry" in title:
        return dict(_SUPPORTING_SPECS["comprehension_poetry"])
    if "जाहिरात" in title or "advertisement" in title:
        return dict(_SUPPORTING_SPECS["comprehension_advertisement"])
    if "उतारा" in title or "passage comprehension" in title:
        return dict(_SUPPORTING_SPECS["comprehension_passage"])
    return {
        "required": False,
        "key": "supporting_passage",
        "label": "Supporting material (optional)",
        "hint": "Attach any passage, problem statement, or reference text students must see first.",
    }


def _template_has_supporting_text(template: Mapping[str, Any]) -> bool:
    for key in _TOP_LEVEL_SOURCE_FIELDS:
        if not _is_missing_value(template.get(key)):
            return True
    mcqs = template.get("mcqs")
    if isinstance(mcqs, list):
        for m in mcqs:
            if not isinstance(m, Mapping):
                continue
            for key in _TOP_LEVEL_SOURCE_FIELDS:
                if not _is_missing_value(m.get(key)):
                    return True
    return False


def _recover_source_passage_from_lesson(series: Series, episode_id: str) -> str:
    """Read-only recovery of source_material slide text from an existing built lesson JSON."""
    try:
        path = series.lesson_path(episode_id)
        if not path.is_file():
            return ""
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    slides = data.get("slides") if isinstance(data, Mapping) else None
    if not isinstance(slides, list):
        return ""
    chunks: list[str] = []
    seen: set[str] = set()
    for slide in slides:
        if not isinstance(slide, Mapping) or slide.get("stage") != "source_material":
            continue
        text = ""
        sp = slide.get("source_passage")
        if isinstance(sp, str) and not _is_missing_value(sp):
            text = sp.strip()
        if not text:
            for field_name in ("body", "points"):
                val = slide.get(field_name)
                if isinstance(val, list):
                    lines = [str(x).strip() for x in val if isinstance(x, str) and not _is_missing_value(x)]
                    if lines:
                        text = "\n".join(lines)
                        break
                elif isinstance(val, str) and not _is_missing_value(val):
                    text = val.strip()
                    break
        if text and text not in seen:
            seen.add(text)
            chunks.append(text)
    return "\n\n".join(chunks)


def build_field_diagnostics(
    raw: Mapping[str, Any],
    template: Mapping[str, Any],
    *,
    concept_family: str,
    topic_title: str,
    field_statuses: Mapping[str, str],
) -> list[dict[str, Any]]:
    """Pre-render deterministic accuracy & quality diagnostics reusing educational_qa rules."""
    from vlp.qa.educational_qa import (
        _BARE_WRONG_FILLERS,
        _CONTRADICTORY_RIGHT_HINTS,
        _FILLER_EXAMPLE_PHRASES,
        _OCR_NOISE_PATTERNS,
    )

    diagnostics: list[dict[str, Any]] = []
    spec = supporting_material_spec(concept_family, topic_title)

    # 1. Required supporting material check (concept-family aware)
    if spec["required"] and not _template_has_supporting_text(template):
        diagnostics.append({
            "field": spec["key"],
            "severity": "blocking",
            "code": "missing_source_passage",
            "message": f"Required {spec['label']} is missing. Students must see the source material before dependent questions.",
        })

    # 2. Missing MCQs check
    raw_mcqs = template.get("mcqs")
    mcqs = raw_mcqs if isinstance(raw_mcqs, list) else []
    if not mcqs:
        diagnostics.append({
            "field": "mcqs",
            "severity": "blocking",
            "code": "missing_mcqs",
            "message": "No MCQ added yet. Add at least one question with options, answer, method, and explanations.",
        })

    # 3. Filler / instruction-only examples check
    raw_examples = template.get("examples")
    examples: Mapping[str, Any] = raw_examples if isinstance(raw_examples, Mapping) else {}
    raw_ex_items = examples.get("items")
    ex_items: list[Any] = raw_ex_items if isinstance(raw_ex_items, list) else []
    for item in ex_items:
        txt = str(item or "").strip()
        if not txt or txt.upper() == "MISSING":
            continue
        low = txt.lower()
        has_demo_marker = any(ch in txt for ch in (":", "—", "–", "->", "→", "≠", "=", "×", "÷"))
        if any(phrase in txt for phrase in _FILLER_EXAMPLE_PHRASES) or (
            not has_demo_marker
            and len(txt) < 70
            and any(low.endswith(end) or low.startswith(end) for end in _GENERIC_INSTRUCTION_ENDINGS)
        ):
            diagnostics.append({
                "field": "examples.items",
                "severity": "warning",
                "code": "filler_example",
                "message": f"Looks like a generic instruction rather than a concrete worked example: '{txt[:80]}'.",
            })
            break

    # Detect worked examples that merely repeat/paraphrase concept points.
    concept_sec = template.get("concept")
    c_points = concept_sec.get("points") if isinstance(concept_sec, Mapping) else None
    if isinstance(c_points, list) and isinstance(ex_items, list) and c_points and ex_items:
        _tok = re.compile(r"[\w\u0900-\u097f]{3,}", re.UNICODE)

        def _stems(text: str) -> set[str]:
            return {w.casefold()[:4] for w in _tok.findall(text)}

        c_sets = [s for line in c_points if (s := _stems(str(line or "")))]
        repeated = any(
            len(es & cs) / len(es) >= 0.5
            for ex in ex_items
            if (es := _stems(str(ex or "")))
            for cs in c_sets
        )
        if repeated:
            diagnostics.append({
                "field": "examples.items",
                "severity": "warning",
                "code": "examples_repeat_concept",
                "message": "Worked examples repeat the concept points instead of showing concrete worked examples.",
            })

    # 4. Positive revision takeaway check
    raw_cm = template.get("common_mistake")
    cm: Mapping[str, Any] = raw_cm if isinstance(raw_cm, Mapping) else {}
    raw_cm_points = cm.get("points")
    cm_points: list[Any] = raw_cm_points if isinstance(raw_cm_points, list) else []
    if cm_points and _is_missing_value(cm.get("revision_tip")):
        diagnostics.append({
            "field": "common_mistake.revision_tip",
            "severity": "warning",
            "code": "missing_revision_tip",
            "message": "No positive revision tip set. Lesson recap will prefix common mistakes with 'Avoid / टाळा'.",
        })

    # 5. OCR artifact scan across editable prose fields
    scan_fields: list[tuple[str, str]] = []
    for sec, lkey in (("concept", "points"), ("examples", "items"), ("common_mistake", "points")):
        raw_sec = template.get(sec)
        sec_map: Mapping[str, Any] = raw_sec if isinstance(raw_sec, Mapping) else {}
        vals = sec_map.get(lkey)
        if isinstance(vals, list):
            joined = " ".join(str(v) for v in vals if isinstance(v, str))
            if joined.strip():
                scan_fields.append((f"{sec}.{lkey}", joined))
        exp = sec_map.get("explanation")
        if isinstance(exp, str) and exp.strip():
            scan_fields.append((f"{sec}.explanation", exp))
    for skey in _TOP_LEVEL_SOURCE_FIELDS:
        sval = template.get(skey)
        if isinstance(sval, str) and sval.strip():
            scan_fields.append((skey, sval))

    for fkey, text in scan_fields:
        for pat, desc in _OCR_NOISE_PATTERNS:
            if pat.search(text):
                diagnostics.append({
                    "field": fkey,
                    "severity": "blocking",
                    "code": "ocr_artifact_detected",
                    "message": f"Contains {desc}. Clean source text before rendering.",
                })
                break

    # 6. Per-MCQ completeness, consistency & evidence checks
    for idx, m in enumerate(mcqs):
        if not isinstance(m, Mapping):
            continue
        n = idx + 1
        raw_opts = m.get("options")
        opts: list[Any] = raw_opts if isinstance(raw_opts, list) else []
        ans = m.get("answer")
        ans_set = set(ans) if isinstance(ans, list) else ({ans} if isinstance(ans, int) else set())
        q_text = str(m.get("q") or "").strip()
        if _is_missing_value(q_text):
            diagnostics.append({
                "field": f"mcqs[{n}].q",
                "severity": "blocking",
                "code": "missing_question",
                "message": f"Question {n} text is missing.",
            })
        if len(opts) < 2:
            diagnostics.append({
                "field": f"mcqs[{n}].options",
                "severity": "blocking",
                "code": "missing_options",
                "message": f"Question {n} needs at least 2 options in printed order.",
            })
        else:
            from vlp.qa.truth_verifier import verify_slide_truth_all_subjects

            truth_res = verify_slide_truth_all_subjects(
                {**m, "id": f"Q{n}", "kind": "mcq"},
                subject=str(template.get("subject") or ""),
                language=str(template.get("language") or "mr"),
            )
            for terr in truth_res.get("errors") or []:
                diagnostics.append({
                    "field": f"mcqs[{n}].answer",
                    "severity": "blocking" if terr.get("severity") == "blocking" else "warning",
                    "code": str(terr.get("code") or "truth_check_failed"),
                    "message": str(terr.get("message") or "MCQ verification failed."),
                })
        if not ans_set:
            diagnostics.append({
                "field": f"mcqs[{n}].answer",
                "severity": "blocking",
                "code": "missing_answer",
                "message": f"Question {n} has no selected answer option.",
            })
        has_paper_ref = not _is_missing_value(m.get("paper_ref"))
        has_qref = isinstance(m.get("question_ref"), Mapping) and bool(m["question_ref"].get("key"))
        if not has_paper_ref and not has_qref:
            diagnostics.append({
                "field": f"mcqs[{n}].paper_ref",
                "severity": "blocking",
                "code": "missing_paper_ref",
                "message": (
                    f"Question {n} has no paper_ref or question_ref "
                    "(use 'ai_practice_draft' for AI practice questions or paper ref like '2026-A Q12')."
                ),
            })
        raw_av = m.get("answer_verification")
        has_human_av = (
            isinstance(raw_av, Mapping)
            and str(raw_av.get("status") or "").strip().lower() == "human_verified"
            and bool(str(raw_av.get("verified_by") or raw_av.get("reviewer") or "").strip())
        )
        from vlp.qa.truth_verifier import local_answer_evidence

        if not has_qref and not has_human_av and ans_set and not local_answer_evidence(m):
            diagnostics.append({
                "field": f"mcqs[{n}].answer",
                "severity": "blocking",
                "code": "unverified_answer",
                "message": (
                    f"Question {n} could not be solved locally. Check the source or replace the question."
                ),
            })
        why_right = str(m.get("why_right") or "").strip()
        if (
            why_right
            and why_right.upper() != "MISSING"
            and any(hint in why_right.lower() for hint in _CONTRADICTORY_RIGHT_HINTS)
        ):
            diagnostics.append({
                "field": f"mcqs[{n}].why_right",
                "severity": "blocking",
                "code": "contradictory_rationale",
                "message": f"Question {n} 'why right' explanation sounds like it marks the answer wrong.",
            })
        raw_ww = m.get("why_wrong")
        ww = raw_ww if isinstance(raw_ww, Mapping) else {}
        seen_ww: dict[str, list[int]] = {}
        for oi in range(1, len(opts) + 1):
            if oi in ans_set:
                continue
            ww_txt = str(ww.get(str(oi)) or "").strip()
            if not ww_txt or ww_txt.upper() == "MISSING":
                continue
            if ww_txt.lower() in _BARE_WRONG_FILLERS:
                diagnostics.append({
                    "field": f"mcqs[{n}].why_wrong.{oi}",
                    "severity": "warning",
                    "code": "weak_wrong_rationale",
                    "message": f"Question {n} option {oi} gives no real reason why it is wrong.",
                })
            norm = " ".join(ww_txt.lower().split())
            if len(norm) >= 12:
                seen_ww.setdefault(norm, []).append(oi)
        for _norm, opt_nums in seen_ww.items():
            if len(opt_nums) >= 2:
                opts_label = ", ".join(str(x) for x in opt_nums)
                diagnostics.append({
                    "field": f"mcqs[{n}].why_wrong.{opt_nums[0]}",
                    "severity": "warning",
                    "code": "duplicate_wrong_rationale",
                    "message": f"Question {n} repeats the same wrong-option explanation for options {opts_label}.",
                })
        if spec["required"] and _is_missing_value(m.get("supporting_passage")) and not _template_has_supporting_text(template):
            diagnostics.append({
                "field": f"mcqs[{n}].supporting_passage",
                "severity": "blocking",
                "code": "missing_source_passage",
                "message": f"Question {n} has no supporting {spec['label'].lower()}.",
            })

        # Keep parameter referenced cleanly without hiding conflicts
        ans_status = field_statuses.get(f"mcqs.{idx}.answer") or field_statuses.get(f"mcqs[{n}].answer")
        if ans_status == "CONFLICTING":
            diagnostics.append({
                "field": f"mcqs[{n}].answer",
                "severity": "blocking",
                "code": "answer_key_conflict",
                "message": f"Question {n} answer conflicts with the official answer key.",
            })

    return diagnostics


def extract_web_research_snippets(
    series: Series,
    topic_title: str,
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Read saved cited web-research JSON notes for this series/topic (never triggers network)."""
    from vlp.research.run import research_paths

    try:
        _, json_path = research_paths(series.subject_dir, topic_title)
    except (OSError, ValueError):
        return []
    if not json_path.is_file() or json_path.is_symlink():
        return []
    data = _load_json_dict(json_path)
    raw_web = data.get("web")
    if not isinstance(raw_web, list):
        return []
    accessed = str(data.get("accessed") or "")
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_web[:limit], start=1):
        if not isinstance(item, Mapping):
            continue
        snippet = " ".join(str(item.get("snippet") or "").split())
        title = " ".join(str(item.get("title") or "").split())
        url = str(item.get("url") or "").strip()
        if not snippet and not title:
            continue
        out.append({
            "kind": "web_research",
            "source_kind": "web_research",
            "source_document": title or f"W{idx}",
            "ref_id": f"W{idx}",
            "url": url,
            "accessed": str(item.get("accessed") or accessed),
            "provider": str(item.get("provider") or "web"),
            "verification_status": "needs_review",
            "pdf_page": None,
            "score": 0,
            "text": (snippet or title)[:600],
        })
    return out


def extract_candidate_snippets(raw: Mapping[str, Any], *, limit: int = 8) -> list[dict[str, Any]]:
    """Return compact deduplicated candidate source snippets from extracted_items."""
    items = raw.get("extracted_items")
    if not isinstance(items, list):
        return []
    ranked: list[tuple[int, dict[str, Any]]] = []
    seen_texts: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            continue
        text = " ".join(str(item.get("text") or "").split())
        if len(text) < 25:
            continue
        key = text[:120]
        if key in seen_texts:
            continue
        seen_texts.add(key)
        raw_prov = item.get("provenance")
        prov: Mapping[str, Any] = raw_prov if isinstance(raw_prov, Mapping) else {}
        raw_mapping = item.get("objective_mapping")
        mapping: Mapping[str, Any] = raw_mapping if isinstance(raw_mapping, Mapping) else {}
        score = int(mapping.get("score") or 0)
        ranked.append((
            score,
            {
                "kind": str(item.get("kind") or "supporting_passage"),
                "source_kind": str(item.get("source_kind") or "source"),
                "source_document": str(prov.get("source_document") or ""),
                "pdf_page": prov.get("pdf_page"),
                "score": score,
                "text": text[:600],
            },
        ))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in ranked[:limit]]


def _sources_from_inventory(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Translate vlp.lesson_prep source_inventory rows into the Dashboard sources shape.

    Never marks a file "verified" solely because it exists on disk: paper and answer-key
    sources are only verified when at least one mapped question is verified against them.
    """
    inventory = raw.get("source_inventory")
    if not isinstance(inventory, list):
        return []
    searched = {
        str(s.get("kind")): s
        for s in (raw.get("sources_searched") or [])
        if isinstance(s, Mapping)
    }
    raw_questions = raw.get("mapped_questions")
    mapped_questions = raw_questions if isinstance(raw_questions, list) else []
    total_mapped = 0
    total_verified = 0
    mapped_by_doc: dict[str, int] = {}
    verified_by_doc: dict[str, int] = {}
    for q in mapped_questions:
        if not isinstance(q, Mapping):
            continue
        total_mapped += 1
        raw_prov = q.get("provenance")
        prov: Mapping[str, Any] = raw_prov if isinstance(raw_prov, Mapping) else {}
        doc_name = str(prov.get("source_document") or q.get("paper_ref") or "").strip()
        if doc_name:
            mapped_by_doc[doc_name] = mapped_by_doc.get(doc_name, 0) + 1
        is_verified = str(prov.get("verification_status") or "").lower() == "verified"
        if is_verified:
            total_verified += 1
            if doc_name:
                verified_by_doc[doc_name] = verified_by_doc.get(doc_name, 0) + 1

    out: list[dict[str, Any]] = []
    for row in inventory:
        if not isinstance(row, Mapping):
            continue
        kind = str(row.get("kind") or "")
        found = str(row.get("status") or "").upper() == "FOUND"
        file_name = str(row.get("file") or "")
        files = [file_name] if found and file_name and file_name != "MISSING" else []
        pages = row.get("candidate_pages")
        candidate_pages = [int(x) for x in pages if isinstance(x, int)] if isinstance(pages, list) else []
        src = searched.get(kind) or {}
        mapped_count = 0
        verified_count = 0
        verified = False
        if found:
            if kind in {"previous-papers", "practice-papers"}:
                mapped_count = sum(mapped_by_doc.get(f, 0) for f in files)
                verified_count = sum(verified_by_doc.get(f, 0) for f in files)
                verified = verified_count > 0
                if verified:
                    status_label = f"Verified ({verified_count} mapped question(s))"
                elif mapped_count > 0:
                    status_label = f"Available ({mapped_count} mapped, needs review)"
                else:
                    status_label = "Available (no mapped questions)"
            elif kind == "answer-keys":
                mapped_count = total_mapped
                verified_count = total_verified
                verified = total_verified > 0
                status_label = (
                    f"Verified ({total_verified} answer(s) matched)"
                    if verified
                    else "Available (no mapped questions verified)"
                )
            elif kind == "textbook":
                verified = bool(candidate_pages)
                status_label = (
                    f"Available ({len(candidate_pages)} candidate page(s))"
                    if candidate_pages
                    else "Available (no matching pages)"
                )
            elif kind == "syllabus":
                verified = str(row.get("evidence_level") or "") == "available_file"
                status_label = "Available & verified" if verified else "Available"
            else:
                verified = False
                status_label = "Available"
        else:
            status_label = "Missing"
        out.append(
            {
                "kind": kind,
                "label": _SOURCE_LABELS.get(kind, kind.replace("-", " ").title()),
                "status": "AVAILABLE" if found else "MISSING",
                "verified": verified,
                "status_label": status_label,
                "mapped_count": mapped_count,
                "verified_count": verified_count,
                "files": files,
                "count": len(files),
                "page": str(row.get("page") or ""),
                "candidate_pages": candidate_pages,
                "evidence_level": str(row.get("evidence_level") or ""),
                "optional": kind in _OPTIONAL_SOURCE_KINDS,
                "checksum": str(src.get("checksum") or ""),
            }
        )
    return out


def _normalize_mapped_questions(raw: Any) -> list[dict[str, Any]]:
    """Add Dashboard display keys (answer_status, paper_ref, question_number) to mapped questions."""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for q in raw:
        if not isinstance(q, Mapping):
            continue
        item = dict(q)
        raw_prov = q.get("provenance")
        prov: Mapping[str, Any] = raw_prov if isinstance(raw_prov, Mapping) else {}
        verification = str(prov.get("verification_status") or "candidate")
        item.setdefault("answer_status", _ANSWER_STATUS_BY_VERIFICATION.get(verification, "NEEDS_REVIEW"))
        raw_paper = q.get("paper_identity")
        paper: Mapping[str, Any] = raw_paper if isinstance(raw_paper, Mapping) else {}
        if not item.get("paper_ref"):
            item["paper_ref"] = str(paper.get("paper_id") or prov.get("source_document") or "")
        if item.get("question_number") is None and prov.get("question_number") is not None:
            item["question_number"] = prov.get("question_number")
        out.append(item)
    return out


def normalize_edit_keys(edits: Mapping[str, Any]) -> dict[str, Any]:
    """Translate Dashboard edit keys (mcqs[1].method, 1-based) to lesson_prep keys (mcqs.0.method).

    Rejects unknown field paths so a typo can never be silently dropped.
    """
    normalized: dict[str, Any] = {}
    for raw_key, value in edits.items():
        key = str(raw_key).strip()
        match = _BRACKET_MCQ_KEY.match(key)
        if match:
            number = int(match.group(1))
            if number < 1:
                raise PrepWorkspaceError(f"Invalid question index in '{key}'.", status=400)
            rest = match.group(2)
            key = f"mcqs.{number - 1}" + (f".{rest}" if rest else "")
        parts = key.split(".")
        ok = False
        if len(parts) == 1 and parts[0] in _TOP_LEVEL_SOURCE_FIELDS:
            ok = isinstance(value, str)
        elif parts[0] in _SECTION_FIELDS:
            ok = (len(parts) == 1 and isinstance(value, Mapping)) or (
                len(parts) == 2 and parts[1] in _SECTION_FIELDS[parts[0]]
            )
        elif parts[0] == "mcqs":
            if len(parts) == 1:
                ok = isinstance(value, list)
            elif len(parts) >= 2 and parts[1].isdigit():
                if len(parts) == 2:
                    ok = isinstance(value, Mapping)
                elif parts[2] in _MCQ_FIELDS:
                    ok = len(parts) == 3 or (parts[2] == "why_wrong" and len(parts) == 4)
        if not ok:
            raise PrepWorkspaceError(f"Unsupported field path '{raw_key}'.", status=400)
        normalized[key] = value
    return normalized


def _video_revision_status(series: Series, episode_id: str) -> dict[str, Any]:
    """Inspect existing lesson file, rendered video, and recorded pipeline state."""
    lesson_path = series.lesson_path(episode_id)
    ep_dir = series.episode_dir(episode_id)
    video_path = ep_dir / "final.mp4"
    state_name = "planned"
    open_review = 0
    try:
        with StateStore(series.out_dir).open(read_only=True) as store:
            ep_state = store.episode(episode_id)
            state_name = str(ep_state.state or "planned")
            open_review = len(ep_state.open_review_items())
    except Exception:
        state_name = "planned"

    lesson_mtime: str | None = None
    if lesson_path.is_file():
        lesson_mtime = datetime.fromtimestamp(lesson_path.stat().st_mtime, tz=UTC).isoformat(
            timespec="seconds"
        )
    video_mtime: str | None = None
    if video_path.is_file():
        video_mtime = datetime.fromtimestamp(video_path.stat().st_mtime, tz=UTC).isoformat(
            timespec="seconds"
        )

    return {
        "lesson_exists": lesson_path.is_file(),
        "lesson_path": str(lesson_path),
        "lesson_updated_utc": lesson_mtime,
        "video_exists": video_path.is_file(),
        "video_updated_utc": video_mtime,
        "state": state_name,
        "open_review": open_review,
        "protected": state_name in PROTECTED_STATES,
    }


def _compute_guided_step(
    prepared: Mapping[str, Any], video_status: Mapping[str, Any]
) -> str:
    if not prepared.get("field_statuses"):
        return "prepare_content"
    if not prepared.get("render_eligible"):
        return "review_missing"
    if not video_status.get("lesson_exists"):
        return "build_lesson"
    return "make_video"


def _enrich_objective_payload(
    series: Series,
    episode_id: str,
    raw: Mapping[str, Any],
    *,
    backend_mode: str,
) -> dict[str, Any]:
    episode = series.episode(episode_id)
    subtopic = exam_lesson.syllabus_subtopic_episode(series, episode_id) or {}
    info = _series_hierarchy(series.name, series.data)
    topic_title = str(
        subtopic.get("title") or episode.get("topic") or episode.get("title") or episode_id
    )
    field_statuses_raw = raw.get("field_statuses")
    field_statuses: dict[str, str] = (
        {str(k): str(v) for k, v in field_statuses_raw.items()}
        if isinstance(field_statuses_raw, Mapping)
        else {}
    )
    field_status_details: dict[str, dict[str, Any]] = {}
    for field_key, status in field_statuses.items():
        meta = FIELD_STATUS_META.get(
            status, {"label": status.replace("_", " ").title(), "tone": "info"}
        )
        field_status_details[field_key] = {
            "status": status,
            "label": meta["label"],
            "tone": meta["tone"],
            "blocking": status in BLOCKING_FIELD_STATUSES,
            "editable": status != "NOT_APPLICABLE",
        }

    missing_raw = raw.get("missing_report")
    missing_report: list[Any] = list(missing_raw) if isinstance(missing_raw, list) else []
    render_eligible = bool(raw.get("render_eligible", False))
    block_reasons: list[str] = []
    if not render_eligible:
        for item in missing_report:
            if isinstance(item, Mapping):
                if item.get("blocks_render") is False:
                    continue
                reason = str(item.get("reason") or item.get("label") or item.get("field") or "")
                if reason:
                    block_reasons.append(reason)
            elif isinstance(item, str) and item.strip():
                block_reasons.append(item.strip())
        if not block_reasons:
            block_reasons.append(
                "Some required lesson fields are missing or need teacher review before video rendering."
            )

    video_status = _video_revision_status(series, episode_id)
    guided_step = _compute_guided_step(raw, video_status)
    from vlp.lessons.teaching_styles import list_teaching_styles, recommend_teaching_style

    style_rec = recommend_teaching_style(
        subject=str(info["subject"] or ""),
        concept_family=str(raw.get("concept_family") or ""),
        objective_title=topic_title,
        source_mode=str(raw.get("source_mode") or ""),
        language=series.language,
    )
    raw_tpl = raw.get("template")
    tpl_obj: dict[str, Any] = dict(raw_tpl) if isinstance(raw_tpl, Mapping) else {}
    concept_family_val = str(raw.get("concept_family") or "")
    support_spec = supporting_material_spec(concept_family_val, topic_title)
    passage_recovered_from_lesson = False
    support_key = str(support_spec["key"])
    has_top_level_support = any(not _is_missing_value(tpl_obj.get(k)) for k in _TOP_LEVEL_SOURCE_FIELDS)
    if support_spec["required"] and not has_top_level_support:
        recovered = ""
        mcqs_list = tpl_obj.get("mcqs")
        if isinstance(mcqs_list, list):
            for m in mcqs_list:
                if not isinstance(m, Mapping):
                    continue
                for k in (support_key, *_TOP_LEVEL_SOURCE_FIELDS):
                    val = m.get(k)
                    if isinstance(val, str) and not _is_missing_value(val):
                        recovered = val.strip()
                        break
                if recovered:
                    break
        if not recovered:
            recovered = _recover_source_passage_from_lesson(series, episode_id)
        if recovered:
            tpl_obj[support_key] = recovered
            passage_recovered_from_lesson = True
            if field_statuses.get(support_key) in {None, "", "MISSING"}:
                field_statuses[support_key] = "NEEDS_REVIEW"
                meta = FIELD_STATUS_META.get("NEEDS_REVIEW", {"label": "Needs review", "tone": "warn"})
                field_status_details[support_key] = {
                    "status": "NEEDS_REVIEW",
                    "label": meta["label"],
                    "tone": meta["tone"],
                    "blocking": False,
                    "editable": True,
                }
    from vlp.sources.source_review import editor_summary

    field_diagnostics = build_field_diagnostics(
        raw,
        tpl_obj,
        concept_family=concept_family_val,
        topic_title=topic_title,
        field_statuses=field_statuses,
    )
    candidate_snippets = [
        *extract_candidate_snippets(raw),
        *extract_web_research_snippets(series, topic_title),
    ]

    return {
        "series": series.name,
        "series_title": info["title"],
        "exam": info["exam"],
        "paper": info["paper"],
        "subject": info["subject"],
        "episode_id": str(raw.get("episode_id") or episode_id),
        "objective_id": str(
            raw.get("objective_id")
            or raw.get("syllabus_objective_id")
            or subtopic.get("subtopic_id")
            or episode.get("syllabus_subtopic_id")
            or episode_id
        ),
        "topic_title": topic_title,
        "template": tpl_obj,
        "passage_recovered_from_lesson": passage_recovered_from_lesson,
        "supporting_material_spec": support_spec,
        "field_diagnostics": field_diagnostics,
        "source_review": editor_summary(series.episode_dir(episode_id), series.lesson_path(episode_id), series.sources_root),
        "candidate_snippets": candidate_snippets,
        "field_statuses": field_statuses,
        "field_status_details": field_status_details,
        "status_summary": {
            "missing": sum(v == "MISSING" for v in field_statuses.values()),
            "needs_review": sum(v in {"NEEDS_REVIEW", "CONFLICTING"} for v in field_statuses.values()),
        },
        "missing_report": missing_report,
        "sources": (
            raw.get("sources")
            if isinstance(raw.get("sources"), list)
            else _sources_from_inventory(raw)
        ),
        "mapped_questions": _normalize_mapped_questions(raw.get("mapped_questions")),
        "render_eligible": render_eligible,
        "render_block_reasons": block_reasons,
        "review_status": str(
            raw.get("review_status") or ("ready" if render_eligible else "needs_review")
        ),
        "provenance": raw.get("provenance") if isinstance(raw.get("provenance"), Mapping) else {},
        "video_status": video_status,
        "guided_step": guided_step,
        "guided_steps": list(GUIDED_STEPS),
        "backend_mode": backend_mode,
        "blocking_fields": [str(f) for f in (raw.get("blocking_fields") or [])],
        "optional_missing_sources": [str(f) for f in (raw.get("optional_missing_sources") or [])],
        "mandatory_missing_sources": [str(f) for f in (raw.get("mandatory_missing_sources") or [])],
        "answer_verification_summary": (
            dict(raw["answer_verification_summary"])
            if isinstance(raw.get("answer_verification_summary"), Mapping)
            else {}
        ),
        "duration_budget": (
            dict(raw["duration_budget"]) if isinstance(raw.get("duration_budget"), Mapping) else {}
        ),
        "syllabus_row": dict(raw["syllabus_row"]) if isinstance(raw.get("syllabus_row"), Mapping) else {},
        "teaching_bank_items_used": list(raw.get("teaching_bank_items_used") or []),
        "stale_bank_items": list(raw.get("stale_bank_items") or []),
        "concept_family": str(raw.get("concept_family") or ""),
        "concept_family_status": str(raw.get("concept_family_status") or ""),
        "unsupported_concept": bool(raw.get("unsupported_concept", False)),
        "unsupported_concept_reason": str(raw.get("unsupported_concept_reason") or ""),
        "strategy": str(raw.get("strategy") or ""),
        "source_mode": str(raw.get("source_mode") or ""),
        "strategy_source_mode": str(raw.get("strategy_source_mode") or ""),
        "source_mode_reason": str(raw.get("source_mode_reason") or ""),
        "source_fingerprint": str(raw.get("source_fingerprint") or ""),
        "source_change_detected": bool(raw.get("source_change_detected", False)),
        "changed_sources": list(raw.get("changed_sources") or []),
        "approval_invalidated": bool(raw.get("approval_invalidated", False)),
        "teaching_style_recommendation": style_rec,
        "teaching_styles": list_teaching_styles(),
        "revisions": list_episode_revisions(series, episode_id),
        "upgrade_modes": [{"id": k, **v} for k, v in UPGRADE_MODES.items()],
        "ollama_drafted": (
            dict(raw["meta"]["ollama_drafted"])
            if isinstance(raw.get("meta"), Mapping) and isinstance(raw["meta"].get("ollama_drafted"), Mapping)
            else None
        ),
        **human_gate_flags(),
    }


def list_prep_catalog(
    project: Project,
    *,
    exam: str = "",
    subject: str = "",
    force_refresh: bool = False,
    loaded_series: dict[str, Series] | None = None,
) -> dict[str, Any]:
    """List exams -> subjects -> syllabus objectives for the guided teacher workflow."""
    from vlp.dashboard.cache import get_cached

    cache_key = f"prep_catalog:{project.root.resolve()}:{exam.strip().casefold()}:{subject.strip().casefold()}"

    def _compute() -> dict[str, Any]:
        return _list_prep_catalog_uncached(project, exam=exam, subject=subject, loaded_series=loaded_series)

    return get_cached(cache_key, _compute, force=force_refresh, root=project.root)


def _list_prep_catalog_uncached(
    project: Project, *, exam: str = "", subject: str = "", loaded_series: dict[str, Series] | None = None
) -> dict[str, Any]:
    series_dir = project.root / "content" / "series"
    exam_filter = exam.strip().casefold()
    subject_filter = subject.strip().casefold()

    series_entries: list[dict[str, Any]] = []
    exams_map: dict[str, dict[str, Any]] = {}

    if series_dir.is_dir():
        for path in sorted(series_dir.glob("*.yaml")):
            key = path.stem
            if not IDENT.fullmatch(key):
                continue
            try:
                series = project.series(key)
            except (ConfigError, OSError, ValueError):
                continue
            info = _series_hierarchy(key, series.data)
            exam_label = info["exam"] or "General"
            subject_label = info["subject"] or info["title"] or key
            if exam_filter and exam_label.casefold() != exam_filter:
                continue
            if subject_filter and subject_label.casefold() != subject_filter:
                continue

            # Only the cold path populates this request-local map. Never cache
            # mutable Series objects in the cross-request JSON payload.
            if loaded_series is not None:
                loaded_series[key] = series
            try:
                with StateStore(series.out_dir).open(read_only=True) as store:
                    states = {ep.id: str(ep.state or "planned") for ep in store.all()}
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                states = {}
            objectives: list[dict[str, Any]] = []
            raw_episodes = series.data.get("episodes")
            episodes = raw_episodes if isinstance(raw_episodes, list) else []
            for ep in episodes:
                if not isinstance(ep, Mapping):
                    continue
                ep_id = str(ep.get("id") or "").strip()
                if not ep_id:
                    continue
                subtopic = ep if ep.get("syllabus_objective_id") else {}
                obj_id = str(
                    subtopic.get("subtopic_id")
                    or ep.get("syllabus_subtopic_id")
                    or ep.get("objective_id")
                    or ep_id
                )
                title = str(subtopic.get("title") or ep.get("topic") or ep.get("title") or ep_id)
                tpl_exists = exam_lesson.teacher_template_path(series, ep_id) is not None
                objectives.append(
                    {
                        "episode_id": ep_id,
                        "objective_id": obj_id,
                        "title": title,
                        "unit": str(subtopic.get("unit") or ep.get("unit") or ""),
                        "unit_weight": subtopic.get("unit_weight") or ep.get("unit_weight"),
                        "has_template": tpl_exists,
                        "lesson_exists": series.lesson_path_for(ep).is_file(),
                        "video_exists": (series.episode_dir(ep_id) / "final.mp4").is_file(),
                        "state": states.get(ep_id, "planned"),
                    }
                )

            entry = {
                "series": key,
                "title": info["title"],
                "exam": exam_label,
                "paper": info["paper"],
                "subject": subject_label,
                "language": series.language,
                "objective_count": len(objectives),
                "objectives": objectives,
            }
            series_entries.append(entry)

            exam_bucket = exams_map.setdefault(
                exam_label,
                {"id": exam_label, "label": exam_label, "subjects": []},
            )
            exam_bucket["subjects"].append(
                {
                    "id": subject_label,
                    "label": subject_label,
                    "series": key,
                    "title": info["title"],
                    "paper": info["paper"],
                    "objective_count": len(objectives),
                }
            )

    backend = resolve_lesson_prep_backend()
    from vlp.lessons.teaching_styles import list_teaching_styles

    return {
        "exams": list(exams_map.values()),
        "series": series_entries,
        "guided_steps": list(GUIDED_STEPS),
        "field_status_legend": FIELD_STATUS_META,
        "teaching_styles": list_teaching_styles(),
        "backend_mode": "lesson_prep" if backend is not None else "fallback",
        **human_gate_flags(),
    }


def inspect_objective(
    project: Project, series_key: str, episode_id: str
) -> dict[str, Any]:
    """Load prepared content, sources, mapped questions, statuses, and video status."""
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    backend = resolve_lesson_prep_backend()
    if backend is not None:
        raw = backend.load_prepared_objective(series, episode_id)
        mode = "lesson_prep"
    else:
        raw = _fallback_load_or_prepare(series, episode_id, mark_prepared=False)
        mode = "fallback"
    return _enrich_objective_payload(series, episode_id, raw, backend_mode=mode)


def prepare_objective_workspace(
    project: Project, series_key: str, episode_id: str, *, force: bool = False
) -> dict[str, Any]:
    """Run prepare_objective for one syllabus objective and return the updated workspace."""
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    backend = resolve_lesson_prep_backend()
    if backend is not None:
        raw = backend.prepare_objective(series, episode_id, force=force)
        mode = "lesson_prep"
    else:
        raw = _fallback_load_or_prepare(series, episode_id, force=force, mark_prepared=True)
        mode = "fallback"
    return _enrich_objective_payload(series, episode_id, raw, backend_mode=mode)


def save_objective_field_edits(
    project: Project,
    series_key: str,
    episode_id: str,
    edits: Mapping[str, Any],
    *,
    reviewer: str = "teacher",
    save_to_bank: bool = False,
) -> dict[str, Any]:
    """Save teacher field edits via save_teacher_field_edits and optionally save to bank."""
    if not isinstance(edits, Mapping) or not edits:
        raise PrepWorkspaceError("Provide at least one field edit to save.", status=400)
    clean_reviewer = reviewer.strip() or "teacher"
    if len(clean_reviewer) > 80:
        raise PrepWorkspaceError("Reviewer name must be 80 characters or fewer.", status=400)
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    backend = resolve_lesson_prep_backend()
    normalized_edits = normalize_edit_keys(edits) if backend is not None else dict(edits)
    if backend is not None:
        raw = backend.save_teacher_field_edits(
            series,
            episode_id,
            normalized_edits,
            reviewer=clean_reviewer,
            save_to_bank=save_to_bank,
        )
        mode = "lesson_prep"
    else:
        raw = _fallback_save_teacher_edits(
            series,
            episode_id,
            edits,
            reviewer=clean_reviewer,
            save_to_bank=save_to_bank,
        )
        mode = "fallback"
    enriched = _enrich_objective_payload(series, episode_id, raw, backend_mode=mode)
    enriched["saved_fields"] = sorted(str(k) for k in edits)
    enriched["saved_to_bank"] = bool(save_to_bank)
    enriched["bank_items_saved"] = [str(x) for x in (raw.get("bank_items_saved") or [])]
    if "approval_invalidated" in raw:
        enriched["approval_invalidated"] = bool(raw.get("approval_invalidated"))
    return enriched


def build_objective_lesson_preview(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    force: bool = False,
    teaching_style: str | None = None,
) -> dict[str, Any]:
    """Preview or rebuild the lesson JSON using the existing lesson builder."""
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    workspace = inspect_objective(project, series_key, episode_id)
    video_status = workspace["video_status"]
    if video_status.get("protected"):
        raise PrepWorkspaceError(
            "This lesson is already approved or published. Changes require a new revision.",
            status=409,
        )

    build_status = "built"
    build_message = "Lesson built and ready for preview."
    lesson_data: dict[str, Any] = {}
    lesson_path = series.lesson_path(episode_id)

    try:
        ep_sub = exam_lesson.syllabus_subtopic_episode(series, episode_id)
        if ep_sub is not None:
            result = exam_lesson.build_syllabus_episode_lesson(
                series, episode_id, ep_sub, force=force, teaching_style=teaching_style
            )
            if isinstance(result, Mapping) and isinstance(result.get("slides"), list):
                lesson_data = dict(result)
            elif lesson_path.is_file():
                # build_syllabus_episode_lesson returns a step summary, not the lesson itself.
                lesson_data = _load_json_dict(lesson_path)
        else:
            exam_lesson.build_exam_lesson(series, episode_id, force=force)
            if lesson_path.is_file():
                lesson_data = _load_json_dict(lesson_path)
    except Exception as exc:
        build_status = "blocked"
        build_message = str(exc) or "Lesson could not be built with the current content."
        if lesson_path.is_file():
            lesson_data = _load_json_dict(lesson_path)

    raw_slides = lesson_data.get("slides")
    slides: list[dict[str, Any]] = []
    if isinstance(raw_slides, list):
        for idx, slide in enumerate(raw_slides, start=1):
            if not isinstance(slide, Mapping):
                continue
            provenance = slide.get("provenance")
            slides.append(
                {
                    "index": idx,
                    "id": str(slide.get("id") or f"slide-{idx}"),
                    "title": str(slide.get("title") or slide.get("heading") or f"Slide {idx}"),
                    "stage": str(slide.get("pedagogy_stage") or slide.get("kind") or ""),
                    "evidence_review": " ".join(
                        str(provenance[key])
                        for key in ("evidence_review", "evidence_readability")
                        if provenance.get(key)
                    ) if isinstance(provenance, Mapping) else "",
                    "narration_preview": (
                        str(slide.get("narration") or "")
                        or " ".join(
                            str(part.get("text") or "")
                            if isinstance(part, Mapping)
                            else str(part).split(":", 1)[-1].rsplit("|", 1)[0]
                            for part in (slide.get("say") or [])
                            if isinstance(part, (Mapping, str))
                        ).strip()
                    )[:180],
                }
            )

    refreshed = inspect_objective(project, series_key, episode_id)
    reason = exam_lesson.render_block_reason(lesson_data)
    if reason or build_status == "blocked":
        refreshed["render_eligible"] = False
        refreshed["render_block_reasons"] = [reason or build_message, *refreshed["render_block_reasons"]]
    if not refreshed["render_eligible"] and build_status == "built":
        build_status = "preview_only"
        build_message = reason or (
            "Lesson preview updated, but missing or unverified fields still block video rendering."
        )

    stamp_prepared_digest(series, episode_id, refreshed)

    return {
        "status": build_status,
        "message": build_message,
        "series": series.name,
        "episode_id": episode_id,
        "lesson_path": str(lesson_path),
        "slide_count": len(slides),
        "slides_preview": slides,
        "render_eligible": refreshed["render_eligible"],
        "render_block_reasons": refreshed["render_block_reasons"],
        "missing_report": refreshed["missing_report"],
        "video_status": refreshed["video_status"],
        **human_gate_flags(),
    }


def prepared_digest(prepared: Mapping[str, Any] | None) -> str:
    """Compute a stable fingerprint of the authored template + blocking fields in prepared.json."""
    if not isinstance(prepared, Mapping):
        return ""
    template = prepared.get("template")
    if not isinstance(template, Mapping):
        return ""
    from vlp.util import sha256_json

    return sha256_json({
        "template": template,
        "blocking_fields": list(prepared.get("blocking_fields") or []),
    })


def stamp_prepared_digest(series: Series, episode_id: str, prepared: Mapping[str, Any] | None) -> None:
    """Record the current prepared_digest inside lesson.json meta after any build/rebuild."""
    digest = prepared_digest(prepared)
    if not digest:
        return
    try:
        lp = series.lesson_path(episode_id)
        if not lp.is_file():
            return
        data = json.loads(lp.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        meta = data.setdefault("meta", {})
        if isinstance(meta, dict):
            meta["prepared_digest"] = digest
            lp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError):
        pass


def lesson_is_complete(series: Series, episode_id: str, prepared: Mapping[str, Any] | None = None) -> bool:
    """Return True when lesson.json is complete, unblocked, verified, and in sync with prepared.json.

    An older/incomplete prepared.json snapshot (with blocking_fields) never forces a
    rebuild over a clean authored lesson.json.
    """
    try:
        lp = series.lesson_path(episode_id)
        if not lp.is_file():
            return False
        data = json.loads(lp.read_text(encoding="utf-8"))
        meta = data.get("meta") if isinstance(data.get("meta"), Mapping) else {}
        if meta.get("render_blocked"):
            return False
        slides = [s for s in (data.get("slides") or []) if isinstance(s, Mapping)]
        stages = {str(s.get("stage") or s.get("section_id") or "") for s in slides}
        mcqs = [s for s in slides if s.get("kind") == "mcq"]
        has_mcq = any(s.get("options") and s.get("answer") for s in mcqs)
        has_unverified = any(
            isinstance(av := s.get("answer_verification"), Mapping) and str(av.get("status") or "") == "unverified"
            for s in mcqs
        )
        if not ({"concept", "examples", "common_mistake"} <= stages and has_mcq and not has_unverified):
            return False
        if isinstance(prepared, Mapping) and not (prepared.get("blocking_fields") or []):
            stored = str(meta.get("prepared_digest") or "")
            current = prepared_digest(prepared)
            if stored and current and stored != current:
                return False
        return True
    except (OSError, ValueError):
        return False


def check_video_production_eligibility(
    project: Project, series_key: str, episode_id: str
) -> dict[str, Any]:
    """Verify whether an objective is eligible to enter video production."""
    workspace = inspect_objective(project, series_key, episode_id)
    block_reasons = list(workspace["render_block_reasons"])
    video_status = workspace["video_status"]
    protected = bool(video_status.get("protected"))
    eligible = bool(workspace["render_eligible"]) and not protected
    # Match Studio: if the authored lesson.json is already complete, unblocked, and verified,
    # stale blocking_fields in an older prepared.json must not block Planner/Prep either.
    if not eligible and not protected and lesson_is_complete(project.series(series_key), episode_id, prepared=workspace):
        eligible = True
        block_reasons = []
    elif protected:
        block_reasons.append(
            f"Episode is in protected state '{video_status['state']}' and cannot be overwritten."
        )
    return {
        "eligible": eligible,
        "series": series_key,
        "episode_id": episode_id,
        "block_reasons": block_reasons,
        "lesson_exists": bool(video_status.get("lesson_exists")),
        "state": str(video_status.get("state") or "planned"),
        **human_gate_flags(),
    }


UPGRADE_MODES: dict[str, dict[str, Any]] = {
    "rebuild_rerender": {
        "label": "Rebuild & Re-render",
        "description": "Rebuild lesson from current sources, style, and pedagogy; back up existing video; re-render and run QA.",
        "requires_rebuild": True,
        "requires_render": True,
        "requires_qa": True,
        "invalidates_approval": True,
    },
    "render_only": {
        "label": "Render only",
        "description": "Keep current lesson JSON and re-render video (e.g. after theme or voice change), then run QA.",
        "requires_rebuild": False,
        "requires_render": True,
        "requires_qa": True,
        "invalidates_approval": True,
    },
    "selective_scene": {
        "label": "Selective scene/audio regeneration",
        "description": "Regenerate only specified dirty chunk(s), restitch into final.mp4, and re-run QA.",
        "requires_rebuild": False,
        "requires_render": True,
        "requires_qa": True,
        "invalidates_approval": True,
    },
    "qa_only": {
        "label": "QA-only revalidation",
        "description": "Re-run technical and educational QA checks on existing final.mp4 without re-rendering.",
        "requires_rebuild": False,
        "requires_render": False,
        "requires_qa": True,
        "invalidates_approval": False,
    },
}


def list_episode_revisions(series: Series, episode_id: str) -> list[dict[str, Any]]:
    """List preserved non-destructive backups for an episode under revisions/."""
    rev_root = series.episode_dir(episode_id) / "revisions"
    if not rev_root.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for entry in sorted(rev_root.iterdir(), reverse=True):
        if not entry.is_dir() or entry.is_symlink():
            continue
        files = sorted(p.name for p in entry.iterdir() if p.is_file() and not p.is_symlink())
        mp4 = entry / "final.mp4"
        out.append({
            "revision_id": entry.name,
            "path": str(entry),
            "files": files,
            "has_video": mp4.is_file(),
            "video_bytes": mp4.stat().st_size if mp4.is_file() else 0,
        })
    return out


def backup_existing_revision(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    reason: str = "pre-upgrade",
) -> dict[str, Any]:
    """Non-destructively snapshot existing final.mp4, qa.json, and lesson JSON before upgrade."""
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    ep_dir = series.episode_dir(episode_id)
    lesson_path = series.lesson_path(episode_id)
    safe_reason = re.sub(r"[^a-zA-Z0-9_-]+", "-", reason.strip() or "pre-upgrade").strip("-")[:32]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    rev_dir = ep_dir / "revisions" / f"{stamp}-{safe_reason}"
    if rev_dir.exists():
        rev_dir = rev_dir.with_name(f"{rev_dir.name}-{datetime.now(UTC).microsecond:06d}")
    copied: list[str] = []
    candidates = [
        ("final.mp4", ep_dir / "final.mp4"),
        ("qa.json", ep_dir / "qa.json"),
        ("review.md", ep_dir / "review.md"),
        ("source-review.json", ep_dir / "source-review.json"),
        ("metadata.json", ep_dir / "metadata.json"),
        ("captions.srt", ep_dir / "captions.srt"),
        ("thumbnail.png", ep_dir / "thumbnail.png"),
        ("lesson.json", lesson_path),
    ]
    existing = [(name, path) for name, path in candidates if path.is_file() and not path.is_symlink()]
    if not existing:
        return {
            "backed_up": False,
            "revision_id": "",
            "files": [],
            "message": "No existing artifacts found to back up.",
            **human_gate_flags(),
        }
    rev_dir.mkdir(parents=True, exist_ok=False)
    for name, src in existing:
        shutil.copy2(src, rev_dir / name)
        copied.append(name)
    return {
        "backed_up": True,
        "revision_id": rev_dir.name,
        "path": str(rev_dir),
        "files": copied,
        "message": f"Preserved {len(copied)} artifact(s) in revision {rev_dir.name}.",
        **human_gate_flags(),
    }


def plan_episode_upgrade(
    project: Project,
    series_key: str,
    episode_id: str,
    mode: str,
    *,
    teaching_style: str | None = None,
    theme: str | None = None,
    voice: str | None = None,
    chunk_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Validate and preview the impact of an upgrade/regeneration action without mutating files."""
    clean_mode = mode.strip().lower()
    if clean_mode not in UPGRADE_MODES:
        valid = ", ".join(UPGRADE_MODES)
        raise PrepWorkspaceError(f"Unknown upgrade mode '{mode}'. Supported modes: {valid}.", status=400)
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    workspace = inspect_objective(project, series_key, episode_id)
    spec = UPGRADE_MODES[clean_mode]

    resolved_style: str | None = None
    if teaching_style is not None and teaching_style.strip():
        from vlp.lessons.teaching_styles import TeachingStyleError, resolve_teaching_style

        try:
            style_obj, _ = resolve_teaching_style(
                teaching_style.strip(),
                subject=str(workspace.get("subject") or ""),
                concept_family=str(workspace.get("concept_family") or ""),
                objective_title=str(workspace.get("topic_title") or ""),
                source_mode=str(workspace.get("source_mode") or ""),
                language=series.language,
            )
            resolved_style = style_obj.style_id
        except TeachingStyleError as exc:
            raise PrepWorkspaceError(str(exc), status=400) from exc

    video_status = workspace["video_status"]
    block_reasons: list[str] = []
    if clean_mode == "rebuild_rerender" and not workspace["render_eligible"]:
        block_reasons.extend(workspace["render_block_reasons"])
    if clean_mode == "qa_only" and not video_status.get("video_exists"):
        block_reasons.append("No existing final.mp4 found to revalidate with QA.")
    if clean_mode == "selective_scene" and not chunk_ids:
        block_reasons.append("Specify at least one chunk ID for selective scene/audio regeneration.")
    if spec["invalidates_approval"] and video_status.get("protected"):
        block_reasons.append(
            f"Episode is currently in protected state '{video_status['state']}'; "
            "changing output revokes stale approval and requires a fresh human review."
        )

    return {
        "mode": clean_mode,
        "label": spec["label"],
        "description": spec["description"],
        "series": series_key,
        "episode_id": episode_id,
        "teaching_style": resolved_style,
        "theme": (theme or "").strip() or None,
        "voice": (voice or "").strip() or None,
        "affected_chunks": list(chunk_ids or []),
        "requires_rebuild": bool(spec["requires_rebuild"]),
        "requires_render": bool(spec["requires_render"]),
        "requires_qa": bool(spec["requires_qa"]),
        "invalidates_approval": bool(spec["invalidates_approval"]),
        "preserves_original_revision": bool(video_status.get("video_exists") and spec["requires_render"]),
        "existing_revisions": list_episode_revisions(series, episode_id),
        "eligible": len(block_reasons) == 0,
        "block_reasons": block_reasons,
        **human_gate_flags(),
    }


def _ollama_status_key(field: str) -> str:
    return field


def _backup_before_ollama(series: Series, episode_id: str, paths: list[tuple[str, Path]]) -> dict[str, Any]:
    """Copy the files Ollama drafting may change into revisions/<stamp>-pre-ollama-draft/."""
    existing = [(name, p) for name, p in paths if p.is_file() and not p.is_symlink()]
    if not existing:
        return {"backed_up": False, "revision_id": "", "files": []}
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    rev_root = series.episode_dir(episode_id) / "revisions"
    rev_dir = rev_root / f"{stamp}-pre-ollama-draft"
    counter = 1
    while rev_dir.exists():
        rev_dir = rev_root / f"{stamp}-pre-ollama-draft-{counter}"
        counter += 1
    rev_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for name, src in existing:
        shutil.copy2(src, rev_dir / name)
        copied.append(name)
    return {"backed_up": True, "revision_id": rev_dir.name, "files": copied}


def _copy_drafted_fields(
    source_tpl: Mapping[str, Any], target: dict[str, Any], fields: list[str]
) -> list[str]:
    """Copy drafted explanation values into another template, only where the target is still missing."""
    from vlp.ai.ollama_explainer import _is_missing_list, is_missing

    copied: list[str] = []
    inner = target.get("template")
    tgt: dict[str, Any] = inner if isinstance(inner, dict) else target
    for field in fields:
        if field == "teaching_style" and tgt.get(field) in (None, "", "auto") and source_tpl.get(field):
            tgt[field] = source_tpl[field]
            copied.append(field)
            continue
        parts = field.split(".")
        if len(parts) == 2 and parts[0] in {"concept", "examples", "common_mistake"}:
            src_sec = source_tpl.get(parts[0])
            if not isinstance(src_sec, Mapping):
                continue
            key = parts[1]
            value = src_sec.get(key)
            raw_dst = tgt.get(parts[0])
            if raw_dst is None:
                raw_dst = {}
                tgt[parts[0]] = raw_dst
            if not isinstance(raw_dst, dict):
                continue
            dst_sec: dict[str, Any] = raw_dst
            is_list = key in {"points", "items"}
            src_empty = _is_missing_list(value) if is_list else is_missing(value)
            dst_empty = _is_missing_list(dst_sec.get(key)) if is_list else is_missing(dst_sec.get(key))
            if src_empty or not dst_empty:
                continue
            dst_sec[key] = value
            copied.append(field)
            continue
        if parts[0] != "mcqs" or len(parts) < 3:
            continue
        idx = int(parts[1])
        src_mcqs = source_tpl.get("mcqs")
        dst_mcqs = tgt.get("mcqs")
        if not isinstance(src_mcqs, list) or not isinstance(dst_mcqs, list):
            continue
        if idx >= len(src_mcqs) or idx >= len(dst_mcqs):
            continue
        s_mcq, d_mcq = src_mcqs[idx], dst_mcqs[idx]
        if not isinstance(s_mcq, Mapping) or not isinstance(d_mcq, dict):
            continue
        if str(s_mcq.get("q") or "").strip() != str(d_mcq.get("q") or "").strip():
            continue  # different question in the teacher template; never copy across
        if parts[2] == "why_wrong" and len(parts) == 4:
            s_ww = s_mcq.get("why_wrong")
            value = s_ww.get(parts[3]) if isinstance(s_ww, Mapping) else None
            d_ww = d_mcq.get("why_wrong")
            if d_ww is None or is_missing(d_ww):
                d_ww = {}
                d_mcq["why_wrong"] = d_ww
            if not isinstance(d_ww, dict) or is_missing(value) or not is_missing(d_ww.get(parts[3])):
                continue
            d_ww[parts[3]] = value
            copied.append(field)
        elif len(parts) == 3 and parts[2] == "evidence_sentences":
            value = s_mcq.get("evidence_sentences")
            if _is_missing_list(value) or not _is_missing_list(d_mcq.get("evidence_sentences")):
                continue
            d_mcq["evidence_sentences"] = list(value) if isinstance(value, list) else value
            copied.append(field)
        elif len(parts) == 3 and parts[2] in {"method", "why_right"}:
            value = s_mcq.get(parts[2])
            if is_missing(value) or not is_missing(d_mcq.get(parts[2])):
                continue
            d_mcq[parts[2]] = value
            copied.append(field)
    return copied


def fill_missing_explanations_with_cloud(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    provider: str,
    model: str | None = None,
    consent: bool = False,
) -> dict[str, Any]:
    """Draft ONLY empty/MISSING explanations using an opted-in free-tier cloud AI provider.

    Requires explicit consent=True. Never overwrites teacher-written text, backs up before
    writing, marks drafted fields NEEDS_REVIEW, and keeps approve/signoff disabled.
    """
    from vlp.ai import ai_enhancer
    from vlp.lessons import lesson_prep

    if not consent:
        raise PrepWorkspaceError(
            "Explicit user consent is required before sending lesson prompts to a cloud AI provider.",
            status=400,
        )
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    video_status = _video_revision_status(series, episode_id)
    if video_status.get("protected"):
        raise PrepWorkspaceError(
            "This lesson is already approved or published. Changes require a new revision.",
            status=409,
        )

    backend = resolve_lesson_prep_backend()
    if backend is not None:
        record = backend.load_prepared_objective(series, episode_id)
        record_path = lesson_prep.prepared_objective_path(series, episode_id)
    else:
        record = _fallback_load_or_prepare(series, episode_id, mark_prepared=False)
        record_path = _fallback_template_path(series, episode_id)
        record = {"template": record["template"], "field_statuses": record["field_statuses"]}

    source_digest = str(record.get("source_fingerprint") or record.get("source_digest") or "")
    drafted = ai_enhancer.draft_missing_lesson_explanations(
        record,
        objective_id=episode_id,
        source_digest=source_digest,
        language=series.language,
        teaching_style=str((record.get("template") or {}).get("teaching_style") or "auto"),
        authoring_mode="cloud_hybrid",
        provider=provider,
        model=model,
        external_consent=True,
        cache_dir=project.output_dir / ".cache" / "ai-enhancer",
    )
    if not drafted["ok"]:
        raise PrepWorkspaceError(
            str(drafted.get("message") or "") or "Cloud AI could not draft explanations.",
            status=503,
        )

    filled_fields: list[str] = list(drafted["filled_fields"])
    backup: dict[str, Any] = {"backed_up": False, "revision_id": "", "files": []}
    teacher_path = exam_lesson.teacher_template_path(series, episode_id)
    teacher_copied: list[str] = []
    if filled_fields:
        lesson_path = series.lesson_path(episode_id)
        backup_paths = [("prepared.json" if backend is not None else "syllabus-lesson.json", record_path)]
        if teacher_path is not None:
            backup_paths.append(("teacher-template.json", teacher_path))
        backup_paths.append(("lesson.json", lesson_path))
        backup = _backup_before_ollama(series, episode_id, backup_paths)
        new_record = drafted["lesson_data"]
        statuses = dict(new_record.get("field_statuses") or {})
        for field in filled_fields:
            statuses[_ollama_status_key(field)] = "NEEDS_REVIEW"
        new_record["field_statuses"] = statuses
        if backend is not None:
            lesson_prep._recompute_record_statuses(new_record)
            lesson_prep.atomic_write_json(record_path, new_record)
        else:
            _atomic_write_json(record_path, new_record["template"])
        if teacher_path is not None:
            teacher_tpl = _load_json_dict(teacher_path)
            if teacher_tpl:
                teacher_copied = _copy_drafted_fields(new_record["template"], teacher_tpl, filled_fields)
                if teacher_copied:
                    meta = teacher_tpl.get("meta")
                    if not isinstance(meta, dict):
                        meta = {}
                        teacher_tpl["meta"] = meta
                    meta["cloud_drafted"] = {
                        **dict(drafted.get("provenance") or {}),
                        "fields": teacher_copied,
                    }
                    _atomic_write_json(teacher_path, teacher_tpl)

    workspace = inspect_objective(project, series_key, episode_id)
    return {
        "ok": True,
        "provider": drafted["provider"],
        "model": drafted["model"],
        "cached": bool(drafted.get("cached")),
        "provenance": drafted.get("provenance", {}),
        "filled_fields": filled_fields,
        "teacher_template_fields": teacher_copied,
        "skipped_fields": list(drafted.get("skipped_fields") or []),
        "warnings": list(drafted.get("warnings") or []),
        "backup": backup,
        **workspace,
    }


def draft_practice_mcq_for_objective(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    provider: str = "ollama",
    model: str | None = None,
    consent: bool = False,
) -> dict[str, Any]:
    """Draft ONE teacher-reviewable practice MCQ via the shared AI enhancer.

    Requires consent=True for cloud providers. Never marks the draft VERIFIED;
    every drafted field stays NEEDS_REVIEW until a teacher reviews it.
    """
    from vlp.ai import ai_enhancer
    from vlp.lessons import lesson_prep

    prov = provider.strip().lower() or "ollama"
    if prov != "ollama" and not consent:
        raise PrepWorkspaceError(
            "Explicit user consent is required before sending lesson prompts to a cloud AI provider.",
            status=400,
        )
    series, episode = _resolve_series_and_episode(project, series_key, episode_id)
    video_status = _video_revision_status(series, episode_id)
    if video_status.get("protected"):
        raise PrepWorkspaceError(
            "This lesson is already approved or published. Changes require a new revision.",
            status=409,
        )

    backend = resolve_lesson_prep_backend()
    if backend is not None:
        record = backend.load_prepared_objective(series, episode_id)
        record_path = lesson_prep.prepared_objective_path(series, episode_id)
    else:
        record = _fallback_load_or_prepare(series, episode_id, mark_prepared=False)
        record_path = _fallback_template_path(series, episode_id)

    template = record.setdefault("template", {})
    if not isinstance(template, dict):
        template = {}
        record["template"] = template
    raw_info = _series_hierarchy(series.name, series.data)
    subtopic = exam_lesson.syllabus_subtopic_episode(series, episode_id) or {}
    topic_title = str(subtopic.get("title") or episode.get("topic") or episode.get("title") or episode_id)
    concept_family_val = str(record.get("concept_family") or "")
    spec = supporting_material_spec(concept_family_val, topic_title)

    raw_concept = template.get("concept")
    concept_sec: Mapping[str, Any] = raw_concept if isinstance(raw_concept, Mapping) else {}
    concept_parts = [str(concept_sec.get("explanation") or "").strip()]
    raw_c_points = concept_sec.get("points")
    if isinstance(raw_c_points, list):
        concept_parts.extend(str(p).strip() for p in raw_c_points if str(p).strip())
    concept_summary = "\n".join(p for p in concept_parts if p and p.upper() != "MISSING")

    supporting_text = ""
    for skey in _TOP_LEVEL_SOURCE_FIELDS:
        val = template.get(skey)
        if isinstance(val, str) and val.strip() and val.strip().upper() != "MISSING":
            supporting_text = val.strip()
            break

    raw_mcqs = template.get("mcqs")
    mcqs: list[Any] = raw_mcqs if isinstance(raw_mcqs, list) else []
    existing_qs = [
        str(m.get("q") or "").strip()
        for m in mcqs
        if isinstance(m, Mapping) and str(m.get("q") or "").strip()
    ]
    snippets = extract_candidate_snippets(record, limit=3)
    candidate_context = "\n---\n".join(s["text"] for s in snippets if s.get("text"))

    drafted = ai_enhancer.draft_practice_mcq(
        objective_id=str(record.get("syllabus_objective_id") or episode_id),
        objective_title=topic_title,
        subject=str(raw_info["subject"] or ""),
        language=series.language,
        concept_family=concept_family_val,
        concept_summary=concept_summary,
        supporting_text=supporting_text,
        supporting_label=str(spec.get("label") or ""),
        require_supporting=bool(spec.get("required")),
        existing_questions=existing_qs,
        candidate_context=candidate_context,
        authoring_mode="local_hybrid" if prov == "ollama" else "cloud_hybrid",
        provider=prov,
        model=model,
        external_consent=bool(consent),
        cache_dir=project.output_dir / ".cache" / "ai-enhancer",
    )
    if not drafted["ok"] or not isinstance(drafted.get("mcq"), dict):
        raise PrepWorkspaceError(
            str(drafted.get("message") or "AI could not draft a valid practice MCQ."),
            status=503,
        )

    backup = _backup_before_ollama(
        series,
        episode_id,
        [("prepared.json" if backend is not None else "syllabus-lesson.json", record_path)],
    )
    new_mcq = drafted["mcq"]
    idx = len(mcqs)
    mcqs.append(new_mcq)
    template["mcqs"] = mcqs
    if spec["required"] and not supporting_text and new_mcq.get("supporting_passage"):
        template[spec["key"]] = str(new_mcq["supporting_passage"])

    statuses = dict(record.get("field_statuses") or {})
    if backend is not None:
        statuses["mcqs"] = "NEEDS_REVIEW"
        for sub in ("q", "options", "answer", "method", "why_right"):
            statuses[f"mcqs.{idx}.{sub}"] = "NEEDS_REVIEW"
        if new_mcq.get("supporting_passage"):
            statuses[f"mcqs.{idx}.supporting_passage"] = "NEEDS_REVIEW"
            if spec["required"] and not supporting_text:
                statuses[spec["key"]] = "NEEDS_REVIEW"
        for opt_k in (new_mcq.get("why_wrong") or {}):
            statuses[f"mcqs.{idx}.why_wrong.{opt_k}"] = "NEEDS_REVIEW"
        record["field_statuses"] = statuses
        lesson_prep._recompute_record_statuses(record)
        lesson_prep.atomic_write_json(record_path, record)
    else:
        _atomic_write_json(record_path, template)

    workspace = inspect_objective(project, series_key, episode_id)
    workspace.update({
        "ok": True,
        "provider": drafted["provider"],
        "model": drafted["model"],
        "drafted_mcq_index": idx + 1,
        "message": drafted["message"],
        "provenance": drafted["provenance"],
        "backup": backup,
    })
    return workspace


def run_web_research_for_objective(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    consent: bool = False,
    force_web: bool = False,
) -> dict[str, Any]:
    """Run opt-in local-first research (web fallback only if local sources miss the topic).

    Reuses ``vlp.research.run.run_research``. Every web result is saved with URL + access date
    and stays ``needs_review``. Never runs automatically during deterministic ``prepare``.
    """
    from vlp.research.run import run_research

    if not consent:
        raise PrepWorkspaceError(
            "Explicit user consent is required before searching the web for topic context.",
            status=400,
        )
    series, episode = _resolve_series_and_episode(project, series_key, episode_id)
    subtopic = exam_lesson.syllabus_subtopic_episode(series, episode_id) or {}
    topic_title = str(subtopic.get("title") or episode.get("topic") or episode.get("title") or episode_id)
    raw_kw = episode.get("keywords")
    keywords = [str(k).strip() for k in raw_kw if str(k).strip()] if isinstance(raw_kw, list) else None

    res, md_path = run_research(
        topic_title,
        series.subject_dir,
        keywords=keywords,
        lang=series.language,
        force_web=force_web,
    )
    workspace = inspect_objective(project, series_key, episode_id)
    web_count = len(res.web)
    local_count = len(res.local)
    if web_count:
        message = (
            f"Found {web_count} cited web result(s) ({local_count} local hit(s)). "
            "All web facts are marked 'Needs teacher review' in Candidate source snippets."
        )
    elif res.web_used:
        message = f"Web search ran ({local_count} local hit(s)) but returned no usable results."
    else:
        message = f"Local sources already cover this topic ({local_count} local hit(s)); no web search needed."
    workspace.update({
        "ok": True,
        "research": {
            "topic": res.topic,
            "query": res.query,
            "web_used": bool(res.web_used),
            "web_count": web_count,
            "local_count": local_count,
            "notes": list(res.notes),
            "md_path": str(md_path),
            "status": "needs_review" if web_count else "local_only",
        },
        "message": message,
    })
    return workspace


def draft_evidence_for_objective(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    provider: str = "ollama",
    model: str | None = None,
    consent: bool = False,
    fallback_ollama_model: str | None = None,
) -> dict[str, Any]:
    """Draft structured passage-evidence line IDs for unresolved passage MCQs.

    Local direct matching runs first. Cloud providers require explicit consent=True.
    Only MCQs with a VERIFIED official answer and no teacher-supplied evidence_quote
    are eligible. Drafted quotes stay NEEDS_REVIEW and never verify crops.
    """
    from vlp.ai import cloud_explainer, evidence_drafter
    from vlp.lessons import lesson_prep

    pid = provider.strip().lower()
    if pid in cloud_explainer.CLOUD_PROVIDERS and not consent:
        raise PrepWorkspaceError(
            "Explicit user consent is required before sending passage excerpts to a cloud AI provider.",
            status=400,
        )
    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    video_status = _video_revision_status(series, episode_id)
    if video_status.get("protected"):
        raise PrepWorkspaceError(
            "This lesson is already approved or published. Changes require a new revision.",
            status=409,
        )

    backend = resolve_lesson_prep_backend()
    if backend is not None:
        record = backend.load_prepared_objective(series, episode_id)
        record_path = lesson_prep.prepared_objective_path(series, episode_id)
    else:
        record = _fallback_load_or_prepare(series, episode_id, mark_prepared=False)
        record_path = _fallback_template_path(series, episode_id)
        record = {"template": record["template"], "field_statuses": record["field_statuses"]}

    raw_tpl = record.get("template")
    tpl: dict[str, Any] = raw_tpl if isinstance(raw_tpl, dict) else {}
    raw_mcqs = tpl.get("mcqs")
    mcqs: list[Any] = raw_mcqs if isinstance(raw_mcqs, list) else []
    statuses = dict(record.get("field_statuses") or {})
    cache_dir = series.episode_dir(episode_id) / "evidence-draft-cache"

    results: list[dict[str, Any]] = []
    changed = False
    drafted_count = 0
    for idx, mcq in enumerate(mcqs):
        if not isinstance(mcq, dict) or not mcq.get("supporting_passage"):
            continue
        if statuses.get(f"mcqs.{idx}.answer") != "VERIFIED":
            results.append({"mcq": idx, "status": "needs_review", "reason": "Verify the official answer key first."})
            continue
        res = evidence_drafter.draft_question_evidence(
            mcq,
            provider=pid,
            model=model,
            language=series.language,
            consent=consent,
            cache_dir=cache_dir,
            sources_root=series.sources_root,
            fallback_ollama_model=fallback_ollama_model,
        )
        results.append({"mcq": idx, **res})
        if res.get("status") in ("drafted", "cached"):
            drafted_count += 1
            if res.get("evidence_quote") and not mcq.get("evidence_quote"):
                mcq["evidence_quote"] = res["evidence_quote"]
                statuses[f"mcqs.{idx}.evidence_quote"] = "NEEDS_REVIEW"
                changed = True
            mcq["evidence_draft"] = {
                "provider": res.get("provider"),
                "model": res.get("model"),
                "line_ids": list(res.get("line_ids") or []),
                "evidence_quotes": list(res.get("evidence_quotes") or []),
                "span_mode": res.get("span_mode"),
                "teaching_explanation": res.get("teaching_explanation"),
                "visual_type": res.get("visual_type"),
                "cached": bool(res.get("cached")),
                "needs_review": True,
                **({"fallback_from": res["fallback_from"]} if res.get("fallback_from") else {}),
            }
            changed = True

    backup: dict[str, Any] = {"backed_up": False, "revision_id": "", "files": []}
    if changed:
        backup = _backup_before_ollama(
            series,
            episode_id,
            [("prepared.json" if backend is not None else "syllabus-lesson.json", record_path)],
        )
        record["field_statuses"] = statuses
        if backend is not None:
            lesson_prep._recompute_record_statuses(record)
            lesson_prep.atomic_write_json(record_path, record)
        else:
            _atomic_write_json(record_path, record["template"])

    workspace = inspect_objective(project, series_key, episode_id)
    return {
        "ok": True,
        "provider": pid,
        "drafted_count": drafted_count,
        "results": results,
        "backup": backup,
        **workspace,
        **human_gate_flags(),
    }


def fill_missing_explanations_with_ollama(
    project: Project,
    series_key: str,
    episode_id: str,
    *,
    model: str | None = None,
) -> dict[str, Any]:
    """Draft empty/MISSING teacher explanations for one objective with local Ollama.

    Teacher-written text is never overwritten. Drafted fields are marked 'Needs teacher review',
    so they still block video rendering until the teacher checks them. Approve/signoff stay disabled.
    """
    from vlp.ai import ai_enhancer, ollama_explainer
    from vlp.lessons import lesson_prep

    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    video_status = _video_revision_status(series, episode_id)
    if video_status.get("protected"):
        raise PrepWorkspaceError(
            "This lesson is already approved or published. Changes require a new revision.",
            status=409,
        )

    status = ollama_explainer.check_ollama_status()
    if not status["available"]:
        raise PrepWorkspaceError(str(status["error"] or ollama_explainer.NOT_RUNNING_MESSAGE), status=503)
    chosen = (model or "").strip() or str(status.get("recommended_model") or "")
    if not chosen:
        raise PrepWorkspaceError(
            str(status.get("error") or "No Ollama model is installed. Install one, for example 'ollama pull qwen2.5:7b'."),
            status=409,
        )
    if chosen not in status["models"] and chosen + ":latest" not in status["models"]:
        raise PrepWorkspaceError(f"The Ollama model '{chosen}' is not installed on this computer.", status=400)

    backend = resolve_lesson_prep_backend()
    if backend is not None:
        record = backend.load_prepared_objective(series, episode_id)
        record_path = lesson_prep.prepared_objective_path(series, episode_id)
    else:
        record = _fallback_load_or_prepare(series, episode_id, mark_prepared=False)
        record_path = _fallback_template_path(series, episode_id)
        record = {"template": record["template"], "field_statuses": record["field_statuses"]}

    source_digest = str(record.get("source_fingerprint") or record.get("source_digest") or "")
    drafted = ai_enhancer.draft_missing_lesson_explanations(
        record,
        objective_id=episode_id,
        source_digest=source_digest,
        language=series.language,
        teaching_style=str((record.get("template") or {}).get("teaching_style") or "auto"),
        authoring_mode="local_hybrid",
        provider="ollama",
        model=chosen,
        cache_dir=project.output_dir / ".cache" / "ai-enhancer",
    )
    if not drafted["ok"]:
        raise PrepWorkspaceError(
            str(drafted.get("message") or "") or "Ollama could not draft explanations.",
            status=503,
        )

    filled_fields: list[str] = list(drafted["filled_fields"])
    backup: dict[str, Any] = {"backed_up": False, "revision_id": "", "files": []}
    teacher_path = exam_lesson.teacher_template_path(series, episode_id)
    teacher_copied: list[str] = []

    if filled_fields:
        lesson_path = series.lesson_path(episode_id)
        backup_paths = [("prepared.json" if backend is not None else "syllabus-lesson.json", record_path)]
        if teacher_path is not None:
            backup_paths.append(("teacher-template.json", teacher_path))
        backup_paths.append(("lesson.json", lesson_path))
        backup = _backup_before_ollama(series, episode_id, backup_paths)

        new_record = drafted["lesson_data"]
        statuses = dict(new_record.get("field_statuses") or {})
        for field in filled_fields:
            statuses[_ollama_status_key(field)] = "NEEDS_REVIEW"
        new_record["field_statuses"] = statuses
        if backend is not None:
            lesson_prep._recompute_record_statuses(new_record)
            lesson_prep.atomic_write_json(record_path, new_record)
        else:
            _atomic_write_json(record_path, new_record["template"])
            state_path = _fallback_state_path(series, episode_id)
            state = _load_json_dict(state_path)
            raw_saved = state.get("field_statuses")
            saved: dict[str, Any] = dict(raw_saved) if isinstance(raw_saved, dict) else {}
            for field in filled_fields:
                # fallback statuses use mcqs[1] bracket keys
                m = re.match(r"^mcqs\.(\d+)\.(.+)$", field)
                key = f"mcqs[{int(m.group(1)) + 1}].{m.group(2)}" if m else field
                saved[key] = "NEEDS_REVIEW"
            state["field_statuses"] = saved
            _atomic_write_json(state_path, state)

        if teacher_path is not None:
            teacher_tpl = _load_json_dict(teacher_path)
            if teacher_tpl:
                teacher_copied = _copy_drafted_fields(new_record["template"], teacher_tpl, filled_fields)
                if teacher_copied:
                    meta = teacher_tpl.get("meta")
                    if not isinstance(meta, dict):
                        meta = {}
                        teacher_tpl["meta"] = meta
                    meta["ollama_drafted"] = copy_meta = dict(
                        (new_record.get("meta") or {}).get("ollama_drafted") or {}
                    )
                    copy_meta["fields"] = teacher_copied
                    _atomic_write_json(teacher_path, teacher_tpl)

    workspace = inspect_objective(project, series_key, episode_id)
    count = len(filled_fields)
    if count:
        message = (
            f"Ollama drafted {count} missing explanation(s). They are marked 'Needs teacher review'. "
            "Please check them in the Advanced Content Editor."
        )
    else:
        message = " ".join(drafted["warnings"]) or "No missing explanations were drafted."
    workspace.update(
        {
            "ollama": {
                "model": chosen,
                "cached": bool(drafted.get("cached")),
                "provenance": drafted.get("provenance", {}),
                "style_recommendation": drafted.get("style_recommendation"),
                "filled_count": count,
                "filled_fields": filled_fields,
                "remaining_missing": drafted["remaining_missing"],
                "warnings": drafted["warnings"],
                "teacher_template_fields": teacher_copied,
                "backup": backup,
            },
            "cached": bool(drafted.get("cached")),
            "provenance": drafted.get("provenance", {}),
            "filled_count": count,
            "message": message,
        }
    )
    return workspace


def review_built_objective(project: Project, series_key: str, episode_id: str) -> dict[str, Any]:
    """Review the saved preview on a separate HTTP request. Never change the lesson or approval state."""
    from vlp.lessons.lesson import Lesson
    from vlp.sources import source_review

    series, _ = _resolve_series_and_episode(project, series_key, episode_id)
    if source_review.mode() == "off":
        return {"decision": "disabled", "findings": []}
    lesson_path = series.lesson_path(episode_id)
    root = series.sources_root
    try:
        lesson = Lesson.load(lesson_path)
        report = source_review.audit(lesson, root)
        if (Lesson.load(lesson_path).sha256() != lesson.sha256()
                or report["sources"] != source_review.fingerprint(source_review.inputs(lesson, root), root)):
            raise PrepWorkspaceError("Preview or sources changed. Rebuild the lesson.", status=409)
    except PrepWorkspaceError:
        raise
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as exc:
        raise PrepWorkspaceError("Cannot verify this preview. Check the lesson and its sources.", status=422) from exc
    return {key: report[key] for key in ("decision", "findings", "mode")}
