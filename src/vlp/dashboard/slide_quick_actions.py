"""Sprint 17 (Phase E, Package E2): Slide quick actions, read-only evidence & storyboard context.

Pure stdlib + existing VLP module helpers for the editable dashboard workflow:
- Supported slide-kind registry covering all 8 VLP slide kinds plus explicit read-only handling
  for unsupported slide kinds.
- Deterministic quick actions returning typed QuickActionResult patches ready for E1's
  apply_slide_edit(...).
- Strictly read-only source/figure evidence presenter exposing textbook provenance, crop bounds,
  S10-02 review status, Sprint 15 visual_intent_trace, and normalized source_mode.
- Storyboard preview and Planner Concept B return-context helper using the ChaiCode theme
  (chai_hybrid) with human-gated approval flags always disabled.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from vlp.lessons.contextual_layouts import LAYOUT_FAMILIES, ContextualFrameLayout
from vlp.util import sha256_json

DEFAULT_DASHBOARD_THEME = "chai_hybrid"

SUPPORTED_SLIDE_KINDS: tuple[str, ...] = (
    "title",
    "concept",
    "worked_example",
    "mcq",
    "practice",
    "diagram",
    "recap",
    "summary",
)

PRACTICE_SLIDE_KINDS: frozenset[str] = frozenset({"practice", "mcq"})

APPROVED_LAYOUT_FAMILIES: tuple[str, ...] = LAYOUT_FAMILIES

QUICK_ACTION_IDS: tuple[str, ...] = (
    "shorten_on_screen_text",
    "split_bullet_points",
    "tighten_narration_pace",
    "toggle_practice_pause",
    "switch_constrained_layout",
    "request_original_diagram_for_blocked_crop",
)

EVIDENCE_SOURCE_MODES: tuple[str, ...] = (
    "textbook_backed",
    "syllabus_only",
    "mixed",
)

HUMAN_GATE_NOTE = (
    "Approval, sign-off, crop verification, and publishing remain separate human-controlled steps."
)

_BLOCKED_CROP_STATUSES: frozenset[str] = frozenset(
    {"blocked", "unverified", "rejected", "pending", "pending_review", "restricted", "uncertain"}
)

_DEFAULT_BULLET_MAX_CHARS = 72
_DEFAULT_BODY_MAX_CHARS = 140
_DEFAULT_PAUSE_SEC = 8
_MIN_PAUSE_SEC = 2
_MAX_PAUSE_SEC = 30

_FILLER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:basically|actually|literally|you know|kind of|sort of)\b,?\s*", re.IGNORECASE), ""),
    (re.compile(r"\s*\[pause\]\s*", re.IGNORECASE), " "),
    (re.compile(r"\.{3,}"), "."),
    (re.compile(r"\s{2,}"), " "),
)

_SENTENCE_SPLIT_RE = re.compile(r"(?:[।॥;]+|\.(?:\s+|$))")


@dataclass(frozen=True)
class SlideKindSpec:
    """Metadata describing how the dashboard handles a given slide kind."""

    kind: str
    label: str
    editable: bool
    surface_role: str
    default_layout_family: str
    supported_actions: tuple[str, ...]
    description: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "label": self.label,
            "editable": self.editable,
            "surface_role": self.surface_role,
            "default_layout_family": self.default_layout_family,
            "supported_actions": list(self.supported_actions),
            "description": self.description,
        }


SLIDE_KIND_REGISTRY: dict[str, SlideKindSpec] = {
    "title": SlideKindSpec(
        kind="title",
        label="Title Slide",
        editable=True,
        surface_role="dark",
        default_layout_family="text_only_focus",
        supported_actions=(
            "shorten_on_screen_text",
            "tighten_narration_pace",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Opening lesson title and hook slide.",
    ),
    "concept": SlideKindSpec(
        kind="concept",
        label="Concept Explanation",
        editable=True,
        surface_role="dark",
        default_layout_family="concept_split",
        supported_actions=(
            "shorten_on_screen_text",
            "split_bullet_points",
            "tighten_narration_pace",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Core concept explanation with structured key points or visual.",
    ),
    "worked_example": SlideKindSpec(
        kind="worked_example",
        label="Worked Example",
        editable=True,
        surface_role="warm_light",
        default_layout_family="worked_example_steps",
        supported_actions=(
            "shorten_on_screen_text",
            "split_bullet_points",
            "tighten_narration_pace",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Step-by-step guided problem solving slide.",
    ),
    "mcq": SlideKindSpec(
        kind="mcq",
        label="Multiple-Choice Question",
        editable=True,
        surface_role="warm_light",
        default_layout_family="practice_mcq",
        supported_actions=(
            "shorten_on_screen_text",
            "split_bullet_points",
            "tighten_narration_pace",
            "toggle_practice_pause",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Exam-style multiple-choice question with optional thinking pause.",
    ),
    "practice": SlideKindSpec(
        kind="practice",
        label="Practice Challenge",
        editable=True,
        surface_role="warm_light",
        default_layout_family="practice_mcq",
        supported_actions=(
            "shorten_on_screen_text",
            "split_bullet_points",
            "tighten_narration_pace",
            "toggle_practice_pause",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Student practice prompt with configurable thinking pause.",
    ),
    "diagram": SlideKindSpec(
        kind="diagram",
        label="Diagram Visual",
        editable=True,
        surface_role="warm_light",
        default_layout_family="diagram_focus",
        supported_actions=(
            "shorten_on_screen_text",
            "split_bullet_points",
            "tighten_narration_pace",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Visual diagram slide supporting original drawings and verified figures.",
    ),
    "recap": SlideKindSpec(
        kind="recap",
        label="Lesson Recap",
        editable=True,
        surface_role="dark",
        default_layout_family="recap_cards",
        supported_actions=(
            "shorten_on_screen_text",
            "split_bullet_points",
            "tighten_narration_pace",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Concise review of key takeaways from the lesson.",
    ),
    "summary": SlideKindSpec(
        kind="summary",
        label="Lesson Summary",
        editable=True,
        surface_role="dark",
        default_layout_family="recap_cards",
        supported_actions=(
            "shorten_on_screen_text",
            "split_bullet_points",
            "tighten_narration_pace",
            "switch_constrained_layout",
            "request_original_diagram_for_blocked_crop",
        ),
        description="Closing summary and next-step study points.",
    ),
}


@dataclass(frozen=True)
class QuickActionDescriptor:
    """UI descriptor for one quick action on a slide."""

    action_id: str
    label: str
    description: str
    available: bool
    reason: str = ""
    requires_payload: bool = False
    allowed_values: tuple[str, ...] = ()
    theme: str = DEFAULT_DASHBOARD_THEME

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "label": self.label,
            "description": self.description,
            "available": self.available,
            "reason": self.reason,
            "requires_payload": self.requires_payload,
            "allowed_values": list(self.allowed_values),
            "theme": self.theme,
        }


@dataclass
class QuickActionResult:
    """Deterministic patch result returned by apply_quick_action for E1 slide editing."""

    action_id: str
    applied: bool
    no_op: bool
    patch: dict[str, Any]
    summary: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "applied": self.applied,
            "no_op": self.no_op,
            "patch": copy.deepcopy(self.patch),
            "summary": self.summary,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class SlideEvidenceView:
    """Strictly read-only source, crop, and visual-intent evidence view for a slide."""

    slide_id: str
    slide_kind: str
    source_mode: str
    raw_source_mode: str | None
    textbook_source: str | None
    page_ref: str | None
    crop_id: str | None
    crop_bounds: dict[str, Any] | None
    s10_02_review_status: str
    s10_02_verified: bool
    visual_slot_state: str | None
    visual_intent_trace: dict[str, Any] | None
    provenance_digest: str
    read_only: bool = True
    approval_actions_enabled: bool = False
    human_gate_note: str = HUMAN_GATE_NOTE
    theme: str = DEFAULT_DASHBOARD_THEME

    def to_dict(self) -> dict[str, Any]:
        return {
            "slide_id": self.slide_id,
            "slide_kind": self.slide_kind,
            "read_only": self.read_only,
            "approval_actions_enabled": self.approval_actions_enabled,
            "human_gate_note": self.human_gate_note,
            "source_mode": self.source_mode,
            "raw_source_mode": self.raw_source_mode,
            "textbook_source": self.textbook_source,
            "page_ref": self.page_ref,
            "crop_id": self.crop_id,
            "crop_bounds": copy.deepcopy(self.crop_bounds),
            "s10_02_review_status": self.s10_02_review_status,
            "s10_02_verified": self.s10_02_verified,
            "visual_slot_state": self.visual_slot_state,
            "visual_intent_trace": copy.deepcopy(self.visual_intent_trace),
            "provenance_digest": self.provenance_digest,
            "theme": self.theme,
        }


@dataclass(frozen=True)
class StoryboardContext:
    """Preserved Planner Concept B return-context for navigating between planner and storyboard."""

    exam: str | None = None
    class_level: str | None = None
    subject: str | None = None
    series_id: str | None = None
    lesson_id: str | None = None
    status_filter: str | None = None
    source_mode_filter: str | None = None
    search_query: str = ""
    page: int = 1
    page_size: int = 20
    return_view: str = "planner"
    theme: str = DEFAULT_DASHBOARD_THEME

    def __post_init__(self) -> None:
        if self.page < 1:
            raise ValueError(f"StoryboardContext.page must be >= 1, got {self.page}")
        if self.page_size < 1:
            raise ValueError(f"StoryboardContext.page_size must be >= 1, got {self.page_size}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "exam": self.exam,
            "class_level": self.class_level,
            "subject": self.subject,
            "series_id": self.series_id,
            "lesson_id": self.lesson_id,
            "status_filter": self.status_filter,
            "source_mode_filter": self.source_mode_filter,
            "search_query": self.search_query,
            "page": self.page,
            "page_size": self.page_size,
            "return_view": self.return_view,
            "theme": self.theme,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> StoryboardContext:
        if data is None:
            return cls()

        def _opt_str(key: str) -> str | None:
            val = data.get(key)
            if val is None:
                return None
            text = str(val).strip()
            return text or None

        raw_page = data.get("page", 1)
        raw_page_size = data.get("page_size", 20)
        page = int(raw_page) if isinstance(raw_page, (int, str)) and not isinstance(raw_page, bool) else 1
        page_size = (
            int(raw_page_size)
            if isinstance(raw_page_size, (int, str)) and not isinstance(raw_page_size, bool)
            else 20
        )
        theme = str(data.get("theme") or DEFAULT_DASHBOARD_THEME).strip() or DEFAULT_DASHBOARD_THEME
        return_view = str(data.get("return_view") or "planner").strip() or "planner"
        return cls(
            exam=_opt_str("exam"),
            class_level=_opt_str("class_level"),
            subject=_opt_str("subject"),
            series_id=_opt_str("series_id"),
            lesson_id=_opt_str("lesson_id"),
            status_filter=_opt_str("status_filter"),
            source_mode_filter=_opt_str("source_mode_filter"),
            search_query=str(data.get("search_query") or "").strip(),
            page=max(1, page),
            page_size=max(1, page_size),
            return_view=return_view,
            theme=theme,
        )


@dataclass(frozen=True)
class StoryboardSlideCard:
    """One slide preview card in the storyboard strip."""

    index: int
    slide_id: str
    kind: str
    kind_label: str
    supported: bool
    read_only: bool
    title: str
    snippet: str
    layout_family: str
    visual_badge: str
    quick_action_count: int
    available_action_ids: tuple[str, ...]
    evidence_summary: dict[str, Any]
    surface_role: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "slide_id": self.slide_id,
            "kind": self.kind,
            "kind_label": self.kind_label,
            "supported": self.supported,
            "read_only": self.read_only,
            "title": self.title,
            "snippet": self.snippet,
            "layout_family": self.layout_family,
            "visual_badge": self.visual_badge,
            "quick_action_count": self.quick_action_count,
            "available_action_ids": list(self.available_action_ids),
            "evidence_summary": copy.deepcopy(self.evidence_summary),
            "surface_role": self.surface_role,
        }


@dataclass(frozen=True)
class StoryboardPreview:
    """Ordered storyboard preview payload with preserved Planner Concept B return context."""

    lesson_id: str
    title: str
    slide_count: int
    supported_slide_count: int
    read_only_slide_count: int
    cards: tuple[StoryboardSlideCard, ...]
    planner_context: StoryboardContext
    theme: str = DEFAULT_DASHBOARD_THEME
    approve_enabled: bool = False
    signoff_enabled: bool = False
    upload_enabled: bool = False
    human_gate_note: str = HUMAN_GATE_NOTE

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "title": self.title,
            "theme": self.theme,
            "slide_count": self.slide_count,
            "supported_slide_count": self.supported_slide_count,
            "read_only_slide_count": self.read_only_slide_count,
            "cards": [card.to_dict() for card in self.cards],
            "planner_context": self.planner_context.to_dict(),
            "approve_enabled": self.approve_enabled,
            "signoff_enabled": self.signoff_enabled,
            "upload_enabled": self.upload_enabled,
            "human_gate_note": self.human_gate_note,
        }


def _normalize_kind(kind: Any) -> str:
    if kind is None:
        return ""
    return str(kind).strip().lower()


def is_supported_slide_kind(kind: Any) -> bool:
    """Return True when kind is one of the 8 supported VLP editable slide kinds."""
    return _normalize_kind(kind) in SLIDE_KIND_REGISTRY


def get_slide_kind_spec(kind: Any) -> SlideKindSpec:
    """Return the registry entry for kind, or an explicit read-only spec for unsupported kinds."""
    normalized = _normalize_kind(kind) or "unknown"
    if normalized in SLIDE_KIND_REGISTRY:
        return SLIDE_KIND_REGISTRY[normalized]
    return SlideKindSpec(
        kind=normalized,
        label=f"Read-Only Slide ({normalized})",
        editable=False,
        surface_role="dark",
        default_layout_family="text_only_focus",
        supported_actions=(),
        description="This slide type is shown in read-only mode because quick actions are not enabled for it.",
    )


def _grapheme_safe_truncate(text: str, max_chars: int) -> str:
    """Truncate text cleanly at a word boundary without splitting Devanagari combining marks."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    if max_chars <= 3:
        return cleaned[:max_chars]

    words = cleaned.split(" ")
    kept: list[str] = []
    current_len = 0
    budget = max_chars - 1
    for word in words:
        extra = len(word) + (1 if kept else 0)
        if current_len + extra <= budget:
            kept.append(word)
            current_len += extra
        else:
            break

    if kept:
        candidate = " ".join(kept).rstrip(" ,;:-।॥")
        if candidate:
            return candidate + "…"

    cut = budget
    while cut > 1 and cut < len(cleaned) and unicodedata.category(cleaned[cut]) in {"Mn", "Mc", "Me"}:
        cut -= 1
    return cleaned[:cut].rstrip(" ,;:-।॥") + "…"


