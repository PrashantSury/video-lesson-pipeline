"""Sprint 15 (Phase C, Package C3): Theme-independent contextual layouts & visual intent trace.

Maps a pedagogy beat (PedagogyBeat or plain dict) plus an optional human-verified AssetRecord
or generated DiagramArtifact dict onto a deterministic 1280x720 ContextualFrameLayout.

Design invariants (09-learning-studio-design-system.md & 03-storyboard-previews.md):
- Theme independence: cosmetic themes (chai_hybrid, whiteboard, etc.) never alter layout family,
  zone coordinates, typography budgets, or visual slot decisions.
- Zero overlap: header_box, primary_text_box, optional visual_box, and footer_box sit strictly
  within 1280x720 safe margins with zero interior overlap.
- No forced image quotas: text-led beats (recap, text_only, structured_text without visual) cleanly
  use text_only without inserting decorative filler.
- Strict S10-02 human crop gate: unverified, rejected, restricted, uncertain, or missing AssetRecords
  are refused and surfaced as blocked_unverified_crop (or fall back to a valid original diagram if
  supplied), never silently rendered.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from vlp.lessons.pedagogy_plan import PedagogyBeat, VisualIntent
from vlp.util import sha256_json
from vlp.visuals.visual_assets import AssetRecord, normalize_medium, normalize_subject

CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 720
SAFE_MARGIN_X = 48
SAFE_MARGIN_Y = 32
ZONE_GAP = 16

LAYOUT_SCHEMA_VERSION = 1

LAYOUT_FAMILIES: tuple[str, ...] = (
    "concept_split",
    "worked_example_steps",
    "diagram_focus",
    "crop_callout",
    "comparison_table",
    "practice_mcq",
    "recap_cards",
    "text_only_focus",
)

VISUAL_SLOT_STATES: tuple[str, ...] = (
    "verified_crop",
    "original_diagram",
    "text_only",
    "blocked_unverified_crop",
)

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")


class ContextualLayoutError(ValueError):
    """Raised when layout inputs, diagram artifacts, or zone geometry are invalid."""


@dataclass(frozen=True)
class ZoneBox:
    """Axis-aligned pixel and percentage rectangle inside the 1280x720 frame."""

    name: str
    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if not self.name:
            raise ContextualLayoutError("ZoneBox.name must be non-empty")
        for field_name, val in (
            ("x", self.x),
            ("y", self.y),
            ("width", self.width),
            ("height", self.height),
        ):
            if isinstance(val, bool) or not isinstance(val, int):
                raise ContextualLayoutError(f"ZoneBox.{field_name} must be an int, got {val!r}")
        if self.x < 0 or self.y < 0 or self.width <= 0 or self.height <= 0:
            raise ContextualLayoutError(
                f"ZoneBox {self.name!r} has invalid geometry ({self.x}, {self.y}, {self.width}, {self.height})"
            )

    @property
    def x2(self) -> int:
        return self.x + self.width

    @property
    def y2(self) -> int:
        return self.y + self.height

    @property
    def area(self) -> int:
        return self.width * self.height

    def x_pct(self, canvas_width: int = CANVAS_WIDTH) -> float:
        return round((self.x / canvas_width) * 100.0, 2)

    def y_pct(self, canvas_height: int = CANVAS_HEIGHT) -> float:
        return round((self.y / canvas_height) * 100.0, 2)

    def width_pct(self, canvas_width: int = CANVAS_WIDTH) -> float:
        return round((self.width / canvas_width) * 100.0, 2)

    def height_pct(self, canvas_height: int = CANVAS_HEIGHT) -> float:
        return round((self.height / canvas_height) * 100.0, 2)

    def inside_canvas(self, canvas_width: int = CANVAS_WIDTH, canvas_height: int = CANVAS_HEIGHT) -> bool:
        return self.x >= 0 and self.y >= 0 and self.x2 <= canvas_width and self.y2 <= canvas_height

    def overlaps(self, other: ZoneBox) -> bool:
        """Return True iff two boxes have strictly positive overlapping area."""
        return self.x < other.x2 and other.x < self.x2 and self.y < other.y2 and other.y < self.y2

    def to_dict(self, canvas_width: int = CANVAS_WIDTH, canvas_height: int = CANVAS_HEIGHT) -> dict[str, Any]:
        return {
            "name": self.name,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "x_pct": self.x_pct(canvas_width),
            "y_pct": self.y_pct(canvas_height),
            "width_pct": self.width_pct(canvas_width),
            "height_pct": self.height_pct(canvas_height),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ZoneBox:
        if not isinstance(data, Mapping):
            raise ContextualLayoutError("ZoneBox payload must be a mapping")
        return cls(
            name=str(data.get("name", "")),
            x=int(data["x"]),
            y=int(data["y"]),
            width=int(data["width"]),
            height=int(data["height"]),
        )


@dataclass(frozen=True)
class TypographyBudget:
    """Readable typography guardrails including Devanagari matra/conjunct line-height margin."""

    header_min_px: int
    body_min_px: int
    footer_min_px: int
    max_lines_per_zone: dict[str, int]
    max_chars_per_line: dict[str, int]
    line_height_multiplier: float
    devanagari_margin_px: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "header_min_px": self.header_min_px,
            "body_min_px": self.body_min_px,
            "footer_min_px": self.footer_min_px,
            "max_lines_per_zone": dict(self.max_lines_per_zone),
            "max_chars_per_line": dict(self.max_chars_per_line),
            "line_height_multiplier": self.line_height_multiplier,
            "devanagari_margin_px": self.devanagari_margin_px,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TypographyBudget:
        return cls(
            header_min_px=int(data["header_min_px"]),
            body_min_px=int(data["body_min_px"]),
            footer_min_px=int(data["footer_min_px"]),
            max_lines_per_zone={str(k): int(v) for k, v in dict(data["max_lines_per_zone"]).items()},
            max_chars_per_line={str(k): int(v) for k, v in dict(data["max_chars_per_line"]).items()},
            line_height_multiplier=float(data["line_height_multiplier"]),
            devanagari_margin_px=int(data["devanagari_margin_px"]),
        )


@dataclass(frozen=True)
class TypographyViolation:
    """Structured readability budget violation detected on a layout zone."""

    zone: str
    code: str
    message: str
    actual: int | float
    limit: int | float

    def to_dict(self) -> dict[str, Any]:
        return {
            "zone": self.zone,
            "code": self.code,
            "message": self.message,
            "actual": self.actual,
            "limit": self.limit,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TypographyViolation:
        return cls(
            zone=str(data["zone"]),
            code=str(data["code"]),
            message=str(data["message"]),
            actual=data["actual"],
            limit=data["limit"],
        )


@dataclass(frozen=True)
class VisualIntentTrace:
    """End-to-end audit trail from pedagogy beat -> layout family -> visual decision -> provenance."""

    beat_id: str
    stage: str
    requested_visual_intent: str
    selected_layout_family: str
    visual_slot_state: str
    decision_reason: str
    provenance_digest: str
    asset_id: str | None = None
    diagram_id: str | None = None
    theme_independent: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "beat_id": self.beat_id,
            "stage": self.stage,
            "requested_visual_intent": self.requested_visual_intent,
            "selected_layout_family": self.selected_layout_family,
            "visual_slot_state": self.visual_slot_state,
            "decision_reason": self.decision_reason,
            "provenance_digest": self.provenance_digest,
            "asset_id": self.asset_id,
            "diagram_id": self.diagram_id,
            "theme_independent": self.theme_independent,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisualIntentTrace:
        return cls(
            beat_id=str(data["beat_id"]),
            stage=str(data["stage"]),
            requested_visual_intent=str(data["requested_visual_intent"]),
            selected_layout_family=str(data["selected_layout_family"]),
            visual_slot_state=str(data["visual_slot_state"]),
            decision_reason=str(data["decision_reason"]),
            provenance_digest=str(data["provenance_digest"]),
            asset_id=data.get("asset_id"),
            diagram_id=data.get("diagram_id"),
            theme_independent=bool(data.get("theme_independent", True)),
        )


@dataclass(frozen=True)
class ContextualFrameLayout:
    """Complete theme-independent 1280x720 frame specification for a pedagogy beat."""

    layout_family: str
    canvas_width: int
    canvas_height: int
    header_box: ZoneBox
    primary_text_box: ZoneBox
    visual_box: ZoneBox | None
    footer_box: ZoneBox
    visual_slot_state: str
    typography: TypographyBudget
    typography_violations: tuple[TypographyViolation, ...]
    visual_intent_trace: VisualIntentTrace
    subject: str
    medium: str
    stage: str
    rendered_asset_id: str | None = None
    rendered_diagram: dict[str, Any] | None = None
    warnings: tuple[str, ...] = ()
    theme_independent: bool = True
    schema_version: int = LAYOUT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.layout_family not in LAYOUT_FAMILIES:
            raise ContextualLayoutError(
                f"layout_family must be one of {LAYOUT_FAMILIES}, got {self.layout_family!r}"
            )
        if self.visual_slot_state not in VISUAL_SLOT_STATES:
            raise ContextualLayoutError(
                f"visual_slot_state must be one of {VISUAL_SLOT_STATES}, got {self.visual_slot_state!r}"
            )
        if self.visual_slot_state == "verified_crop" and not self.rendered_asset_id:
            raise ContextualLayoutError("verified_crop slot requires rendered_asset_id")
        if self.visual_slot_state != "verified_crop" and self.rendered_asset_id is not None:
            raise ContextualLayoutError("rendered_asset_id must be None unless visual_slot_state=='verified_crop'")
        if self.visual_slot_state == "original_diagram" and not self.rendered_diagram:
            raise ContextualLayoutError("original_diagram slot requires rendered_diagram")
        if self.visual_slot_state != "original_diagram" and self.rendered_diagram is not None:
            raise ContextualLayoutError("rendered_diagram must be None unless visual_slot_state=='original_diagram'")

    def zones(self) -> list[ZoneBox]:
        boxes = [self.header_box, self.primary_text_box, self.footer_box]
        if self.visual_box is not None:
            boxes.insert(2, self.visual_box)
        return boxes

    def has_overlaps(self) -> bool:
        boxes = self.zones()
        for i, a in enumerate(boxes):
            for b in boxes[i + 1 :]:
                if a.overlaps(b):
                    return True
        return False

    def is_within_canvas(self) -> bool:
        return all(box.inside_canvas(self.canvas_width, self.canvas_height) for box in self.zones())

    def is_readable(self) -> bool:
        return len(self.typography_violations) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "layout_family": self.layout_family,
            "canvas_width": self.canvas_width,
            "canvas_height": self.canvas_height,
            "header_box": self.header_box.to_dict(self.canvas_width, self.canvas_height),
            "primary_text_box": self.primary_text_box.to_dict(self.canvas_width, self.canvas_height),
            "visual_box": (
                self.visual_box.to_dict(self.canvas_width, self.canvas_height)
                if self.visual_box is not None
                else None
            ),
            "footer_box": self.footer_box.to_dict(self.canvas_width, self.canvas_height),
            "visual_slot_state": self.visual_slot_state,
            "typography": self.typography.to_dict(),
            "typography_violations": [v.to_dict() for v in self.typography_violations],
            "visual_intent_trace": self.visual_intent_trace.to_dict(),
            "subject": self.subject,
            "medium": self.medium,
            "stage": self.stage,
            "rendered_asset_id": self.rendered_asset_id,
            "rendered_diagram": dict(self.rendered_diagram) if self.rendered_diagram is not None else None,
            "warnings": list(self.warnings),
            "theme_independent": self.theme_independent,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ContextualFrameLayout:
        return cls(
            layout_family=str(data["layout_family"]),
            canvas_width=int(data["canvas_width"]),
            canvas_height=int(data["canvas_height"]),
            header_box=ZoneBox.from_dict(data["header_box"]),
            primary_text_box=ZoneBox.from_dict(data["primary_text_box"]),
            visual_box=ZoneBox.from_dict(data["visual_box"]) if data.get("visual_box") is not None else None,
            footer_box=ZoneBox.from_dict(data["footer_box"]),
            visual_slot_state=str(data["visual_slot_state"]),
            typography=TypographyBudget.from_dict(data["typography"]),
            typography_violations=tuple(
                TypographyViolation.from_dict(v) for v in data.get("typography_violations") or ()
            ),
            visual_intent_trace=VisualIntentTrace.from_dict(data["visual_intent_trace"]),
            subject=str(data.get("subject", "")),
            medium=str(data.get("medium", "")),
            stage=str(data.get("stage", "")),
            rendered_asset_id=data.get("rendered_asset_id"),
            rendered_diagram=dict(data["rendered_diagram"]) if data.get("rendered_diagram") is not None else None,
            warnings=tuple(str(w) for w in data.get("warnings") or ()),
            theme_independent=bool(data.get("theme_independent", True)),
            schema_version=int(data.get("schema_version", LAYOUT_SCHEMA_VERSION)),
        )


def validate_diagram_artifact(diagram: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a generated DiagramArtifact dict from Package C2 (src/vlp/visual_diagrams/)."""
    if not isinstance(diagram, Mapping):
        raise ContextualLayoutError("diagram artifact must be a mapping")
    diagram_id = str(diagram.get("diagram_id") or "").strip()
    kind = str(diagram.get("kind") or "").strip()
    svg_markup = str(diagram.get("svg_markup") or "").strip()
    provenance_digest = str(diagram.get("provenance_digest") or "").strip()
    if not diagram_id:
        raise ContextualLayoutError("diagram artifact missing non-empty 'diagram_id'")
    if not kind:
        raise ContextualLayoutError("diagram artifact missing non-empty 'kind'")
    if "<svg" not in svg_markup.casefold():
        raise ContextualLayoutError("diagram artifact 'svg_markup' must contain an <svg> root element")
    if not provenance_digest:
        raise ContextualLayoutError("diagram artifact missing non-empty 'provenance_digest'")
    width = diagram.get("width")
    height = diagram.get("height")
    if (
        isinstance(width, bool)
        or not isinstance(width, (int, float))
        or width <= 0
        or isinstance(height, bool)
        or not isinstance(height, (int, float))
        or height <= 0
    ):
        raise ContextualLayoutError(f"diagram artifact requires positive width/height, got ({width!r}, {height!r})")
    labels = diagram.get("labels", [])
    if not isinstance(labels, Sequence) or isinstance(labels, (str, bytes)):
        raise ContextualLayoutError("diagram artifact 'labels' must be a sequence of strings")
    return {
        "diagram_id": diagram_id,
        "kind": kind,
        "svg_markup": svg_markup,
        "width": int(width),
        "height": int(height),
        "labels": [str(lbl) for lbl in labels],
        "provenance_digest": provenance_digest,
    }


