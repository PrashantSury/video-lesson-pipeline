"""Sprint 17 (Phase E / E4) dashboard workflow orchestration.

Wires E1 (guarded slide editor), E2 (quick actions, read-only evidence, storyboard
context, curriculum coverage workspace), and E3 (manual edit persistence & cache
recovery) into clean JSON-serializable payloads for the loopback dashboard.

Owner invariants preserved everywhere:
- Plain English messages only (no terminal commands).
- ChaiCode theme (chai_hybrid) remains the default.
- Approval, sign-off, and upload remain strictly human-gated (never auto-enabled).
- Only one guarded slide editor extending Planner Concept B & Chunks QA.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from functools import wraps
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

import yaml  # type: ignore[import-untyped]

from vlp.dashboard.coverage_workspace import (
    COVERAGE_STATUSES,
    CoverageItem,
    build_coverage_workspace,
)
from vlp.dashboard.edit_persistence import (
    EditLedger,
    record_manual_edit,
    recover_from_cache_mismatch,
)
from vlp.dashboard.slide_editor import (
    PRACTICE_PAUSE_MAX_MS,
    PRACTICE_PAUSE_MIN_MS,
    EditableSlideView,
    SlideEditConflictError,
    SlideFieldValidationError,
    SlideNotFoundError,
    SlideReadOnlyError,
    apply_slide_edit,
    compute_lesson_revision,
    inspect_lesson_slides,
)
from vlp.dashboard.slide_quick_actions import (
    DEFAULT_DASHBOARD_THEME,
    HUMAN_GATE_NOTE,
    StoryboardContext,
    apply_quick_action,
    build_slide_evidence_view,
    build_storyboard_preview,
    list_quick_actions_for_slide,
)
from vlp.qa.educational_qa import check_lesson_structure_and_explanations

DEFAULT_RENDERER_ID = "pillow_ffmpeg"
DEFAULT_EDITOR_ACTOR = "owner"
_BLOCKED_CROP_STATES = frozenset({"unverified", "pending", "rejected", "restricted", "blocked", "missing", "ambiguous"})
_IQ_SUBJECT_TOKENS = frozenset({"iq", "intelligence", "mental_ability", "mental-ability", "buddhimatta", "reasoning"})


class WorkflowPathError(ValueError):
    """Raised when a requested lesson path is invalid, missing, or escapes the workspace."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def default_ledger_path(lesson_path: str | Path) -> Path:
    """Return the sidecar EditLedger path for a lesson JSON file."""
    p = Path(lesson_path)
    return p.with_name(f"{p.stem}.edit-ledger.json")


def _human_gate_flags() -> dict[str, Any]:
    return {
        "approve_enabled": False,
        "signoff_enabled": False,
        "upload_enabled": False,
        "human_gate_note": HUMAN_GATE_NOTE,
    }


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    """Atomically write UTF-8 JSON to path using a temp file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(dict(data), ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _load_lesson_json(lesson_path: Path) -> dict[str, Any]:
    if not lesson_path.is_file():
        raise FileNotFoundError(f"Lesson file was not found: {lesson_path.name}.")
    try:
        raw = json.loads(lesson_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SlideFieldValidationError("The lesson file could not be read as valid JSON.") from exc
    if not isinstance(raw, dict):
        raise SlideFieldValidationError("The lesson file must contain a JSON object.")
    return raw


def _load_or_init_ledger(ledger_path: Path, lesson_id: str) -> EditLedger:
    if ledger_path.is_file():
        return EditLedger.load_json(ledger_path)
    return EditLedger(lesson_id=lesson_id)


def _lesson_id_of(lesson: Mapping[str, Any], lesson_path: Path) -> str:
    for key in ("lesson_id", "id", "episode_id"):
        val = lesson.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return lesson_path.stem


def _extract_raw_slides(lesson: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return raw slide dicts in order for both legacy slides and V2 beats lessons."""
    container_key = next(
        (key for key in ("slides", "chunks", "beats", "scenes") if isinstance(lesson.get(key), list)), "slides"
    )
    raw_items = lesson.get(container_key)
    if not isinstance(raw_items, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, Mapping):
            inner = item.get("slide")
            if isinstance(inner, Mapping) and "kind" not in item:
                out.append(dict(inner))
            else:
                out.append(dict(item))
    return out


_E1_TO_E2_KIND: dict[str, str] = {
    "hook": "title",
    "text": "concept",
    "steps": "worked_example",
    "flow": "concept",
    "guided_application": "worked_example",
    "misconception": "concept",
}