def _has_blocked_crop(slide: Mapping[str, Any]) -> bool:
    if bool(slide.get("crop_blocked")):
        return True
    slot_state = str(slide.get("visual_slot_state") or "").strip().lower()
    if slot_state == "blocked_unverified_crop":
        return True
    status = str(
        slide.get("s10_02_review_status")
        or slide.get("s10_02_status")
        or slide.get("crop_review_status")
        or ""
    ).strip().lower()
    if status in _BLOCKED_CROP_STATUSES:
        return True
    crop = slide.get("crop")
    if isinstance(crop, Mapping):
        if crop.get("verified") is False:
            return True
        crop_status = str(
            crop.get("s10_02_review_status")
            or crop.get("review_status")
            or crop.get("status")
            or ""
        ).strip().lower()
        if crop_status in _BLOCKED_CROP_STATUSES:
            return True
    visual_frame = slide.get("visual_frame")
    return (
        isinstance(visual_frame, Mapping)
        and str(visual_frame.get("visual_slot_state") or "").strip().lower() == "blocked_unverified_crop"
    )


def _extract_crop_id(slide: Mapping[str, Any]) -> str | None:
    for key in ("mapped_crop", "crop_id", "figure_crop_id"):
        val = slide.get(key)
        if val:
            return str(val)
    crop = slide.get("crop")
    if isinstance(crop, Mapping):
        for key in ("crop_id", "id", "asset_id"):
            val = crop.get(key)
            if val:
                return str(val)
    return None


