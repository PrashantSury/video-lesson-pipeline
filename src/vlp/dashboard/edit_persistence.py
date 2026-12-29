"""Manual-edit persistence, provenance, cache dependency checks and mismatch recovery.

Package E3 (former Sprint 12.3) of Sprint 17 / Phase E. Pure stdlib plus existing repo modules.

* Manual slide edits are stored in an EditLedger with full render/voice/theme provenance.
* reapply_manual_edits keeps those edits across retries, resume and upstream regeneration, and
  reports explicit conflicts instead of silently dropping an edit whose slide disappeared or
  changed kind.
* verify_cache_dependencies and recover_from_cache_mismatch compare Sprint 16 chunk
  fingerprints, invalidate only stale chunks and always require fresh QA before approval.
* Nothing here signs off, approves, passes QA or publishes.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vlp.dashboard.slide_editor import (
    ARTIFACTS_TO_REFRESH,
    SlideEditorError,
    apply_slide_edit,
    compute_lesson_fingerprints,
    compute_lesson_revision,
    inspect_lesson_slides,
)
from vlp.util import replace_with_retry
from vlp.visuals.timeline_cues import ChunkFingerprint, diff_changed_chunks

LEDGER_SCHEMA_VERSION = 1
DEFAULT_EDITOR_ACTOR = "owner"

_FINGERPRINT_PARTS = (
    ("scene_digest", "slide content changed"),
    ("asset_digest", "visual asset changed"),
    ("cue_digest", "timeline cues changed"),
    ("renderer_digest", "renderer changed"),
    ("config_digest", "render/voice/theme configuration changed"),
)


class EditPersistenceError(ValueError):
    """Raised when a persisted edit ledger or recovery input is malformed."""


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _fp_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, ChunkFingerprint):
        return value.to_dict()
    if hasattr(value, "fingerprint"):
        return dict(value.fingerprint.to_dict())
    if isinstance(value, Mapping):
        inner = value.get("fingerprint")
        if isinstance(inner, Mapping):
            return dict(inner)
        return dict(value)
    if isinstance(value, str):
        return {"combined_digest": value}
    raise EditPersistenceError("A fingerprint must be a ChunkFingerprint, mapping or digest string.")


def _combined(value: Any) -> str:
    return str(_fp_dict(value).get("combined_digest") or "")


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EditProvenance:
    """Who changed which slide, from which revision/fingerprint to which, and with which render setup."""

    lesson_id: str
    slide_id: str
    chunk_id: str
    renderer_id: str
    voice_id: str
    theme_id: str
    before_revision: str
    after_revision: str
    before_fingerprint: str
    after_fingerprint: str
    edited_at_utc: str
    editor_actor: str
    changed_fields: tuple[str, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "slide_id": self.slide_id,
            "chunk_id": self.chunk_id,
            "renderer_id": self.renderer_id,
            "voice_id": self.voice_id,
            "theme_id": self.theme_id,
            "before_revision": self.before_revision,
            "after_revision": self.after_revision,
            "before_fingerprint": self.before_fingerprint,
            "after_fingerprint": self.after_fingerprint,
            "edited_at_utc": self.edited_at_utc,
            "editor_actor": self.editor_actor,
            "changed_fields": list(self.changed_fields),
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EditProvenance:
        if not isinstance(data, Mapping):
            raise EditPersistenceError("Edit provenance must be a JSON object.")
        return cls(
            lesson_id=str(data.get("lesson_id") or ""),
            slide_id=str(data.get("slide_id") or ""),
            chunk_id=str(data.get("chunk_id") or ""),
            renderer_id=str(data.get("renderer_id") or ""),
            voice_id=str(data.get("voice_id") or ""),
            theme_id=str(data.get("theme_id") or ""),
            before_revision=str(data.get("before_revision") or ""),
            after_revision=str(data.get("after_revision") or ""),
            before_fingerprint=str(data.get("before_fingerprint") or ""),
            after_fingerprint=str(data.get("after_fingerprint") or ""),
            edited_at_utc=str(data.get("edited_at_utc") or ""),
            editor_actor=str(data.get("editor_actor") or DEFAULT_EDITOR_ACTOR),
            changed_fields=tuple(str(f) for f in data.get("changed_fields") or ()),
            reason=str(data.get("reason") or ""),
        )


@dataclass(frozen=True)
class ManualEditRecord:
    """The accumulated manual field overrides for one slide."""

    slide_id: str
    kind: str
    patch: dict[str, Any]
    provenance: EditProvenance
    requires_fresh_qa: bool = True
    qa_verified_at_utc: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "slide_id": self.slide_id,
            "kind": self.kind,
            "patch": copy.deepcopy(self.patch),
            "provenance": self.provenance.to_dict(),
            "requires_fresh_qa": self.requires_fresh_qa,
            "qa_verified_at_utc": self.qa_verified_at_utc,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ManualEditRecord:
        if not isinstance(data, Mapping):
            raise EditPersistenceError("A manual edit record must be a JSON object.")
        patch = data.get("patch") or {}
        if not isinstance(patch, Mapping):
            raise EditPersistenceError("A manual edit patch must be a JSON object.")
        verified = data.get("qa_verified_at_utc")
        return cls(
            slide_id=str(data.get("slide_id") or ""),
            kind=str(data.get("kind") or ""),
            patch=copy.deepcopy(dict(patch)),
            provenance=EditProvenance.from_dict(data.get("provenance") or {}),
            requires_fresh_qa=bool(data.get("requires_fresh_qa", True)),
            qa_verified_at_utc=str(verified) if verified is not None else None,
        )


@dataclass
class EditLedger:
    """All manual edits for one lesson plus the append-only provenance log."""

    lesson_id: str = ""
    edits: dict[str, ManualEditRecord] = field(default_factory=dict)
    provenance_log: list[EditProvenance] = field(default_factory=list)
    current_revision: str = ""
    qa_digest: str | None = None
    qa_verified_at_utc: str | None = None
    schema_version: int = LEDGER_SCHEMA_VERSION

    @property
    def requires_fresh_qa(self) -> bool:
        return any(r.requires_fresh_qa for r in self.edits.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "lesson_id": self.lesson_id,
            "current_revision": self.current_revision,
            "qa_digest": self.qa_digest,
            "qa_verified_at_utc": self.qa_verified_at_utc,
            "requires_fresh_qa": self.requires_fresh_qa,
            "edits": {sid: self.edits[sid].to_dict() for sid in sorted(self.edits)},
            "provenance_log": [p.to_dict() for p in self.provenance_log],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EditLedger:
        if not isinstance(data, Mapping):
            raise EditPersistenceError("The edit ledger must be a JSON object.")
        version = data.get("schema_version", LEDGER_SCHEMA_VERSION)
        if version != LEDGER_SCHEMA_VERSION:
            raise EditPersistenceError(f"Unsupported edit ledger version: {version!r}.")
        raw_edits = data.get("edits") if data.get("edits") is not None else {}
        if not isinstance(raw_edits, Mapping):
            raise EditPersistenceError("The edit ledger 'edits' must be a JSON object.")
        raw_log = data.get("provenance_log") if data.get("provenance_log") is not None else []
        if not isinstance(raw_log, list):
            raise EditPersistenceError("The edit ledger 'provenance_log' must be a list.")
        qa_digest = data.get("qa_digest")
        qa_at = data.get("qa_verified_at_utc")
        return cls(
            lesson_id=str(data.get("lesson_id") or ""),
            edits={str(k): ManualEditRecord.from_dict(v) for k, v in raw_edits.items()},
            provenance_log=[EditProvenance.from_dict(p) for p in raw_log],
            current_revision=str(data.get("current_revision") or ""),
            qa_digest=str(qa_digest) if qa_digest is not None else None,
            qa_verified_at_utc=str(qa_at) if qa_at is not None else None,
            schema_version=LEDGER_SCHEMA_VERSION,
        )

    def save_json(self, path: str | Path) -> Path:
        """Write the ledger atomically (temporary file in the same folder, then os.replace)."""

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.to_dict(), fh, ensure_ascii=False, indent=2, sort_keys=True)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            replace_with_retry(tmp, target)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return target

    @classmethod
    def load_json(cls, path: str | Path) -> EditLedger:
        source = Path(path)
        try:
            data = json.loads(source.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise EditPersistenceError(f"The edit ledger could not be read: {exc}") from exc
        except ValueError as exc:
            raise EditPersistenceError(f"The edit ledger is not valid JSON: {exc}") from exc
        return cls.from_dict(data)


def _copy_ledger(ledger: EditLedger) -> EditLedger:
    return EditLedger.from_dict(ledger.to_dict())


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------


def record_manual_edit(
    ledger: EditLedger,
    edit_result: Any,
    *,
    renderer_id: str,
    voice_id: str,
    theme_id: str,
    editor_actor: str = DEFAULT_EDITOR_ACTOR,
    edited_at_utc: str | None = None,
    reason: str = "",
) -> EditLedger:
    """Return a new ledger with the edit recorded. No-op edits leave the ledger unchanged."""

    if not isinstance(ledger, EditLedger):
        raise EditPersistenceError("ledger must be an EditLedger.")
    new = _copy_ledger(ledger)
    if getattr(edit_result, "no_op", False):
        return new
    slide_id = str(edit_result.slide_id)
    lesson_id = str(getattr(edit_result, "lesson_id", "") or "")
    if new.lesson_id and lesson_id and new.lesson_id != lesson_id:
        raise EditPersistenceError(
            f"This edit belongs to lesson '{lesson_id}', but the ledger is for lesson '{new.lesson_id}'."
        )
    if not new.lesson_id:
        new.lesson_id = lesson_id
    patch = dict(getattr(edit_result, "patch", {}) or {})
    changed = tuple(str(f) for f in getattr(edit_result, "changed_fields", ()) or ())
    prov = EditProvenance(
        lesson_id=lesson_id or new.lesson_id,
        slide_id=slide_id,
        chunk_id=str(edit_result.chunk_id),
        renderer_id=str(renderer_id),
        voice_id=str(voice_id),
        theme_id=str(theme_id),
        before_revision=str(edit_result.before_revision),
        after_revision=str(edit_result.after_revision),
        before_fingerprint=str(edit_result.before_fingerprint),
        after_fingerprint=str(edit_result.after_fingerprint),
        edited_at_utc=edited_at_utc or _utc_now(),
        editor_actor=str(editor_actor or DEFAULT_EDITOR_ACTOR),
        changed_fields=changed,
        reason=reason or str(getattr(edit_result, "invalidation_reason", "") or "Manual slide edit."),
    )
    previous = new.edits.get(slide_id)
    merged = dict(previous.patch) if previous is not None else {}
    merged.update(copy.deepcopy(patch))
    new.edits[slide_id] = ManualEditRecord(
        slide_id=slide_id,
        kind=str(edit_result.kind),
        patch=merged,
        provenance=prov,
        requires_fresh_qa=True,
        qa_verified_at_utc=None,
    )
    new.provenance_log.append(prov)
    new.current_revision = prov.after_revision
    new.qa_digest = None
    new.qa_verified_at_utc = None
    return new


# ---------------------------------------------------------------------------
# Re-applying
# ---------------------------------------------------------------------------


def _conflict(slide_id: str, code: str, message: str, record: ManualEditRecord) -> dict[str, Any]:
    return {
        "slide_id": slide_id,
        "code": code,
        "message": message,
        "kind": record.kind,
        "patch": copy.deepcopy(record.patch),
    }


def reapply_manual_edits(
    regenerated_lesson: Any,
    ledger: EditLedger,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Re-apply persisted manual edits onto a regenerated/retried lesson.

    Returns (lesson, conflicts). A missing slide or a changed slide kind produces a conflict
    entry and leaves that slide untouched; nothing is silently dropped.
    """

    if not isinstance(ledger, EditLedger):
        raise EditPersistenceError("ledger must be an EditLedger.")
    try:
        views = inspect_lesson_slides(regenerated_lesson)
    except SlideEditorError as exc:
        raise EditPersistenceError(f"The regenerated lesson could not be read: {exc}") from exc
    lesson: dict[str, Any]
    if isinstance(regenerated_lesson, Mapping):
        lesson = copy.deepcopy(dict(regenerated_lesson))
    else:
        from vlp.dashboard.slide_editor import _lesson_dict

        lesson = _lesson_dict(regenerated_lesson)
    by_id = {v.slide_id: v for v in views}
    for v in views:
        by_id.setdefault(v.chunk_id, v)
    conflicts: list[dict[str, Any]] = []
    for slide_id in sorted(ledger.edits):
        record = ledger.edits[slide_id]
        view = by_id.get(slide_id)
        if view is None:
            conflicts.append(_conflict(
                slide_id, "slide_missing",
                f"Slide '{slide_id}' no longer exists in the regenerated lesson, so your manual edit was not applied. "
                "Please review the new lesson and re-apply the edit if it is still needed.",
                record,
            ))
            continue
        if view.kind != record.kind:
            conflicts.append(_conflict(
                slide_id, "kind_changed",
                f"Slide '{slide_id}' changed from kind '{record.kind}' to '{view.kind}', so your manual edit was not "
                "applied. Please review the slide and re-apply the edit if it is still needed.",
                record,
            ))
            continue
        if not view.editable:
            conflicts.append(_conflict(
                slide_id, "slide_read_only",
                f"Slide '{slide_id}' is now read-only, so your manual edit was not applied.",
                record,
            ))
            continue
        try:
            result = apply_slide_edit(lesson, view.slide_id, record.patch, compute_lesson_revision(lesson))
        except SlideEditorError as exc:
            conflicts.append(_conflict(
                slide_id, "patch_rejected",
                f"Your manual edit to slide '{slide_id}' could not be applied to the regenerated lesson: {exc}",
                record,
            ))
            continue
        lesson = result.lesson
    return lesson, conflicts


