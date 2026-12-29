"""Sprint 15 (Phase C, Package C4): end-to-end visual pipeline integration.

Wires the three Sprint 15 packages into one deterministic, local-only visual planner:

* C1 ``visual_assets.VisualAssetRegistry`` / ``match_asset_for_concept`` - which textbook crop,
  if any, matches a beat's concept, and whether it passed the S10-02 human crop gate.
* C2 ``visual_diagrams.generate_diagram`` - original deterministic SVG diagrams.
* C3 ``contextual_layouts.build_contextual_layout`` - theme-independent 1280x720 layout plus the
  visual intent trace.

Decision rules per beat (strict S10-02):

* verified + permitted crop                       -> ``verified_crop``
* pending / rejected / restricted / uncertain /
  missing / ambiguous crop requested              -> ``blocked_unverified_crop`` (explicitly
  surfaced with the blocked asset id and reason; never silently placed, auto-approved, or
  quietly replaced by a diagram)
* semantic diagram spec (no crop requested)       -> ``original_diagram`` via C2
* text-only beat                                  -> ``text_only`` (no forced image quota)

Every frame keeps its C3 visual intent trace and a frame-level provenance digest; every lesson
plan keeps a lesson-level digest. ``render_contact_sheet_html`` produces a self-contained,
pure-stdlib HTML contact sheet for human review (no external URLs, no scripts).
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from vlp.lessons.contextual_layouts import (
    VISUAL_SLOT_STATES,
    ContextualFrameLayout,
    build_contextual_layout,
    validate_layout_geometry,
)
from vlp.lessons.pedagogy_plan import PedagogyBeat, PedagogyPlan, VisualIntent
from vlp.util import sha256_json
from vlp.visual_diagrams import DiagramError, generate_diagram
from vlp.visual_diagrams.base import extract_visible_text
from vlp.visuals.visual_assets import (
    AssetRecord,
    CropBounds,
    VisualAssetRegistry,
    normalize_medium,
    normalize_subject,
)

VISUAL_PIPELINE_SCHEMA_VERSION = 1

SUBJECTS: tuple[str, ...] = (
    "mathematics",
    "marathi_poetry",
    "marathi_prose",
    "english",
    "science",
    "iq",
)

#: Visual intent kinds that ask for a textbook/source crop.
CROP_INTENT_KINDS: frozenset[str] = frozenset(
    {"source_excerpt", "crop_callout", "textbook_focus", "annotated_text", "phrase_highlight"}
)
TEXT_ONLY_INTENT_KINDS: frozenset[str] = frozenset({"text_only", "text_only_focus"})

_SVG_NS_DECL = 'xmlns="http://www.w3.org/2000/svg"'
_EXTERNAL_URL_RE = re.compile(r"(?:https?:)?//|\b(?:src|href)\s*=", re.IGNORECASE)


class VisualPipelineError(ValueError):
    """Raised when visual pipeline inputs are malformed."""


@dataclass(frozen=True)
class FrameVisualPlan:
    """One beat's visual decision: slot state, layout, trace, provenance and block details."""

    beat_id: str
    subject: str
    medium: str
    stage: str
    requested_visual: str
    visual_slot_state: str
    layout: ContextualFrameLayout
    provenance_digest: str
    asset_id: str | None = None
    diagram_id: str | None = None
    diagram: dict[str, Any] | None = None
    asset: dict[str, Any] | None = None
    match_status: str | None = None
    blocked_asset_id: str | None = None
    blocked_reason: str = ""
    blocked_review_status: str | None = None
    blocked_rights_status: str | None = None
    title: str = ""
    on_screen_text: str = ""
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.visual_slot_state not in VISUAL_SLOT_STATES:
            raise VisualPipelineError(f"unknown visual_slot_state {self.visual_slot_state!r}")
        if self.visual_slot_state == "blocked_unverified_crop" and not self.blocked_reason:
            raise VisualPipelineError("blocked_unverified_crop frame requires a blocked_reason")

    @property
    def is_blocked(self) -> bool:
        return self.visual_slot_state == "blocked_unverified_crop"

    @property
    def visual_intent_trace(self) -> dict[str, Any]:
        return self.layout.visual_intent_trace.to_dict()

    def to_dict(self) -> dict[str, Any]:
        return {
            "beat_id": self.beat_id,
            "subject": self.subject,
            "medium": self.medium,
            "stage": self.stage,
            "title": self.title,
            "on_screen_text": self.on_screen_text,
            "requested_visual": self.requested_visual,
            "visual_slot_state": self.visual_slot_state,
            "asset_id": self.asset_id,
            "diagram_id": self.diagram_id,
            "diagram": dict(self.diagram) if self.diagram is not None else None,
            "asset": dict(self.asset) if self.asset is not None else None,
            "match_status": self.match_status,
            "blocked_asset_id": self.blocked_asset_id,
            "blocked_reason": self.blocked_reason,
            "blocked_review_status": self.blocked_review_status,
            "blocked_rights_status": self.blocked_rights_status,
            "visual_intent_trace": self.visual_intent_trace,
            "layout": self.layout.to_dict(),
            "provenance_digest": self.provenance_digest,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class LessonVisualPlan:
    """All frame plans of one lesson/objective plus a summary and lesson provenance digest."""

    lesson_id: str
    subject: str
    medium: str
    frames: tuple[FrameVisualPlan, ...]
    provenance_digest: str
    schema_version: int = VISUAL_PIPELINE_SCHEMA_VERSION

    def slot_counts(self) -> dict[str, int]:
        counts = dict.fromkeys(VISUAL_SLOT_STATES, 0)
        for frame in self.frames:
            counts[frame.visual_slot_state] = counts.get(frame.visual_slot_state, 0) + 1
        return counts

    @property
    def blocked_frames(self) -> tuple[FrameVisualPlan, ...]:
        return tuple(f for f in self.frames if f.is_blocked)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "lesson_id": self.lesson_id,
            "subject": self.subject,
            "medium": self.medium,
            "frames": [f.to_dict() for f in self.frames],
            "slot_counts": self.slot_counts(),
            "blocked_beat_ids": [f.beat_id for f in self.blocked_frames],
            "provenance_digest": self.provenance_digest,
        }