def list_quick_actions_for_slide(slide: Mapping[str, Any]) -> list[QuickActionDescriptor]:
    """Return available quick actions for slide with plain-English labels and descriptions."""
    kind = _normalize_kind(slide.get("kind"))
    spec = get_slide_kind_spec(kind)
    if not spec.editable:
        return []

    has_blocked = _has_blocked_crop(slide)
    descriptors: list[QuickActionDescriptor] = []

    action_meta: dict[str, tuple[str, str, bool, tuple[str, ...]]] = {
        "shorten_on_screen_text": (
            "Shorten On-Screen Text",
            "Trim long bullet points and body lines so the slide stays easy to read.",
            False,
            (),
        ),
        "split_bullet_points": (
            "Split Into Concise Bullets",
            "Break long sentences into separate, scannable bullet points.",
            False,
            (),
        ),
        "tighten_narration_pace": (
            "Tighten Narration Pace",
            "Remove filler pauses and trim narration pacing for a crisper delivery.",
            False,
            (),
        ),
        "toggle_practice_pause": (
            "Toggle Practice Pause",
            "Turn the student thinking pause on or off for this practice question.",
            False,
            (),
        ),
        "switch_constrained_layout": (
            "Switch Approved Layout",
            "Change the slide layout to another approved Learning Studio layout family.",
            True,
            APPROVED_LAYOUT_FAMILIES,
        ),
        "request_original_diagram_for_blocked_crop": (
            "Request Original Diagram",
            "Replace a blocked textbook crop slot with an original diagram request without approving the crop.",
            False,
            (),
        ),
    }

    for action_id in spec.supported_actions:
        label, description, requires_payload, allowed_values = action_meta[action_id]
        available = True
        reason = ""
        if action_id == "request_original_diagram_for_blocked_crop" and not has_blocked:
            available = False
            reason = "Available only when a textbook crop on this slide is blocked or unverified."
        descriptors.append(
            QuickActionDescriptor(
                action_id=action_id,
                label=label,
                description=description,
                available=available,
                reason=reason,
                requires_payload=requires_payload,
                allowed_values=allowed_values,
                theme=DEFAULT_DASHBOARD_THEME,
            )
        )
    return descriptors