# ---------------------------------------------------------------------------
# Cache dependencies
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CacheDependencyReport:
    """Which cached chunks are stale compared with the current lesson fingerprints."""

    stale_chunk_ids: tuple[str, ...]
    fresh_chunk_ids: tuple[str, ...]
    missing_chunk_ids: tuple[str, ...]
    removed_chunk_ids: tuple[str, ...]
    mismatch_reasons: dict[str, tuple[str, ...]]
    requires_fresh_qa: bool
    manual_edit_chunk_ids: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.stale_chunk_ids

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "stale_chunk_ids": list(self.stale_chunk_ids),
            "fresh_chunk_ids": list(self.fresh_chunk_ids),
            "missing_chunk_ids": list(self.missing_chunk_ids),
            "removed_chunk_ids": list(self.removed_chunk_ids),
            "mismatch_reasons": {k: list(v) for k, v in self.mismatch_reasons.items()},
            "requires_fresh_qa": self.requires_fresh_qa,
            "manual_edit_chunk_ids": list(self.manual_edit_chunk_ids),
        }


def _fp_map(values: Any) -> dict[str, dict[str, Any]]:
    if values is None:
        return {}
    if isinstance(values, Mapping) and isinstance(values.get("fingerprints"), Mapping | list):
        values = values["fingerprints"]
    elif isinstance(values, Mapping) and isinstance(values.get("phase_e_fingerprints"), Mapping | list):
        values = values["phase_e_fingerprints"]
    out: dict[str, dict[str, Any]] = {}
    if isinstance(values, Mapping):
        if "combined_digest" in values and "chunk_id" in values:
            out[str(values["chunk_id"])] = dict(values)
            return out
        for key, val in values.items():
            d = _fp_dict(val)
            d.setdefault("chunk_id", str(key))
            if not d.get("chunk_id"):
                d["chunk_id"] = str(key)
            out[str(key)] = d
        return out
    if isinstance(values, Sequence) and not isinstance(values, str | bytes):
        for item in values:
            d = _fp_dict(item)
            cid = str(d.get("chunk_id") or "")
            if not cid:
                raise EditPersistenceError("A fingerprint without a chunk_id cannot be checked.")
            out[cid] = d
        return out
    raise EditPersistenceError("Fingerprints must be a mapping or a list.")