def select_layout_family(
    stage: str,
    visual_intent: str,
    *,
    has_verified_crop: bool = False,
    has_diagram: bool = False,
) -> str:
    """Deterministically choose a theme-independent layout family from teaching role & visual intent."""
    norm_stage = str(stage or "").strip().casefold()
    norm_intent = str(visual_intent or "").strip().casefold()

    if norm_intent in ("text_only", "text_only_focus"):
        return "text_only_focus"
    if norm_stage == "practice" or norm_intent in ("question_options", "practice_mcq", "mcq"):
        return "practice_mcq"
    if norm_stage == "recap" or norm_intent in ("recap_points", "recap_cards", "summary"):
        return "recap_cards"
    if norm_stage == "misconception" or norm_intent in ("classification_cards", "comparison_table", "compare"):
        return "comparison_table"
    if norm_intent in ("worked_steps", "worked_example_steps") or norm_stage == "guided_application":
        return "worked_example_steps"
    if has_verified_crop and norm_intent in (
        "source_excerpt",
        "crop_callout",
        "textbook_focus",
        "annotated_text",
        "phrase_highlight",
    ):
        return "crop_callout"
    if has_diagram and norm_intent in (
        "process_diagram",
        "labelled_diagram",
        "pattern_grid",
        "letter_grid",
        "number_array",
        "diagram_focus",
    ):
        return "diagram_focus"
    if has_verified_crop:
        return "crop_callout"
    if has_diagram:
        return "concept_split"
    return "text_only_focus"