def _apply_shorten_on_screen_text(
    slide: Mapping[str, Any],
    payload: Mapping[str, Any],
) -> QuickActionResult:
    raw_bullet_limit = payload.get("max_bullet_chars", _DEFAULT_BULLET_MAX_CHARS)
    raw_body_limit = payload.get("max_body_chars", _DEFAULT_BODY_MAX_CHARS)
    if (
        isinstance(raw_bullet_limit, bool)
        or not isinstance(raw_bullet_limit, int)
        or raw_bullet_limit < 12
    ):
        return QuickActionResult(
            action_id="shorten_on_screen_text",
            applied=False,
            no_op=False,
            patch={},
            summary="Maximum bullet length must be at least 12 characters.",
            warnings=["Invalid maximum bullet length provided."],
        )
    if (
        isinstance(raw_body_limit, bool)
        or not isinstance(raw_body_limit, int)
        or raw_body_limit < 20
    ):
        return QuickActionResult(
            action_id="shorten_on_screen_text",
            applied=False,
            no_op=False,
            patch={},
            summary="Maximum body length must be at least 20 characters.",
            warnings=["Invalid maximum body length provided."],
        )

    patch: dict[str, Any] = {}

    for list_key in ("bullets", "points"):
        raw_items = slide.get(list_key)
        if isinstance(raw_items, Sequence) and not isinstance(raw_items, (str, bytes)):
            shortened = [_grapheme_safe_truncate(str(item), raw_bullet_limit) for item in raw_items]
            original = [str(item) for item in raw_items]
            if shortened != original:
                patch[list_key] = shortened

    for text_key in ("body", "text", "subtitle"):
        raw_text = slide.get(text_key)
        if isinstance(raw_text, str) and raw_text.strip():
            shortened_text = _grapheme_safe_truncate(raw_text, raw_body_limit)
            if shortened_text != raw_text:
                patch[text_key] = shortened_text

    if not patch:
        return QuickActionResult(
            action_id="shorten_on_screen_text",
            applied=False,
            no_op=True,
            patch={},
            summary="On-screen text is already concise.",
            warnings=[],
        )
    return QuickActionResult(
        action_id="shorten_on_screen_text",
        applied=True,
        no_op=False,
        patch=patch,
        summary="Shortened on-screen text to fit cleanly within reading limits.",
        warnings=[],
    )


def _split_text_into_clauses(text: str) -> list[str]:
    parts = [part.strip(" \t\r\n-;•") for part in _SENTENCE_SPLIT_RE.split(text)]
    return [" ".join(part.split()) for part in parts if part and part.strip(" \t\r\n-;•")]


