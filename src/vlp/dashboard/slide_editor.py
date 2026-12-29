"""Guarded per-slide editor service for the Sprint 17 (Phase E) dashboard editor.

Package E1 (former Sprint 12.1). Pure stdlib plus existing repo modules; no new dependencies.

Invariants enforced here:

* Legacy Lesson JSON (slides / chunks) and V2 beats lessons are both supported.
* Slides can never be inserted, deleted or reordered (SlideStructuralChangeError).
* Optimistic revision locking: every lesson and slide exposes a deterministic revision
  (canonical SHA-256 of editable content). apply_slide_edit requires expected_revision.
* Only whitelisted fields may change; identity, review, rights, approval, signoff and provenance
  fields are always rejected, so human gates (S10-02 crop verification, approval, signoff) can
  never be mutated through a slide edit.
* No-op edits change nothing: no dirty chunk, no re-render, no approval invalidation.
* Real edits dirty only the chunk(s) whose Sprint 16 ChunkFingerprint actually changed and
  invalidate prior QA, approval and signoff.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from vlp.delivery import chunks as chunks_mod
from vlp.lessons.contextual_layouts import LAYOUT_FAMILIES
from vlp.lessons.lesson import KINDS
from vlp.util import sha256_json
from vlp.visuals.timeline_cues import (
    DEFAULT_RENDERER_ID,
    MIN_PRACTICE_PAUSE_MS,
    ChunkFingerprint,
    build_legacy_fallback_timeline,
    build_scene_timeline,
    compute_chunk_fingerprint,
    diff_changed_chunks,
)

APPROVED_LAYOUT_FAMILIES: tuple[str, ...] = tuple(LAYOUT_FAMILIES)
PRACTICE_PAUSE_MIN_MS = MIN_PRACTICE_PAUSE_MS
PRACTICE_PAUSE_MAX_MS = 30_000
DEFAULT_SCENE_DURATION_MS = 8000
MAX_TEXT_LENGTH = 2000
MAX_LIST_ITEMS = 12

LEGACY_SLIDE_KINDS: tuple[str, ...] = tuple(KINDS)
BEAT_SLIDE_KINDS: tuple[str, ...] = ("hook", "concept", "guided_application", "misconception", "practice", "recap")
SUPPORTED_SLIDE_KINDS: tuple[str, ...] = LEGACY_SLIDE_KINDS + tuple(k for k in BEAT_SLIDE_KINDS if k not in LEGACY_SLIDE_KINDS)

_DIAGRAM_REQUEST_FIELDS: tuple[str, ...] = ("visual_mode", "diagram_request")

ALLOWED_FIELDS_BY_KIND: dict[str, tuple[str, ...]] = {
    # legacy Lesson slide kinds
    "hook": ("title", "on_screen_text", "narration", "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    "steps": ("heading", "body", "bullets", "narration", "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    "flow": ("heading", "bullets", "narration", "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    "text": ("heading", "body", "bullets", "narration", "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    "mcq": ("title", "question", "options", "correct_answer", "rationale", "narration", "practice_pause_ms",
            "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    "practice": ("title", "question", "options", "correct_answer", "rationale", "narration", "practice_pause_ms",
                 "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    "recap": ("heading", "bullets", "on_screen_text", "narration", "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    # V2 beat stages
    "concept": ("title", "body", "bullets", "narration", "on_screen_text", "layout_family", *_DIAGRAM_REQUEST_FIELDS),
    "guided_application": (
        "title", "body", "bullets", "narration", "on_screen_text", "layout_family", *_DIAGRAM_REQUEST_FIELDS,
    ),
    "misconception": (
        "title", "body", "bullets", "narration", "on_screen_text", "layout_family", *_DIAGRAM_REQUEST_FIELDS,
    ),
}
_BEAT_PRACTICE_FIELDS = ("title", "question", "options", "correct_answer", "rationale", "narration",
                         "practice_pause_ms", "layout_family", *_DIAGRAM_REQUEST_FIELDS)
_BEAT_RECAP_FIELDS = ("title", "body", "bullets", "narration", "on_screen_text", "layout_family",
                      *_DIAGRAM_REQUEST_FIELDS)
_BEAT_HOOK_FIELDS = ("title", "body", "narration", "on_screen_text", "layout_family", *_DIAGRAM_REQUEST_FIELDS)

PROTECTED_FIELDS: frozenset[str] = frozenset({
    "slide_id", "chunk_id", "kind", "id", "beat_id", "scene_id", "stage", "role", "content_id",
    "outline_slide_id", "parent_content_id", "review_status", "rights_status", "approval_status",
    "signoff_status", "provenance_digest", "source_excerpt_raw", "figure", "figure_marks", "sources",
    "source_unit_ids", "literal_text", "question_ref", "provenance", "mapped_crop", "evidence_origin",
})
STRUCTURAL_KEYS: frozenset[str] = frozenset({
    "slides", "beats", "chunks", "scenes", "insert", "delete", "remove", "reorder", "move", "order",
    "position", "index", "insert_slide", "delete_slide", "remove_slide", "reorder_slides", "new_slide",
    "slide_order",
})

ARTIFACTS_TO_REFRESH: tuple[str, ...] = (
    "final.mp4", "captions.srt", "contact_sheet", "timeline", "layout_report", "chunk_fingerprints",
)
INVALIDATION_REASON = (
    "This slide was edited, so the earlier quality check, sign-off and approval no longer apply. "
    "Run the quality check again and review the updated video before you sign off or approve it."
)

_CUE_PREFIX = {"steps": "r", "flow": "r", "recap": "p", "text": "b"}


class SlideEditorError(ValueError):
    """Base error for the slide editor; messages are plain English for the dashboard."""


class SlideEditConflictError(SlideEditorError):
    """The lesson changed since the editor loaded it, or another editor holds the lock."""


class SlideReadOnlyError(SlideEditorError):
    """The slide kind is not supported for editing."""


class SlideStructuralChangeError(SlideEditorError):
    """The edit tried to insert, delete or reorder slides."""


class SlideFieldValidationError(SlideEditorError):
    """The patch names a protected/unknown field or carries an invalid value."""


class SlideNotFoundError(SlideFieldValidationError):
    """No slide matches the requested slide id."""


# ---------------------------------------------------------------------------
# Lesson normalisation
# ---------------------------------------------------------------------------


@dataclass
class _LessonView:
    data: dict[str, Any]
    form: str  # "legacy" | "beats"
    key: str
    slides: list[dict[str, Any]]
    ids: list[str]
    chunk_ids: list[str]
    wrapped: list[bool]


def _lesson_dict(lesson: Any) -> dict[str, Any]:
    if isinstance(lesson, Mapping):
        data: Any = dict(lesson)
    elif hasattr(lesson, "to_dict") and not isinstance(lesson, list | tuple | str):
        data = dict(lesson.to_dict())
    elif isinstance(getattr(lesson, "data", None), Mapping):
        data = dict(lesson.data)
    elif isinstance(lesson, str | Path):
        try:
            data = json.loads(Path(lesson).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise SlideEditorError(f"The lesson file could not be read: {exc}") from exc
    else:
        raise SlideEditorError("The lesson must be a lesson object, a mapping or a JSON file path.")
    if not isinstance(data, dict):
        raise SlideEditorError("The lesson must be a JSON object.")
    return copy.deepcopy(data)


def _is_wrapped(item: Any) -> bool:
    return isinstance(item, Mapping) and isinstance(item.get("slide"), Mapping) and "kind" not in item


def _view(lesson: Any) -> _LessonView:
    data = _lesson_dict(lesson)
    form = ""
    key = ""
    for candidate, name in (("slides", "legacy"), ("chunks", "legacy"), ("beats", "beats"), ("scenes", "beats")):
        if isinstance(data.get(candidate), list):
            form, key = name, candidate
            break
    if not form:
        raise SlideEditorError("The lesson has no slides or beats to edit.")
    slides: list[dict[str, Any]] = []
    wrapped: list[bool] = []
    for item in data[key]:
        if _is_wrapped(item):
            slides.append(dict(item["slide"]))
            wrapped.append(True)
        elif isinstance(item, Mapping):
            slides.append(dict(item))
            wrapped.append(False)
        else:
            raise SlideEditorError("Every slide must be a JSON object.")
    if not slides:
        raise SlideEditorError("The lesson has no slides or beats to edit.")
    ids: list[str] = []
    chunk_ids: list[str] = []
    if form == "legacy":
        derived = chunks_mod.derive([dict(s) for s in slides])
        for s, info in zip(slides, derived, strict=True):
            ids.append(str(s.get("slide_id") or s.get("id") or f"slide-{info.index:02d}"))
            chunk_ids.append(str(s.get("chunk_id") or s.get("id") or f"slide-{info.index:02d}"))
    else:
        used: set[str] = set()
        for n, s in enumerate(slides, 1):
            base = str(s.get("slide_id") or s.get("beat_id") or s.get("scene_id") or s.get("id") or f"beat-{n:02d}")
            sid, k = base, 2
            while sid in used:
                sid, k = f"{base}-{k}", k + 1
            used.add(sid)
            ids.append(sid)
            chunk_ids.append(str(s.get("chunk_id") or s.get("scene_id") or sid))
    return _LessonView(data, form, key, slides, ids, chunk_ids, wrapped)


def _lesson_id(view: _LessonView) -> str:
    d = view.data
    return str(d.get("lesson_id") or d.get("id") or d.get("episode") or "")


def _kind_of(view: _LessonView, slide: Mapping[str, Any]) -> str:
    if view.form == "legacy":
        return str(slide.get("kind") or "")
    stage = str(slide.get("stage") or "").strip().casefold()
    role = str(slide.get("role") or "").strip().casefold()
    scene_type = str(slide.get("scene_type") or slide.get("kind") or "").strip().casefold()
    if stage == "practice" or role in {"practice", "question", "assessment"} or scene_type in {"practice", "mcq"}:
        return "practice"
    if stage == "recap" or role == "recap":
        return "recap"
    if stage:
        return stage
    if scene_type:
        return scene_type
    return "concept"


def _is_supported(view: _LessonView, kind: str) -> bool:
    allowed = LEGACY_SLIDE_KINDS if view.form == "legacy" else BEAT_SLIDE_KINDS
    return kind in allowed


def _allowed_fields(view: _LessonView, kind: str) -> tuple[str, ...]:
    if not _is_supported(view, kind):
        return ()
    if view.form == "beats":
        if kind == "practice":
            return _BEAT_PRACTICE_FIELDS
        if kind == "recap":
            return _BEAT_RECAP_FIELDS
        if kind == "hook":
            return _BEAT_HOOK_FIELDS
        return ALLOWED_FIELDS_BY_KIND.get(kind, ("title", "body", "narration", "layout_family"))
    return ALLOWED_FIELDS_BY_KIND.get(kind, ())


# ---------------------------------------------------------------------------
# Field access (canonical field name <-> stored key)
# ---------------------------------------------------------------------------

_BEAT_KEYS: dict[str, tuple[str, ...]] = {
    "title": ("title",),
    "body": ("teaching_text", "body"),
    "bullets": ("steps",),
    "narration": ("narration", "narration_text"),
    "on_screen_text": ("on_screen_text",),
    "question": ("question", "q"),
    "options": ("options",),
    "correct_answer": ("answer", "answer_text", "correct_answer"),
    "rationale": ("rationale", "reason"),
    "layout_family": ("layout_family",),
    "practice_pause_ms": ("practice_pause_ms",),
}


def _legacy_keys(kind: str, name: str) -> tuple[str, ...]:
    if name == "narration":
        return ("say",)
    if name == "title":
        return ("title",) if kind == "hook" else ("tag",)
    if name == "on_screen_text":
        return ("subtitle",) if kind == "hook" else ("next",)
    if name == "question":
        return ("q",)
    if name == "correct_answer":
        return ("answer",)
    if name == "rationale":
        return ("why",)
    if name == "body":
        return ("tip",) if kind == "steps" else ("body",)
    if name == "bullets":
        if kind == "steps":
            return ("rows",)
        if kind == "flow":
            return ("steps",)
        if kind == "recap":
            return ("points",)
        return ("body",)
    return (name,)


def _storage_key(view: _LessonView, slide: Mapping[str, Any], kind: str, name: str) -> str:
    keys = _BEAT_KEYS.get(name, (name,)) if view.form == "beats" else _legacy_keys(kind, name)
    for k in keys:
        if k in slide:
            return k
    return keys[0]


def _get_field(view: _LessonView, slide: Mapping[str, Any], kind: str, name: str) -> Any:
    return copy.deepcopy(slide.get(_storage_key(view, slide, kind, name)))


_PAIR_SEPARATOR = " – "


def _pair_parts(item: Any) -> tuple[str, str] | None:
    if not isinstance(item, Mapping):
        return None
    pair = item.get("pair")
    if isinstance(pair, Sequence) and not isinstance(pair, str) and len(pair) == 2 and all(isinstance(p, str) for p in pair):
        return str(pair[0]), str(pair[1])
    return None


def _bullet_text(item: Any) -> str | None:
    if isinstance(item, str):
        return item
    if isinstance(item, Mapping) and isinstance(item.get("t"), str):
        return str(item["t"])
    pair = _pair_parts(item)
    if pair is not None:
        return f"{pair[0]}{_PAIR_SEPARATOR}{pair[1]}"
    return None


def _split_pair_text(text: str) -> tuple[str, str] | None:
    for sep in (_PAIR_SEPARATOR, " - ", " –", "– "):
        if sep in text:
            left, right = text.split(sep, 1)
            if left.strip() and right.strip():
                return left.strip(), right.strip()
    return None


def _bullets_editable(value: Any) -> bool:
    if value is None or isinstance(value, str):
        return True
    return isinstance(value, list) and all(_bullet_text(v) is not None for v in value)


# ---------------------------------------------------------------------------
# Revisions
# ---------------------------------------------------------------------------


def _slide_revision(view: _LessonView, i: int) -> str:
    slide = view.slides[i]
    kind = _kind_of(view, slide)
    fields = {name: _get_field(view, slide, kind, name) for name in _allowed_fields(view, kind)}
    return sha256_json({"slide_id": view.ids[i], "kind": kind, "fields": fields})


def _lesson_revision(view: _LessonView) -> str:
    return sha256_json({
        "lesson_id": _lesson_id(view),
        "slides": [[view.ids[i], _kind_of(view, view.slides[i]), _slide_revision(view, i)] for i in range(len(view.slides))],
    })


def compute_lesson_revision(lesson: Any) -> str:
    """Deterministic canonical SHA-256 revision of the lesson's editable content."""

    return _lesson_revision(_view(lesson))