def _normalize_slide_for_e2(raw_slide: Mapping[str, Any], view: EditableSlideView) -> dict[str, Any]:
    """Build a non-mutated slide dict carrying canonical kind and id for E2 helpers."""
    slide = copy.deepcopy(dict(raw_slide))
    slide["kind"] = _E1_TO_E2_KIND.get(view.kind, view.kind)
    slide.setdefault("slide_id", view.slide_id)
    slide.setdefault("content_id", view.slide_id)
    if "bullets" not in slide and isinstance(view.fields.get("bullets"), list):
        slide["bullets"] = list(view.fields["bullets"])
    if "narration" not in slide and view.fields.get("narration") is not None:
        slide["narration"] = copy.deepcopy(view.fields["narration"])
    return slide


def _build_storyboard_lesson(
    lesson: Mapping[str, Any],
    views: Sequence[EditableSlideView],
    raw_slides: Sequence[Mapping[str, Any]],
    lesson_id: str,
) -> dict[str, Any]:
    """Prepare a normalized copy of lesson so E2 build_storyboard_preview handles legacy and V2 beats."""
    slides_for_preview = [
        _normalize_slide_for_e2(raw_slides[idx], view)
        if idx < len(raw_slides)
        else {"slide_id": view.slide_id, "kind": view.kind}
        for idx, view in enumerate(views)
    ]
    return {
        "lesson_id": lesson_id,
        "title": str(lesson.get("title") or lesson.get("topic") or lesson_id),
        "theme": str(lesson.get("theme") or DEFAULT_DASHBOARD_THEME),
        "slides": slides_for_preview,
    }