def _compute_zones(layout_family: str, *, include_visual: bool) -> tuple[ZoneBox, ZoneBox, ZoneBox | None, ZoneBox]:
    """Compute exact non-overlapping 1280x720 safe zones for each layout family."""
    inner_x = SAFE_MARGIN_X
    inner_w = CANVAS_WIDTH - 2 * SAFE_MARGIN_X  # 1184 px
    header_y = SAFE_MARGIN_Y  # 32
    header_h = 84  # y2 = 116
    footer_h = 48
    footer_y = CANVAS_HEIGHT - SAFE_MARGIN_Y - footer_h  # 640 (y2 = 688)

    body_y = header_y + header_h + ZONE_GAP  # 132
    body_h = footer_y - ZONE_GAP - body_y  # 492 (y2 = 624)

    header_box = ZoneBox("header", inner_x, header_y, inner_w, header_h)
    footer_box = ZoneBox("footer", inner_x, footer_y, inner_w, footer_h)

    if not include_visual or layout_family in ("text_only_focus", "recap_cards"):
        primary_box = ZoneBox("primary_text", inner_x, body_y, inner_w, body_h)
        return header_box, primary_box, None, footer_box

    if layout_family == "diagram_focus":
        vis_w = int((inner_w - ZONE_GAP) * 0.60)
        txt_w = inner_w - ZONE_GAP - vis_w
        visual_box = ZoneBox("visual", inner_x, body_y, vis_w, body_h)
        primary_box = ZoneBox("primary_text", inner_x + vis_w + ZONE_GAP, body_y, txt_w, body_h)
        return header_box, primary_box, visual_box, footer_box

    if layout_family == "crop_callout":
        vis_w = int((inner_w - ZONE_GAP) * 0.52)
        txt_w = inner_w - ZONE_GAP - vis_w
        visual_box = ZoneBox("visual", inner_x, body_y, vis_w, body_h)
        primary_box = ZoneBox("primary_text", inner_x + vis_w + ZONE_GAP, body_y, txt_w, body_h)
        return header_box, primary_box, visual_box, footer_box

    if layout_family == "worked_example_steps":
        txt_w = int((inner_w - ZONE_GAP) * 0.56)
        vis_w = inner_w - ZONE_GAP - txt_w
        primary_box = ZoneBox("primary_text", inner_x, body_y, txt_w, body_h)
        visual_box = ZoneBox("visual", inner_x + txt_w + ZONE_GAP, body_y, vis_w, body_h)
        return header_box, primary_box, visual_box, footer_box

    if layout_family == "practice_mcq":
        txt_w = int((inner_w - ZONE_GAP) * 0.58)
        vis_w = inner_w - ZONE_GAP - txt_w
        primary_box = ZoneBox("primary_text", inner_x, body_y, txt_w, body_h)
        visual_box = ZoneBox("visual", inner_x + txt_w + ZONE_GAP, body_y, vis_w, body_h)
        return header_box, primary_box, visual_box, footer_box

    if layout_family == "comparison_table":
        txt_h = int((body_h - ZONE_GAP) * 0.58)
        vis_h = body_h - ZONE_GAP - txt_h
        primary_box = ZoneBox("primary_text", inner_x, body_y, inner_w, txt_h)
        visual_box = ZoneBox("visual", inner_x, body_y + txt_h + ZONE_GAP, inner_w, vis_h)
        return header_box, primary_box, visual_box, footer_box

    # Default: concept_split — 50/50 split (text left, visual right).
    txt_w = (inner_w - ZONE_GAP) // 2
    vis_w = inner_w - ZONE_GAP - txt_w
    primary_box = ZoneBox("primary_text", inner_x, body_y, txt_w, body_h)
    visual_box = ZoneBox("visual", inner_x + txt_w + ZONE_GAP, body_y, vis_w, body_h)
    return header_box, primary_box, visual_box, footer_box