def compute_slide_revision(lesson: Any, slide_id: str) -> str:
    """Deterministic canonical SHA-256 revision of one slide's editable content."""

    view = _view(lesson)
    return _slide_revision(view, _find(view, slide_id))


def _find(view: _LessonView, slide_id: str) -> int:
    sid = str(slide_id)
    for i, known in enumerate(view.ids):
        if known == sid:
            return i
    for i, known in enumerate(view.chunk_ids):
        if known == sid:
            return i
    raise SlideNotFoundError(f"No slide '{slide_id}' exists in this lesson.")


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EditableSlideView:
    """Read model of one slide for the dashboard editor."""

    slide_id: str
    chunk_id: str
    index: int
    kind: str
    revision: str
    lesson_revision: str
    editable: bool
    read_only: bool
    reason: str
    editable_fields: tuple[str, ...]
    fields: dict[str, Any]
    protected: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "slide_id": self.slide_id,
            "chunk_id": self.chunk_id,
            "index": self.index,
            "kind": self.kind,
            "revision": self.revision,
            "lesson_revision": self.lesson_revision,
            "editable": self.editable,
            "read_only": self.read_only,
            "reason": self.reason,
            "editable_fields": list(self.editable_fields),
            "fields": copy.deepcopy(self.fields),
            "protected": copy.deepcopy(self.protected),
        }


