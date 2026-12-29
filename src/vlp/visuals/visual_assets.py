"""Sprint 10.5: Educational visual asset tracing, rights fallback policy, and poem stanza checks.

Traces each textbook crop or slide figure across four stages without ever auto-verifying a crop
or adding decorative fallback images:

    source -> chosen_slide -> projection -> rendered_frame

Fallback rules when rights are missing or verification is incomplete:
- ``unverified_or_missing_rights`` -> ``text_only`` (never render unverified textbook material)
- ``missing_or_stale_asset``       -> ``text_only`` (flag missing/changed file clearly)
- ``unassigned_or_changed_slide``  -> ``text_only`` (wait for explicit slide choice or review)
- ``ok``                           -> ``render_crop`` (crop is permitted and projected onto the slide)
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.config import Series
from vlp.figures import image_mapping
from vlp.lessons.lesson import Lesson, LessonError
from vlp.util import atomic_write_json, read_json, sha256_file, sha256_json

Record = dict[str, Any]
_TRUNCATION = re.compile(r"(?:\.{3}|…)\s*$")


def classify_fallback(crop: Record | None, assignment: Record | None) -> tuple[str, str]:
    """Return ``(fallback_action, reason_code)`` for a crop assignment."""
    if crop is None:
        return "text_only", "missing_or_stale_asset"
    if crop.get("state") != "cropped":
        return "text_only", "missing_or_stale_asset"
    if not crop.get("verified"):
        return "text_only", "unverified_or_missing_rights"
    if not assignment or not assignment.get("target"):
        return "text_only", "unassigned_or_changed_slide"
    warning = str(assignment.get("warning") or "")
    if warning == image_mapping.VERIFY:
        return "text_only", "unverified_or_missing_rights"
    if warning:
        return "text_only", "unassigned_or_changed_slide"
    return "render_crop", "ok"


def _load_chunk_map(ep_dir: Path) -> tuple[dict[str, Record], bool, str | None]:
    manifest_path = ep_dir / "chunks" / "manifest.json"
    has_video = (ep_dir / "final.mp4").is_file() and not (ep_dir / "final.mp4").is_symlink()
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return {}, has_video, None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, has_video, None
    by_id = {
        str(c.get("id")): c
        for c in (manifest.get("chunks") or [])
        if isinstance(c, dict) and c.get("id")
    }
    stitched = manifest.get("stitched") if isinstance(manifest.get("stitched"), dict) else {}
    return by_id, has_video, stitched.get("video_sha256")


def trace_assets(series: Series, episode: str) -> dict[str, Any]:
    """Build a 4-stage visibility trace for every crop in `episode` (read-only)."""
    lesson_path = series.lesson_path(episode)
    if lesson_path.is_symlink() or not lesson_path.is_file():
        raise LessonError("Lesson file not found.")
    lesson = Lesson.load(lesson_path)
    crops = image_mapping.inventory(series, lesson_path)
    previous = (lesson.data.get("meta") or {}).get("image_assignments", {})
    assignments = image_mapping.apply_mapping(
        {"meta": dict(lesson.data.get("meta") or {}), "slides": [dict(s) for s in lesson.slides]},
        crops,
        previous,
    ) if crops else {}

    by_content_id = {
        str(s.get("content_id")): (idx, s)
        for idx, s in enumerate(lesson.slides, 1)
        if s.get("content_id")
    }
    ep_dir = series.out_dir / episode
    chunks_by_id, has_video, video_sha = _load_chunk_map(ep_dir)
    video_matches_manifest = bool(
        has_video and video_sha and sha256_file(ep_dir / "final.mp4") == video_sha
    )

    items: list[Record] = []
    for crop in crops:
        cid = str(crop["id"])
        row = assignments.get(cid, {})
        fallback, code = classify_fallback(crop, row)
        target_cid = str(row.get("target") or "")
        slide_index, slide = by_content_id.get(target_cid, (None, None))
        slide_id = str(slide.get("id") or "") if slide else ""
        projected = bool(
            slide is not None
            and slide.get("figure") == crop.get("name")
            and slide.get("mapped_crop") == cid
        )
        chunk = chunks_by_id.get(slide_id) if slide_id else None
        rendered = bool(chunk is not None and has_video and video_matches_manifest)
        items.append({
            "crop_id": cid,
            "name": crop.get("name"),
            "source": {
                "path": crop.get("source"),
                "page": crop.get("page"),
                "checksum": crop.get("checksum"),
                "state": crop.get("state"),
                "verified": bool(crop.get("verified")),
            },
            "chosen_slide": {
                "content_id": target_cid or None,
                "slide_id": slide_id or None,
                "slide_index": slide_index,
                "mode": row.get("mode"),
                "method": row.get("method"),
                "warning": row.get("warning") or "",
            },
            "projection": {
                "projected": projected,
                "fallback": fallback,
                "reason_code": code,
            },
            "rendered_frame": {
                "has_video": has_video,
                "chunk_present": chunk is not None,
                "video_matches_manifest": video_matches_manifest,
                "visible_in_render": bool(projected and rendered and fallback == "render_crop"),
            },
        })

    poem_issues = check_lesson_poems(lesson)
    return {
        "series": series.name,
        "episode": episode,
        "total_crops": len(items),
        "permitted_crops": sum(i["projection"]["fallback"] == "render_crop" for i in items),
        "blocked_crops": sum(i["projection"]["fallback"] != "render_crop" for i in items),
        "visible_in_render": sum(i["rendered_frame"]["visible_in_render"] for i in items),
        "items": items,
        "poem_issues": poem_issues,
    }


def check_poem_integrity(slide: Record) -> list[str]:
    """Flag omitted or truncated stanza lines on poem slides without rewriting dialect wording."""
    if slide.get("teaching_intent") != "poem":
        return []
    body = slide.get("body")
    if not isinstance(body, list) or not body:
        return ["Poem slide has no stanza lines."]
    issues: list[str] = []
    for idx, line in enumerate(body, 1):
        text = str(line or "").strip()
        if not text:
            issues.append(f"Poem line {idx} is blank.")
        elif _TRUNCATION.search(text):
            issues.append(f"Poem line {idx} ends with an ellipsis; preserve the complete stanza.")
    return issues


def check_lesson_poems(lesson: Lesson) -> list[Record]:
    out: list[Record] = []
    for idx, slide in enumerate(lesson.slides, 1):
        issues = check_poem_integrity(slide)
        if issues:
            out.append({"slide_index": idx, "slide_id": slide.get("id"), "issues": issues})
    return out


# ---------------------------------------------------------------------------
# Sprint 15 (Phase C, Package C1): Visual Asset Registry & Concept Matching
# ---------------------------------------------------------------------------

ASSET_REGISTRY_SCHEMA_VERSION = 1

RIGHTS_STATUSES: tuple[str, ...] = ("permitted", "restricted", "unknown")
REVIEW_STATUSES: tuple[str, ...] = (
    "verified",
    "pending_human_review",
    "rejected",
    "missing",
    "uncertain",
)
MATCH_STATUSES: tuple[str, ...] = (
    "matched",
    "blocked_pending_review",
    "blocked_rejected",
    "blocked_rights",
    "uncertain",
    "missing",
)
BOUNDS_UNITS: tuple[str, ...] = ("normalized", "px")

MEDIUM_ALIASES: dict[str, str] = {
    "mr": "marathi",
    "marathi": "marathi",
    "en": "english",
    "english": "english",
    "hi": "hindi",
    "hindi": "hindi",
}
MEDIUM_TO_SHORT: dict[str, str] = {
    "marathi": "mr",
    "english": "en",
    "hindi": "hi",
}

_TOKEN_RE = re.compile(r"[\w\u0900-\u097f]+", re.UNICODE)


class VisualAssetError(ValueError):
    """Raised when visual asset registry or crop bounds data is invalid."""


def normalize_medium(medium: str | None) -> str:
    """Normalize medium codes accepting both short (mr/en/hi) and full names."""
    raw = str(medium or "").strip().casefold()
    if not raw:
        return ""
    return MEDIUM_ALIASES.get(raw, raw)


def normalize_subject(subject: str | None) -> str:
    """Normalize subject identifier for deterministic comparison."""
    return re.sub(r"\s+", "_", str(subject or "").strip().casefold())


def _normalize_tags(tags: Sequence[str] | None) -> list[str]:
    if not tags:
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in tags:
        tag = str(raw or "").strip()
        if not tag:
            continue
        key = tag.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(tag)
    return cleaned


def _tokenize(text: str) -> set[str]:
    return {m.group(0).casefold() for m in _TOKEN_RE.finditer(text or "") if m.group(0)}


@dataclass(frozen=True)
class CropBounds:
    """Validated crop bounding box in normalized [0..1] or pixel coordinates."""

    x: float
    y: float
    width: float
    height: float
    unit: str = "normalized"

    def __post_init__(self) -> None:
        if self.unit not in BOUNDS_UNITS:
            raise VisualAssetError(f"bounds.unit must be one of {BOUNDS_UNITS}, got {self.unit!r}")
        for name, val in (
            ("x", self.x),
            ("y", self.y),
            ("width", self.width),
            ("height", self.height),
        ):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise VisualAssetError(f"bounds.{name} must be a finite number, got {val!r}")
        if self.x < 0 or self.y < 0:
            raise VisualAssetError(f"bounds x/y must be >= 0, got ({self.x}, {self.y})")
        if self.width <= 0 or self.height <= 0:
            raise VisualAssetError(f"bounds width/height must be > 0, got ({self.width}, {self.height})")
        if self.unit == "normalized":
            eps = 1e-6
            if self.x >= 1.0 or self.y >= 1.0:
                raise VisualAssetError(f"normalized bounds x/y must be < 1.0, got ({self.x}, {self.y})")
            if self.x + self.width > 1.0 + eps or self.y + self.height > 1.0 + eps:
                raise VisualAssetError(
                    f"normalized bounds exceed 1.0: x+w={self.x + self.width}, y+h={self.y + self.height}"
                )

    @property
    def x2(self) -> float:
        return self.x + self.width

    @property
    def y2(self) -> float:
        return self.y + self.height

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": float(self.x),
            "y": float(self.y),
            "width": float(self.width),
            "height": float(self.height),
            "unit": self.unit,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CropBounds:
        if not isinstance(data, Mapping):
            raise VisualAssetError("bounds must be a mapping")
        for key in ("x", "y", "width", "height"):
            if key not in data:
                raise VisualAssetError(f"bounds missing required field {key!r}")
            raw_val = data[key]
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
                raise VisualAssetError(f"bounds.{key} must be numeric, got {raw_val!r}")
        return cls(
            x=float(data["x"]),
            y=float(data["y"]),
            width=float(data["width"]),
            height=float(data["height"]),
            unit=str(data.get("unit", "normalized")),
        )

    @classmethod
    def from_xyxy(cls, box: Sequence[float], *, unit: str = "normalized") -> CropBounds:
        """Convert [x0, y0, x1, y1] coordinates (as used in figure_provenance) to CropBounds."""
        if len(box) != 4:
            raise VisualAssetError(f"xyxy box must have 4 numbers, got {len(box)}")
        for v in box:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise VisualAssetError(f"xyxy coordinates must be numeric, got {v!r}")
        x0, y0, x1, y1 = (float(v) for v in box)
        return cls(x=x0, y=y0, width=x1 - x0, height=y1 - y0, unit=unit)


@dataclass
class AssetRecord:
    """One tracked visual asset with rights, human review state, and provenance."""

    asset_id: str
    source_id: str
    page: int
    bounds: CropBounds
    rights_status: str = "unknown"
    review_status: str = "pending_human_review"
    concept_tags: list[str] = field(default_factory=list)
    subject: str = ""
    medium: str = ""
    provenance_digest: str = ""
    caption: str = ""
    section_id: str = ""
    file_path: str = ""
    png_sha256: str = ""
    edition: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        self.asset_id = str(self.asset_id or "").strip()
        if not self.asset_id:
            raise VisualAssetError("asset_id must be a non-empty string")
        self.source_id = str(self.source_id or "").strip()
        if not self.source_id:
            raise VisualAssetError("source_id must be a non-empty string")
        if isinstance(self.page, bool) or not isinstance(self.page, int) or self.page < 1:
            raise VisualAssetError(f"page must be an integer >= 1, got {self.page!r}")
        if not isinstance(self.bounds, CropBounds):
            raise VisualAssetError("bounds must be a CropBounds instance")
        if self.rights_status not in RIGHTS_STATUSES:
            raise VisualAssetError(
                f"rights_status must be one of {RIGHTS_STATUSES}, got {self.rights_status!r}"
            )
        if self.review_status not in REVIEW_STATUSES:
            raise VisualAssetError(
                f"review_status must be one of {REVIEW_STATUSES}, got {self.review_status!r}"
            )
        self.concept_tags = _normalize_tags(self.concept_tags)
        self.subject = normalize_subject(self.subject)
        self.medium = normalize_medium(self.medium)
        self.caption = str(self.caption or "").strip()
        self.section_id = str(self.section_id or "").strip()
        self.file_path = str(self.file_path or "").strip()
        self.png_sha256 = str(self.png_sha256 or "").strip()
        self.edition = str(self.edition or "").strip()
        self.notes = str(self.notes or "").strip()
        self.provenance_digest = str(self.provenance_digest or "").strip()
        if not self.provenance_digest:
            self.provenance_digest = self.compute_provenance_digest()

    def compute_provenance_digest(self) -> str:
        """Deterministic SHA-256 provenance digest for cache and trace integrity."""
        return sha256_json(
            {
                "asset_id": self.asset_id,
                "source_id": self.source_id,
                "page": self.page,
                "bounds": self.bounds.to_dict(),
                "rights_status": self.rights_status,
                "review_status": self.review_status,
                "subject": self.subject,
                "medium": self.medium,
                "png_sha256": self.png_sha256,
                "edition": self.edition,
            }
        )

    @property
    def is_usable(self) -> bool:
        """Only permitted AND human-verified assets may be placed in teaching frames (S10-02)."""
        return self.rights_status == "permitted" and self.review_status == "verified"

    @property
    def blocking_reason(self) -> str | None:
        if self.rights_status != "permitted":
            return (
                f"Asset {self.asset_id!r} rights_status is {self.rights_status!r}; "
                "permitted reuse rights are required."
            )
        if self.review_status == "pending_human_review":
            return f"Asset {self.asset_id!r} is pending human crop verification (S10-02)."
        if self.review_status == "rejected":
            return f"Asset {self.asset_id!r} was rejected during human review and cannot be rendered."
        if self.review_status == "uncertain":
            return f"Asset {self.asset_id!r} review_status is uncertain and requires human confirmation."
        if self.review_status == "missing":
            return f"Asset {self.asset_id!r} source or cropped image file is missing."
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "source_id": self.source_id,
            "page": self.page,
            "bounds": self.bounds.to_dict(),
            "rights_status": self.rights_status,
            "review_status": self.review_status,
            "concept_tags": list(self.concept_tags),
            "subject": self.subject,
            "medium": self.medium,
            "provenance_digest": self.provenance_digest,
            "caption": self.caption,
            "section_id": self.section_id,
            "file_path": self.file_path,
            "png_sha256": self.png_sha256,
            "edition": self.edition,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AssetRecord:
        if not isinstance(data, Mapping):
            raise VisualAssetError("asset record must be a mapping")
        bounds_raw = data.get("bounds")
        if isinstance(bounds_raw, Mapping):
            bounds = CropBounds.from_dict(bounds_raw)
        elif isinstance(bounds_raw, (list, tuple)):
            bounds = CropBounds.from_xyxy(bounds_raw)
        else:
            raise VisualAssetError("asset record missing valid 'bounds'")
        return cls(
            asset_id=str(data.get("asset_id", "")),
            source_id=str(data.get("source_id", "")),
            page=data.get("page", 0),  # type: ignore[arg-type]
            bounds=bounds,
            rights_status=str(data.get("rights_status", "unknown")),
            review_status=str(data.get("review_status", "pending_human_review")),
            concept_tags=list(data.get("concept_tags") or []),
            subject=str(data.get("subject", "")),
            medium=str(data.get("medium", "")),
            provenance_digest=str(data.get("provenance_digest", "")),
            caption=str(data.get("caption", "")),
            section_id=str(data.get("section_id", "")),
            file_path=str(data.get("file_path", "")),
            png_sha256=str(data.get("png_sha256", "")),
            edition=str(data.get("edition", "")),
            notes=str(data.get("notes", "")),
        )


@dataclass(frozen=True)
class AssetMatchCandidate:
    """One ranked candidate considered during concept-to-figure matching."""

    asset_id: str
    score: float
    matched_tags: tuple[str, ...]
    rights_status: str
    review_status: str
    usable: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "score": round(self.score, 4),
            "matched_tags": list(self.matched_tags),
            "rights_status": self.rights_status,
            "review_status": self.review_status,
            "usable": self.usable,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class AssetMatchResult:
    """Deterministic result of concept-to-figure matching with strict S10-02 gating."""

    status: str
    asset: AssetRecord | None
    reason: str
    action: str = ""
    score: float = 0.0
    blocked_asset_id: str | None = None
    candidates: tuple[AssetMatchCandidate, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in MATCH_STATUSES:
            raise VisualAssetError(f"status must be one of {MATCH_STATUSES}, got {self.status!r}")
        if self.status == "matched" and (self.asset is None or not self.asset.is_usable):
            raise VisualAssetError("status='matched' requires a permitted and verified AssetRecord")
        if self.status != "matched" and self.asset is not None:
            raise VisualAssetError(f"status={self.status!r} must never return a renderable asset")

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "asset": self.asset.to_dict() if self.asset is not None else None,
            "blocked_asset_id": self.blocked_asset_id,
            "reason": self.reason,
            "action": self.action,
            "score": round(self.score, 4),
            "candidates": [c.to_dict() for c in self.candidates],
        }


def asset_record_from_crop_metadata(
    crop: Mapping[str, Any],
    *,
    default_rights: str = "unknown",
    default_subject: str = "",
    default_medium: str = "",
) -> AssetRecord:
    """Non-destructively adapt an existing crop/inventory/provenance dict into an AssetRecord.

    Never auto-verifies a crop: only records with verified=True and state='cropped'
    (or explicit review_status='verified' alongside verified=True) become 'verified'.
    """
    if not isinstance(crop, Mapping):
        raise VisualAssetError("crop metadata must be a mapping")
    asset_id = str(crop.get("asset_id") or crop.get("id") or crop.get("name") or "").strip()
    source_id = str(crop.get("source_id") or crop.get("path") or crop.get("source") or "").strip()
    page_raw = crop.get("page", 1)
    if isinstance(page_raw, bool) or not isinstance(page_raw, int) or page_raw < 1:
        raise VisualAssetError(f"crop metadata page must be an integer >= 1, got {page_raw!r}")

    bounds_raw = crop.get("bounds") or crop.get("bbox") or crop.get("box") or crop.get("crop")
    if isinstance(bounds_raw, CropBounds):
        bounds = bounds_raw
    elif isinstance(bounds_raw, Mapping):
        bounds = CropBounds.from_dict(bounds_raw)
    elif isinstance(bounds_raw, (list, tuple)) and len(bounds_raw) == 4:
        unit = "px" if any(float(v) > 1.0 + 1e-6 for v in bounds_raw) else "normalized"
        bounds = CropBounds.from_xyxy(bounds_raw, unit=unit)
    else:
        bounds = CropBounds(x=0.0, y=0.0, width=1.0, height=1.0, unit="normalized")

    state = str(crop.get("state") or "").strip().casefold()
    explicit_review = str(crop.get("review_status") or "").strip().casefold()
    verified_flag = crop.get("verified") is True
    rejected_flag = crop.get("rejected") is True

    if rejected_flag or state == "rejected" or explicit_review == "rejected":
        review_status = "rejected"
    elif state in ("missing", "stale") or explicit_review == "missing":
        review_status = "missing"
    elif explicit_review == "pending_human_review":
        review_status = "pending_human_review"
    elif explicit_review == "uncertain":
        review_status = "uncertain"
    elif verified_flag and (state in ("", "cropped") or explicit_review == "verified"):
        review_status = "verified"
    else:
        review_status = "pending_human_review"

    rights_raw = str(crop.get("rights_status") or default_rights).strip().casefold()
    rights_status = rights_raw if rights_raw in RIGHTS_STATUSES else "unknown"

    raw_tags = crop.get("concept_tags") or crop.get("tags") or []
    tags: list[str] = [str(t) for t in raw_tags] if isinstance(raw_tags, (list, tuple)) else []
    for anchor_key in ("section_id", "paragraph", "stanza", "region"):
        anchor_val = crop.get(anchor_key)
        if anchor_val is not None and str(anchor_val).strip():
            tags.append(f"{anchor_key}:{str(anchor_val).strip()}")

    return AssetRecord(
        asset_id=asset_id,
        source_id=source_id,
        page=page_raw,
        bounds=bounds,
        rights_status=rights_status,
        review_status=review_status,
        concept_tags=tags,
        subject=str(crop.get("subject") or default_subject),
        medium=str(crop.get("medium") or default_medium),
        provenance_digest=str(crop.get("provenance_digest") or crop.get("evidence") or ""),
        caption=str(crop.get("caption") or crop.get("label") or ""),
        section_id=str(crop.get("section_id") or ""),
        file_path=str(crop.get("file_path") or crop.get("png_path") or ""),
        png_sha256=str(crop.get("png_sha256") or crop.get("checksum") or crop.get("source_sha256") or ""),
        edition=str(crop.get("edition") or ""),
        notes=str(crop.get("notes") or ""),
    )


class VisualAssetRegistry:
    """In-memory and JSON-serializable registry of educational visual assets (Package C1)."""

    def __init__(self, assets: Sequence[AssetRecord] | None = None) -> None:
        self._assets: dict[str, AssetRecord] = {}
        for record in assets or ():
            self.register(record)

    def __len__(self) -> int:
        return len(self._assets)

    def register(self, record: AssetRecord, *, overwrite: bool = False) -> AssetRecord:
        if not isinstance(record, AssetRecord):
            raise VisualAssetError("record must be an AssetRecord")
        if record.asset_id in self._assets and not overwrite:
            raise VisualAssetError(f"asset_id {record.asset_id!r} already exists in registry")
        self._assets[record.asset_id] = record
        return record

    def get(self, asset_id: str) -> AssetRecord | None:
        return self._assets.get(asset_id)

    def remove(self, asset_id: str) -> bool:
        return self._assets.pop(asset_id, None) is not None

    def list_assets(
        self,
        *,
        subject: str | None = None,
        medium: str | None = None,
        source_id: str | None = None,
        usable_only: bool = False,
    ) -> list[AssetRecord]:
        norm_subject = normalize_subject(subject) if subject else ""
        norm_medium = normalize_medium(medium) if medium else ""
        results: list[AssetRecord] = []
        for asset_id in sorted(self._assets):
            rec = self._assets[asset_id]
            if norm_subject and rec.subject != norm_subject:
                continue
            if norm_medium and rec.medium != norm_medium:
                continue
            if source_id and rec.source_id != source_id:
                continue
            if usable_only and not rec.is_usable:
                continue
            results.append(rec)
        return results

    def import_crop_metadata(
        self,
        records: Sequence[Mapping[str, Any]],
        *,
        default_rights: str = "unknown",
        default_subject: str = "",
        default_medium: str = "",
        overwrite: bool = False,
    ) -> list[AssetRecord]:
        """Non-destructively import existing crop/inventory metadata dicts."""
        imported: list[AssetRecord] = []
        for raw in records:
            rec = asset_record_from_crop_metadata(
                raw,
                default_rights=default_rights,
                default_subject=default_subject,
                default_medium=default_medium,
            )
            self.register(rec, overwrite=overwrite)
            imported.append(rec)
        return imported

    def summary(self) -> dict[str, Any]:
        by_review: dict[str, int] = dict.fromkeys(REVIEW_STATUSES, 0)
        by_rights: dict[str, int] = dict.fromkeys(RIGHTS_STATUSES, 0)
        usable = 0
        for rec in self._assets.values():
            by_review[rec.review_status] = by_review.get(rec.review_status, 0) + 1
            by_rights[rec.rights_status] = by_rights.get(rec.rights_status, 0) + 1
            if rec.is_usable:
                usable += 1
        return {
            "total": len(self._assets),
            "usable": usable,
            "blocked": len(self._assets) - usable,
            "by_review_status": by_review,
            "by_rights_status": by_rights,
        }

    def match_asset_for_concept(
        self,
        concept_tags: Sequence[str],
        *,
        subject: str = "",
        medium: str = "",
        source_id: str | None = None,
        page: int | None = None,
        section_id: str | None = None,
        min_score: float = 0.25,
        ambiguity_margin: float = 0.10,
    ) -> AssetMatchResult:
        """Deterministically match a concept to a registered asset with strict S10-02 gating.

        Only assets with rights_status=='permitted' AND review_status=='verified' return
        status=='matched'. Unverified, rejected, restricted, uncertain, or missing matches
        are explicitly surfaced and never silently substituted or auto-approved.
        """
        query_tags = _normalize_tags(concept_tags)
        if not query_tags:
            return AssetMatchResult(
                status="missing",
                asset=None,
                reason="No concept tags were supplied for asset matching.",
                action="Provide at least one concept tag or use a structured-text/original-diagram layout.",
            )

        query_lower = {t.casefold() for t in query_tags}
        query_tokens = set().union(*(_tokenize(t) for t in query_tags))
        norm_subject = normalize_subject(subject)
        norm_medium = normalize_medium(medium)

        scored: list[tuple[float, AssetRecord, tuple[str, ...]]] = []
        for asset_id in sorted(self._assets):
            rec = self._assets[asset_id]
            if norm_subject and rec.subject and rec.subject != norm_subject:
                continue
            if norm_medium and rec.medium and rec.medium != norm_medium:
                continue
            if source_id and rec.source_id != source_id:
                continue

            rec_tags_lower = {t.casefold(): t for t in rec.concept_tags}
            exact_hits = sorted(rec_tags_lower[k] for k in query_lower if k in rec_tags_lower)
            rec_tokens = set().union(*(_tokenize(t) for t in rec.concept_tags)) if rec.concept_tags else set()
            caption_tokens = _tokenize(rec.caption)
            all_rec_tokens = rec_tokens | caption_tokens

            exact_ratio = len(exact_hits) / len(query_lower) if query_lower else 0.0
            token_overlap = query_tokens & all_rec_tokens
            token_ratio = len(token_overlap) / len(query_tokens) if query_tokens else 0.0

            base_score = 0.56 * exact_ratio + 0.24 * token_ratio
            if base_score <= 0.0:
                continue

            bonus = 0.0
            if page is not None:
                if rec.page == page:
                    bonus += 0.12
                elif abs(rec.page - page) == 1:
                    bonus += 0.04
            if section_id and rec.section_id and rec.section_id.casefold() == section_id.casefold():
                bonus += 0.08

            total_score = min(1.0, base_score + bonus)
            if total_score >= min_score:
                matched_labels = tuple(exact_hits) if exact_hits else tuple(sorted(token_overlap))
                scored.append((total_score, rec, matched_labels))

        if not scored:
            return AssetMatchResult(
                status="missing",
                asset=None,
                reason=f"No registered asset matched concept tags {query_tags!r}.",
                action="Add and verify a permitted textbook crop, or use a validated original diagram / text-only layout.",
            )

        scored.sort(key=lambda item: (-item[0], item[1].asset_id))
        candidates = tuple(
            AssetMatchCandidate(
                asset_id=rec.asset_id,
                score=score,
                matched_tags=matched,
                rights_status=rec.rights_status,
                review_status=rec.review_status,
                usable=rec.is_usable,
                reason=rec.blocking_reason or "permitted and human-verified",
            )
            for score, rec, matched in scored
        )

        top_score, top_rec, _ = scored[0]

        if top_rec.rights_status != "permitted":
            return AssetMatchResult(
                status="blocked_rights",
                asset=None,
                blocked_asset_id=top_rec.asset_id,
                score=top_score,
                reason=top_rec.blocking_reason or "Asset reuse rights are not permitted.",
                action=(
                    "Confirm permitted reuse rights for this source asset or fall back to an "
                    "original diagram / text-only layout."
                ),
                candidates=candidates,
            )

        if top_rec.review_status == "pending_human_review":
            return AssetMatchResult(
                status="blocked_pending_review",
                asset=None,
                blocked_asset_id=top_rec.asset_id,
                score=top_score,
                reason=top_rec.blocking_reason or "Asset is pending human crop verification (S10-02).",
                action="Complete human crop verification (S10-02) before placing this crop in a rendered frame.",
                candidates=candidates,
            )

        if top_rec.review_status == "rejected":
            return AssetMatchResult(
                status="blocked_rejected",
                asset=None,
                blocked_asset_id=top_rec.asset_id,
                score=top_score,
                reason=top_rec.blocking_reason or "Asset was rejected in human review.",
                action="Re-crop and re-verify the figure, or use a validated original diagram / text-only layout.",
                candidates=candidates,
            )

        if top_rec.review_status == "uncertain":
            return AssetMatchResult(
                status="uncertain",
                asset=None,
                blocked_asset_id=top_rec.asset_id,
                score=top_score,
                reason=top_rec.blocking_reason or "Asset review state is uncertain.",
                action="Human review is required to confirm this figure matches the target concept.",
                candidates=candidates,
            )

        if top_rec.review_status == "missing":
            return AssetMatchResult(
                status="missing",
                asset=None,
                blocked_asset_id=top_rec.asset_id,
                score=top_score,
                reason=top_rec.blocking_reason or "Asset file is missing.",
                action="Restore or re-extract the crop file and re-verify it before rendering.",
                candidates=candidates,
            )

        if len(scored) >= 2 and (top_score - scored[1][0]) < ambiguity_margin:
            second_rec = scored[1][1]
            return AssetMatchResult(
                status="uncertain",
                asset=None,
                blocked_asset_id=top_rec.asset_id,
                score=top_score,
                reason=(
                    f"Ambiguous match between {top_rec.asset_id!r} ({top_score:.2f}) and "
                    f"{second_rec.asset_id!r} ({scored[1][0]:.2f})."
                ),
                action="Select the intended asset explicitly or narrow concept tags / page / section_id.",
                candidates=candidates,
            )

        return AssetMatchResult(
            status="matched",
            asset=top_rec,
            score=top_score,
            reason=f"Matched permitted and human-verified asset {top_rec.asset_id!r}.",
            action="",
            candidates=candidates,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": ASSET_REGISTRY_SCHEMA_VERSION,
            "assets": [self._assets[k].to_dict() for k in sorted(self._assets)],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisualAssetRegistry:
        if not isinstance(data, Mapping):
            raise VisualAssetError("registry payload must be a mapping")
        version = data.get("schema_version", ASSET_REGISTRY_SCHEMA_VERSION)
        if version != ASSET_REGISTRY_SCHEMA_VERSION:
            raise VisualAssetError(f"unsupported asset registry schema_version: {version!r}")
        raw_assets = data.get("assets", [])
        if not isinstance(raw_assets, list):
            raise VisualAssetError("registry 'assets' must be a list")
        return cls([AssetRecord.from_dict(item) for item in raw_assets])

    def save(self, path: Path) -> None:
        atomic_write_json(path, self.to_dict())

    @classmethod
    def load(cls, path: Path) -> VisualAssetRegistry:
        data = read_json(path)
        if not isinstance(data, Mapping):
            raise VisualAssetError(f"asset registry file {path} must contain a JSON object")
        return cls.from_dict(data)