# ---------------------------------------------------------------------------
# Input normalisation
# ---------------------------------------------------------------------------

RegistryLike = (
    VisualAssetRegistry | Sequence[AssetRecord | Mapping[str, Any]] | Mapping[str, Any] | None
)


def _as_registry(registry: RegistryLike) -> VisualAssetRegistry:
    if registry is None:
        return VisualAssetRegistry()
    if isinstance(registry, VisualAssetRegistry):
        return registry
    if isinstance(registry, Mapping):
        if "assets" in registry:
            return VisualAssetRegistry.from_dict(registry)
        raise VisualPipelineError("registry mapping must be a VisualAssetRegistry.to_dict() payload")
    if isinstance(registry, Sequence) and not isinstance(registry, (str, bytes)):
        records: list[AssetRecord] = []
        for item in registry:
            if isinstance(item, AssetRecord):
                records.append(item)
            elif isinstance(item, Mapping):
                records.append(AssetRecord.from_dict(item))
            else:
                raise VisualPipelineError("registry items must be AssetRecord or mapping")
        return VisualAssetRegistry(records)
    raise VisualPipelineError("registry must be a VisualAssetRegistry, sequence, mapping or None")


def _beat_mapping(beat: PedagogyBeat | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(beat, PedagogyBeat):
        return dict(beat.to_dict())
    if isinstance(beat, Mapping):
        return dict(beat)
    raise VisualPipelineError("beat must be a PedagogyBeat or mapping")


def _intent(beat: Mapping[str, Any]) -> tuple[str, bool, dict[str, Any]]:
    raw = beat.get("visual_intent", "structured_text")
    crop_required = bool(beat.get("crop_required", False))
    semantic: dict[str, Any] = {}
    if isinstance(raw, VisualIntent):
        kind, crop_required, semantic = raw.kind, crop_required or raw.crop_required, dict(raw.semantic)
    elif isinstance(raw, Mapping):
        kind = str(raw.get("kind") or "structured_text")
        crop_required = crop_required or bool(raw.get("crop_required", False))
        sem = raw.get("semantic")
        semantic = dict(sem) if isinstance(sem, Mapping) else {}
    else:
        kind = str(raw or "structured_text")
    return kind.strip().casefold(), crop_required, semantic


def _diagram_spec(beat: Mapping[str, Any], semantic: Mapping[str, Any]) -> Mapping[str, Any] | None:
    for source in (beat, semantic):
        for key in ("diagram_spec", "diagram", "visual_spec"):
            value = source.get(key)
            if isinstance(value, Mapping):
                return value
    return None


def _concept_tags(beat: Mapping[str, Any], semantic: Mapping[str, Any]) -> list[str]:
    raw = beat.get("concept_tags")
    if raw is None:
        raw = semantic.get("concept_tags")
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, Sequence):
        return [str(t) for t in raw if str(t).strip()]
    return []