def resolve_workspace_lesson_path(
    workspace_root: str | Path,
    *,
    path: str | None = None,
    lesson_id: str | None = None,
) -> Path:
    """Safely resolve a lesson JSON path within workspace_root, rejecting traversal or escapes."""
    root = Path(workspace_root).resolve()
    raw_path = (path or "").strip()
    raw_id = (lesson_id or "").strip()

    if raw_path:
        if "\x00" in raw_path or raw_path.startswith("\\"):
            raise WorkflowPathError(403, "That lesson path is not allowed.")
        candidate_rel = Path(raw_path)
        if candidate_rel.is_absolute():
            resolved = candidate_rel.resolve()
            if not resolved.is_relative_to(root):
                raise WorkflowPathError(403, "Lesson files must stay inside the project workspace.")
        else:
            if ".." in candidate_rel.parts:
                raise WorkflowPathError(403, "Lesson paths cannot step outside the project workspace.")
            candidate = root / candidate_rel
            resolved = candidate.resolve()
            if not resolved.is_relative_to(root):
                raise WorkflowPathError(403, "Lesson files must stay inside the project workspace.")
        if resolved.suffix.lower() != ".json":
            raise WorkflowPathError(400, "Only JSON lesson files can be opened in the slide editor.")
        if not resolved.is_file():
            raise WorkflowPathError(404, "The requested lesson file was not found.")
        return resolved

    if raw_id:
        if "/" in raw_id or "\\" in raw_id or ".." in raw_id or "\x00" in raw_id:
            raise WorkflowPathError(403, "That lesson identifier is not allowed.")
        search_dirs = [root / "content", root / "lessons", root / "output"]
        for base_dir in search_dirs:
            if not base_dir.is_dir():
                continue
            for json_file in sorted(base_dir.rglob("*.json")):
                if json_file.name.endswith(".edit-ledger.json"):
                    continue
                resolved = json_file.resolve()
                if not resolved.is_relative_to(root):
                    continue
                if json_file.stem == raw_id:
                    return resolved
                try:
                    data = json.loads(json_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(data, Mapping) and str(data.get("lesson_id") or data.get("id") or "") == raw_id:
                    return resolved
        raise WorkflowPathError(404, f"Lesson '{raw_id}' was not found in the workspace.")

    raise WorkflowPathError(400, "Provide a lesson path or lesson_id.")


# The dashboard serves concurrent requests in one process. Keep revision
# checks and both writes together, including nested quick-action saves.
_editor_lock = threading.RLock()
_P = ParamSpec("_P")
_R = TypeVar("_R")


def lesson_write_lock() -> threading.RLock:
    """Shared lock for every in-process read-modify-write of a lesson JSON file."""
    return _editor_lock


def _serialized(fn: Callable[_P, _R]) -> Callable[_P, _R]:
    @wraps(fn)
    def guarded(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        with _editor_lock:
            return fn(*args, **kwargs)
    return guarded


def _editor_diagnostics(
    lesson: Mapping[str, Any], raw_slides: Sequence[Mapping[str, Any]], views: Sequence[EditableSlideView]
) -> dict[str, Any]:
    """Run shared QA against the same ordered slides and identities the drawer displays."""
    slides = []
    for raw, view in zip(raw_slides, views, strict=True):
        slide = {**raw, "id": view.slide_id, "kind": raw.get("kind") or view.kind}
        if "say" not in slide and "narration" in slide:
            narration = slide["narration"]
            slide["say"] = narration if isinstance(narration, list) else [narration]
        slides.append(slide)
    findings = check_lesson_structure_and_explanations({**lesson, "slides": slides})
    targets = {view.slide_id for view in views}
    items: list[dict[str, Any]] = []
    for finding in findings:
        message = finding.message
        slide_id = ""
        for marker in ("Slide ", "MCQ ", "Practice slide "):
            if message.startswith(marker):
                candidate = message.removeprefix(marker).partition(" ")[0].rstrip(":,;.")
                if candidate in targets:
                    slide_id = candidate
                break
        action = "Review the lesson content before building or rendering."
        if slide_id:
            action = "Open the affected slide and correct the reported content."
        elif finding.code == "missing_required_stage":
            action = "Add the missing teaching stage in Lesson Prep before editing slides."
        items.append({
            "code": finding.code,
            "severity": finding.severity,
            "message": message,
            "slide_id": slide_id,
            "action": action,
        })
    blocking = [item for item in items if item["severity"] == "blocking"]
    review = [item for item in items if item["severity"] == "review"]
    return {
        "status": "blocked" if blocking else ("needs_review" if review else "ready"),
        "blocking_count": len(blocking),
        "review_count": len(review),
        "items": items,
    }


@_serialized
def load_lesson_editor_payload(
    lesson_path: str | Path,
    *,
    ledger_path: str | Path | None = None,
    planner_context: StoryboardContext | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Load the full editor payload for one lesson: slides, quick actions, evidence, storyboard & ledger."""
    path_obj = Path(lesson_path)
    lesson = _load_lesson_json(path_obj)
    lesson_id = _lesson_id_of(lesson, path_obj)
    revision = compute_lesson_revision(lesson)
    views = inspect_lesson_slides(lesson)
    raw_slides = _extract_raw_slides(lesson)

    resolved_ledger_path = Path(ledger_path) if ledger_path is not None else default_ledger_path(path_obj)
    ledger = _load_or_init_ledger(resolved_ledger_path, lesson_id)

    from vlp.qa.truth_verifier import verify_slide_truth_all_subjects

    lesson_lang = str(lesson.get("language") or "mr")
    raw_meta = lesson.get("meta")
    lesson_subj = str(raw_meta.get("subject") or "") if isinstance(raw_meta, Mapping) else ""
    slide_entries: list[dict[str, Any]] = []
    truth_counts: dict[str, int] = {
        "key_verified": 0, "math_verified": 0, "rule_verified": 0, "error_blocked": 0, "needs_review": 0,
    }
    for idx, view in enumerate(views):
        raw_slide = raw_slides[idx] if idx < len(raw_slides) else {}
        e2_slide = _normalize_slide_for_e2(raw_slide, view)
        quick_actions = [desc.to_dict() for desc in list_quick_actions_for_slide(e2_slide)] if view.editable else []
        evidence = build_slide_evidence_view(e2_slide).to_dict()
        truth = verify_slide_truth_all_subjects(
            raw_slide,
            subject=str(raw_slide.get("subject") or lesson_subj),
            language=str(raw_slide.get("language") or lesson_lang),
        )
        av = raw_slide.get("answer_verification")
        truth["source_grounding"] = {
            "answer_verification": dict(av) if isinstance(av, Mapping) else None,
            "paper_ref": str(raw_slide.get("paper_ref") or "").strip() or None,
            "question_ref": dict(raw_slide["question_ref"]) if isinstance(raw_slide.get("question_ref"), Mapping) else None,
            "citation_count": len(evidence.get("citations") or []),
            "has_evidence": bool(evidence.get("has_evidence")),
        }
        truth_counts[truth["status"]] = truth_counts.get(truth["status"], 0) + 1
        entry = view.to_dict()
        entry["quick_actions"] = quick_actions
        entry["evidence"] = evidence
        entry["truth"] = truth
        slide_entries.append(entry)

    storyboard_lesson = _build_storyboard_lesson(lesson, views, raw_slides, lesson_id)
    storyboard = build_storyboard_preview(storyboard_lesson, planner_context=planner_context).to_dict()
    theme = str(lesson.get("theme") or DEFAULT_DASHBOARD_THEME)

    return {
        "lesson_id": lesson_id,
        "lesson_path": str(path_obj),
        "lesson_revision": revision,
        "truth_summary": truth_counts,
        "theme": theme,
        "slide_count": len(slide_entries),
        "slides": slide_entries,
        "diagnostics": _editor_diagnostics(lesson, raw_slides, views),
        "storyboard": storyboard,
        "edit_ledger": {
            "ledger_path": str(resolved_ledger_path),
            "requires_fresh_qa": ledger.requires_fresh_qa,
            "manual_edit_count": len(ledger.edits),
            "provenance_count": len(ledger.provenance_log),
            "current_revision": ledger.current_revision,
            "qa_verified_at_utc": ledger.qa_verified_at_utc,
        },
        **_human_gate_flags(),
    }


def recheck_slide_truth(
    lesson_path: str | Path,
    slide_id: str,
    *,
    authoring_mode: str = "deterministic",
    provider: str = "",
    model: str | None = None,
    external_consent: bool = False,
    caller: Any | None = None,
) -> dict[str, Any]:
    """Read-only re-check combining Layer 1 exact math verifier and optional Layer 2 blind critic."""
    from vlp.ai.blind_critic import run_blind_critic
    from vlp.qa.truth_verifier import verify_slide_truth_all_subjects

    path_obj = Path(lesson_path)
    lesson = _load_lesson_json(path_obj)
    raw_slides = _extract_raw_slides(lesson)
    target = next((s for s in raw_slides if str(s.get("id") or "") == slide_id), None)
    if target is None:
        raise ValueError(f"Slide '{slide_id}' not found in lesson '{path_obj.name}'.")
    raw_meta = lesson.get("meta")
    meta: Mapping[str, Any] = raw_meta if isinstance(raw_meta, Mapping) else {}
    lang = str(target.get("language") or lesson.get("language") or "mr")
    subj = str(target.get("subject") or meta.get("subject") or "")
    truth = verify_slide_truth_all_subjects(target, subject=subj, language=lang)
    critic = run_blind_critic(
        target,
        subject=str(meta.get("subject") or ""),
        language=lang,
        objective=str(meta.get("syllabus_objective_id") or lesson.get("title") or ""),
        source_snippet=str(target.get("source_excerpt") or ""),
        authoring_mode=authoring_mode,
        provider=provider,
        model=model,
        external_consent=external_consent,
        caller=caller,
    )
    if critic.get("status") in {"disagree", "issue_found"} and truth["status"] != "error_blocked":
        truth["status"] = "needs_review"
        truth["badge"] = "yellow"
        truth["label"] = "Critic Disagreement — Needs Review"
    truth["critic"] = critic
    return {"slide_id": slide_id, "truth": truth}


@_serialized
def save_slide_edit_workflow(
    lesson_path: str | Path,
    slide_id: str,
    patch: Mapping[str, Any],
    expected_revision: str,
    *,
    ledger_path: str | Path | None = None,
    lock_owner: str | None = None,
    current_lock_owner: str | None = None,
    renderer_id: str = DEFAULT_RENDERER_ID,
    voice_id: str = "",
    theme_id: str = DEFAULT_DASHBOARD_THEME,
    editor_actor: str = DEFAULT_EDITOR_ACTOR,
    reason: str = "",
) -> dict[str, Any]:
    """Validate and apply one guarded slide edit, atomically saving JSON and persisting E3 EditLedger."""
    path_obj = Path(lesson_path)
    lesson = _load_lesson_json(path_obj)
    lesson_id = _lesson_id_of(lesson, path_obj)
    resolved_ledger_path = Path(ledger_path) if ledger_path is not None else default_ledger_path(path_obj)
    ledger = _load_or_init_ledger(resolved_ledger_path, lesson_id)

    result = apply_slide_edit(
        lesson,
        slide_id,
        patch,
        expected_revision,
        lock_owner=lock_owner,
        current_lock_owner=current_lock_owner,
        renderer_id=renderer_id,
        voice_id=voice_id,
        theme_id=theme_id,
    )

    if not result.no_op:
        ledger = record_manual_edit(
            ledger,
            result,
            renderer_id=renderer_id,
            voice_id=voice_id,
            theme_id=theme_id,
            editor_actor=editor_actor,
            reason=reason,
        )
        _atomic_write_json(path_obj, result.lesson)
        try:
            ledger.save_json(resolved_ledger_path)
        except Exception:
            _atomic_write_json(path_obj, lesson)
            raise
        summary = (
            f"Saved changes to slide {result.slide_id} ({', '.join(result.changed_fields)}). "
            f"Marked {len(result.dirty_chunk_ids)} chunk(s) for re-render while keeping "
            f"{len(result.unchanged_chunk_ids)} chunk(s) cached. Fresh quality review is required before sign-off."
        )
    else:
        summary = f"No changes were needed for slide {result.slide_id}; existing chunks and review state are unchanged."

    return {
        "ok": True,
        "lesson_id": result.lesson_id or lesson_id,
        "slide_id": result.slide_id,
        "chunk_id": result.chunk_id,
        "kind": result.kind,
        "no_op": result.no_op,
        "changed_fields": list(result.changed_fields),
        "before_revision": result.before_revision,
        "after_revision": result.after_revision,
        "dirty_chunk_ids": list(result.dirty_chunk_ids),
        "unchanged_chunk_ids": list(result.unchanged_chunk_ids),
        "restitch_plan": result.restitch_plan.to_dict(),
        "approval_invalidated": result.approval_invalidated,
        "signoff_invalidated": result.signoff_invalidated,
        "requires_fresh_qa": result.requires_fresh_qa or ledger.requires_fresh_qa,
        "invalidation_reason": result.invalidation_reason,
        "manual_edit_count": len(ledger.edits),
        "summary": summary,
        "theme": theme_id,
        **_human_gate_flags(),
    }


def _translate_quick_action_patch(
    view: EditableSlideView,
    qa_patch: Mapping[str, Any],
) -> dict[str, Any]:
    """Translate E2 QuickActionResult patch keys into canonical E1 editable slide fields."""
    allowed = set(view.editable_fields)
    translated: dict[str, Any] = {}

    for key, val in qa_patch.items():
        if key in allowed:
            translated[key] = copy.deepcopy(val)
            continue
        if key == "points" and "bullets" in allowed:
            translated["bullets"] = copy.deepcopy(val)
            continue
        if key in {"text", "subtitle"}:
            if "body" in allowed:
                translated["body"] = copy.deepcopy(val)
            elif "on_screen_text" in allowed:
                translated["on_screen_text"] = copy.deepcopy(val)
            continue
        if key == "say" and "narration" in allowed:
            translated["narration"] = copy.deepcopy(val)
            continue
        if key == "pause_sec" and "practice_pause_ms" in allowed:
            enabled = qa_patch.get("pause_enabled", True)
            if enabled and isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0:
                ms = int(round(float(val) * 1000))
                ms = max(PRACTICE_PAUSE_MIN_MS, min(PRACTICE_PAUSE_MAX_MS, ms))
                translated["practice_pause_ms"] = ms
            elif not enabled:
                translated["practice_pause_ms"] = PRACTICE_PAUSE_MIN_MS
            continue
        if key in {"pause_enabled", "target_duration_sec", "duration_sec", "pace"}:
            continue

    return translated


@_serialized
def apply_quick_action_workflow(
    lesson_path: str | Path,
    slide_id: str,
    action_id: str,
    expected_revision: str,
    *,
    payload: Mapping[str, Any] | None = None,
    ledger_path: str | Path | None = None,
    lock_owner: str | None = None,
    current_lock_owner: str | None = None,
    renderer_id: str = DEFAULT_RENDERER_ID,
    voice_id: str = "",
    theme_id: str = DEFAULT_DASHBOARD_THEME,
    editor_actor: str = DEFAULT_EDITOR_ACTOR,
) -> dict[str, Any]:
    """Run an E2 quick action and feed any resulting patch through E1 + E3 persistence."""
    path_obj = Path(lesson_path)
    lesson = _load_lesson_json(path_obj)
    lesson_id = _lesson_id_of(lesson, path_obj)

    current_revision = compute_lesson_revision(lesson)
    if not isinstance(expected_revision, str) or not expected_revision.strip():
        raise SlideEditConflictError("Provide the current lesson revision before applying a quick action.")
    if expected_revision.strip() != current_revision:
        raise SlideEditConflictError(
            "This lesson changed since you loaded it. Reload the latest version before applying a quick action."
        )

    views = inspect_lesson_slides(lesson)
    raw_slides = _extract_raw_slides(lesson)
    target_idx: int | None = None
    for idx, view in enumerate(views):
        if view.slide_id == slide_id:
            target_idx = idx
            break
    if target_idx is None:
        raise SlideNotFoundError(f"Slide '{slide_id}' was not found in this lesson.")

    view = views[target_idx]
    if view.read_only:
        raise SlideReadOnlyError(view.reason or f"Slide '{slide_id}' is read-only and cannot be edited.")

    raw_slide = raw_slides[target_idx] if target_idx < len(raw_slides) else {}
    e2_slide = _normalize_slide_for_e2(raw_slide, view)
    qa_result = apply_quick_action(e2_slide, action_id, payload)

    if not qa_result.applied and not qa_result.no_op:
        raise SlideFieldValidationError(qa_result.summary)

    resolved_ledger_path = Path(ledger_path) if ledger_path is not None else default_ledger_path(path_obj)
    ledger = _load_or_init_ledger(resolved_ledger_path, lesson_id)

    def _noop_response() -> dict[str, Any]:
        return {
            "ok": True,
            "lesson_id": lesson_id,
            "slide_id": view.slide_id,
            "chunk_id": view.chunk_id,
            "kind": view.kind,
            "no_op": True,
            "changed_fields": [],
            "before_revision": current_revision,
            "after_revision": current_revision,
            "dirty_chunk_ids": [],
            "unchanged_chunk_ids": [v.chunk_id for v in views],
            "restitch_plan": {
                "dirty_chunk_ids": [],
                "unchanged_chunk_ids": [v.chunk_id for v in views],
                "restitch_required": False,
                "artifacts_to_refresh": [],
            },
            "approval_invalidated": False,
            "signoff_invalidated": False,
            "requires_fresh_qa": ledger.requires_fresh_qa,
            "invalidation_reason": "",
            "manual_edit_count": len(ledger.edits),
            "summary": qa_result.summary,
            "quick_action": qa_result.to_dict(),
            "warnings": list(qa_result.warnings),
            "theme": theme_id,
            **_human_gate_flags(),
        }

    if qa_result.no_op or not qa_result.patch:
        return _noop_response()

    canonical_patch = _translate_quick_action_patch(view, qa_result.patch)
    if not canonical_patch:
        return _noop_response()

    saved = save_slide_edit_workflow(
        path_obj,
        slide_id,
        canonical_patch,
        expected_revision,
        ledger_path=resolved_ledger_path,
        lock_owner=lock_owner,
        current_lock_owner=current_lock_owner,
        renderer_id=renderer_id,
        voice_id=voice_id,
        theme_id=theme_id,
        editor_actor=editor_actor,
        reason=f"quick_action:{action_id}",
    )
    saved["quick_action"] = qa_result.to_dict()
    saved["warnings"] = list(qa_result.warnings)
    return saved


def _slide_has_blocked_crop(slide: Mapping[str, Any]) -> bool:
    if bool(slide.get("crop_blocked")):
        return True
    slot_state = str(slide.get("visual_slot_state") or "").strip().lower()
    if slot_state == "blocked_unverified_crop":
        return True
    for key in ("s10_02_review_status", "s10_02_status", "crop_review_status"):
        if str(slide.get(key) or "").strip().lower() in _BLOCKED_CROP_STATES:
            return True
    crop = slide.get("crop")
    if isinstance(crop, Mapping):
        if crop.get("verified") is False:
            return True
        if str(crop.get("review_status") or crop.get("status") or "").strip().lower() in _BLOCKED_CROP_STATES:
            return True
    return False


def _collect_workspace_coverage_items(workspace_root: Path) -> list[CoverageItem]:
    """Scan workspace metadata honestly to build CoverageItem records without inflating denominators."""
    items: list[CoverageItem] = []
    seen_ids: set[str] = set()

    for manifest_rel in ("output/coverage_items.json", "content/coverage_items.json", "coverage_items.json"):
        manifest_path = workspace_root / manifest_rel
        if manifest_path.is_file():
            try:
                raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw_manifest = None
            raw_list = (
                raw_manifest.get("items")
                if isinstance(raw_manifest, Mapping)
                else raw_manifest if isinstance(raw_manifest, list) else None
            )
            if isinstance(raw_list, list):
                for entry in raw_list:
                    if isinstance(entry, Mapping):
                        item = CoverageItem.from_dict(entry)
                        if item.item_id not in seen_ids:
                            seen_ids.add(item.item_id)
                            items.append(item)

    series_meta: dict[str, dict[str, Any]] = {}
    series_dir = workspace_root / "content" / "series"
    if series_dir.is_dir():
        for yaml_file in sorted(series_dir.glob("*.yaml")):
            try:
                parsed = yaml.safe_load(yaml_file.read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError):
                continue
            if isinstance(parsed, Mapping):
                series_meta[yaml_file.stem] = dict(parsed)

    lesson_dirs = [workspace_root / "content", workspace_root / "lessons"]
    for base_dir in lesson_dirs:
        if not base_dir.is_dir():
            continue
        for json_file in sorted(base_dir.rglob("*.json")):
            if json_file.name.endswith(".edit-ledger.json") or json_file.name == "coverage_items.json":
                continue
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, Mapping):
                continue
            if not (isinstance(data.get("slides"), list) or isinstance(data.get("beats"), list)):
                continue

            lesson_id = _lesson_id_of(data, json_file)
            item_id = str(data.get("item_id") or lesson_id)
            if item_id in seen_ids:
                continue

            series_id = str(data.get("series_id") or data.get("series") or json_file.parent.name)
            meta = series_meta.get(series_id, {})
            exam = str(data.get("exam") or meta.get("exam") or "unknown")
            class_level = str(data.get("class_level") or meta.get("class_level") or meta.get("class") or "general")
            subject = str(data.get("subject") or meta.get("subject") or "general")
            topic = str(data.get("topic") or data.get("title") or lesson_id)
            medium = str(data.get("medium") or data.get("language") or meta.get("language") or "marathi")

            subject_lower = subject.strip().lower()
            is_iq = any(tok in subject_lower for tok in _IQ_SUBJECT_TOKENS)
            textbook_required = bool(data.get("textbook_required", not is_iq))
            raw_source_mode = str(
                data.get("source_mode")
                or ("textbookless_iq" if is_iq and not textbook_required else "textbook_backed")
            )

            raw_status = str(data.get("coverage_status") or data.get("status") or "").strip().upper()
            raw_slides = _extract_raw_slides(data)
            blocked_crop = any(_slide_has_blocked_crop(s) for s in raw_slides)

            if raw_status in COVERAGE_STATUSES:
                status = raw_status
                reason = str(data.get("coverage_reason") or data.get("reason") or "")
            elif blocked_crop:
                status = "BLOCKED"
                reason = "One or more textbook crops still require human verification."
            elif not raw_slides:
                status = "BLOCKED"
                reason = "Lesson does not contain any slides yet."
            elif textbook_required and data.get("textbook_missing"):
                status = "BLOCKED"
                reason = "Required textbook source is missing."
            else:
                status = "READY"
                reason = (
                    "Textbookless IQ lesson is ready from the syllabus."
                    if is_iq and not textbook_required
                    else "Lesson content is ready for production review."
                )

            seen_ids.add(item_id)
            items.append(
                CoverageItem(
                    item_id=item_id,
                    objective_id=str(data.get("objective_id") or lesson_id),
                    exam=exam,
                    class_level=class_level,
                    subject=subject,
                    topic=topic,
                    status=status,
                    source_mode=raw_source_mode,
                    medium=medium,
                    textbook_required=textbook_required,
                    reason=reason,
                    series_id=series_id,
                    lesson_id=lesson_id,
                )
            )

    return items


def get_coverage_workspace_payload(
    workspace_root: str | Path,
    *,
    query: str = "",
    status: str | None = None,
    subject: str | None = None,
    exam: str | None = None,
    source_mode: str | None = None,
    page: int = 1,
    page_size: int = 25,
    sort_by: str = "item_id",
    sort_desc: bool = False,
) -> dict[str, Any]:
    """Build an honest Curriculum Coverage Workspace payload from workspace metadata."""
    root = Path(workspace_root).resolve()
    items = _collect_workspace_coverage_items(root)
    workspace = build_coverage_workspace(
        items,
        search=query,
        status=status,
        subject=subject,
        exam=exam,
        source_mode=source_mode,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_desc=sort_desc,
    )
    return workspace.to_dict()


@_serialized
def recover_lesson_cache_workflow(
    lesson_path: str | Path,
    cached_state: Mapping[str, Any],
    *,
    ledger_path: str | Path | None = None,
    renderer_id: str | None = None,
    voice_id: str | None = None,
    theme_id: str | None = None,
) -> dict[str, Any]:
    """Recover from upstream regeneration or cache mismatch while preserving manual edits."""
    path_obj = Path(lesson_path)
    current_lesson = _load_lesson_json(path_obj)
    lesson_id = _lesson_id_of(current_lesson, path_obj)
    resolved_ledger_path = Path(ledger_path) if ledger_path is not None else default_ledger_path(path_obj)
    ledger = _load_or_init_ledger(resolved_ledger_path, lesson_id)

    plan = recover_from_cache_mismatch(
        cached_state,
        current_lesson,
        ledger,
        renderer_id=renderer_id,
        voice_id=voice_id,
        theme_id=theme_id,
    )

    if plan.preserved_manual_slide_ids and plan.lesson != current_lesson:
        _atomic_write_json(path_obj, plan.lesson)

    payload = plan.to_dict()
    payload["lesson_id"] = lesson_id
    payload["theme"] = theme_id or DEFAULT_DASHBOARD_THEME
    payload.update(_human_gate_flags())
    return payload


def _find_series_episode(
    project: Any,
    lesson_path: Path,
    *,
    series_key: str | None = None,
    episode_id: str | None = None,
) -> tuple[Any | None, str | None]:
    """Locate the (Series, episode_id) in project matching a lesson JSON path."""
    resolved = lesson_path.resolve()
    if series_key and episode_id:
        try:
            s = project.series(series_key)
            return s, episode_id
        except Exception:
            pass
    try:
        series_list = list(project.series_list())
    except Exception:
        series_list = []
    for s in series_list:
        for ep in (s.data.get("episodes") or []):
            eid = str(ep.get("id") or "")
            if not eid:
                continue
            try:
                if s.lesson_path(eid).resolve() == resolved:
                    return s, eid
            except Exception:
                continue
    return None, None


@_serialized
def rerender_dirty_chunks_workflow(
    project: Any,
    lesson_path: str | Path,
    dirty_chunk_ids: Sequence[str] | None = None,
    *,
    series_key: str | None = None,
    episode_id: str | None = None,
    no_stitch: bool = False,
    tts_provider: str | None = None,
) -> dict[str, Any]:
    """Re-render only the changed slide chunks for an edited lesson and restitch final.mp4.

    Never approves, signs off, or publishes an episode. If the lesson has not been rendered yet,
    reports a clear plain-English status without failing.
    """
    from vlp.delivery import chunks as vlp_chunks
    from vlp.lessons.exam_lesson import render_block_reason
    from vlp.lessons.lesson import Lesson, LessonError
    from vlp.pipeline import Pipeline, StateError

    path_obj = Path(lesson_path)
    if not path_obj.is_file():
        raise FileNotFoundError(f"Lesson file not found: {path_obj}")

    series, ep_id = _find_series_episode(
        project, path_obj, series_key=series_key, episode_id=episode_id,
    )
    if series is None or not ep_id:
        return {
            "rerendered": False,
            "status": "not_linked",
            "rendered_chunks": [],
            "reused_chunks": [],
            "stitched": False,
            "message": "Slide saved. Link this lesson to a series in Planner to build its video.",
            **_human_gate_flags(),
        }

    fallback_label = series.path.stem if hasattr(series, "path") else getattr(series, "name", "")
    series_label = str(getattr(series, "key", None) or fallback_label)
    pipe = Pipeline(series) if tts_provider is None else Pipeline(series, tts_provider=tts_provider)
    with pipe.store.open() as st:
        ep = st.episode(ep_id)
        pipe.sync(ep)
        state = ep.state
        if state == "uploaded":
            return {
                "rerendered": False,
                "status": "uploaded_frozen",
                "series": series_label,
                "episode": ep_id,
                "rendered_chunks": [],
                "reused_chunks": [],
                "stitched": False,
                "message": "This episode is already uploaded and locked. Create a new episode for changes.",
                **_human_gate_flags(),
            }
        if not ep.at_least("reviewed"):
            return {
                "rerendered": False,
                "status": "saved_only",
                "series": series_label,
                "episode": ep_id,
                "rendered_chunks": [],
                "reused_chunks": [],
                "stitched": False,
                "message": "Slide saved. Start a video build from Planner when you are ready to render.",
                **_human_gate_flags(),
            }

    lesson = Lesson.load(path_obj)
    block_reason = render_block_reason(lesson.data)
    if block_reason:
        return {
            "rerendered": False,
            "status": "blocked",
            "series": series_label,
            "episode": ep_id,
            "rendered_chunks": [],
            "reused_chunks": [],
            "stitched": False,
            "message": block_reason,
            **_human_gate_flags(),
        }
    infos = vlp_chunks.derive(lesson.slides)
    known_ids = {info.id for info in infos}
    matched_chunks = [cid for cid in (dirty_chunk_ids or []) if cid in known_ids]

    try:
        render_res = pipe.render(ep_id, chunk=matched_chunks or None, no_stitch=no_stitch)
    except (StateError, LessonError) as exc:
        return {
            "rerendered": False,
            "status": "error",
            "series": series_label,
            "episode": ep_id,
            "rendered_chunks": [],
            "reused_chunks": [],
            "stitched": False,
            "message": str(exc),
            **_human_gate_flags(),
        }

    rendered = list(render_res.get("rendered") or [])
    reused = list(render_res.get("reused") or [])
    skipped = bool(render_res.get("skipped"))
    stitched = bool(render_res.get("stitched"))
    if skipped or not rendered:
        msg = "Video is already up to date with your latest slide edits."
    elif stitched:
        msg = (
            f"Updated {len(rendered)} changed slide(s) and rebuilt the video "
            f"({len(reused)} unchanged slide(s) reused)."
        )
    else:
        msg = f"Updated {len(rendered)} changed slide preview chunk(s)."

    return {
        "rerendered": not skipped and bool(rendered),
        "status": "skipped" if skipped else "updated",
        "series": series_label,
        "episode": ep_id,
        "rendered_chunks": rendered,
        "reused_chunks": reused,
        "stitched": stitched,
        "message": msg,
        **_human_gate_flags(),
    }