def _slide_view(view: _LessonView, i: int, lesson_revision: str) -> EditableSlideView:
    slide = view.slides[i]
    kind = _kind_of(view, slide)
    supported = _is_supported(view, kind)
    allowed = list(_allowed_fields(view, kind))
    reasons: list[str] = []
    if not supported:
        reasons.append(f"Slides of kind '{kind or 'unknown'}' cannot be edited here; they are shown read-only.")
    if "bullets" in allowed and not _bullets_editable(slide.get(_storage_key(view, slide, kind, "bullets"))):
        allowed.remove("bullets")
        reasons.append("This slide uses structured rows, so its bullet list is read-only.")
    values = {name: _get_field(view, slide, kind, name) for name in allowed}
    if "bullets" in values and isinstance(values["bullets"], list):
        values["bullets"] = [_bullet_text(item) if _bullet_text(item) is not None else item for item in values["bullets"]]
    protected = {k: copy.deepcopy(v) for k, v in slide.items() if k in PROTECTED_FIELDS}
    return EditableSlideView(
        slide_id=view.ids[i],
        chunk_id=view.chunk_ids[i],
        index=i + 1,
        kind=kind,
        revision=_slide_revision(view, i),
        lesson_revision=lesson_revision,
        editable=supported,
        read_only=not supported,
        reason=" ".join(reasons),
        editable_fields=tuple(allowed),
        fields=values,
        protected=protected,
    )