def _unusable_record(
    asset_id: str, subject: str, medium: str, note: str, review_status: str = "missing"
) -> AssetRecord:
    """Placeholder record that is never usable; only carries a crop block through C3."""
    return AssetRecord(
        asset_id=asset_id,
        source_id="unresolved",
        page=1,
        bounds=CropBounds(0.0, 0.0, 1.0, 1.0),
        rights_status="unknown",
        review_status=review_status,
        subject=subject,
        medium=medium,
        notes=note,
    )


def _status_for_record(rec: AssetRecord) -> str:
    if rec.rights_status != "permitted":
        return "blocked_rights"
    if rec.review_status == "rejected":
        return "blocked_rejected"
    if rec.review_status == "missing":
        return "missing"
    if rec.review_status == "uncertain":
        return "uncertain"
    return "blocked_pending_review"


def _resolve_crop(
    reg: VisualAssetRegistry,
    *,
    beat_id: str,
    explicit_asset_id: str,
    tags: Sequence[str],
    subject: str,
    medium: str,
    data: Mapping[str, Any],
) -> tuple[AssetRecord, str, str | None, str]:
    """Return (record, match_status, blocked_asset_id, reason). Never auto-approves a record."""
    if explicit_asset_id:
        rec = reg.get(explicit_asset_id)
        if rec is None:
            reason = f"Requested asset {explicit_asset_id!r} is not registered (missing)."
            return _unusable_record(explicit_asset_id, subject, medium, reason), "missing", explicit_asset_id, reason
        if rec.is_usable:
            return rec, "matched", None, ""
        reason = rec.blocking_reason or f"Asset {rec.asset_id!r} failed the S10-02 gate."
        return rec, _status_for_record(rec), rec.asset_id, reason

    page_raw = data.get("page")
    page = page_raw if isinstance(page_raw, int) and not isinstance(page_raw, bool) else None
    result = reg.match_asset_for_concept(
        list(tags),
        subject=subject,
        medium=medium,
        source_id=(str(data["source_id"]) if data.get("source_id") else None),
        page=page,
        section_id=(str(data["section_id"]) if data.get("section_id") else None),
    )
    if result.status == "matched" and result.asset is not None:
        return result.asset, "matched", None, ""
    reason = result.reason or f"Crop match status {result.status!r}."
    blocked_id = result.blocked_asset_id
    rec = reg.get(blocked_id) if blocked_id else None
    if rec is None or rec.is_usable:
        # Missing, or an ambiguous tie between usable candidates: never pick one automatically.
        placeholder_id = blocked_id or f"missing:{beat_id}"
        placeholder = _unusable_record(
            placeholder_id,
            subject,
            medium,
            reason,
            review_status="uncertain" if rec is not None else "missing",
        )
        return placeholder, result.status, placeholder_id, reason
    return rec, result.status, rec.asset_id, reason