def build_typography_budget(
    layout_family: str,
    *,
    medium: str,
    has_devanagari: bool,
    has_visual: bool,
) -> TypographyBudget:
    """Compute readable mobile-safe typography limits with Devanagari line-height margin."""
    is_devanagari = has_devanagari or normalize_medium(medium) in ("marathi", "hindi")
    line_height = 1.45 if is_devanagari else 1.30
    devanagari_margin = 10 if is_devanagari else 0

    if layout_family == "diagram_focus":
        primary_max_lines, primary_max_chars = 5, 36
    elif layout_family in ("crop_callout", "concept_split", "worked_example_steps", "practice_mcq") and has_visual:
        primary_max_lines, primary_max_chars = 7, 46
    elif layout_family == "comparison_table":
        primary_max_lines, primary_max_chars = 6, 68
    else:
        primary_max_lines, primary_max_chars = 8, 68

    if is_devanagari:
        primary_max_chars = max(28, primary_max_chars - 4)

    return TypographyBudget(
        header_min_px=32,
        body_min_px=24,
        footer_min_px=18,
        max_lines_per_zone={
            "header": 2,
            "primary_text": primary_max_lines,
            "footer": 1,
        },
        max_chars_per_line={
            "header": 52 if is_devanagari else 56,
            "primary_text": primary_max_chars,
            "footer": 72,
        },
        line_height_multiplier=line_height,
        devanagari_margin_px=devanagari_margin,
    )