def _apply_split_bullet_points(
    slide: Mapping[str, Any],
    payload: Mapping[str, Any],
) -> QuickActionResult:
    raw_max_bullets = payload.get("max_bullets", 6)
    if isinstance(raw_max_bullets, bool) or not isinstance(raw_max_bullets, int) or raw_max_bullets < 2:
        return QuickActionResult(
            action_id="split_bullet_points",
            applied=False,
            no_op=False,
            patch={},
            summary="Maximum bullet count must be at least 2.",
            warnings=["Invalid maximum bullet count provided."],
        )

    new_bullets: list[str] = []
    changed = False
    warnings: list[str] = []

    raw_bullets = slide.get("bullets")
    if isinstance(raw_bullets, Sequence) and not isinstance(raw_bullets, (str, bytes)):
        original_bullets = [str(item) for item in raw_bullets]
        for item in original_bullets:
            clauses = _split_text_into_clauses(item)
            if len(clauses) > 1:
                changed = True
                new_bullets.extend(clauses)
            elif clauses:
                new_bullets.append(clauses[0])
        if len(new_bullets) > raw_max_bullets:
            new_bullets = new_bullets[:raw_max_bullets]
            warnings.append(
                f"Kept the first {raw_max_bullets} bullet points so the slide stays uncluttered."
            )
        if changed and new_bullets != original_bullets:
            return QuickActionResult(
                action_id="split_bullet_points",
                applied=True,
                no_op=False,
                patch={"bullets": new_bullets},
                summary=f"Split long bullet lines into {len(new_bullets)} concise bullet points.",
                warnings=warnings,
            )

    for text_key in ("body", "text"):
        raw_text = slide.get(text_key)
        if isinstance(raw_text, str) and raw_text.strip():
            clauses = _split_text_into_clauses(raw_text)
            if len(clauses) > 1:
                if len(clauses) > raw_max_bullets:
                    clauses = clauses[:raw_max_bullets]
                    warnings.append(
                        f"Kept the first {raw_max_bullets} bullet points so the slide stays uncluttered."
                    )
                return QuickActionResult(
                    action_id="split_bullet_points",
                    applied=True,
                    no_op=False,
                    patch={"bullets": clauses, text_key: ""},
                    summary=f"Converted paragraph text into {len(clauses)} concise bullet points.",
                    warnings=warnings,
                )

    return QuickActionResult(
        action_id="split_bullet_points",
        applied=False,
        no_op=True,
        patch={},
        summary="Slide text is already cleanly split into concise points.",
        warnings=[],
    )


def _clean_narration_text(text: str) -> str:
    cleaned = text.strip()
    for pattern, replacement in _FILLER_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return " ".join(cleaned.split()).strip()


def _apply_tighten_narration_pace(
    slide: Mapping[str, Any],
    payload: Mapping[str, Any],
) -> QuickActionResult:
    patch: dict[str, Any] = {}
    warnings: list[str] = []

    for narr_key in ("say", "narration"):
        raw_val = slide.get(narr_key)
        if isinstance(raw_val, str) and raw_val.strip():
            cleaned = _clean_narration_text(raw_val)
            if cleaned != raw_val:
                patch[narr_key] = cleaned
        elif isinstance(raw_val, Sequence) and not isinstance(raw_val, (str, bytes)):
            original_lines = [str(line) for line in raw_val]
            cleaned_lines = [
                _clean_narration_text(line) for line in original_lines if _clean_narration_text(line)
            ]
            if cleaned_lines != original_lines:
                patch[narr_key] = cleaned_lines

    for dur_key in ("target_duration_sec", "duration_sec"):
        raw_dur = slide.get(dur_key)
        if isinstance(raw_dur, (int, float)) and not isinstance(raw_dur, bool) and raw_dur > 18:
            target_ratio = payload.get("duration_ratio", 0.85)
            if (
                isinstance(target_ratio, bool)
                or not isinstance(target_ratio, (int, float))
                or not (0.5 <= float(target_ratio) < 1.0)
            ):
                return QuickActionResult(
                    action_id="tighten_narration_pace",
                    applied=False,
                    no_op=False,
                    patch={},
                    summary="Duration tightening ratio must be between 0.5 and 1.0.",
                    warnings=["Invalid duration tightening ratio provided."],
                )
            tightened = max(12, round(float(raw_dur) * float(target_ratio)))
            if tightened < raw_dur:
                patch[dur_key] = tightened

    if str(slide.get("pace") or "").strip().lower() == "slow":
        patch["pace"] = "brisk"

    if not patch:
        return QuickActionResult(
            action_id="tighten_narration_pace",
            applied=False,
            no_op=True,
            patch={},
            summary="Narration pacing is already tight.",
            warnings=warnings,
        )

    return QuickActionResult(
        action_id="tighten_narration_pace",
        applied=True,
        no_op=False,
        patch=patch,
        summary="Tightened narration wording and pacing.",
        warnings=warnings,
    )


def _apply_toggle_practice_pause(
    slide: Mapping[str, Any],
    payload: Mapping[str, Any],
) -> QuickActionResult:
    kind = _normalize_kind(slide.get("kind"))
    if kind not in PRACTICE_SLIDE_KINDS:
        return QuickActionResult(
            action_id="toggle_practice_pause",
            applied=False,
            no_op=True,
            patch={},
            summary="Practice pause is only available on practice and multiple-choice slides.",
            warnings=["Practice pause is not applicable to this slide type."],
        )

    current_pause_sec = slide.get("pause_sec")
    if "pause_enabled" in slide:
        current_enabled = bool(slide.get("pause_enabled"))
    elif isinstance(current_pause_sec, (int, float)) and not isinstance(current_pause_sec, bool):
        current_enabled = float(current_pause_sec) > 0
    else:
        current_enabled = False

    if "enabled" in payload:
        if not isinstance(payload["enabled"], bool):
            return QuickActionResult(
                action_id="toggle_practice_pause",
                applied=False,
                no_op=False,
                patch={},
                summary="Practice pause toggle must be either on or off.",
                warnings=["Invalid practice pause setting provided."],
            )
        target_enabled = payload["enabled"]
    else:
        target_enabled = not current_enabled

    raw_pause_sec = payload.get("pause_sec", _DEFAULT_PAUSE_SEC)
    if (
        isinstance(raw_pause_sec, bool)
        or not isinstance(raw_pause_sec, (int, float))
        or not (_MIN_PAUSE_SEC <= float(raw_pause_sec) <= _MAX_PAUSE_SEC)
    ):
        return QuickActionResult(
            action_id="toggle_practice_pause",
            applied=False,
            no_op=False,
            patch={},
            summary=f"Practice pause duration must be between {_MIN_PAUSE_SEC} and {_MAX_PAUSE_SEC} seconds.",
            warnings=["Invalid practice pause duration provided."],
        )

    target_pause_sec = int(round(float(raw_pause_sec))) if target_enabled else 0
    existing_sec = (
        int(round(float(current_pause_sec)))
        if isinstance(current_pause_sec, (int, float)) and not isinstance(current_pause_sec, bool)
        else 0
    )

    if target_enabled == current_enabled and target_pause_sec == existing_sec:
        return QuickActionResult(
            action_id="toggle_practice_pause",
            applied=False,
            no_op=True,
            patch={},
            summary="Practice pause is already set to the requested state.",
            warnings=[],
        )

    state_label = f"enabled ({target_pause_sec} seconds)" if target_enabled else "disabled"
    return QuickActionResult(
        action_id="toggle_practice_pause",
        applied=True,
        no_op=False,
        patch={"pause_enabled": target_enabled, "pause_sec": target_pause_sec},
        summary=f"Practice pause is now {state_label}.",
        warnings=[],
    )