# ---------------------------------------------------------------------------
# Frame planning
# ---------------------------------------------------------------------------


def build_visual_frame_plan(
    beat: PedagogyBeat | Mapping[str, Any],
    *,
    registry: RegistryLike = None,
    subject: str = "",
    medium: str = "",
    theme: str | None = None,
) -> FrameVisualPlan:
    """Plan one beat's visual: C1 crop gate -> C2 diagram -> C3 layout, with full trace."""
    reg = _as_registry(registry)
    data = _beat_mapping(beat)
    kind, crop_required, semantic = _intent(data)
    beat_id = str(data.get("beat_id") or "beat-01")
    subj = normalize_subject(subject or str(data.get("subject") or ""))
    med = normalize_medium(medium or str(data.get("medium") or ""))
    tags = _concept_tags(data, semantic)
    explicit_asset_id = str(data.get("asset_id") or semantic.get("asset_id") or "").strip()
    requested_source = str(data.get("visual_source") or "").strip().casefold()
    spec = _diagram_spec(data, semantic)
    warnings: list[str] = []

    asset: AssetRecord | None = None
    diagram: dict[str, Any] | None = None
    match_status: str | None = None
    blocked_asset_id: str | None = None
    blocked_reason = ""

    text_only_beat = requested_source == "text_only" or (
        kind in TEXT_ONLY_INTENT_KINDS and not crop_required and requested_source != "crop"
    )
    crop_requested = not text_only_beat and (
        requested_source == "crop"
        or bool(explicit_asset_id)
        or crop_required
        or bool(tags)
        or (kind in CROP_INTENT_KINDS and requested_source != "diagram")
    )

    requested_visual: str
    if text_only_beat:
        requested_visual = "text_only"
    elif crop_requested:
        requested_visual = "textbook_crop"
        asset, match_status, blocked_asset_id, blocked_reason = _resolve_crop(
            reg,
            beat_id=beat_id,
            explicit_asset_id=explicit_asset_id,
            tags=tags,
            subject=subj,
            medium=med,
            data=data,
        )
        if not asset.is_usable and spec is not None:
            warnings.append(
                f"Beat {beat_id!r}: crop blocked by the S10-02 gate; the supplied diagram spec was not "
                "substituted so the block stays visible for human review."
            )
    elif spec is not None:
        requested_visual = "original_diagram"
        try:
            diagram = generate_diagram(spec).to_dict()
        except DiagramError as exc:
            warnings.append(f"Beat {beat_id!r}: diagram spec rejected by C2 ({exc}); using text_only.")
            diagram = None
    else:
        requested_visual = "none"

    layout = build_contextual_layout(
        data,
        asset=asset,
        diagram=diagram,
        subject=subj,
        medium=med,
        theme=theme,
        footer_text=str(data.get("footer_text") or ""),
    )
    state = layout.visual_slot_state
    warnings.extend(w for w in layout.warnings if w not in warnings)
    trace = layout.visual_intent_trace

    if state == "blocked_unverified_crop":
        if asset is not None:
            blocked_asset_id = blocked_asset_id or asset.asset_id
            if not blocked_reason:
                blocked_reason = asset.blocking_reason or f"Asset {asset.asset_id!r} failed the S10-02 gate."
        if not blocked_reason:
            blocked_reason = trace.decision_reason or "Crop blocked by the S10-02 gate."
    else:
        blocked_asset_id = None
        blocked_reason = ""

    blocked = state == "blocked_unverified_crop"
    provenance = sha256_json(
        {
            "schema_version": VISUAL_PIPELINE_SCHEMA_VERSION,
            "beat_id": beat_id,
            "subject": subj,
            "medium": med,
            "requested_visual": requested_visual,
            "visual_slot_state": state,
            "trace_provenance_digest": trace.provenance_digest,
            "asset_id": layout.rendered_asset_id,
            "asset_provenance_digest": asset.provenance_digest if asset is not None else None,
            "diagram_id": trace.diagram_id,
            "diagram_provenance_digest": diagram.get("provenance_digest") if diagram is not None else None,
            "blocked_asset_id": blocked_asset_id,
            "match_status": match_status,
        }
    )

    title = str(data.get("title") or "")
    on_screen = str(data.get("on_screen_text") or data.get("literal_text") or data.get("teaching_text") or "")
    return FrameVisualPlan(
        beat_id=beat_id,
        subject=layout.subject,
        medium=layout.medium,
        stage=layout.stage,
        requested_visual=requested_visual,
        visual_slot_state=state,
        layout=layout,
        provenance_digest=provenance,
        asset_id=layout.rendered_asset_id,
        diagram_id=trace.diagram_id if state == "original_diagram" else None,
        diagram=dict(layout.rendered_diagram) if layout.rendered_diagram is not None else None,
        asset=asset.to_dict() if (asset is not None and state == "verified_crop") else None,
        match_status=match_status,
        blocked_asset_id=blocked_asset_id,
        blocked_reason=blocked_reason,
        blocked_review_status=asset.review_status if (asset is not None and blocked) else None,
        blocked_rights_status=asset.rights_status if (asset is not None and blocked) else None,
        title=title,
        on_screen_text=on_screen,
        warnings=tuple(warnings),
    )