def inspect_lesson_slides(lesson: Any) -> list[EditableSlideView]:
    """Describe every slide: kind, revision, editable fields and current values."""

    view = _view(lesson)
    rev = _lesson_revision(view)
    return [_slide_view(view, i, rev) for i in range(len(view.slides))]


# ---------------------------------------------------------------------------
# Patch validation
# ---------------------------------------------------------------------------


def _clean_text(name: str, value: Any, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise SlideFieldValidationError(f"'{name}' must be text.")
    if len(value) > MAX_TEXT_LENGTH:
        raise SlideFieldValidationError(f"'{name}' is too long (maximum {MAX_TEXT_LENGTH} characters).")
    if not allow_empty and not value.strip():
        raise SlideFieldValidationError(f"'{name}' cannot be empty.")
    return value


def _clean_text_list(name: str, value: Any, *, minimum: int = 1) -> list[str]:
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise SlideFieldValidationError(f"'{name}' must be a list of text items.")
    items = [_clean_text(f"{name}[{n}]", v) for n, v in enumerate(value, 1)]
    if len(items) < minimum:
        raise SlideFieldValidationError(f"'{name}' needs at least {minimum} item(s).")
    if len(items) > MAX_LIST_ITEMS:
        raise SlideFieldValidationError(f"'{name}' can have at most {MAX_LIST_ITEMS} items.")
    return items


def _clean_narration(value: Any) -> Any:
    if isinstance(value, str):
        return _clean_text("narration", value)
    if not isinstance(value, list):
        raise SlideFieldValidationError("'narration' must be text or a list of narration items.")
    if not value:
        raise SlideFieldValidationError("'narration' cannot be empty.")
    out: list[Any] = []
    for n, item in enumerate(value, 1):
        if isinstance(item, str):
            out.append(_clean_text(f"narration[{n}]", item))
        elif isinstance(item, Mapping):
            try:
                json.dumps(dict(item))
            except (TypeError, ValueError) as exc:
                raise SlideFieldValidationError(f"narration[{n}] is not valid JSON data.") from exc
            out.append(copy.deepcopy(dict(item)))
        else:
            raise SlideFieldValidationError(f"narration[{n}] must be text or an object.")
    return out


def _normalise_value(name: str, value: Any) -> Any:
    if name in {"title", "heading", "question", "rationale"}:
        return _clean_text(name, value)
    if name == "on_screen_text":
        return _clean_text(name, value, allow_empty=True)
    if name == "body":
        if isinstance(value, list):
            return _clean_text_list(name, value)
        return _clean_text(name, value, allow_empty=True)
    if name == "bullets":
        return _clean_text_list(name, value)
    if name == "narration":
        return _clean_narration(value)
    if name == "options":
        opts = _clean_text_list(name, value, minimum=2)
        if len({o.strip().lower() for o in opts}) != len(opts):
            raise SlideFieldValidationError("'options' must all be different.")
        return opts
    if name == "correct_answer":
        if isinstance(value, bool) or not isinstance(value, int | str | list):
            raise SlideFieldValidationError("'correct_answer' must be an option number, option text or a list of numbers.")
        if isinstance(value, list):
            if not value or any(isinstance(v, bool) or not isinstance(v, int) for v in value):
                raise SlideFieldValidationError("'correct_answer' list must contain option numbers.")
            if len(set(value)) != len(value):
                raise SlideFieldValidationError("'correct_answer' list must not repeat an option.")
        if isinstance(value, str) and not value.strip():
            raise SlideFieldValidationError("'correct_answer' cannot be empty.")
        return copy.deepcopy(value)
    if name == "layout_family":
        if not isinstance(value, str) or value not in APPROVED_LAYOUT_FAMILIES:
            raise SlideFieldValidationError(
                f"'layout_family' must be one of the approved layouts: {', '.join(APPROVED_LAYOUT_FAMILIES)}."
            )
        return value
    if name == "practice_pause_ms":
        if isinstance(value, bool) or not isinstance(value, int):
            raise SlideFieldValidationError("'practice_pause_ms' must be a whole number of milliseconds.")
        if not PRACTICE_PAUSE_MIN_MS <= value <= PRACTICE_PAUSE_MAX_MS:
            raise SlideFieldValidationError(
                f"'practice_pause_ms' must be between {PRACTICE_PAUSE_MIN_MS} and {PRACTICE_PAUSE_MAX_MS} milliseconds."
            )
        return value
    if name == "visual_mode":
        if not isinstance(value, str) or value != "original_diagram_requested":
            raise SlideFieldValidationError(
                "'visual_mode' may only be set to 'original_diagram_requested' from the slide editor."
            )
        return value
    if name == "diagram_request":
        if not isinstance(value, Mapping):
            raise SlideFieldValidationError("'diagram_request' must be an object describing the requested diagram.")
        allowed_req_keys = {"status", "diagram_kind", "replaces_crop_id", "reason", "human_review_required"}
        extra_keys = sorted(str(k) for k in value if str(k) not in allowed_req_keys)
        if extra_keys:
            raise SlideFieldValidationError(
                f"'diagram_request' contains unsupported fields: {', '.join(extra_keys)}."
            )
        if value.get("status") != "requested":
            raise SlideFieldValidationError("'diagram_request.status' must be 'requested'.")
        diagram_kind = value.get("diagram_kind")
        if not isinstance(diagram_kind, str) or not diagram_kind.strip():
            raise SlideFieldValidationError("'diagram_request.diagram_kind' must be a non-empty diagram type.")
        if value.get("human_review_required") is not True:
            raise SlideFieldValidationError("'diagram_request.human_review_required' must remain true.")
        replaces_crop_id = value.get("replaces_crop_id")
        if replaces_crop_id is not None and not isinstance(replaces_crop_id, str):
            raise SlideFieldValidationError("'diagram_request.replaces_crop_id' must be text or empty.")
        reason = value.get("reason", "")
        if not isinstance(reason, str):
            raise SlideFieldValidationError("'diagram_request.reason' must be text.")
        return {
            "status": "requested",
            "diagram_kind": diagram_kind.strip(),
            "replaces_crop_id": replaces_crop_id,
            "reason": reason,
            "human_review_required": True,
        }
    raise SlideFieldValidationError(f"'{name}' is not an editable field.")


def _check_answer_against_options(answer: Any, options: Any) -> None:
    if not isinstance(options, list) or not options:
        if isinstance(answer, int | list):
            raise SlideFieldValidationError("'correct_answer' as an option number needs a list of options.")
        return
    n = len(options)
    if isinstance(answer, int):
        if not 1 <= answer <= n:
            raise SlideFieldValidationError(f"'correct_answer' must be an option number between 1 and {n}.")
    elif isinstance(answer, list):
        if any(not 1 <= a <= n for a in answer):
            raise SlideFieldValidationError(f"'correct_answer' must use option numbers between 1 and {n}.")
    elif isinstance(answer, str):
        text = answer.strip()
        if text not in {str(o).strip() for o in options} and not (text.isdigit() and 1 <= int(text) <= n):
            raise SlideFieldValidationError("'correct_answer' must match one of the options.")


def validate_slide_patch(lesson: Any, slide_id: str, patch: Any) -> dict[str, Any]:
    """Validate a patch for one slide and return the normalised patch (canonical field names)."""

    view = _view(lesson)
    i = _find(view, slide_id)
    return _validate(view, i, patch)


def _validate(view: _LessonView, i: int, patch: Any) -> dict[str, Any]:
    if not isinstance(patch, Mapping):
        raise SlideFieldValidationError("The edit must be an object of field names and new values.")
    keys = [str(k) for k in patch]
    structural = sorted(k for k in keys if k in STRUCTURAL_KEYS)
    if structural:
        raise SlideStructuralChangeError(
            "Slides cannot be added, removed or reordered from the editor "
            f"(rejected: {', '.join(structural)})."
        )
    slide = view.slides[i]
    kind = _kind_of(view, slide)
    if not _is_supported(view, kind):
        raise SlideReadOnlyError(f"Slides of kind '{kind or 'unknown'}' cannot be edited here; they are shown read-only.")
    protected = sorted(k for k in keys if k in PROTECTED_FIELDS)
    if protected:
        raise SlideFieldValidationError(
            f"These fields are protected and cannot be changed from the editor: {', '.join(protected)}."
        )
    allowed = _allowed_fields(view, kind)
    unknown = sorted(k for k in keys if k not in allowed)
    if unknown:
        raise SlideFieldValidationError(
            f"These fields cannot be edited on a '{kind}' slide: {', '.join(unknown)}. "
            f"Editable fields: {', '.join(allowed)}."
        )
    if "bullets" in keys and not _bullets_editable(slide.get(_storage_key(view, slide, kind, "bullets"))):
        raise SlideFieldValidationError("This slide uses structured rows, so its bullet list is read-only.")
    out: dict[str, Any] = {}
    for name in allowed:
        if name in patch:
            out[name] = _normalise_value(name, patch[name])
    if "options" in out or "correct_answer" in out:
        options_now = _get_field(view, slide, kind, "options")
        options = out.get("options", options_now)
        answer = out.get("correct_answer", _get_field(view, slide, kind, "correct_answer"))
        if answer is not None:
            _check_answer_against_options(answer, options)
    return out


# ---------------------------------------------------------------------------
# Applying values
# ---------------------------------------------------------------------------


def _apply_bullets(view: _LessonView, slide: dict[str, Any], kind: str, new: list[str]) -> None:
    key = _storage_key(view, slide, kind, "bullets")
    old = slide.get(key)
    old_list: list[Any] = list(old) if isinstance(old, list) else ([old] if isinstance(old, str) else [])
    rebuilt: list[Any] = []
    for n, text in enumerate(new):
        if n < len(old_list) and isinstance(old_list[n], Mapping) and _pair_parts(old_list[n]) is not None:
            item = dict(old_list[n])
            parts = _split_pair_text(text)
            if parts is None:
                raise SlideFieldValidationError(
                    f"'bullets[{n + 1}]' should be a word and its meaning, separated by ' – '."
                )
            item["pair"] = [parts[0], parts[1]]
            item.pop("t", None)
            rebuilt.append(item)
        elif n < len(old_list) and isinstance(old_list[n], Mapping):
            item = dict(old_list[n])
            item["t"] = text
            rebuilt.append(item)
        elif old_list and all(_pair_parts(old_item) is not None for old_item in old_list):
            parts = _split_pair_text(text)
            if parts is None:
                raise SlideFieldValidationError(
                    f"'bullets[{n + 1}]' should be a word and its meaning, separated by ' – '."
                )
            rebuilt.append({"pair": [parts[0], parts[1]], "color": "blue"})
        else:
            rebuilt.append(text)
    slide[key] = rebuilt
    prefix = _CUE_PREFIX.get(kind) if view.form == "legacy" else None
    say = slide.get("say")
    if prefix is None or not isinstance(say, list) or len(new) >= len(old_list):
        return
    limit = len(new)
    token = re.compile(rf"(?<!\w)@{prefix}(\d+)\b")
    kept: list[Any] = []
    for item in say:
        if isinstance(item, str):
            if any(int(m.group(1)) > limit for m in token.finditer(item)):
                continue
            fixed = item
            if fixed.strip():
                kept.append(fixed)
        elif isinstance(item, Mapping) and isinstance(item.get("cue"), str):
            m = re.fullmatch(rf"{prefix}(\d+)", str(item["cue"]))
            if m and int(m.group(1)) > limit:
                continue
            kept.append(item)
        else:
            kept.append(item)
    slide["say"] = kept


def _apply_values(view: _LessonView, i: int, values: Mapping[str, Any]) -> None:
    slide = view.slides[i]
    kind = _kind_of(view, slide)
    for name, value in values.items():
        if name == "bullets":
            _apply_bullets(view, slide, kind, list(value))
            continue
        key = _storage_key(view, slide, kind, name)
        current = slide.get(key)
        if name == "body" and isinstance(current, str) and isinstance(value, list):
            slide[key] = " ".join(value)
        elif isinstance(value, str) and (
            (name == "body" and isinstance(current, list)) or (name == "narration" and view.form == "legacy")
        ):
            slide[key] = [value]
        else:
            slide[key] = copy.deepcopy(value)
    raw = view.data[view.key]
    if view.wrapped[i]:
        target = dict(raw[i])
        target["slide"] = slide
        raw[i] = target
    else:
        raw[i] = slide


# ---------------------------------------------------------------------------
# Fingerprints
# ---------------------------------------------------------------------------


def _beat_like(view: _LessonView, i: int) -> dict[str, Any]:
    slide = view.slides[i]
    kind = _kind_of(view, slide)
    beat = copy.deepcopy(slide)
    beat["chunk_id"] = view.chunk_ids[i]
    if view.form == "legacy":
        beat.setdefault("beat_id", view.ids[i])
        beat["kind"] = kind
        if kind in {"mcq", "practice"}:
            beat["stage"] = "practice"
        elif kind == "recap":
            beat["stage"] = "recap"
        say = slide.get("say")
        if isinstance(say, list) and "narration_text" not in beat:
            beat["narration_text"] = " ".join(s for s in say if isinstance(s, str))
    return beat


def _fingerprints(
    view: _LessonView,
    *,
    renderer_id: str,
    renderer_config: Mapping[str, Any] | None,
    voice_id: str,
    theme_id: str,
) -> dict[str, ChunkFingerprint]:
    config = dict(renderer_config or {})
    config.setdefault("voice_id", voice_id)
    config.setdefault("theme_id", theme_id)
    out: dict[str, ChunkFingerprint] = {}
    for i in range(len(view.slides)):
        beat = _beat_like(view, i)
        pause = beat.get("practice_pause_ms")
        pause_ms = pause if isinstance(pause, int) and not isinstance(pause, bool) and pause >= 0 else 3000
        duration = beat.get("duration_ms")
        if not isinstance(duration, int) or isinstance(duration, bool) or duration <= 0:
            secs = beat.get("duration_seconds")
            duration = int(secs * 1000) if isinstance(secs, int | float) and not isinstance(secs, bool) and secs > 0 \
                else DEFAULT_SCENE_DURATION_MS
        asset = str(beat.get("asset_digest") or beat.get("provenance_digest") or "")
        try:
            if view.form == "legacy":
                tl = build_legacy_fallback_timeline(
                    beat, audio_duration_ms=duration, asset_digest=asset, renderer_config=config
                )
                fp = compute_chunk_fingerprint(
                    beat, asset, list(tl.cues), renderer_id, config, chunk_id=view.chunk_ids[i]
                )
                if fp.chunk_id in out:
                    fp = replace(fp, chunk_id=f"{fp.chunk_id}#{i + 1}")
                out[fp.chunk_id] = fp
                continue
            else:
                tl = build_scene_timeline(
                    beat, audio_duration_ms=duration, asset_digest=asset, renderer_id=renderer_id,
                    renderer_config=config, practice_pause_ms=pause_ms,
                )
            fp = tl.fingerprint
        except Exception:  # timeline builders reject odd payloads; fall back to a content-only fingerprint
            fp = compute_chunk_fingerprint(beat, asset, [], renderer_id, config, chunk_id=view.chunk_ids[i])
        if fp.chunk_id in out:
            fp = replace(fp, chunk_id=f"{fp.chunk_id}#{i + 1}")
        out[fp.chunk_id] = fp
    return out


def compute_lesson_fingerprints(
    lesson: Any,
    *,
    renderer_id: str = DEFAULT_RENDERER_ID,
    renderer_config: Mapping[str, Any] | None = None,
    voice_id: str = "",
    theme_id: str = "",
) -> dict[str, ChunkFingerprint]:
    """Sprint 16 ChunkFingerprint per chunk for a legacy or beats lesson (keyed by chunk id)."""

    return _fingerprints(_view(lesson), renderer_id=renderer_id, renderer_config=renderer_config,
                         voice_id=voice_id, theme_id=theme_id)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RestitchPlan:
    """Which chunks must be re-rendered and which cached chunks are reused before re-stitching."""

    dirty_chunk_ids: tuple[str, ...]
    unchanged_chunk_ids: tuple[str, ...]
    restitch_required: bool
    artifacts_to_refresh: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dirty_chunk_ids": list(self.dirty_chunk_ids),
            "unchanged_chunk_ids": list(self.unchanged_chunk_ids),
            "restitch_required": self.restitch_required,
            "artifacts_to_refresh": list(self.artifacts_to_refresh),
        }