def _apply_switch_constrained_layout(
    slide: Mapping[str, Any],
    payload: Mapping[str, Any],
) -> QuickActionResult:
    requested = payload.get("layout_family") or payload.get("layout")
    if not isinstance(requested, str) or not requested.strip():
        return QuickActionResult(
            action_id="switch_constrained_layout",
            applied=False,
            no_op=False,
            patch={},
            summary="Choose one of the approved Learning Studio layout families.",
            warnings=[
                "Approved layout families: " + ", ".join(APPROVED_LAYOUT_FAMILIES) + "."
            ],
        )

    layout_family = requested.strip()
    if layout_family not in APPROVED_LAYOUT_FAMILIES:
        return QuickActionResult(
            action_id="switch_constrained_layout",
            applied=False,
            no_op=False,
            patch={},
            summary=f"Layout '{layout_family}' is not an approved Learning Studio layout family.",
            warnings=[
                "Choose one of the approved layout families: " + ", ".join(APPROVED_LAYOUT_FAMILIES) + "."
            ],
        )

    current_layout = str(slide.get("layout_family") or slide.get("layout") or "").strip()
    if current_layout == layout_family:
        return QuickActionResult(
            action_id="switch_constrained_layout",
            applied=False,
            no_op=True,
            patch={},
            summary=f"Slide already uses the '{layout_family}' layout.",
            warnings=[],
        )

    return QuickActionResult(
        action_id="switch_constrained_layout",
        applied=True,
        no_op=False,
        patch={"layout_family": layout_family},
        summary=f"Switched slide layout to approved family '{layout_family}'.",
        warnings=[],
    )


def _apply_request_original_diagram_for_blocked_crop(
    slide: Mapping[str, Any],
    payload: Mapping[str, Any],
) -> QuickActionResult:
    if not _has_blocked_crop(slide):
        return QuickActionResult(
            action_id="request_original_diagram_for_blocked_crop",
            applied=False,
            no_op=True,
            patch={},
            summary="This slide does not have a blocked textbook crop.",
            warnings=[],
        )

    crop_id = _extract_crop_id(slide)
    requested_kind = str(payload.get("diagram_kind") or "subject_schematic").strip() or "subject_schematic"
    existing_req = slide.get("diagram_request")
    if (
        isinstance(existing_req, Mapping)
        and existing_req.get("status") == "requested"
        and existing_req.get("diagram_kind") == requested_kind
        and existing_req.get("replaces_crop_id") == crop_id
    ):
        return QuickActionResult(
            action_id="request_original_diagram_for_blocked_crop",
            applied=False,
            no_op=True,
            patch={},
            summary="An original diagram request is already recorded for this blocked crop.",
            warnings=["The textbook crop remains unapproved and still requires human review."],
        )

    patch: dict[str, Any] = {
        "visual_mode": "original_diagram_requested",
        "diagram_request": {
            "status": "requested",
            "diagram_kind": requested_kind,
            "replaces_crop_id": crop_id,
            "reason": "Replaced blocked textbook crop slot with an original diagram request.",
            "human_review_required": True,
        },
    }
    return QuickActionResult(
        action_id="request_original_diagram_for_blocked_crop",
        applied=True,
        no_op=False,
        patch=patch,
        summary="Requested an original diagram in place of the blocked textbook crop.",
        warnings=[
            "The textbook crop was not approved. Crop verification and final sign-off remain human-controlled."
        ],
    )


def apply_quick_action(
    slide: Mapping[str, Any],
    action_id: str,
    payload: Mapping[str, Any] | None = None,
) -> QuickActionResult:
    """Apply a deterministic quick action to slide without mutating slide.

    Returns a QuickActionResult whose patch can be passed directly into E1's apply_slide_edit(...).
    """
    action = str(action_id or "").strip()
    kind = _normalize_kind(slide.get("kind"))
    spec = get_slide_kind_spec(kind)
    action_payload: Mapping[str, Any] = payload if payload is not None else {}

    if not spec.editable:
        return QuickActionResult(
            action_id=action,
            applied=False,
            no_op=True,
            patch={},
            summary=f"Slide type '{spec.kind}' is read-only and does not support quick actions.",
            warnings=["Unsupported slide types stay read-only to protect existing lesson content."],
        )

    if action not in QUICK_ACTION_IDS:
        return QuickActionResult(
            action_id=action,
            applied=False,
            no_op=False,
            patch={},
            summary=f"Quick action '{action}' is not recognized.",
            warnings=["Choose one of the supported quick actions for this slide."],
        )

    if action == "shorten_on_screen_text":
        return _apply_shorten_on_screen_text(slide, action_payload)
    if action == "split_bullet_points":
        return _apply_split_bullet_points(slide, action_payload)
    if action == "tighten_narration_pace":
        return _apply_tighten_narration_pace(slide, action_payload)
    if action == "toggle_practice_pause":
        return _apply_toggle_practice_pause(slide, action_payload)
    if action == "switch_constrained_layout":
        return _apply_switch_constrained_layout(slide, action_payload)
    return _apply_request_original_diagram_for_blocked_crop(slide, action_payload)