def _manual_chunks(ledger: EditLedger | None) -> tuple[str, ...]:
    if ledger is None:
        return ()
    return tuple(sorted({r.provenance.chunk_id for r in ledger.edits.values() if r.provenance.chunk_id}))


def verify_cache_dependencies(
    cached_fingerprints: Any,
    current_fingerprints: Any,
    *,
    ledger: EditLedger | None = None,
) -> CacheDependencyReport:
    """Compare cached Sprint 16 chunk fingerprints with the current ones."""

    cached = _fp_map(cached_fingerprints)
    current = _fp_map(current_fingerprints)
    diff = diff_changed_chunks(
        {k: ChunkFingerprint.from_dict({**v, "chunk_id": k}) for k, v in cached.items()},
        {k: ChunkFingerprint.from_dict({**v, "chunk_id": k}) for k, v in current.items()},
    )
    reasons: dict[str, tuple[str, ...]] = {}
    for cid in diff["changed"]:
        parts = [label for key, label in _FINGERPRINT_PARTS if cached[cid].get(key) != current[cid].get(key)]
        reasons[cid] = tuple(parts or ("combined fingerprint changed",))
    for cid in diff["added"]:
        reasons[cid] = ("no cached render exists for this chunk",)
    for cid in diff["removed"]:
        reasons[cid] = ("cached chunk is no longer part of the lesson",)
    stale = tuple(sorted(set(diff["changed"]) | set(diff["added"])))
    manual = _manual_chunks(ledger)
    pending = bool(ledger is not None and ledger.requires_fresh_qa)
    return CacheDependencyReport(
        stale_chunk_ids=stale,
        fresh_chunk_ids=tuple(diff["unchanged"]),
        missing_chunk_ids=tuple(diff["added"]),
        removed_chunk_ids=tuple(diff["removed"]),
        mismatch_reasons=reasons,
        requires_fresh_qa=bool(stale or diff["removed"] or pending),
        manual_edit_chunk_ids=manual,
    )


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RecoveryPlan:
    """Deterministic plan to recover from a cache mismatch without losing manual edits."""

    lesson: dict[str, Any]
    lesson_revision: str
    preserved_manual_slide_ids: tuple[str, ...]
    conflicts: tuple[dict[str, Any], ...]
    dirty_chunk_ids: tuple[str, ...]
    reused_chunk_ids: tuple[str, ...]
    removed_chunk_ids: tuple[str, ...]
    mismatch_reasons: dict[str, tuple[str, ...]]
    requires_fresh_qa: bool
    approval_invalidated: bool
    signoff_invalidated: bool
    restitch_required: bool
    artifacts_to_refresh: tuple[str, ...]
    fingerprints: dict[str, dict[str, Any]]
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson": copy.deepcopy(self.lesson),
            "lesson_revision": self.lesson_revision,
            "preserved_manual_slide_ids": list(self.preserved_manual_slide_ids),
            "conflicts": copy.deepcopy(list(self.conflicts)),
            "dirty_chunk_ids": list(self.dirty_chunk_ids),
            "reused_chunk_ids": list(self.reused_chunk_ids),
            "removed_chunk_ids": list(self.removed_chunk_ids),
            "mismatch_reasons": {k: list(v) for k, v in self.mismatch_reasons.items()},
            "requires_fresh_qa": self.requires_fresh_qa,
            "approval_invalidated": self.approval_invalidated,
            "signoff_invalidated": self.signoff_invalidated,
            "restitch_required": self.restitch_required,
            "artifacts_to_refresh": list(self.artifacts_to_refresh),
            "fingerprints": copy.deepcopy(self.fingerprints),
            "notes": list(self.notes),
        }