# ---------------------------------------------------------------------------
# Lesson planning
# ---------------------------------------------------------------------------


def build_lesson_visual_plan(
    lesson: PedagogyPlan | Mapping[str, Any] | Sequence[PedagogyBeat | Mapping[str, Any]],
    *,
    registry: RegistryLike = None,
    subject: str = "",
    medium: str = "",
    lesson_id: str = "",
    theme: str | None = None,
) -> LessonVisualPlan:
    """Plan every beat of a lesson (PedagogyPlan, lesson mapping with ``beats``, or beat list)."""
    reg = _as_registry(registry)
    beats: list[Any]
    if isinstance(lesson, PedagogyPlan):
        beats = list(lesson.beats)
        subject = subject or lesson.subject
        medium = medium or lesson.medium
        lesson_id = lesson_id or lesson.objective_id
    elif isinstance(lesson, Mapping):
        raw = lesson.get("beats", [])
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
            raise VisualPipelineError("lesson 'beats' must be a list")
        beats = list(raw)
        subject = subject or str(lesson.get("subject") or "")
        medium = medium or str(lesson.get("medium") or "")
        lesson_id = lesson_id or str(lesson.get("lesson_id") or lesson.get("objective_id") or "")
    elif isinstance(lesson, Sequence) and not isinstance(lesson, (str, bytes)):
        beats = list(lesson)
    else:
        raise VisualPipelineError("lesson must be a PedagogyPlan, mapping or sequence of beats")

    frames = tuple(
        build_visual_frame_plan(b, registry=reg, subject=subject, medium=medium, theme=theme) for b in beats
    )
    digest = sha256_json(
        {
            "schema_version": VISUAL_PIPELINE_SCHEMA_VERSION,
            "lesson_id": lesson_id,
            "subject": normalize_subject(subject),
            "medium": normalize_medium(medium),
            "frames": [f.provenance_digest for f in frames],
        }
    )
    return LessonVisualPlan(
        lesson_id=lesson_id,
        subject=normalize_subject(subject),
        medium=normalize_medium(medium),
        frames=frames,
        provenance_digest=digest,
    )


def validate_visual_plan(plan: LessonVisualPlan) -> list[str]:
    """Return invariant violations (geometry, S10-02 placement rules); empty list means valid."""
    errors: list[str] = []
    for frame in plan.frames:
        for err in validate_layout_geometry(frame.layout):
            errors.append(f"{frame.beat_id}: {err}")
        if frame.layout.has_overlaps():
            errors.append(f"{frame.beat_id}: overlapping zones")
        if frame.visual_slot_state == "verified_crop":
            rec = frame.asset or {}
            if rec.get("review_status") != "verified" or rec.get("rights_status") != "permitted":
                errors.append(f"{frame.beat_id}: verified_crop without permitted+verified asset (S10-02)")
        if frame.is_blocked and (frame.layout.rendered_asset_id or frame.layout.rendered_diagram):
            errors.append(f"{frame.beat_id}: blocked frame rendered a visual")
    return errors