def _check_zone_text(
    zone: str,
    text: str,
    budget: TypographyBudget,
) -> list[TypographyViolation]:
    violations: list[TypographyViolation] = []
    if not text.strip():
        return violations
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    max_lines = budget.max_lines_per_zone.get(zone, 8)
    max_chars = budget.max_chars_per_line.get(zone, 68)
    if len(lines) > max_lines:
        violations.append(
            TypographyViolation(
                zone=zone,
                code="too_many_lines",
                message=f"Zone {zone!r} has {len(lines)} lines, exceeding max {max_lines}.",
                actual=len(lines),
                limit=max_lines,
            )
        )
    longest = max((len(line) for line in lines), default=0)
    if longest > max_chars:
        violations.append(
            TypographyViolation(
                zone=zone,
                code="line_too_long",
                message=f"Zone {zone!r} has a {longest}-char line, exceeding max {max_chars}.",
                actual=longest,
                limit=max_chars,
            )
        )
    return violations


def _extract_beat_fields(
    beat: PedagogyBeat | Mapping[str, Any],
    *,
    subject: str,
    medium: str,
) -> dict[str, Any]:
    if isinstance(beat, PedagogyBeat):
        return {
            "beat_id": beat.beat_id or "beat-01",
            "stage": beat.stage or "concept",
            "title": beat.title,
            "visual_intent": beat.visual_intent.kind,
            "crop_required": beat.visual_intent.crop_required,
            "narration_text": beat.teaching_text,
            "on_screen_text": beat.literal_text or beat.teaching_text,
            "subject": normalize_subject(subject),
            "medium": normalize_medium(medium),
        }
    if not isinstance(beat, Mapping):
        raise ContextualLayoutError("beat must be a PedagogyBeat or mapping")

    vi_raw = beat.get("visual_intent", "structured_text")
    crop_required = bool(beat.get("crop_required", False))
    if isinstance(vi_raw, VisualIntent):
        vi_kind = vi_raw.kind
        crop_required = crop_required or vi_raw.crop_required
    elif isinstance(vi_raw, Mapping):
        vi_kind = str(vi_raw.get("kind") or "structured_text")
        crop_required = crop_required or bool(vi_raw.get("crop_required", False))
    else:
        vi_kind = str(vi_raw or "structured_text")

    narration_text = str(beat.get("narration_text") or beat.get("teaching_text") or "")
    on_screen_text = str(
        beat.get("on_screen_text") or beat.get("literal_text") or narration_text
    )
    return {
        "beat_id": str(beat.get("beat_id") or "beat-01"),
        "stage": str(beat.get("stage") or "concept"),
        "title": str(beat.get("title") or ""),
        "visual_intent": vi_kind,
        "crop_required": crop_required,
        "narration_text": narration_text,
        "on_screen_text": on_screen_text,
        "subject": normalize_subject(subject or str(beat.get("subject") or "")),
        "medium": normalize_medium(medium or str(beat.get("medium") or "")),
    }