def recover_from_cache_mismatch(
    cached_state: Any,
    current_lesson: Any,
    ledger: EditLedger,
    *,
    renderer_id: str | None = None,
    voice_id: str | None = None,
    theme_id: str | None = None,
) -> RecoveryPlan:
    """Preserve manual edits, invalidate only stale chunks and keep valid cached chunks.

    cached_state may be a fingerprint collection or a mapping with 'fingerprints' and optional
    'renderer_id', 'voice_id', 'theme_id'. Fresh QA is always required before approval/signoff
    whenever anything is stale, a manual edit is pending QA, or an edit conflict exists.
    """

    if not isinstance(ledger, EditLedger):
        raise EditPersistenceError("ledger must be an EditLedger.")
    state = cached_state if isinstance(cached_state, Mapping) else {}
    renderer = renderer_id or str(state.get("renderer_id") or "") or "pillow_ffmpeg"
    voice = voice_id if voice_id is not None else str(state.get("voice_id") or "")
    theme = theme_id if theme_id is not None else str(state.get("theme_id") or "")

    lesson, conflicts = reapply_manual_edits(current_lesson, ledger)
    current_fps = compute_lesson_fingerprints(lesson, renderer_id=renderer, voice_id=voice, theme_id=theme)
    report = verify_cache_dependencies(cached_state, current_fps, ledger=ledger)

    views = inspect_lesson_slides(lesson)
    chunk_by_slide = {v.slide_id: v.chunk_id for v in views}
    for v in views:
        chunk_by_slide.setdefault(v.chunk_id, v.chunk_id)
    conflict_ids = {str(c["slide_id"]) for c in conflicts}
    preserved = tuple(sorted(sid for sid in ledger.edits if sid not in conflict_ids))

    dirty = set(report.stale_chunk_ids)
    # A manual edit whose chunk is cached with an older fingerprint is already stale; if the cache
    # was produced before the edit was rendered and matches nothing, it is covered by 'added'.
    reused = tuple(c for c in report.fresh_chunk_ids if c not in dirty)
    pending = ledger.requires_fresh_qa
    needs_qa = bool(dirty or report.removed_chunk_ids or pending or conflicts)
    notes: list[str] = []
    if preserved:
        notes.append(f"Kept your manual edits on {len(preserved)} slide(s).")
    if conflicts:
        notes.append("Some manual edits could not be re-applied and need your review.")
    if dirty:
        notes.append(f"{len(dirty)} chunk(s) must be rendered again; {len(reused)} cached chunk(s) are reused.")
    else:
        notes.append("All cached chunks still match the lesson.")
    if needs_qa:
        notes.append("Run the quality check again and review the video before you sign off or approve it.")
    return RecoveryPlan(
        lesson=lesson,
        lesson_revision=compute_lesson_revision(lesson),
        preserved_manual_slide_ids=preserved,
        conflicts=tuple(conflicts),
        dirty_chunk_ids=tuple(sorted(dirty)),
        reused_chunk_ids=tuple(sorted(reused)),
        removed_chunk_ids=report.removed_chunk_ids,
        mismatch_reasons=report.mismatch_reasons,
        requires_fresh_qa=needs_qa,
        approval_invalidated=needs_qa,
        signoff_invalidated=needs_qa,
        restitch_required=bool(dirty or report.removed_chunk_ids),
        artifacts_to_refresh=ARTIFACTS_TO_REFRESH if (dirty or report.removed_chunk_ids) else (),
        fingerprints={k: v.to_dict() for k, v in current_fps.items()},
        notes=tuple(notes),
    )