def _normalize_evidence_source_mode(
    raw_mode: str | None,
    *,
    has_textbook: bool,
    has_syllabus: bool,
) -> str:
    mode = (raw_mode or "").strip().lower()
    if mode in {"textbook", "textbook_backed"}:
        return "textbook_backed"
    if mode in {"combined", "mixed"}:
        return "mixed"
    if mode in {"syllabus", "syllabus_only", "textbookless_iq", "not_applicable"}:
        return "syllabus_only"
    if has_textbook and has_syllabus:
        return "mixed"
    if has_textbook:
        return "textbook_backed"
    return "syllabus_only"


def build_slide_evidence_view(
    slide: Mapping[str, Any],
    visual_frame: ContextualFrameLayout | Mapping[str, Any] | None = None,
) -> SlideEvidenceView:
    """Build a strictly read-only source, crop, and visual-intent evidence view for slide.

    Never mutates slide or visual_frame and never auto-approves crops or sign-offs.
    """
    slide_id = str(slide.get("content_id") or slide.get("slide_id") or slide.get("id") or "slide")
    slide_kind = _normalize_kind(slide.get("kind")) or "unknown"

    raw_provenance = slide.get("provenance")
    provenance: Mapping[str, Any] = raw_provenance if isinstance(raw_provenance, Mapping) else {}
    raw_crop = slide.get("crop")
    crop: Mapping[str, Any] = raw_crop if isinstance(raw_crop, Mapping) else {}

    textbook_source_raw = (
        slide.get("textbook_source")
        or provenance.get("textbook_source")
        or provenance.get("source")
        or crop.get("source")
        or crop.get("path")
    )
    textbook_source = str(textbook_source_raw) if textbook_source_raw else None

    page_ref_raw = (
        slide.get("page_ref")
        or provenance.get("page_ref")
        or provenance.get("page")
        or crop.get("page")
    )
    page_ref = str(page_ref_raw) if page_ref_raw is not None and str(page_ref_raw).strip() else None

    crop_id = _extract_crop_id(slide)

    raw_bounds = slide.get("crop_bounds") or crop.get("bounds") or crop.get("bbox")
    crop_bounds = copy.deepcopy(dict(raw_bounds)) if isinstance(raw_bounds, Mapping) else None

    visual_slot_state: str | None = None
    visual_intent_trace: dict[str, Any] | None = None

    if isinstance(visual_frame, ContextualFrameLayout):
        visual_slot_state = visual_frame.visual_slot_state
        visual_intent_trace = visual_frame.visual_intent_trace.to_dict()
    elif isinstance(visual_frame, Mapping):
        raw_slot = visual_frame.get("visual_slot_state")
        visual_slot_state = str(raw_slot) if raw_slot else None
        raw_trace = visual_frame.get("visual_intent_trace")
        if isinstance(raw_trace, Mapping):
            visual_intent_trace = copy.deepcopy(dict(raw_trace))
    else:
        raw_slot = slide.get("visual_slot_state")
        visual_slot_state = str(raw_slot) if raw_slot else None
        raw_trace = slide.get("visual_intent_trace")
        if isinstance(raw_trace, Mapping):
            visual_intent_trace = copy.deepcopy(dict(raw_trace))

    raw_s10_status = (
        slide.get("s10_02_review_status")
        or slide.get("s10_02_status")
        or crop.get("s10_02_review_status")
        or crop.get("review_status")
    )
    if raw_s10_status:
        s10_02_status = str(raw_s10_status).strip().lower()
    elif visual_slot_state == "verified_crop" or crop.get("verified") is True:
        s10_02_status = "verified"
    elif (
        visual_slot_state == "blocked_unverified_crop"
        or crop.get("verified") is False
        or bool(slide.get("crop_blocked"))
    ):
        s10_02_status = "blocked"
    elif crop_id or crop_bounds:
        s10_02_status = "pending_review"
    else:
        s10_02_status = "not_applicable"

    s10_02_verified = s10_02_status == "verified" and not _has_blocked_crop(slide)

    raw_source_mode_val = slide.get("source_mode") or provenance.get("source_mode")
    raw_source_mode = str(raw_source_mode_val).strip() if raw_source_mode_val else None
    has_syllabus = bool(
        slide.get("objective_refs") or provenance.get("syllabus_ref") or provenance.get("objective_id")
    )
    normalized_source_mode = _normalize_evidence_source_mode(
        raw_source_mode,
        has_textbook=bool(textbook_source or crop_id),
        has_syllabus=has_syllabus,
    )

    digest_payload = {
        "slide_id": slide_id,
        "slide_kind": slide_kind,
        "source_mode": normalized_source_mode,
        "textbook_source": textbook_source,
        "page_ref": page_ref,
        "crop_id": crop_id,
        "crop_bounds": crop_bounds,
        "s10_02_review_status": s10_02_status,
        "visual_slot_state": visual_slot_state,
        "visual_intent_trace": visual_intent_trace,
    }
    provenance_digest = sha256_json(digest_payload)

    return SlideEvidenceView(
        slide_id=slide_id,
        slide_kind=slide_kind,
        source_mode=normalized_source_mode,
        raw_source_mode=raw_source_mode,
        textbook_source=textbook_source,
        page_ref=page_ref,
        crop_id=crop_id,
        crop_bounds=crop_bounds,
        s10_02_review_status=s10_02_status,
        s10_02_verified=s10_02_verified,
        visual_slot_state=visual_slot_state,
        visual_intent_trace=visual_intent_trace,
        provenance_digest=provenance_digest,
        read_only=True,
        approval_actions_enabled=False,
        human_gate_note=HUMAN_GATE_NOTE,
        theme=DEFAULT_DASHBOARD_THEME,
    )