# ---------------------------------------------------------------------------
# Contact sheet (pure stdlib, self-contained)
# ---------------------------------------------------------------------------

_STATE_COLORS = {
    "verified_crop": "#1b7f3b",
    "original_diagram": "#1f5fbf",
    "text_only": "#555555",
    "blocked_unverified_crop": "#b3261e",
}

_FONT = "'Noto Sans Devanagari', 'Noto Sans', sans-serif"


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _inline_svg(svg_markup: str) -> str:
    cleaned = re.sub(r"<\?xml[^>]*\?>", "", svg_markup)
    cleaned = re.sub(r"<!DOCTYPE[^>]*>", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _frame_preview_svg(frame: FrameVisualPlan) -> str:
    layout = frame.layout
    w, h = layout.canvas_width, layout.canvas_height
    parts = [
        f'<svg class="frame" viewBox="0 0 {w} {h}" width="480" height="270" role="img" '
        f'aria-label="{_e(frame.beat_id)}">',
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="#fbf7ef" stroke="#999" stroke-width="2"/>',
    ]
    for box in layout.zones():
        fill, stroke, dash = "#ffffff", "#8a8a8a", ""
        if box.name == "visual":
            if frame.is_blocked:
                fill, stroke, dash = "#fbe3e1", "#b3261e", ' stroke-dasharray="8 6"'
            else:
                fill, stroke = "#eef3fb", "#1f5fbf"
        parts.append(
            f'<rect x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2"{dash}/>'
        )
        label = box.name
        if box.name == "header" and frame.title:
            label = frame.title
        elif box.name == "primary_text" and frame.on_screen_text:
            label = frame.on_screen_text.splitlines()[0]
        elif box.name == "visual":
            label = frame.visual_slot_state
        parts.append(
            f'<text x="{box.x + 12}" y="{box.y + 34}" font-size="26" font-family="{_FONT}" '
            f'fill="#222">{_e(label[:60])}</text>'
        )
    if frame.is_blocked:
        anchor = layout.visual_box or layout.primary_text_box
        parts.append(
            f'<text class="blocked-badge" x="{anchor.x + 12}" y="{anchor.y + anchor.height - 16}" '
            f'font-size="26" font-weight="bold" fill="#b3261e">BLOCKED: blocked_unverified_crop '
            f"({_e(frame.blocked_asset_id or 'unknown')})</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def render_contact_sheet_html(
    plan: LessonVisualPlan | Sequence[LessonVisualPlan],
    *,
    title: str = "Sprint 15 visual contact sheet (human review)",
) -> str:
    """Render a self-contained HTML contact sheet for human (owner/teacher) visual review.

    Pure stdlib; inline CSS and inline SVG only. No scripts, no external URLs, no embedded
    raster crops (crop frames show the asset id and provenance instead of image bytes).
    Generating this sheet never changes any review status (S10-02 stays human-gated).
    """
    plans = [plan] if isinstance(plan, LessonVisualPlan) else list(plan)
    out: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>{_e(title)}</title>",
        "<style>",
        f"body{{font-family:{_FONT};margin:24px;background:#f4f1ea;color:#222}}",
        ".grid{display:flex;flex-wrap:wrap;gap:16px}",
        ".card{background:#fff;border:1px solid #ccc;border-radius:8px;padding:12px;width:500px}",
        ".card.blocked{border:3px solid #b3261e}",
        ".badge{display:inline-block;color:#fff;padding:2px 8px;border-radius:4px;font-size:13px}",
        ".trace{font-size:12px;white-space:pre-wrap;background:#f7f7f7;padding:6px;border-radius:4px}",
        ".diagram svg{width:480px;height:auto}",
        "code{font-size:11px;word-break:break-all}",
        "</style></head><body>",
        f"<h1>{_e(title)}</h1>",
        "<p>Review aid only. Blocked crops require human crop verification (S10-02); "
        "this sheet does not approve anything. D8 owner visual review remains pending.</p>",
    ]
    for lp in plans:
        counts = lp.slot_counts()
        out.append(
            f'<section class="lesson" data-lesson-id="{_e(lp.lesson_id)}">'
            f"<h2>{_e(lp.lesson_id or 'lesson')} — {_e(lp.subject)} / {_e(lp.medium)}</h2>"
        )
        out.append(
            "<p>Slots: "
            + ", ".join(f"{_e(k)}={v}" for k, v in counts.items())
            + f" · lesson provenance <code>{_e(lp.provenance_digest)}</code></p>"
        )
        out.append('<div class="grid">')
        for frame in lp.frames:
            color = _STATE_COLORS.get(frame.visual_slot_state, "#555")
            cls = "card blocked" if frame.is_blocked else "card"
            out.append(
                f'<article class="{cls}" data-beat-id="{_e(frame.beat_id)}" '
                f'data-slot-state="{_e(frame.visual_slot_state)}">'
            )
            out.append(
                f"<h3>{_e(frame.beat_id)} · {_e(frame.stage)}</h3>"
                f'<span class="badge" style="background:{color}">{_e(frame.visual_slot_state)}</span> '
                f"<span>requested: {_e(frame.requested_visual)}</span>"
            )
            out.append(_frame_preview_svg(frame))
            if frame.is_blocked:
                out.append(
                    '<p class="blocked-badge" style="color:#b3261e;font-weight:bold">'
                    f"BLOCKED crop badge: blocked_unverified_crop — asset {_e(frame.blocked_asset_id)} "
                    f"(review={_e(frame.blocked_review_status)}, rights={_e(frame.blocked_rights_status)}, "
                    f"match={_e(frame.match_status)})</p>"
                    f"<p>{_e(frame.blocked_reason)}</p>"
                )
            if frame.visual_slot_state == "verified_crop" and frame.asset is not None:
                out.append(
                    f"<p>Verified crop: {_e(frame.asset_id)} · source {_e(frame.asset.get('source_id'))} "
                    f"· page {_e(frame.asset.get('page'))} · asset provenance "
                    f"<code>{_e(frame.asset.get('provenance_digest'))}</code></p>"
                )
            if frame.diagram is not None:
                svg = _inline_svg(str(frame.diagram.get("svg_markup") or ""))
                labels = frame.diagram.get("labels") or extract_visible_text(svg)
                out.append(f'<div class="diagram">{svg}</div>')
                out.append("<p>Diagram labels: " + _e(" | ".join(str(x) for x in labels)) + "</p>")
            trace_lines = "\n".join(f"{_e(k)}: {_e(v)}" for k, v in frame.visual_intent_trace.items())
            out.append(
                '<div class="trace">visual intent trace\n'
                + trace_lines
                + f"\nframe provenance_digest: {_e(frame.provenance_digest)}</div>"
            )
            if frame.warnings:
                out.append("<ul>" + "".join(f"<li>{_e(w)}</li>" for w in frame.warnings) + "</ul>")
            out.append("</article>")
        out.append("</div></section>")
    out.append("</body></html>")
    return "\n".join(out)


def contact_sheet_external_references(doc: str) -> list[str]:
    """Return external URL/reference markers in a contact sheet (SVG namespace excluded)."""
    sanitized = doc.replace(_SVG_NS_DECL, "").replace("xmlns='http://www.w3.org/2000/svg'", "")
    return [m.group(0) for m in _EXTERNAL_URL_RE.finditer(sanitized)]


__all__ = [
    "SUBJECTS",
    "FrameVisualPlan",
    "LessonVisualPlan",
    "VisualPipelineError",
    "build_lesson_visual_plan",
    "build_visual_frame_plan",
    "contact_sheet_external_references",
    "render_contact_sheet_html",
    "validate_visual_plan",
]