# ---------------------------------------------------------------------------
# Fresh QA
# ---------------------------------------------------------------------------


def mark_fresh_qa_completed(
    ledger: EditLedger,
    *,
    qa_digest: str,
    verified_at_utc: str,
) -> EditLedger:
    """Clear requires_fresh_qa only when qa_digest matches the current post-edit revision.

    qa_digest may be the post-edit lesson revision itself, or a QA report digest that the
    caller binds to that revision by passing the revision. A stale digest raises
    EditPersistenceError and leaves the ledger unchanged.
    """

    if not isinstance(ledger, EditLedger):
        raise EditPersistenceError("ledger must be an EditLedger.")
    if not isinstance(qa_digest, str) or not qa_digest:
        raise EditPersistenceError("A fresh quality check digest is required.")
    if not ledger.current_revision or qa_digest != ledger.current_revision:
        raise EditPersistenceError(
            "This quality check does not match the latest edited version of the lesson. "
            "Run the quality check again on the current version."
        )
    new = _copy_ledger(ledger)
    new.edits = {
        sid: replace(r, requires_fresh_qa=False, qa_verified_at_utc=verified_at_utc) for sid, r in new.edits.items()
    }
    new.qa_digest = qa_digest
    new.qa_verified_at_utc = verified_at_utc
    return new


__all__ = [
    "DEFAULT_EDITOR_ACTOR",
    "LEDGER_SCHEMA_VERSION",
    "CacheDependencyReport",
    "EditLedger",
    "EditPersistenceError",
    "EditProvenance",
    "ManualEditRecord",
    "RecoveryPlan",
    "mark_fresh_qa_completed",
    "reapply_manual_edits",
    "record_manual_edit",
    "recover_from_cache_mismatch",
    "verify_cache_dependencies",
]