def _slide_snippet(slide: Mapping[str, Any]) -> str:
    bullets = slide.get("bullets")
    if isinstance(bullets, Sequence) and not isinstance(bullets, (str, bytes)) and bullets:
        return _grapheme_safe_truncate(str(bullets[0]), 90)
    for key in ("body", "text", "question", "subtitle", "say"):
        val = slide.get(key)
        if isinstance(val, str) and val.strip():
            return _grapheme_safe_truncate(val, 90)
    return "No on-screen text yet."


def _visual_badge(slide: Mapping[str, Any], evidence: SlideEvidenceView) -> str:
    if evidence.visual_slot_state == "verified_crop":
        return "Verified Textbook Figure"
    if evidence.visual_slot_state == "original_diagram":
        return "Original Diagram"
    if evidence.visual_slot_state == "blocked_unverified_crop" or _has_blocked_crop(slide):
        return "Blocked Crop (Review Required)"
    if str(slide.get("visual_mode") or "").strip().lower() == "original_diagram_requested":
        return "Original Diagram Requested"
    return "Text-Led Layout"


def build_storyboard_preview(
    lesson: Mapping[str, Any],
    planner_context: StoryboardContext | Mapping[str, Any] | None = None,
    *,
    visual_frames: Mapping[str, ContextualFrameLayout | Mapping[str, Any]] | None = None,
) -> StoryboardPreview:
    """Build an ordered storyboard preview preserving Planner Concept B return context."""
    raw_meta = lesson.get("meta")
    meta: Mapping[str, Any] = raw_meta if isinstance(raw_meta, Mapping) else {}
    lesson_id = str(
        lesson.get("lesson_id")
        or lesson.get("id")
        or meta.get("lesson_id")
        or meta.get("slug")
        or "untitled-lesson"
    )
    title = str(lesson.get("title") or meta.get("title") or "Untitled Lesson")
    theme = str(lesson.get("theme") or meta.get("theme") or DEFAULT_DASHBOARD_THEME).strip() or DEFAULT_DASHBOARD_THEME

    ctx = planner_context if isinstance(planner_context, StoryboardContext) else StoryboardContext.from_dict(planner_context)

    if ctx.lesson_id is None:
        ctx = StoryboardContext(
            exam=ctx.exam,
            class_level=ctx.class_level,
            subject=ctx.subject,
            series_id=ctx.series_id,
            lesson_id=lesson_id,
            status_filter=ctx.status_filter,
            source_mode_filter=ctx.source_mode_filter,
            search_query=ctx.search_query,
            page=ctx.page,
            page_size=ctx.page_size,
            return_view=ctx.return_view,
            theme=ctx.theme,
        )

    raw_slides = lesson.get("slides")
    slides_seq: Sequence[Any] = (
        raw_slides if isinstance(raw_slides, Sequence) and not isinstance(raw_slides, (str, bytes)) else ()
    )

    cards: list[StoryboardSlideCard] = []
    supported_count = 0
    read_only_count = 0

    for idx, raw_slide in enumerate(slides_seq, start=1):
        slide_map: Mapping[str, Any] = raw_slide if isinstance(raw_slide, Mapping) else {}
        slide_id = str(
            slide_map.get("content_id")
            or slide_map.get("slide_id")
            or slide_map.get("id")
            or f"slide-{idx}"
        )
        kind = _normalize_kind(slide_map.get("kind")) or "unknown"
        spec = get_slide_kind_spec(kind)
        if spec.editable:
            supported_count += 1
        else:
            read_only_count += 1

        frame = visual_frames.get(slide_id) if visual_frames else None
        evidence = build_slide_evidence_view(slide_map, visual_frame=frame)
        actions = list_quick_actions_for_slide(slide_map)
        available_ids = tuple(a.action_id for a in actions if a.available)

        raw_layout = str(slide_map.get("layout_family") or slide_map.get("layout") or "").strip()
        layout_family = raw_layout if raw_layout in APPROVED_LAYOUT_FAMILIES else spec.default_layout_family

        slide_title = str(slide_map.get("title") or slide_map.get("heading") or f"Slide {idx}")
        cards.append(
            StoryboardSlideCard(
                index=idx,
                slide_id=slide_id,
                kind=spec.kind,
                kind_label=spec.label,
                supported=spec.editable,
                read_only=not spec.editable,
                title=slide_title,
                snippet=_slide_snippet(slide_map),
                layout_family=layout_family,
                visual_badge=_visual_badge(slide_map, evidence),
                quick_action_count=len(available_ids),
                available_action_ids=available_ids,
                evidence_summary={
                    "source_mode": evidence.source_mode,
                    "s10_02_review_status": evidence.s10_02_review_status,
                    "s10_02_verified": evidence.s10_02_verified,
                    "textbook_source": evidence.textbook_source,
                    "page_ref": evidence.page_ref,
                    "read_only": True,
                },
                surface_role=spec.surface_role,
            )
        )

    return StoryboardPreview(
        lesson_id=lesson_id,
        title=title,
        slide_count=len(cards),
        supported_slide_count=supported_count,
        read_only_slide_count=read_only_count,
        cards=tuple(cards),
        planner_context=ctx,
        theme=theme,
        approve_enabled=False,
        signoff_enabled=False,
        upload_enabled=False,
        human_gate_note=HUMAN_GATE_NOTE,
    )