@dataclass(frozen=True)
class SlideEditResult:
    """Outcome of one guarded slide edit."""

    lesson_id: str
    slide_id: str
    chunk_id: str
    kind: str
    no_op: bool
    lesson: dict[str, Any]
    patch: dict[str, Any]
    changed_fields: tuple[str, ...]
    before_revision: str
    after_revision: str
    before_slide_revision: str
    after_slide_revision: str
    before_fingerprint: str
    after_fingerprint: str
    dirty_chunk_ids: tuple[str, ...]
    unchanged_chunk_ids: tuple[str, ...]
    approval_invalidated: bool
    signoff_invalidated: bool
    requires_fresh_qa: bool
    invalidation_reason: str
    restitch_plan: RestitchPlan
    fingerprints_before: dict[str, ChunkFingerprint] = field(default_factory=dict)
    fingerprints_after: dict[str, ChunkFingerprint] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "slide_id": self.slide_id,
            "chunk_id": self.chunk_id,
            "kind": self.kind,
            "no_op": self.no_op,
            "lesson": copy.deepcopy(self.lesson),
            "patch": copy.deepcopy(self.patch),
            "changed_fields": list(self.changed_fields),
            "before_revision": self.before_revision,
            "after_revision": self.after_revision,
            "before_slide_revision": self.before_slide_revision,
            "after_slide_revision": self.after_slide_revision,
            "before_fingerprint": self.before_fingerprint,
            "after_fingerprint": self.after_fingerprint,
            "dirty_chunk_ids": list(self.dirty_chunk_ids),
            "unchanged_chunk_ids": list(self.unchanged_chunk_ids),
            "approval_invalidated": self.approval_invalidated,
            "signoff_invalidated": self.signoff_invalidated,
            "requires_fresh_qa": self.requires_fresh_qa,
            "invalidation_reason": self.invalidation_reason,
            "restitch_plan": self.restitch_plan.to_dict(),
        }