def validate_layout_geometry(layout: ContextualFrameLayout) -> list[str]:
    """Return a list of geometry errors; an empty list confirms zero overlap inside 1280x720."""
    errors: list[str] = []
    boxes = layout.zones()
    for box in boxes:
        if not box.inside_canvas(layout.canvas_width, layout.canvas_height):
            errors.append(f"Zone {box.name!r} exceeds {layout.canvas_width}x{layout.canvas_height} canvas.")
        if box.x < SAFE_MARGIN_X or box.x2 > layout.canvas_width - SAFE_MARGIN_X:
            errors.append(f"Zone {box.name!r} violates horizontal safe margin ({SAFE_MARGIN_X}px).")
        if box.y < SAFE_MARGIN_Y or box.y2 > layout.canvas_height - SAFE_MARGIN_Y:
            errors.append(f"Zone {box.name!r} violates vertical safe margin ({SAFE_MARGIN_Y}px).")
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            if a.overlaps(b):
                errors.append(f"Zones {a.name!r} and {b.name!r} overlap.")
    return errors


def build_contextual_layout(
    beat: PedagogyBeat | Mapping[str, Any],
    *,
    asset: AssetRecord | None = None,
    diagram: Mapping[str, Any] | None = None,
    subject: str = "",
    medium: str = "",
    layout_override: str | None = None,
    theme: str | None = None,
    footer_text: str = "",
    font_sizes: Mapping[str, int] | None = None,
) -> ContextualFrameLayout:
    """Build a theme-independent 1280x720 ContextualFrameLayout with full visual intent trace.

    The optional 'theme' argument is accepted solely for caller convenience and is intentionally
    ignored for layout structure, zone coordinates, typography budgets, and visual decisions
    (09-learning-studio-design-system.md: "Choosing a theme never changes the teaching layout").
    """
    _ = theme  # Explicitly unused: layout is strictly theme-independent.
    fields = _extract_beat_fields(beat, subject=subject, medium=medium)

    validated_diagram = validate_diagram_artifact(diagram) if diagram is not None else None
    warnings: list[str] = []

    visual_slot_state: str
    rendered_asset_id: str | None = None
    rendered_diagram: dict[str, Any] | None = None
    decision_reason: str
    provenance_digest: str
    trace_asset_id: str | None = None
    trace_diagram_id: str | None = None

    if asset is not None:
        if not isinstance(asset, AssetRecord):
            raise ContextualLayoutError("asset must be an AssetRecord or None")
        if asset.is_usable:
            visual_slot_state = "verified_crop"
            rendered_asset_id = asset.asset_id
            trace_asset_id = asset.asset_id
            provenance_digest = asset.provenance_digest
            decision_reason = f"Placed human-verified, permitted crop {asset.asset_id!r}."
        else:
            block_msg = asset.blocking_reason or f"Asset {asset.asset_id!r} failed S10-02 verification gate."
            warnings.append(block_msg)
            trace_asset_id = asset.asset_id
            if validated_diagram is not None:
                visual_slot_state = "original_diagram"
                rendered_diagram = validated_diagram
                trace_diagram_id = validated_diagram["diagram_id"]
                provenance_digest = validated_diagram["provenance_digest"]
                decision_reason = (
                    f"Refused unverified/blocked crop {asset.asset_id!r}; "
                    f"fell back to validated original diagram {trace_diagram_id!r}."
                )
            else:
                visual_slot_state = "blocked_unverified_crop"
                provenance_digest = asset.provenance_digest
                decision_reason = (
                    f"Refused unverified/blocked crop {asset.asset_id!r} ({block_msg}); "
                    "no visual rendered."
                )
    elif validated_diagram is not None:
        visual_slot_state = "original_diagram"
        rendered_diagram = validated_diagram
        trace_diagram_id = validated_diagram["diagram_id"]
        provenance_digest = validated_diagram["provenance_digest"]
        decision_reason = f"Placed validated original diagram {trace_diagram_id!r} ({validated_diagram['kind']})."
    else:
        visual_slot_state = "text_only"
        provenance_digest = sha256_json(
            {
                "beat_id": fields["beat_id"],
                "stage": fields["stage"],
                "visual_intent": fields["visual_intent"],
                "on_screen_text": fields["on_screen_text"],
            }
        )
        if fields["crop_required"]:
            warnings.append(
                f"Beat {fields['beat_id']!r} marked crop_required=True but no verified crop was supplied; "
                "using structured text_only fallback."
            )
            decision_reason = "Required crop unavailable; fell back cleanly to text_only with warning."
        else:
            decision_reason = "Structured text-only layout; no forced image quota."

    if layout_override is not None:
        if layout_override not in LAYOUT_FAMILIES:
            raise ContextualLayoutError(
                f"layout_override must be one of {LAYOUT_FAMILIES}, got {layout_override!r}"
            )
        layout_family = layout_override
    else:
        layout_family = select_layout_family(
            fields["stage"],
            fields["visual_intent"],
            has_verified_crop=(visual_slot_state == "verified_crop"),
            has_diagram=(visual_slot_state == "original_diagram"),
        )

    include_visual = visual_slot_state in ("verified_crop", "original_diagram")
    if layout_family in ("text_only_focus", "recap_cards") and include_visual and layout_override is None:
        include_visual = False
        visual_slot_state = "text_only"
        rendered_asset_id = None
        rendered_diagram = None
        trace_asset_id = None
        trace_diagram_id = None
        decision_reason = f"Layout family {layout_family!r} is text-led; no forced image placed."

    header_box, primary_box, visual_box, footer_box = _compute_zones(
        layout_family,
        include_visual=include_visual,
    )

    combined_text = f"{fields['title']}\n{fields['on_screen_text']}\n{footer_text}"
    has_devanagari = bool(_DEVANAGARI_RE.search(combined_text))
    typography = build_typography_budget(
        layout_family,
        medium=fields["medium"],
        has_devanagari=has_devanagari,
        has_visual=(visual_box is not None),
    )

    violations: list[TypographyViolation] = []
    violations.extend(_check_zone_text("header", fields["title"], typography))
    violations.extend(_check_zone_text("primary_text", fields["on_screen_text"], typography))
    violations.extend(_check_zone_text("footer", footer_text, typography))

    if font_sizes:
        min_map = {
            "header": typography.header_min_px,
            "primary_text": typography.body_min_px,
            "footer": typography.footer_min_px,
        }
        for zone_key, min_px in min_map.items():
            if zone_key in font_sizes and font_sizes[zone_key] < min_px:
                violations.append(
                    TypographyViolation(
                        zone=zone_key,
                        code="font_below_minimum",
                        message=f"Zone {zone_key!r} font size {font_sizes[zone_key]}px is below minimum {min_px}px.",
                        actual=font_sizes[zone_key],
                        limit=min_px,
                    )
                )

    trace = VisualIntentTrace(
        beat_id=fields["beat_id"],
        stage=fields["stage"],
        requested_visual_intent=fields["visual_intent"],
        selected_layout_family=layout_family,
        visual_slot_state=visual_slot_state,
        decision_reason=decision_reason,
        provenance_digest=provenance_digest,
        asset_id=trace_asset_id,
        diagram_id=trace_diagram_id,
        theme_independent=True,
    )

    layout = ContextualFrameLayout(
        layout_family=layout_family,
        canvas_width=CANVAS_WIDTH,
        canvas_height=CANVAS_HEIGHT,
        header_box=header_box,
        primary_text_box=primary_box,
        visual_box=visual_box,
        footer_box=footer_box,
        visual_slot_state=visual_slot_state,
        typography=typography,
        typography_violations=tuple(violations),
        visual_intent_trace=trace,
        subject=fields["subject"],
        medium=fields["medium"],
        stage=fields["stage"],
        rendered_asset_id=rendered_asset_id,
        rendered_diagram=rendered_diagram,
        warnings=tuple(warnings),
        theme_independent=True,
    )

    geom_errors = validate_layout_geometry(layout)
    if geom_errors:
        raise ContextualLayoutError("Invalid layout geometry: " + "; ".join(geom_errors))
    return layout