def _lesson_lock_owner(data: Mapping[str, Any]) -> str | None:
    lock = data.get("edit_lock")
    if isinstance(lock, Mapping) and lock.get("owner"):
        return str(lock["owner"])
    if data.get("lock_owner"):
        return str(data["lock_owner"])
    return None


def _canonical(name: str, value: Any) -> Any:
    if name == "bullets":
        if isinstance(value, list):
            return [_bullet_text(v) if _bullet_text(v) is not None else v for v in value]
        if isinstance(value, str):
            return [value]
    if name == "narration" and isinstance(value, str):
        return [value]
    return value


def _combined_for(fps: Mapping[str, ChunkFingerprint], chunk_id: str) -> str:
    if chunk_id in fps:
        return fps[chunk_id].combined_digest
    for key, fp in fps.items():
        if key.startswith(chunk_id + "#"):
            return fp.combined_digest
    return ""


def apply_slide_edit(
    lesson: Any,
    slide_id: str,
    patch: Mapping[str, Any],
    expected_revision: str,
    *,
    lock_owner: str | None = None,
    current_lock_owner: str | None = None,
    renderer_id: str = DEFAULT_RENDERER_ID,
    renderer_config: Mapping[str, Any] | None = None,
    voice_id: str = "",
    theme_id: str = "",
) -> SlideEditResult:
    """Apply a guarded edit to one slide and return the updated lesson plus a restitch plan.

    expected_revision must equal the current lesson revision or the current revision of the
    target slide; otherwise SlideEditConflictError is raised. If lock_owner is given and the
    lesson (or current_lock_owner) is locked by someone else, the edit is rejected.
    The input lesson is never mutated.
    """

    view = _view(lesson)
    if not isinstance(expected_revision, str) or not expected_revision:
        raise SlideEditConflictError("The edit is missing the revision it was based on. Reload the slide and try again.")
    before_rev = _lesson_revision(view)
    i = _find(view, slide_id)
    before_slide_rev = _slide_revision(view, i)
    if expected_revision not in {before_rev, before_slide_rev}:
        raise SlideEditConflictError(
            "This lesson was changed after you opened it. Reload the slide to see the latest version, then edit again."
        )
    if lock_owner is not None:
        holder = current_lock_owner if current_lock_owner is not None else _lesson_lock_owner(view.data)
        if holder is not None and holder != lock_owner:
            raise SlideEditConflictError(f"Another editor ({holder}) is currently editing this lesson. Try again later.")

    normalised = _validate(view, i, patch)
    slide = view.slides[i]
    kind = _kind_of(view, slide)
    changed = {
        name: value for name, value in normalised.items()
        if _canonical(name, _get_field(view, slide, kind, name)) != _canonical(name, value)
    }
    before_fps = _fingerprints(view, renderer_id=renderer_id, renderer_config=renderer_config,
                               voice_id=voice_id, theme_id=theme_id)
    chunk_id = view.chunk_ids[i]
    lesson_id = _lesson_id(view)

    if not changed:
        same = tuple(before_fps)
        fp = _combined_for(before_fps, chunk_id)
        return SlideEditResult(
            lesson_id=lesson_id, slide_id=view.ids[i], chunk_id=chunk_id, kind=kind, no_op=True,
            lesson=view.data, patch={}, changed_fields=(),
            before_revision=before_rev, after_revision=before_rev,
            before_slide_revision=before_slide_rev, after_slide_revision=before_slide_rev,
            before_fingerprint=fp, after_fingerprint=fp,
            dirty_chunk_ids=(), unchanged_chunk_ids=same,
            approval_invalidated=False, signoff_invalidated=False, requires_fresh_qa=False,
            invalidation_reason="",
            restitch_plan=RestitchPlan((), same, False, ()),
            fingerprints_before=before_fps, fingerprints_after=before_fps,
        )

    _apply_values(view, i, changed)
    after_fps = _fingerprints(view, renderer_id=renderer_id, renderer_config=renderer_config,
                              voice_id=voice_id, theme_id=theme_id)
    diff = diff_changed_chunks(before_fps, after_fps)
    dirty = tuple(sorted(set(diff["changed"]) | set(diff["added"])))
    unchanged = tuple(diff["unchanged"])
    if not dirty:  # content changed but fingerprint did not: still re-render the edited chunk
        dirty = (chunk_id,)
        unchanged = tuple(c for c in unchanged if c != chunk_id)
    return SlideEditResult(
        lesson_id=lesson_id, slide_id=view.ids[i], chunk_id=chunk_id, kind=kind, no_op=False,
        lesson=view.data, patch=copy.deepcopy(changed), changed_fields=tuple(changed),
        before_revision=before_rev, after_revision=_lesson_revision(view),
        before_slide_revision=before_slide_rev, after_slide_revision=_slide_revision(view, i),
        before_fingerprint=_combined_for(before_fps, chunk_id), after_fingerprint=_combined_for(after_fps, chunk_id),
        dirty_chunk_ids=dirty, unchanged_chunk_ids=unchanged,
        approval_invalidated=True, signoff_invalidated=True, requires_fresh_qa=True,
        invalidation_reason=INVALIDATION_REASON,
        restitch_plan=RestitchPlan(dirty, unchanged, True, ARTIFACTS_TO_REFRESH),
        fingerprints_before=before_fps, fingerprints_after=after_fps,
    )


__all__ = [
    "ALLOWED_FIELDS_BY_KIND",
    "APPROVED_LAYOUT_FAMILIES",
    "ARTIFACTS_TO_REFRESH",
    "BEAT_SLIDE_KINDS",
    "LEGACY_SLIDE_KINDS",
    "PRACTICE_PAUSE_MAX_MS",
    "PRACTICE_PAUSE_MIN_MS",
    "PROTECTED_FIELDS",
    "SUPPORTED_SLIDE_KINDS",
    "EditableSlideView",
    "RestitchPlan",
    "SlideEditConflictError",
    "SlideEditResult",
    "SlideEditorError",
    "SlideFieldValidationError",
    "SlideNotFoundError",
    "SlideReadOnlyError",
    "SlideStructuralChangeError",
    "apply_slide_edit",
    "compute_lesson_fingerprints",
    "compute_lesson_revision",
    "compute_slide_revision",
    "inspect_lesson_slides",
    "validate_slide_patch",
]
